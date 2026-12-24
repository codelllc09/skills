# Windows 平台

Windows 上 pi 的 bash 工具默认用 Git Bash（需装 Git for Windows）；PowerShell 是可选工具（`defaultTools` 配 `powershell`）。本 skill 的 `scripts/*.sh` 在 Windows 原生（Git Bash/MSYS）会直接拒绝；Linux 侧隔离统一进 WSL，Windows 原生交互留 PowerShell。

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
& .\probe.ps1 -Expect L4           # Windows Sandbox / Hyper-V / VirtualBox / VMware
& .\probe.ps1 -Workspace "<路径>"   # 同 probe.sh --workspace：指定检查目录，带 -Expect 时断言 present；-From 模式不重查目录
```

输出与 `probe.sh` 同一契约（`key=value` + `RESULT`），额外字段：`wsl`、`docker`、`podman`、`sandbox`、`hyperv`、`elevated`、`virtualization`。

- `env=windows-host|windows-sandbox|hyperv|vm|windows-container`。
- L1-L3 在 Windows 原生没有对应实现：探针直接失败并提示改用 WSL + `probe.sh`（Git Bash 下 `scripts/*.sh` 也会拒绝）；不要用 `env=windows-host` 冒充。
- 需要管理员权限的项（可选功能状态）拿不到时输出 `unavailable`，不猜。
- PS 5.1 与 7+ 都可运行；输出 UTF-8（脚本内设置 `Console.OutputEncoding`）。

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
| L4 | Hyper-V / VirtualBox / VMware 独立 VM；或 Windows Sandbox | `env=vm`（probe 识别 hyperv/windows-sandbox/vm；其他虚拟化平台可能落到 windows-host） |

L2 没有 Windows 原生等价物：Windows Sandbox 是整机级（接近 L4），不是逐命令沙箱。

## Windows 原生隔离选项

| 方式 | 版本/条件 | 隔离边界 | 备注 |
|---|---|---|---|
| Windows Sandbox | Pro/Enterprise/Education；CPU 虚拟化 + ≥4GB RAM + 2 核；Home 无 | 一次性整机 VM（近 L4） | `.wsb` 可 `<Networking>Disable</Networking>`；无持久化；不是逐命令沙箱 |
| Hyper-V VM | Pro/Enterprise/Education；Home 无完整 Hyper-V | 独立 VM（L4） | Home 可用 WSL2 / Windows Hypervisor Platform，不等于 Hyper-V 管理器 |
| Windows 容器 | Pro/Enterprise + 容器功能 | 共享内核（近 L3） | Home 不支持；Docker Desktop 在 Home 只能跑 Linux 容器 |
| WSL2 | Home 可用（需 WSL2 + 发行版） | 长期 Linux VM | 看不到 Windows 系统对象；Linux 侧 L1-L3 在其中跑 `probe.sh` |
| VirtualBox / VMware | 可在 Home 安装 | 独立 VM（L4） | 自备 Windows 11 ISO（推荐 Enterprise 评估版，90 天）；与 Hyper-V/WSL2 同开有兼容/性能取舍 |
| Sandboxie-Plus | Home 可用 | 单应用文件/注册表虚拟化 | 轻量；非整机、非安全边界，不套 L1-L4 |
| Win32 App Isolation / AppContainer / Job Objects | Win11 24H2+ 预览 / 开发 API | 进程级能力沙箱 | 需打包声明能力，不是现成通用 CLI，本 skill 不采用 |

本 skill 自动探测 Windows Sandbox / Hyper-V / VirtualBox / VMware（`env=vm`）/ WSL / Docker / Podman（见 `probe.ps1` 的 `sandbox`、`hyperv`、`wsl`、`docker`、`podman`）；Sandboxie-Plus 不探测。Home 版上原生整机隔离不可用，需装 WSL2 或第三方 VM，不能拿 `env=windows-host` 冒充 L1-L4。

## 推荐路线（Windows 原生）

### Home 版完整环境：VirtualBox/VMware + 评估版 ISO

1. 从 Microsoft Evaluation Center 下载 **Windows 11 Enterprise 评估版 ISO**（90 天评估期，需注册；到期重置或重装即可；不要用来源不明的精简 ISO）。
2. VirtualBox/VMware 新建 VM（建议 2–4 核、4–8GB，网络按需 NAT/仅主机）；装好 Git for Windows 与被测工具；动手前打快照 `before-<task>-<时间>`。
3. guest 内跑 `scripts/probe.ps1 -Expect L4`：VirtualBox/VMware 应报 `env=vm`（Hyper-V 报 `env=hyperv`，Windows Sandbox 报 `env=windows-sandbox`）；其他虚拟化平台若报 `env=windows-host` 则探针不通过，换平台或人工核查；`RESULT=PASS` 后才算进入隔离环境。
4. 结束回滚/删除快照或销毁 VM，报告附 probe 输出。

### Pro/Enterprise/Education：Windows Sandbox（一次性整机）

- 无需 ISO；`.wsb` 可关网络：`<Configuration><Networking>Disable</Networking></Configuration>`。
- 映射目录按需只读/读写；结束即销毁；`scripts/probe.ps1 -Expect L4` 期望 `env=windows-sandbox`。

### Home 可用轻量：Sandboxie-Plus（应用级）

- 适用：隔离单个安装器/程序对文件与注册表的改动，清理沙箱即还原。
- 边界：不是完整干净 Windows，不是内核/安全隔离；**不套 L1-L4**，不能声称整机已隔离。

## Windows 原生任务的报告

- 整机隔离（VM / Windows Sandbox）：按 L4 流程跑 `probe.ps1 -Expect L4`，报告写 `platform=windows env=vm|hyperv|windows-sandbox` 并贴 probe 输出。
- Sandboxie-Plus 应用级或未隔离：报告写 `platform=windows env=windows-host`，注明 Sandboxie-Plus/未隔离；不冒充 L2/L3/L4。
- 涉及 PowerShell/系统对象而未用任何隔离时，明确写“未隔离”。

## 前提

- WSL2 + 一个发行版（`wsl --status`、`wsl -l -v`）；
- WSL 内装 bubblewrap / podman（见 [dependencies.md](dependencies.md)）；
- Windows Sandbox / Hyper-V 需 Pro/Enterprise/Education；Windows 容器需 Pro/Enterprise；Home 仅可用 WSL2（Linux 容器）、第三方 VM 或 Sandboxie-Plus（应用级）。
