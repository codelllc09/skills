---
name: isolated-test
description: 用户明确要求“在隔离环境中验证/测试”时使用：复现新机器、对比软件行为、跑 GUI/性能测试、验证安装脚本。按 L1-L4 选档，用断言证明隔离真的生效；后端不可用即停止报告，禁止退回宿主。
license: MIT
metadata:
  short-description: 隔离验证四档：选档·断言·报告
---

# isolated-test：隔离环境验证

只在用户点名“隔离环境 / 沙箱 / 新机器 / 别在我桌面上”时启用。日常改代码、只读排查不适用。

先判平台：

- **Linux / WSL** → [Linux 隔离](#linux-隔离)
- **Windows 原生**（注册表、服务、COM、GUI、PowerShell 模块）→ [Windows 原生](#windows-原生)
- **在 Windows 上模拟 Linux 环境** → 进 WSL2，按 [Linux 隔离](#linux-隔离) 执行（`wsl.exe -d <distro> -- bash -lc '<命令>'`）；WSL 是长期 Linux VM，不是一次性隔离，看不到 Windows 系统对象。

## 通用纪律

- 断言不通过即停，不得退回宿主继续跑；不得把未隔离写成已隔离。
- 先跑该平台探针，把输出（含 `RESULT`）贴进报告；缺档位或缺断言不算完成。
- 用完清理：临时目录、容器、快照/VM、沙箱、残留进程。
- 报告模板见 [references/report.md](references/report.md)；Windows 报告字段见 [references/platform-windows.md](references/platform-windows.md)。

## Linux 隔离

面向 Linux 与 WSL（Windows 上先按上文进 WSL2）。

### 四档

| 档 | 手段 | 边界 | 用在哪 |
|---|---|---|---|
| L1 | 临时 HOME + `env -i` + 独立 tmpdir | **无**：进程/网络/内核全共享，只换文件视角 | 配置复现、`install.sh` 演练、依赖版本对照 |
| L2 | `bwrap --unshare-all`（默认） | 文件 + 网络 + 命名空间 | 构建、测试、服务、不可信脚本 |
| L3 | 一次性容器（podman/docker） | 独立发行版与依赖树，共享内核 | 需要别的 distro / 依赖树 |
| L4 | libvirt/qemu VM | 独立内核、GUI、GPU | 整机复现、GUI 验证、性能对比 |

选满足任务的最低档；GUI、性能、“新电脑复现”一律 L4；拿不准用 L2。

### 工具

| 时机 | 命令 |
|---|---|
| 选档前 | `scripts/check-deps.sh`（`--tier L2` 单档，非零=不可用） |
| L2 执行 | `scripts/run-l2.sh -- <命令...>`（封装 bwrap、只读源码、自动跑 probe；`--ro PATH` 追加工具目录） |
| 进入后 | `scripts/probe.sh --expect L2 --workspace "$PWD"`（失败非零；L4 需 `env=vm`） |
| 收尾 | `scripts/cleanup.sh --list` 查残留；`--rm` 只删带 `.iso-marker` 的目录或 `$PWD/.iso` / `~/.cache/iso` |

### 硬规则

1. 后端起不来（`bwrap` 缺失、podman 报错、VM 起不来）→ **停止并报告**；不得退回宿主继续跑。
2. 禁止“备份真实 HOME 再还原”式隔离；L1 也必须 `env -i` 起步。
3. 禁止在宿主 `/tmp`（常为 tmpfs，占 RAM）放大目录；用 `$PWD/.iso`（加 `.gitignore`）或 `~/.cache/iso`（跨项目）。
4. L2/L3 及容器内先探测安全组件：缺 `bwrap`/`socat` 时 `sandbox-runtime` 会静默关闭（实测）——容器边界仍在，但任务依赖逐命令策略时必须停止报告。
5. 用完清理：删临时目录、停容器、回滚或销毁一次性 VM、杀 Xvfb 等残留进程；`cleanup.sh --list` 核对，`--rm` 只删带 `.iso-marker` 的目录或 `$PWD/.iso` / `~/.cache/iso`。

### 路由

| 场景 | 读 |
|---|---|
| L1 临时 HOME / 配置复现 | [references/l1-fakehome.md](references/l1-fakehome.md) |
| L2 bwrap / GPU / headless GUI | [references/l2-bwrap.md](references/l2-bwrap.md) |
| L3 容器 / 依赖树隔离 | [references/l3-container.md](references/l3-container.md) |
| L4 libvirt VM / GUI / 性能 | [references/l4-vm.md](references/l4-vm.md) |
| 断言清单与失效模式 | [references/verify.md](references/verify.md) |
| 依赖与安装 | [references/dependencies.md](references/dependencies.md) |
| 实测记录 | [references/tested.md](references/tested.md) |

`scripts/*.sh` 在 Windows 原生（Git Bash/MSYS）会拒绝；Windows 原生不要调用它们。

## Windows 原生

不经 WSL，用 PowerShell 执行；注册表、服务、COM、GUI、PowerShell 模块只能在这一面操作。详细版本限制与步骤见 [references/platform-windows.md](references/platform-windows.md)。

### 隔离路线

| 路线 | 条件 | 边界 | 探针 |
|---|---|---|---|
| VirtualBox/VMware + Windows 11 Enterprise 评估版 ISO | Home 可用；90 天评估期；快照回滚 | 独立 VM（L4 类比） | `scripts/probe.ps1 -Expect L4`（`env=vm`） |
| Windows Sandbox | Pro/Enterprise/Education | 一次性整机 VM（L4 类比）；`.wsb` 可关网 | `scripts/probe.ps1 -Expect L4`（`env=windows-sandbox`） |
| Hyper-V VM | Pro/Enterprise/Education | 独立 VM（L4 类比） | `scripts/probe.ps1 -Expect L4`（`env=hyperv`） |
| Sandboxie-Plus | Home 可用 | 单应用文件/注册表虚拟化；非整机、非安全边界 | 不套 L1-L4；报告 `env=windows-host` 并注明 |

- `scripts/check-deps.sh`、`probe.sh`、`cleanup.sh` 仅用于 Linux/WSL；Windows 原生用 `scripts/probe.ps1`。
- Windows 原生只接受 `-Expect windows-host`（宿主/未隔离）或 `-Expect L4`（VM/Sandbox）；`-Expect L1/L2/L3` 会失败并提示走 WSL。

### 硬规则

1. Windows 原生无 L1-L3 等价物；整机隔离按 L4 流程，Sandboxie-Plus 不冒充整机隔离。
2. VM 起不来、Sandbox 不可用 → **停止并报告**，不得退回宿主继续跑。
3. VM 用快照 `before-<task>-<时间>`；结束回滚/删除快照或销毁 VM；Windows Sandbox 用完销毁；Sandboxie-Plus 清空沙箱；报告注明已清理。
4. 不要在 Git Bash/Windows 原生跑 `scripts/probe.sh`；Linux 隔离进 WSL 并跳回 [Linux 隔离](#linux-隔离)。
5. Windows 原生 VM/Sandbox 不要求 `bwrap`/`socat`；断言以 `probe.ps1` 的 `env` 与 `RESULT` 为准。

### 报告

- 整机隔离（VM / Sandbox）：写 `platform=windows env=vm|hyperv|windows-sandbox`，贴 `probe.ps1 -Expect L4` 输出。
- Sandboxie-Plus 应用级或未隔离：写 `platform=windows env=windows-host`，注明 Sandboxie-Plus 或未隔离。
- 详细字段见 [references/platform-windows.md](references/platform-windows.md)。
