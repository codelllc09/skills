# L2：bubblewrap（默认档）

## 模板

推荐用 `scripts/run-l2.sh`（封装挂载、只读源码、run 目录与 probe 预检，避免内联长 bwrap 命令）：

```bash
bash scripts/run-l2.sh -- /bin/bash -c '<command>'
# 默认只读挂载 $PWD；run 目录 ${ISO_ROOT:-$PWD/.iso}/run.<ts>.<pid> 可写
# 工具目录示例：--ro "$HOME/.local/share/pi-node"；需要可写目录：--rw PATH；需要联网：--share-net
```

裸 bwrap 模板（`SKILL_DIR` 换成 isolated-test 目录；否则需自行把 `probe.sh` 复制进沙箱）：

```bash
W=$PWD
ISO_DIR=${ISO_ROOT:-$W/.iso}/run.$(date +%s).$$
mkdir -p "$ISO_DIR/work"
touch "$ISO_DIR/.iso-marker"
HOST_HOME=$HOME
SKILL_DIR=<isolated-test 目录>
write_skill_bind=()
case "$SKILL_DIR" in "$W"|"$W"/*) ;; *) write_skill_bind=(--ro-bind "$SKILL_DIR" "$SKILL_DIR") ;; esac
exec bwrap --die-with-parent --unshare-all --new-session --clearenv \
  --ro-bind /usr /usr --ro-bind /etc /etc --ro-bind /sys /sys --proc /proc \
  --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --dev /dev --dev-bind /dev/dri/renderD128 /dev/dri/renderD128 \
  --tmpfs /tmp --ro-bind "$W" "$W" --bind "$ISO_DIR" "$ISO_DIR" --chdir "$W" \
  --setenv HOME /tmp --setenv TMPDIR /tmp --setenv PATH "$PATH" \
  --setenv TERM "${TERM:-xterm-256color}" --setenv ISO_HOST_HOME "$HOST_HOME" "${write_skill_bind[@]}" \
  -- /bin/bash -c 'set -eu; bash "'"$SKILL_DIR"'/scripts/probe.sh" --expect L2 --workspace "$PWD"; <command>'
```

- 默认断网（`--unshare-all` 含 net）。装依赖先在宿主准备好，或显式 `--share-net` 并在报告说明理由。
- GPU：`--dev-bind /dev/dri/renderD128`（无 GPU 删掉该行）；多卡绑整个 `/dev/dri`。
- `--clearenv` + `--setenv HOME /tmp` + `bash -c`（非登录 shell）：避免读到宿主 profile/缓存和敏感环境变量（API key/代理等）；`ISO_HOST_HOME` 供 probe 断言 HOME 不等于宿主 HOME。
- 默认只读源码：`--ro-bind "$W" "$W"`；产物写到可写的 `$ISO_DIR/work`（或 `run-l2.sh --rw PATH`）。
- 长任务/服务：`--die-with-parent` 保证父进程退出即回收。

## headless GUI

- X11 程序：宿主起 `Xvfb :99`，bwrap 内 `--bind /tmp/.X11-unix /tmp/.X11-unix`，`DISPLAY=:99`。
- 只认 Wayland 的程序（如 PGTK 版 Emacs）：用 `weston --backend=headless-backend.so`，别用 Xvfb 硬测，否则数据作废（实测过）。
- 截图优先用程序自身导出（如 Emacs `x-export-frames`），比抓屏干净。

## 检查

```bash
command -v bwrap && bwrap --version
bash <skill>/scripts/check-deps.sh --tier L2
```
