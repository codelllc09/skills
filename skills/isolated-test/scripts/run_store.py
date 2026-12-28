"""Only the outer process sees the registry. A marker in a worktree is never authority."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import sys
import time

RUN = re.compile(r"run\.[0-9a-f]{32}")
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def reserved(path):
    # This is a refusal rule only. Names never grant permission to remove anything.
    return path.parent.name == "isolated-test" and RUN.fullmatch(path.name.removesuffix(".json"))


def lock(fd, writer):
    flags = (fcntl.LOCK_EX if writer else fcntl.LOCK_SH) | fcntl.LOCK_NB
    try:
        fcntl.flock(fd, flags)
    except BlockingIOError:
        # Concurrent siblings can briefly check the same ancestor.
        time.sleep(0.01)
        try:
            fcntl.flock(fd, flags)
        except BlockingIOError:
            raise ValueError("input/output tree already in use") from None


def locked(path, writer, regular=False):
    flags = (os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK) if regular else DIRECTORY
    fd = os.open(path, flags)
    try:
        if regular and not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("expected a regular file")
        lock(fd, writer)
        return fd
    except BaseException:
        os.close(fd)
        raise


def check_parents(path, writer, creating=False):
    if reserved(path):
        raise ValueError("reserved run storage")
    for parent in path.parents:
        if parent in (Path("/"), Path("/tmp")):
            break
        if reserved(parent):
            raise ValueError("reserved run storage")
        try:
            os.close(locked(parent, writer))
        except FileNotFoundError:
            if not creating:
                raise


def absolute(value, *, mount=False):
    p = Path(value)
    if not value or (".." in p.parts and not mount) or any(ord(c) < 32 for c in str(p)):
        raise ValueError("invalid path")
    resolved = p.resolve()
    p = Path(os.path.abspath(p))
    if resolved != p or p.resolve() != p:
        raise ValueError("symlink in path (use an explicit physical path)")
    return p


def registry():
    base = os.getenv("ISO_ROOT") or os.getenv("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    if not os.path.isabs(base):
        raise ValueError("ISO_ROOT and XDG_CACHE_HOME must be absolute")
    p = absolute(base)
    if p in (Path("/"), Path.home(), Path("/tmp")) or any(
        p == Path(d) or Path(d) in p.parents for d in ("/dev", "/sys", "/proc", "/etc", "/usr")
    ):
        raise ValueError("choose a dedicated private storage directory")
    return absolute(str(p / "isolated-test"))


def open_registry(root, create=False):
    """Walk from / with pinned parents. Never create through a link."""
    if create:
        check_parents(root, True, creating=True)
    fd = os.open("/", DIRECTORY)
    try:
        for part in root.parts[1:]:
            try:
                child = os.open(part, DIRECTORY, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    os.close(fd)
                    return None
                reject_run_alias(fd)
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
                child = os.open(part, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
            s = os.fstat(fd)
            if s.st_mode & 0o022 and not s.st_mode & stat.S_ISVTX:
                raise ValueError("unsafe writable ancestor of registry")
        if s.st_uid != os.getuid() or s.st_mode & 0o077:
            raise ValueError("registry must be private and owned by this user")
        reject_run_alias(fd)
        return fd
    except BaseException:
        os.close(fd)
        raise


def checked_record(fd):
    st = os.fstat(fd)
    if not (stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_uid == os.getuid()
            and not st.st_mode & 0o077 and st.st_size <= 1024):
        raise ValueError("invalid run record")


def claim(root, name):
    fd = os.open(name + ".json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root)
    try:
        checked_record(fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except BaseException:
        os.close(fd)
        raise


def identity(name, st):
    return {"id": name, "device": st.st_dev, "inode": st.st_ino, "uid": st.st_uid}


class IncompleteRun(RuntimeError):
    def __init__(self, name):
        self.run_id = name
        super().__init__(f"cannot safely roll back registration of {name}")


def run_id(receipt):
    # Listing or reading the registry must not reveal the value needed for removal.
    return "run." + hashlib.sha256(receipt.encode("ascii")).hexdigest()[:32]


def create_run(root):
    receipt = secrets.token_hex(16)
    name = run_id(receipt)
    fd = os.open(name + ".json", os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=root)
    created = None
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.mkdir(name, 0o700, dir_fd=root)
        created = os.stat(name, dir_fd=root, follow_symlinks=False)
        data = json.dumps(identity(name, created)).encode()
        if os.write(fd, data) != len(data):
            raise OSError("short write to run registry")
        job = os.open(name, DIRECTORY, dir_fd=root)
        try:
            if not os.path.samestat(os.fstat(job), created):
                raise ValueError("run directory changed while registering")
            os.close(os.open("live", os.O_CREAT | os.O_EXCL | os.O_RDONLY, 0o600, dir_fd=job))
        finally:
            os.close(job)
        return name, fd, receipt
    except BaseException:
        # The directory must still be ours and empty. Never recurse on a partial record.
        try:
            if created is not None:
                if not os.path.samestat(created, os.stat(name, dir_fd=root, follow_symlinks=False)):
                    raise ValueError("run directory changed")
                os.rmdir(name, dir_fd=root)
            if not os.path.samestat(os.fstat(fd), os.stat(name + ".json", dir_fd=root, follow_symlinks=False)):
                raise ValueError("record changed")
            os.unlink(name + ".json", dir_fd=root)
        except (OSError, ValueError) as error:
            raise IncompleteRun(name) from error
        finally:
            os.close(fd)
        raise


def mount_paths(fd):
    """Resolve a pinned path in both the caller's namespace and its backing filesystem."""
    def decode(value):
        return Path(os.fsdecode(re.sub(rb"\\([0-7]{3})", lambda m: bytes([int(m[1], 8)]), value)))

    path = Path(os.readlink(f"/proc/self/fd/{fd}"))
    with open(f"/proc/self/fdinfo/{fd}", "rb") as info:
        current = next((line.split()[1] for line in info if line.startswith(b"mnt_id:")), None)
    entries = {}
    with open("/proc/self/mountinfo", "rb") as mounts:
        for line in mounts:
            mount, _, device, root, point, _ = line.split(b" ", 5)
            entries[mount] = (device, decode(root), decode(point))
    if current not in entries:
        raise ValueError("cannot identify the containing mount")
    device, root, point = entries[current]
    return path, device, root / path.relative_to(point), entries.values()


def reject_run_alias(fd, *, include_submounts=False):
    path, _, source, mounts = mount_paths(fd)
    sources = [source]
    if include_submounts:
        sources.extend(root for _, root, point in mounts if point.is_relative_to(path))
    # A registry can itself be a bind mount with a completely different backing name.
    if any(RUN.fullmatch(part.removesuffix(".json")) for src in sources for part in src.parts):
        raise ValueError("reserved run storage behind a mount")


def assert_unmounted(directory):
    path, device, source, mounts = mount_paths(directory)
    for dev, root, point in mounts:
        if point.is_relative_to(path) or (dev == device and root.is_relative_to(source)):
            raise ValueError("a mount still points into or out of this run")


def verified_directory(root, name, lease):
    if not RUN.fullmatch(name) or not shutil.rmtree.avoids_symlink_attacks:
        raise ValueError("safe deletion unavailable")
    checked_record(lease)
    if not os.path.samestat(os.fstat(lease), os.stat(name + ".json", dir_fd=root, follow_symlinks=False)):
        raise ValueError("substituted record")
    record = json.loads(os.pread(lease, 1024, 0))
    fd = os.open(name, DIRECTORY, dir_fd=root)
    try:
        st = os.fstat(fd)
        if st.st_uid != os.getuid() or st.st_mode & 0o077 or record != identity(name, st):
            raise ValueError("run ownership or identity mismatch")
        # The launcher holds the registry lease. A surviving L1 child uses flock,
        # bwrap --lock-file uses a POSIX read lock on this separate empty file.
        live = os.open("live", os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        try:
            checked_record(live)
            fcntl.flock(live, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.lockf(live, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(live)
        return fd, st
    except BaseException:
        os.close(fd)
        raise


def check_inactive(fd):
    def failed(error):
        raise error

    # Check every directory before the first unlink, including legacy cross-root users.
    for base, dirs, files, child in os.fwalk(".", dir_fd=fd, follow_symlinks=False, onerror=failed):
        lock(child, True)
        if os.path.basename(base) == "isolated-test" and any(
                RUN.fullmatch(n.removesuffix(".json")) for n in dirs + files):
            raise ValueError("nested run storage")


def remove_run(root, name, lease):
    fd, st = verified_directory(root, name, lease)
    try:
        assert_unmounted(fd)
        check_inactive(fd)
        # Delete relative to the pinned directory. Never follow a replaced child symlink.
        for child in os.listdir(fd):
            if child == "live":
                continue
            if stat.S_ISDIR(os.stat(child, dir_fd=fd, follow_symlinks=False).st_mode):
                shutil.rmtree(f"/proc/self/fd/{fd}/{child}")
            else:
                os.unlink(child, dir_fd=fd)
        if not os.path.samestat(st, os.stat(name, dir_fd=root, follow_symlinks=False)):
            raise ValueError("run changed during cleanup")
        os.unlink("live", dir_fd=fd)
        os.rmdir(name, dir_fd=root)
        if not os.path.samestat(os.fstat(lease), os.stat(name + ".json", dir_fd=root, follow_symlinks=False)):
            raise ValueError("registry changed during cleanup")
        os.unlink(name + ".json", dir_fd=root)
    finally:
        os.close(fd)


def cleanup():
    parser = argparse.ArgumentParser(allow_abbrev=False, prog="cleanup.sh")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--list", action="store_true", help="only this registry; never consult daemons")
    action.add_argument("--rm", action="append", nargs=2, metavar=("RUN_ID", "RECEIPT"),
                        help="remove one inactive run with its original cleanup_receipt")
    args = parser.parse_args()
    if args.rm:
        if len(args.rm) != 1:
            parser.error("specify --rm only once")
        target, receipt = args.rm[0]
        if not re.fullmatch(r"[0-9a-f]{32}", receipt) or run_id(receipt) != target:
            parser.error("expected a run ID and its matching cleanup_receipt")
    else:
        cache = Path(os.getenv("XDG_CACHE_HOME") or Path.home() / ".cache")
        print("scope=local-registry")
        for label, path in (("project", Path.cwd() / ".iso"), ("cache", cache / "iso")):
            if os.path.lexists(path):
                print("legacy=" + label + " (unmanaged, preserved)")
    root = open_registry(registry())
    if root is None:
        print("cleanup=absent" if args.rm else "runs=none")
        return
    try:
        entries = os.listdir(root)
        if args.rm:
            if target not in entries and target + ".json" not in entries:
                print("cleanup=absent")
                return
            lease = claim(root, target)
            try:
                remove_run(root, target, lease)
                print("cleanup=removed")
            finally:
                os.close(lease)
        else:
            names = {x.removesuffix(".json") for x in entries if RUN.fullmatch(x.removesuffix(".json"))}
            if not names:
                print("runs=none")
            for name in sorted(names):
                try:
                    fd = claim(root, name)
                    try:
                        directory, _ = verified_directory(root, name, fd)
                        os.close(directory)
                    finally:
                        os.close(fd)
                except BlockingIOError:
                    state = "active"
                except (ValueError, OSError):
                    state = "unverified"
                else:
                    state = "inactive"
                print(f"run_id={name} state={state}")
    finally:
        os.close(root)


if __name__ == "__main__":
    try:
        cleanup()
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"cleanup refused: {exc}", file=sys.stderr)
        sys.exit(1)
