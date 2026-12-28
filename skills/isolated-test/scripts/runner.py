"""Launch one configuration test or one bubblewrap instance, never fall back."""
import argparse
import codecs
import ctypes
import fcntl
import json
import os
from pathlib import Path
import re
import resource
import select
import signal
import subprocess
import sys
import tempfile
import threading
import time

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import run_store as store

PROXY = ("http_proxy", "https_proxy", "all_proxy", "no_proxy")
NS = ("mnt", "pid", "ipc", "net")
SYSTEM = ("/proc", "/sys", "/dev", "/run", "/usr", "/etc", "/bin", "/sbin", "/lib", "/lib64",
          "/boot", "/__iso", "/__iso-live", "/out", "/tmp/.X11-unix")
PRIVATE = ("home", "tmp", "config", "data", "state", "cache", "runtime", "work")


def positive(value):
    number = int(value)
    if not 1 <= number <= 2**31 - 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


class Once(argparse.Action):
    def __call__(self, parser, namespace, value, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"specify {self.dest} only once")
        setattr(namespace, self.dest, self.const or value)


def parse(tier):
    p = argparse.ArgumentParser(prog="run-" + tier.lower() + ".sh", allow_abbrev=False)
    p.add_argument("--timeout", action=Once, type=positive, metavar="SECONDS")
    p.add_argument("--cpus", action=Once, type=positive, help="limit CPU affinity")
    p.add_argument("--max-file-mib", action=Once, type=positive, help="per-file limit, not a disk quota")
    p.add_argument("--json", action="store_true", help="one JSON verdict on stdout; target output on stderr")
    p.add_argument("--keep", action="store_true", help="retain scratch and return its cleanup receipt")
    p.add_argument("--out", action=Once, help="existing empty external directory for ISO_OUT; otherwise temporary unless --keep")
    p.add_argument("--inherit-proxy", action="store_true", help="allow proxy variables on host network only")
    if tier == "L2":
        p.add_argument("--network", action=Once, choices=("isolated", "host"))
        p.add_argument("--share-net", action=Once, nargs=0, dest="network", const="host")
        p.add_argument("--ro", action="append", default=[], help="additional read-only path")
        p.add_argument("--rw", action="append", default=[], help="existing, empty and separately locked writable directory")
        p.add_argument("--gpu", action=Once, metavar="RENDER_NODE")
        p.add_argument("--display", action=Once, choices=("none", "x11", "wayland", "nested"))
    else:
        p.set_defaults(network="host", display="none", ro=[], rw=[], gpu=None)
    p.add_argument("command", nargs=argparse.REMAINDER, help="-- command [arguments ...]")
    a = p.parse_args()
    a.tier = tier
    a.cpus = a.cpus or 1
    a.timeout = a.timeout or 900
    a.display = a.display or "none"
    a.network = a.network or "isolated"
    if a.command[:1] == ["--"]:
        a.command.pop(0)
    if not a.command or not a.command[0]:
        p.error("target command required")
    if a.network == "host" and a.display != "none":
        p.error("private displays require isolated networking (shared abstract sockets)")
    if a.inherit_proxy and a.network != "host":
        p.error("--inherit-proxy requires host networking")
    return a


def overlaps(a, b):
    return a == b or a in b.parents or b in a.parents


def reserve(a, path, writer):
    # Hold only the selected root. Readers also check descendants during the input walk.
    fd = store.locked(path, writer, regular=not writer and path.is_file())
    if writer:
        a.locks[path] = fd
        st = os.fstat(fd)
        if st.st_uid != os.getuid() or st.st_mode & 0o022 or os.listdir(fd):
            raise ValueError("writable paths must be empty directories owned and controlled by this user")
    else:
        a.inputs[path] = fd
    store.check_parents(path, writer)
    store.reject_run_alias(fd, include_submounts=not writer)


def check_inputs(path):
    # Read-only still permits connecting to a filesystem socket.
    pending = [path] if path.is_dir() else []
    while pending:
        current = pending.pop()
        if current != path:
            os.close(store.locked(current, False))
        registry = os.path.basename(current) == "isolated-test"
        with os.scandir(current) as entries:
            for item in entries:
                if (item.name.startswith("run.") and store.RUN.fullmatch(item.name.removesuffix(".json"))
                        and (registry or (item.is_dir(follow_symlinks=False) and os.path.lexists(item.path + ".json")))):
                    raise ValueError("run storage inside input tree")
                if item.is_dir(follow_symlinks=False):
                    pending.append(item.path)
                elif not (item.is_symlink() or item.is_file(follow_symlinks=False)):
                    raise ValueError("socket or special file in input; stage a clean copy")


def verify_mounts(a, empty):
    for path, fd in (a.locks | a.inputs).items():
        if (not os.path.samestat(os.fstat(fd), path.lstat()) or path.resolve() != path
                or (empty and path in a.locks and os.listdir(fd))):
            raise ValueError("input/output directory changed")


def reap_descendants():
    # We are a Linux subreaper. Only signal children not yet waited on by us.
    start = time.monotonic()
    while True:
        try:
            if os.waitpid(-1, os.WNOHANG)[0]:
                continue
        except ChildProcessError:
            return
        elapsed = time.monotonic() - start
        if elapsed > 2:
            raise RuntimeError("descendants still active")
        for pid in Path("/proc/thread-self/children").read_text().split():
            try:
                os.kill(int(pid), signal.SIGTERM if elapsed < 0.4 else signal.SIGKILL)
            except ProcessLookupError:
                pass
        time.sleep(0.03)


def target_path(roots):
    # A mounted tool may already be on the caller's PATH. Do not use it for setup.
    system = ["/usr/bin", "/bin"]
    paths = []
    for name in os.getenv("PATH", "").split(os.pathsep):
        path = Path(name)
        if name in system:
            paths.append(name)
        elif (path.is_absolute() and ".." not in path.parts and not any(ord(c) < 32 for c in name)
              and any(path.is_relative_to(root) and path.resolve().is_relative_to(root) for root in roots)
              and path.is_dir()):
            paths.append(name)
    return os.pathsep.join(dict.fromkeys(paths + system))


def validate(a):
    a.cwd = Path.cwd()
    a.root = store.registry()
    a.host_home = Path.home().resolve(strict=True)
    a.cpus = sorted(os.sched_getaffinity(0))[:a.cpus]
    if a.gpu:
        if not re.fullmatch(r"/dev/dri/renderD[0-9]+", a.gpu) or not store.absolute(a.gpu).is_char_device():
            raise ValueError("invalid render node")
    if a.out is not None:
        a.out = store.absolute(a.out)
    reads = {store.absolute(x, mount=True) for x in a.ro}
    a.ro = []
    for src in sorted(reads, key=lambda p: (len(p.parts), str(p))):
        if not (src.is_dir() or src.is_file()):
            raise ValueError("missing or invalid read-only path")
        if not any(src.is_relative_to(parent) for parent in [a.cwd, *a.ro]):
            a.ro.append(src)
    a.rw = [store.absolute(x, mount=True) for x in a.rw]
    mounts = [a.cwd, *a.ro, *a.rw] if a.tier == "L2" else []
    if a.out:
        mounts.append(a.out)
    a.locks, a.inputs = {}, {}
    for i, target in enumerate(mounts):
        if not (target.is_dir() or (target in a.ro and target.is_file())):
            raise ValueError("missing or invalid input/output path")
        if target in (Path("/"), Path("/tmp"), a.host_home) or target in a.host_home.parents:
            raise ValueError("refusing a broad mount")
        if overlaps(target, a.root) or any(overlaps(target, earlier) for earlier in mounts[:i]):
            raise ValueError("overlapping workspace, mounts or run storage")
        if a.tier == "L2" and any(overlaps(target, Path(d)) for d in SYSTEM):
            raise ValueError("system or reserved mount")
        if target in a.rw or target == a.out:
            if not os.access(target, os.W_OK | os.X_OK) or overlaps(target, SCRIPTS):
                raise ValueError("writable directory unavailable or contains launcher")
        reserve(a, target, target in a.rw or target == a.out)
    for d in (a.root, *mounts):
        if any(ord(c) < 32 for c in str(d)):
            raise ValueError("control character in path")
    if a.tier == "L2" and not os.access("/usr/bin/bwrap", os.X_OK):
        raise OSError("bwrap unavailable")
    if a.tier == "L2":
        for src in [a.cwd, *a.ro]:
            check_inputs(src)
    # An explicit tool directory may already be covered by the read-only workspace.
    a.target_path = target_path(reads)
    a.prctl = ctypes.CDLL(None, use_errno=True).prctl
    if a.prctl(36, 1, 0, 0, 0) != 0:  # PR_SET_CHILD_SUBREAPER
        raise OSError("cannot supervise background processes")


def build(a, directory, status):
    box = directory / "scratch"
    box.mkdir()
    for name in PRIVATE:
        (box / name).mkdir()
    out = a.out or directory / "out"
    if not a.out:
        out.mkdir()
        a.delivery = os.open(out, store.DIRECTORY)
    isolated = a.tier == "L2"
    base = Path("/run/iso") if isolated else box
    home = a.host_home.stat()
    source = os.fstat(a.inputs[a.cwd]) if isolated else a.cwd.stat()
    term = os.getenv("TERM", "") if isolated else ""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,63}", term):
        term = "xterm-256color"
    env = {
        "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "TERM": term,
        "HOME": str(base / "home"), "TMPDIR": str(base / "tmp"),
        "XDG_RUNTIME_DIR": str(base / "runtime"), "XDG_CONFIG_HOME": str(base / "config"),
        "XDG_CACHE_HOME": str(base / "cache"), "XDG_DATA_HOME": str(base / "data"),
        "XDG_STATE_HOME": str(base / "state"), "ISO_OUT": "/out" if isolated else str(out),
        "ISO_PARENT_WORKSPACE": f"{source.st_dev}:{source.st_ino}",
        "ISO_PARENT_HOME": f"{home.st_dev}:{home.st_ino}",
        "ISO_BACKEND": "bwrap" if isolated else "config",
        "ISO_PROXY": "inherited" if a.inherit_proxy else "none",
    }
    if a.inherit_proxy:
        for key in PROXY + tuple(x.upper() for x in PROXY):
            if key in os.environ:
                env[key] = os.environ[key]
    a.parent = {k: os.stat("/proc/self/ns/" + k).st_ino for k in NS}
    env.update({"ISO_PARENT_" + k.upper(): str(v) for k, v in a.parent.items()})
    scripts = Path("/__iso") if isolated else SCRIPTS
    entry = ["/bin/bash", str(scripts / "entry.sh"), str(scripts), a.tier, a.network, a.display,
             a.target_path, *a.command]
    if not isolated:
        return entry, env, box / "work", (*a.locks.values(), a.job_lock)
    args = ["/usr/bin/bwrap", "--die-with-parent", "--unshare-all", "--new-session",
            "--json-status-fd", str(status),
            "--ro-bind", str(directory / "live"), "/__iso-live", "--lock-file", "/__iso-live",
            "--ro-bind", "/usr", "/usr", "--proc", "/proc", "--dev", "/dev",
            "--size", str(64 * 1024**2), "--tmpfs", "/tmp"]
    for folder in ("/bin", "/sbin", "/lib", "/lib64"):
        if Path(folder).is_symlink():
            args += ["--symlink", os.readlink(folder), folder]
        elif Path(folder).exists():
            args += ["--ro-bind", folder, folder]
    # No host /run, display sockets, entire /etc, /sys or automatic GPU device.
    files = ["/etc/ld.so.cache", "/etc/fonts", "/etc/localtime"]
    if a.network == "host":
        args += ["--share-net"]
        files += ["/etc/resolv.conf", "/etc/hosts", "/etc/nsswitch.conf", "/etc/gai.conf",
                  "/etc/ssl/certs", "/etc/ssl/cert.pem", "/etc/pki/tls/cert.pem",
                  "/etc/pki/ca-trust/extracted", "/etc/pki/tls/certs"]
    else:
        (directory / "hosts").write_text("127.0.0.1 localhost\n::1 localhost\n")
        args += ["--ro-bind", str(directory / "hosts"), "/etc/hosts"]
    for f in files:
        if os.path.exists(f):
            args += ["--ro-bind", os.path.realpath(f), f]
    (directory / "passwd").write_text(f"iso:x:{os.getuid()}:{os.getgid()}::/run/iso/home:/bin/bash\n")
    (directory / "group").write_text(f"iso:x:{os.getgid()}:\n")
    for name in ("passwd", "group"):
        args += ["--ro-bind", str(directory / name), "/etc/" + name]
    if a.display != "none":
        import secrets
        (directory / "machine-id").write_text(secrets.token_hex(16) + "\n")
        args += ["--ro-bind", str(directory / "machine-id"), "/etc/machine-id"]
    if a.gpu:
        args += ["--dev-bind", a.gpu, a.gpu]
    args += ["--bind-fd", str(a.locks[out]), "/out"] if a.out else ["--bind", str(out), "/out"]
    args += ["--bind", str(box), str(base),
             "--ro-bind", str(SCRIPTS), "/__iso", "--chdir", str(a.cwd)]
    for target in [a.cwd, *a.ro]:
        args += ["--ro-bind-fd", str(a.inputs[target]), str(target)]
    for target in a.rw:
        args += ["--bind-fd", str(a.locks[target]), str(target)]
    return args + ["--", *entry], env, a.cwd, (status, *a.inputs.values(), *a.locks.values())


def read_control(proc, deadline, tag):
    buf = bytearray()
    while len(buf) < 16384:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([proc.stdout], [], [], remaining)[0]:
            raise TimeoutError("setup timeout")
        block = os.read(proc.stdout.fileno(), 4096)
        if not block:
            break
        buf += block
        # The bwrap monitor can keep the pipe open until the target exits.
        if buf.endswith(b"\n") and tag in buf:
            break
    return buf.decode().splitlines()


def handshake(proc, status, a, deadline):
    lines = read_control(proc, deadline, b"\nRESULT=")
    if not lines or lines[-1] != "RESULT=PASS tier=" + a.tier:
        errors = [x for x in lines if x.startswith("assert: ")]
        raise ValueError(", ".join(errors) or "probe did not complete")
    checks = dict(line.split("=", 1) for line in lines[:-1] if "=" in line)
    if checks.get("source") != "live" or checks.get("network") != a.network:
        raise ValueError("unexpected probe response")
    if a.tier == "L2":
        docs = [json.loads(line) for line in os.pread(status, 16384, 0).splitlines()]
        first = next((d for d in docs if "child-pid" in d), {})
        for k, parent in a.parent.items():
            reported = first.get(k + "-namespace")
            if k == "net" and a.network == "host":
                # bwrap omits namespaces it did not create.
                if checks.get("net_ns") != "same" or reported not in (None, parent):
                    raise ValueError("host network mismatch")
            elif not reported or reported == parent:
                raise ValueError("missing or unchanged namespace: " + k)
    return checks


class Interrupted(Exception):
    pass


def interrupt(sig, _frame):
    raise Interrupted(sig)


class LogRelay(threading.Thread):
    """Keep host descriptors outside the target. Drain during setup and execution."""

    def __init__(self, stream):
        super().__init__(daemon=True)
        self.source = os.dup(stream.fileno())
        self.complete = False

    def run(self):
        decoder = codecs.getincrementaldecoder("utf-8")("replace") if os.isatty(2) else None
        try:
            while True:
                block = os.read(self.source, 65536)
                data = block
                if decoder:
                    text = decoder.decode(block, final=not block)
                    data = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", lambda m: ascii(m[0])[1:-1], text).encode()
                remaining = memoryview(data)
                while remaining:
                    remaining = remaining[os.write(2, remaining):]
                if not block:
                    self.complete = True
                    return
        except OSError:
            pass
        finally:
            os.close(self.source)


def wait_target(proc, deadline):
    """Relay non-terminal bytes only after all gates. Never pass a host FD."""
    proc.stdin.flush()
    if sys.stdin is not None and not os.isatty(0):
        chunk = memoryview(b"")
        while proc.poll() is None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("test timeout")
            readable, writable, _ = select.select(
                [] if chunk else [0], [proc.stdin] if chunk else [], [], min(0.1, remaining))
            if readable:
                chunk = memoryview(os.read(0, 65536))
                if not chunk:
                    break
            if writable:
                try:
                    sent = os.write(proc.stdin.fileno(), chunk[:select.PIPE_BUF])
                except BrokenPipeError:
                    break
                chunk = chunk[sent:]
    proc.stdin.close()
    return proc.wait(timeout=max(0, deadline - time.monotonic()))


def execute(a, directory, result):
    def limits():
        if a.tier == "L1" and a.prctl(1, signal.SIGKILL, 0, 0, 0) != 0:  # PR_SET_PDEATHSIG
            raise OSError("cannot bind child lifetime")
        os.sched_setaffinity(0, a.cpus)
        if a.max_file_mib:
            limit = a.max_file_mib * 1024**2
            resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))

    verify_mounts(a, empty=True)
    with tempfile.TemporaryFile(dir=directory) as status:
        argv, env, cwd, fds = build(a, directory, status.fileno())
        deadline = time.monotonic() + a.timeout
        with subprocess.Popen(argv, env=env, cwd=cwd, pass_fds=fds, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              preexec_fn=limits, start_new_session=True) as proc:
            try:
                logs = LogRelay(proc.stderr)
                try:
                    logs.start()
                except RuntimeError:
                    os.close(logs.source)
                    raise
                a.logs = logs
                for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                    signal.signal(sig, interrupt)
                result["failed_stage"] = "probe"
                result["checks"] = handshake(proc, status.fileno(), a, min(deadline, time.monotonic() + 10))
                result["probe"] = "PASS"
                result["failed_stage"] = "artifacts"
                verify_mounts(a, empty=True)
                proc.stdin.write(b"start\n")
                if a.display != "none":
                    result["failed_stage"] = "display"
                    proc.stdin.flush()
                    ready = read_control(proc, min(deadline, time.monotonic() + 10), b"display_ready=")
                    if ready != ["display_ready=" + a.display]:
                        raise ValueError("private display unavailable")
                    proc.stdin.write(b"start\n")
                result["checks"]["display_ready"] = a.display
                result["failed_stage"] = "test"
                rc = wait_target(proc, deadline)
                if a.display != "none":
                    result["failed_stage"] = "display"
                    end = read_control(proc, time.monotonic() + 1, b"display_alive=")
                    if len(end) != 2 or not end[0].startswith("test_exit="):
                        raise ValueError("no display completion record")
                    result["test_exit"] = int(end[0].split("=", 1)[1])
                    alive = end[1] == "display_alive=yes"
                    result["checks"]["display_alive"] = "yes" if alive else "no"
                    if not alive or rc != result["test_exit"]:
                        return 125
                else:
                    result["test_exit"] = rc if rc >= 0 else 128 - rc
                result["failed_stage"] = "artifacts"
                verify_mounts(a, empty=False)
                result["failed_stage"] = "test" if result["test_exit"] else None
                return result["test_exit"]
            finally:
                for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                    signal.signal(sig, signal.SIG_IGN)
                if proc.poll() is None:
                    # Only this launcher's child group. Never match a global process name.
                    try:
                        os.killpg(proc.pid, signal.SIGTERM)
                        proc.wait(timeout=0.5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    except ProcessLookupError:
                        if proc.poll() is None:
                            proc.kill()
                    proc.wait()


def main(tier):
    os.umask(0o077)
    # Otherwise waitpid may lose the exit code and Popen can report zero.
    signal.signal(signal.SIGCHLD, signal.SIG_DFL)
    signal.pthread_sigmask(signal.SIG_UNBLOCK, (signal.SIGCHLD, signal.SIGTERM, signal.SIGINT, signal.SIGHUP))
    args = parse(tier)
    try:
        validate(args)
        root = store.open_registry(args.root, create=True)
        store.lock(root, True)
        try:
            store.check_parents(args.root, True)
            name, lease, receipt = store.create_run(root)
        finally:
            fcntl.flock(root, fcntl.LOCK_UN)
    except (ValueError, OSError, RuntimeError) as error:
        print(f"setup refused: {error}", file=sys.stderr)
        if args.json:
            info = dict(result="FAIL", tier=tier, network=args.network, failed_stage="setup",
                        probe="not-run", test_exit=None, cleanup="not-started")
            if isinstance(error, store.IncompleteRun):
                info.update(run_id=error.run_id, cleanup="failed")
            print(json.dumps(info))
        return 2 if isinstance(error, ValueError) else 1
    directory = args.root / name
    started = time.monotonic()
    result = dict(run_id=name, tier=tier, network=args.network, display=args.display,
                  proxy="inherited" if args.inherit_proxy else "none", cpus=len(args.cpus),
                  probe="FAIL", test_exit=None, timeout=False, cleanup="pending", failed_stage="setup",
                  artifacts="external" if args.out else ("retained" if args.keep else "temporary"))
    rc = 125
    try:
        if args.tier == "L1":
            args.job_lock = os.open(directory / "live", os.O_RDONLY | os.O_NOFOLLOW)
            fcntl.flock(args.job_lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        rc = execute(args, directory, result)
    except (TimeoutError, subprocess.TimeoutExpired):
        result["timeout"] = True
        rc = 124
    except Interrupted as event:
        rc = 128 + event.args[0]
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"launch failed: {error}", file=sys.stderr)
    finally:
        try:
            reap_descendants()
            if hasattr(args, "logs"):
                args.logs.join(timeout=1)
                if not args.logs.complete:
                    result["logs"] = "incomplete"
                    result["failed_stage"] = result["failed_stage"] or "output"
                    rc = rc or 125
            if hasattr(args, "job_lock"):
                os.close(args.job_lock)
            # Recheck after reaping, including timeout and cancellation paths.
            # A displaced delivery must not become removable scratch.
            verify_mounts(args, empty=False)
            if hasattr(args, "delivery") and not os.path.samestat(os.fstat(args.delivery), (directory / "out").lstat()):
                raise ValueError("temporary output changed")
            if args.keep:
                fd, st = store.verified_directory(root, name, lease)
                try:
                    store.assert_unmounted(fd)
                    if directory.resolve() != directory or not os.path.samestat(st, directory.lstat()):
                        raise ValueError("retained path changed")
                    if not args.out and not hasattr(args, "delivery"):
                        raise ValueError("retained output was not initialized")
                finally:
                    os.close(fd)
                result.update(cleanup="kept", run_dir=str(directory), cleanup_receipt=receipt)
            else:
                store.remove_run(root, name, lease)
                result["cleanup"] = "removed"
        except (OSError, ValueError, RuntimeError) as error:
            print(f"cleanup failed: {error}", file=sys.stderr)
            result["cleanup"] = "failed"
            result["artifacts"] = "unverified"
            result["failed_stage"] = result["failed_stage"] or "cleanup"
            rc = rc or 125
        finally:
            if hasattr(args, "delivery"):
                os.close(args.delivery)
            for fd in (*args.locks.values(), *args.inputs.values()):
                os.close(fd)
            os.close(lease)
            os.close(root)
    result["elapsed_ms"] = round((time.monotonic() - started) * 1000)
    result["result"] = "PASS" if rc == 0 else "FAIL"
    if args.json:
        usage = resource.getrusage(resource.RUSAGE_CHILDREN)
        result.update(platform=result.get("checks", {}).get("platform", "unknown"),
                      requested=dict(tier=tier, network=args.network, display=args.display,
                                     gpu=bool(args.gpu), ro=len(args.ro), rw=len(args.rw)),
                      limits=dict(timeout_s=args.timeout, max_file_mib=args.max_file_mib, cpus=len(args.cpus)),
                      resources=dict(max_child_rss_kib=usage.ru_maxrss,
                                     child_cpu_s=round(usage.ru_utime + usage.ru_stime, 4)))
        print(json.dumps(result, separators=(",", ":")))
    else:
        for key, value in result.items():
            if key == "checks":
                for field, item in value.items():
                    if field != "network":
                        print(f"{field}={item}")
            elif key != "result":
                print(f"{key}={value}")
        print(f"RESULT={result['result']} tier={tier}")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv.pop(1)))
