#!/usr/bin/env python3
"""fake-ssh 的跨平台替身（Windows 不能直接执行 .sh）：回显 argv；支持 --rc N 退出码。"""
import sys


def main() -> int:
    args = sys.argv[1:]
    print(" ".join(args))
    prev = None
    for arg in args:
        if prev == "--rc":
            return int(arg)
        prev = arg
    return 0


if __name__ == "__main__":
    sys.exit(main())
