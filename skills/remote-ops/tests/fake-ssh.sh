#!/usr/bin/env bash
# fake-ssh — remote-run 测试替身：回显 argv 到 stdout；支持 --rc N 退出码模拟
echo "$@"
for a in "$@"; do
  if [[ $prev == "--rc" ]]; then exit "$a"; fi
  prev=$a
done
exit 0
