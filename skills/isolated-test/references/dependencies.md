# 依赖

skill 本体无依赖：Markdown + POSIX bash 脚本。

## 分档

| 档 | 必需 | 可选 | 自检 |
|---|---|---|---|
| L1 | `bash`、`env`、`mktemp`、`find` | 被测工具链（git/npm/uv…） | `command -v env mktemp find` |
| L2 | `bubblewrap` ≥ 0.8 | `Xvfb`（X11）或 `weston`（Wayland）、`mesa-utils` | `bwrap --version` |
| L3 | `podman` ≥ 4（或 docker） | 本地镜像、`skopeo`（离线搬运） | `podman info` |
| L4 | `libvirt` + `qemu-kvm`、`virsh` | `virt-install`、`cloud-init`、guest agent | `virsh version` + `guest-ping` |
| probe.sh | `bash`、`find`、`cat`、`curl` | `bwrap`/`socat`/`podman`/`virsh` | `bash scripts/probe.sh` |

`probe.sh` 对缺失工具降级为 `absent`/`unknown`，不中断。

## 工具箱

| 脚本 | 用途 |
|---|---|
| `scripts/check-deps.sh` | 选档前检查；`--tier` 单档非零退出 |
| `scripts/run-l2.sh` | L2 执行封装：bwrap 挂载 + 只读源码 + run 目录 + 自动 probe |
| `scripts/probe.sh --expect <档> [--workspace <path>]` | 进入后断言，失败非零 |
| `scripts/probe.ps1 -Expect <env>` | Windows 原生：无需额外依赖（PS 5.1 自带） |
| `scripts/cleanup.sh --list` | 收尾列残留；`--rm` 只删带 `.iso-marker` 的目录或 `$PWD/.iso` / `~/.cache/iso` |
| `tests/`（`npm test`） | 夹具契约 + L1/L2 活体；L3 需 `ISO_TEST_IMAGE` |

## 安装

Fedora：

```bash
sudo dnf install bubblewrap socat podman libvirt qemu-kvm virt-install xorg-x11-server-Xvfb
```

Debian/Ubuntu：

```bash
sudo apt install bubblewrap socat podman libvirt-daemon-system qemu-system-x86 xvfb
```

Wayland headless 另装 `weston`。

## 与 pi 扩展的关系

| 扩展 | 额外依赖 |
|---|---|
| `pi-sandbox` / `pi-permission-modes` / `sandbox-runtime` | `bwrap` + `socat` + `rg`（ripgrep） |
| `pi-enclave` / `pi-gondolin-mount` / `@khimaros/pi-sandbox` | Node ≥ 23.6、QEMU、Gondolin 镜像 |
| `pi-container-sandbox` / `pi-sandbox-docker` | 容器运行时 + 镜像 |

容器内缺 `bwrap`/`socat` 时 `sandbox-runtime` 静默关闭——见 [verify.md](verify.md)。

## 平台

- Linux / WSL：`scripts/*.sh` 直接可用。
- Windows 原生：用 PowerShell；本 skill 暂不提供原生隔离脚本，见 [platform-windows.md](platform-windows.md)。
- WSL2 需要发行版与 `bubblewrap`/`podman`；`/mnt/c` IO 慢，重活放 WSL 内部路径。

## 权限

- L2：非特权 user namespace（Fedora 默认开启；Debian 需 `kernel.unprivileged_userns_clone=1`）。
- L3：rootless podman 需 `/run/user/<uid>` 可写；SELinux 主机挂载加 `--security-opt label=disable`（或 `:Z`）。
- L4：优先能连 `qemu:///session`（`qemu:///system` 可能触发 Polkit 授权弹窗）。
