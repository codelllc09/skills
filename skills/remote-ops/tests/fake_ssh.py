#!/usr/bin/env python3
"""不联网的 ssh/scp/rsync/pwsh 替身。"""
import os
import shlex
import subprocess
import sys
import time


def main():
    args = sys.argv[1:]
    mode = os.environ.get("REMOTE_TEST_MODE", "")
    if mode == "write":
        # 仅在本测试临时目录执行 CLI 生成的实际 sh 指令，包含远端外层引号解析。
        script = shlex.split(args[-1])
        root = os.path.dirname(os.environ["REMOTE_TEST_TRACE"])
        assert script[:2] == ["sh", "-c"] and script[3:5] == ["remote-run", root]
        assert "/" not in script[5] and script[5] not in (".", "..")
        data = sys.stdin.buffer.read()
        fault = os.environ.get("REMOTE_TEST_FAULT")
        if fault == "eof":
            data = data[:4096]
        elif fault == "corrupt":
            data = b"?" + data[1:]
        return subprocess.run(["/bin/sh", "-c", args[-1]], input=data).returncode
    if mode == "probe":
        with open(os.environ["REMOTE_TEST_TRACE"], "a", encoding="utf-8") as trace:
            trace.write(repr(args) + "\n")
        sys.stdout.write(os.environ["REMOTE_TEST_REPORT"])
        return int(os.environ.get("REMOTE_TEST_RC", "0"))
    if mode == "parent":
        subprocess.Popen([sys.executable, __file__], env=dict(os.environ, REMOTE_TEST_MODE="lock"))
        time.sleep(10)
    elif mode == "lock":
        import fcntl
        with open(os.environ["REMOTE_TEST_TRACE"], "w") as trace:
            fcntl.flock(trace, fcntl.LOCK_EX)
            print("locked", flush=True)
            time.sleep(10)
    elif mode == "wait":
        print("started", flush=True)
        print("pending", file=sys.stderr, flush=True)
        if os.environ.get("REMOTE_TEST_TRACE"):
            with open(os.environ["REMOTE_TEST_TRACE"], "a") as trace:
                trace.write("started\n")
        time.sleep(20)
    elif mode == "stdin":
        sys.stdout.buffer.write(sys.stdin.buffer.read())
    elif mode == "flood":
        # 交错写满两根管道，含 JSON 转义、非法 UTF-8 及无换行的长行。
        for pipe in (sys.stdout.buffer, sys.stderr.buffer):
            pipe.write("开头".encode())
        for _ in range(32):
            sys.stdout.buffer.write(b"\x00" * 32768)
            sys.stderr.buffer.write(b"\xff" * 32768)
        for pipe in (sys.stdout.buffer, sys.stderr.buffer):
            pipe.write("结尾".encode())
    else:
        print(" ".join(args))
    if "--rc" in args:
        return int(args[args.index("--rc") + 1])
    return int(os.environ.get("REMOTE_TEST_RC", "0"))


if __name__ == "__main__":
    sys.exit(main())
