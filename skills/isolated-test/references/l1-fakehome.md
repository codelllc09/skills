# L1：临时 HOME（非安全边界）

只隔离文件视角；进程、网络、内核与宿主共享。**报告里不要称它为沙箱。**

## 模板

```bash
SB="${ISO_ROOT:-$PWD/.iso}/run.$(date +%s).$$"
HOST_HOME=$HOME
mkdir -p "$SB"/{box,proj,tmp}
touch "$SB/.iso-marker" "$SB/box/.iso-marker"
trap 'rm -r -- "$SB" 2>/dev/null || true' EXIT

env -i \
  PATH=/usr/bin:/bin \
  HOME="$SB/box" \
  XDG_CONFIG_HOME="$SB/box/.config" \
  XDG_DATA_HOME="$SB/box/.local/share" \
  XDG_CACHE_HOME="$SB/box/.cache" \
  TMPDIR="$SB/tmp" \
  ISO_HOST_HOME="$HOST_HOME" \
  bash -lc "set -eu; cd $SB/proj; test \"\$HOME\" = \"$SB/box\"; test -e \"\$HOME/.iso-marker\"; echo HOME_ISOLATED"
```

- `env -i` 是重点：挡掉 `PI_SESSION_*`、API key、代理变量。
- 需要网络装包时只加必要变量；不要把宿主 token 带进去。
- 大目录别放 `/tmp`（tmpfs 吃 RAM）：默认 `$PWD/.iso`，跨项目可用 `~/.cache/iso`。
- `trap` 防中断残留；结束时确认目录已删。
- `$PWD/.iso` 记得加进 `.gitignore`；跨项目复用时设 `ISO_ROOT=~/.cache/iso`（`cleanup.sh` 可识别）。
- 若 harness 的命令守卫拦截 `rm -r`：改逐层 `rmdir`，或请用户清理；不要跳过清理。

## 适用

- 仓库自带 `install.sh` 的复现演练：克隆 → 假 HOME 安装 → 与真机逐项比对。
- 依赖版本对照、配置生成结果比对、升级前演练。

## 不适用

GUI、性能、不可信代码、需要 root 或系统服务的任务。
