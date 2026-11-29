# Windows 平台

Windows 上 pi 默认用 PowerShell。本 skill 的 `scripts/*.sh` 不在 PowerShell 里直接跑；Linux 侧隔离统一进 WSL，Windows 原生交互留在 PowerShell。

## 两条执行面

| 任务 | 执行面 | 入口 |
|---|---|---|
| Linux 侧隔离（L1-L3） | WSL2 | `wsl.exe -d <distro> -- bash -lc '<命令>'` |
| Windows 原生（注册表、服务、COM、GUI、PowerShell 模块） | PowerShell | 直接用；WSL 看不到这些 |

**WSL 不是 Windows 的万能替代**：它只是 Linux 执行面，不能操作 Windows 系统对象；也不是一次性隔离（每个 distro 是长期 VM）。

## 原生探针 probe.ps1

```powershell
& .\probe.ps1                      # 打印能力与环境
& .\probe.ps1 -Expect windows-host # 断言：确实在 Windows 宿主
& .\probe.ps1 -Expect L4           # Windows Sandbox / Hyper-V / 其他 VM
```

输出与 `probe.sh` 同一契约（`key=value` + `RESULT`），额外字段：`wsl`、`docker`、`podman`、`sandbox`、`hyperv`、`elevated`、`virtualization`。

- `env=windows-host|windows-sandbox|hyperv|vm|windows-container`。
- L1-L3 在 Windows 原生没有对应实现：探针直接失败并提示改用 WSL + `probe.sh`；不要用 `env=windows-host` 冒充。
- 需要管理员权限的项（可选功能状态）拿不到时输出 `unavailable`，不猜。
- PS 5.1 与 7+ 都可运行；输出为 ASCII，避免 GBK 码页问题。

## WSL 侧用法

```powershell
wsl.exe -d <distro> -- bash -lc 'cd /mnt/c/work/proj && bash /mnt/c/.../scripts/check-deps.sh'
wsl.exe -d <distro> -- bash -lc 'cd /mnt/c/work/proj && bash /mnt/c/.../scripts/probe.sh --expect L2'
```

- 路径：`C:\work\proj` → `/mnt/c/work/proj`。
- `/mnt/c` 走 9p/drvfs，IO 慢；大量文件或大构建放 WSL 内部路径（`~/work`），结果再拷回。
- 先跑 `check-deps.sh`：确认 `platform=wsl`，再决定 L1/L2/L3。
- WSL 内 `podman` 与 Docker Desktop 的 Linux 容器都可作为 L3；probe 会报 `env=container`。
- 收尾跑 `cleanup.sh --list`；WSL 内部目录与容器一起清。

## 四档映射

| 档 | Windows 上的做法 | probe 期望 |
|---|---|---|
| L1 | WSL 内假 HOME + `env -i` | `env=wsl` |
| L2 | WSL 内 bwrap | `env=bwrap` |
| L3 | WSL 内 podman / Docker Desktop Linux 容器 | `env=container` |
| L4 | Hyper-V / VirtualBox 等独立 VM；或 Windows Sandbox | `env=vm`（本 skill 暂不自动探测） |

L2 没有 Windows 原生等价物：Windows Sandbox 是整机级（接近 L4），不是逐命令沙箱。

## Windows 原生任务的报告

当前脚本不覆盖 Windows 原生隔离。涉及 PowerShell/系统对象时：

- 不套用 L1-L4 的断言；
- 报告里写 `platform=windows env=windows-host|windows-sandbox|hyperv`；
- 明确说明“未使用 WSL 隔离”或“未隔离”，不要冒充 L2/L3。

## 前提

- WSL2 + 一个发行版（`wsl --status`、`wsl -l -v`）；
- WSL 内装 bubblewrap / podman（见 [dependencies.md](dependencies.md)）；
- Windows Sandbox 需 Pro/Enterprise；Hyper-V 同。
