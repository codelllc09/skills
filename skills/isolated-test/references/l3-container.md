# L3：一次性容器

共享宿主内核；比 L2 多的是独立发行版与依赖树。

## 模板

```bash
podman run --rm -it \
  --name "iso-<task>-$$" \
  --network=none \
  --cap-drop=all --security-opt=no-new-privileges \
  --pids-limit=256 --memory=2g \
  --userns=keep-id \
  -e ISO_HOST_HOME="$HOME" \
  -v "$PWD":/workspace:rw -w /workspace \
  <image> bash -lc 'set -eu; <command>'
```

- 装包时才加 `--network=bridge`，装完再断网跑测试。
- 只读根：`--read-only --tmpfs /tmp:size=512m`。
- 缓存：`-v ~/.cache/<tool>:<容器内路径>`，别把宿主凭证挂进去。

## 硬检查（必做）

进入容器先跑：

```bash
command -v bwrap socat || echo MISSING
```

缺 `bwrap`/`socat` 时 `sandbox-runtime` 会**静默关闭**，出网零审计（实测）。容器边界仍成立；若任务依赖逐命令策略，停止并报告“容器可用但安全组件缺失”，不得继续声称已隔离。

rootless podman 常见故障：`/run/user/<uid>` 只读 → 直接报错，不退回宿主。

SELinux 主机（Fedora 等）挂载仓库会 `Permission denied`：加 `--security-opt label=disable`（或挂载用 `:Z`）。

容器名用 `iso-*`，中断后 `scripts/cleanup.sh --list` 能找到。

## 适用

需要 Debian/Fedora 差异、不同 Node/Python 版本、系统包依赖的构建与测试。
