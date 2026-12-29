"""Compare installed releases and check only the repositories in the private ledger."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def fingerprint(root):
    if not (root / "SKILL.md").is_file():
        return ""
    digest = hashlib.sha256()
    for pattern in ("SKILL.md", "references/*.md", "scripts/*", "scripts/hooks/*"):
        for file in sorted(root.glob(pattern)):
            if file.is_file() and not file.is_symlink():
                digest.update(file.relative_to(root).as_posix().encode() + b"\0")
                digest.update(hashlib.sha256(file.read_bytes()).digest())
    return digest.hexdigest()


def registered(bash):
    cfg = Path(os.environ.get("PRIVACY_CFG") or Path.home() / ".pi/agent/privacy-scan.json")
    try:
        entries = json.loads(cfg.read_text(encoding="utf-8")).get("repos", {})
        if not isinstance(entries, dict):
            raise ValueError
    except FileNotFoundError:
        return 0
    except (OSError, ValueError, AttributeError):
        print("git-guard: invalid_ledger", file=sys.stderr)
        return 1

    installer = Path(__file__).resolve().with_name("install-hook.sh")
    seen = set()
    failed = False
    for index, entry in enumerate(entries.values()):
        raw = entry.get("path") if isinstance(entry, dict) else None
        ok, reason = False, "invalid_repo"
        try:
            if isinstance(raw, str) and os.path.isabs(path := os.path.expanduser(raw)):
                key = os.path.normcase(os.path.realpath(path))
                if key in seen:
                    continue
                seen.add(key)
                result = subprocess.run(
                    [bash, str(installer), "--ensure", path], stdin=subprocess.DEVNULL,
                    capture_output=True, timeout=15, check=False,
                )
                data = json.loads(result.stdout)
                ok = result.returncode == 0 and data["ok"] is True
                reason = data["reason"]
        except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
            ok, reason = False, "check_failed"
        if not ok or reason:
            print(json.dumps({"index": index, "ok": ok, "reason": reason}))
        failed |= not ok
    print(f"git-guard: checked={len(seen)}")
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--fingerprint", type=Path)
    action.add_argument("--registered", action="store_true")
    parser.add_argument("--bash", default="bash")
    args = parser.parse_args()
    if args.registered:
        sys.exit(registered(args.bash))
    print(fingerprint(args.fingerprint))
