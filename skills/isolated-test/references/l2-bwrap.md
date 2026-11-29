# L2：bubblewrap（默认档）

## 模板

```bash
W=$PWD
exec bwrap --die-with-parent --unshare-all --new-session \
  --ro-bind /usr /usr --ro-bind /etc /etc --ro-bind /sys /sys --proc /proc \
  --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --dev /dev --dev-bind /dev/dri/renderD128 /dev/dri/renderD128 \
  --tmpfs /tmp --bind "$W" "$W" --chdir "$W" --setenv HOME /tmp \
  -- /bin/bash -c 'set -eu; <command>'
```

- 默认断网（`--unshare-all` 含 net）。装依赖先在宿主准备好，或显式 `--share-net` 并在报告说明理由。
- GPU：`--dev-bind /dev/dri/renderD128`（无 GPU 删掉该行）；多卡绑整个 `/dev/dri`。
- `--setenv HOME /tmp` + `bash -c`（非登录 shell）：避免读到宿主 home 的 profile/缓存，也避免 profile 引用沙箱里不存在的命令。
- 只读源码：`--ro-bind "$W" "$W"`，产物写到额外 `--bind` 的目录。
- 长任务/服务：`--die-with-parent` 保证父进程退出即回收。

## headless GUI

- X11 程序：宿主起 `Xvfb :99`，bwrap 内 `--bind /tmp/.X11-unix /tmp/.X11-unix`，`DISPLAY=:99`。
- 只认 Wayland 的程序（如 PGTK 版 Emacs）：用 `weston --backend=headless-backend.so`，别用 Xvfb 硬测，否则数据作废（实测过）。
- 截图优先用程序自身导出（如 Emacs `x-export-frames`），比抓屏干净。

## 检查

```bash
command -v bwrap && bwrap --version
unshare -Ur true || echo "userns 受限，换 L1 或 L3"
```
