---
name: isolated-test
description: 用户明确要求“在隔离环境中验证/测试”时使用：复现新机器、对比软件行为、跑 GUI/性能测试、验证安装脚本。按 L1-L4 选档，用断言证明隔离真的生效；后端不可用即停止报告，禁止退回宿主。
license: MIT
metadata:
  short-description: 隔离验证四档：选档·断言·报告
---

# isolated-test：隔离环境验证

只在用户点名“隔离环境 / 沙箱 / 新机器 / 别在我桌面上”时启用。日常改代码、只读排查不适用。

## 四档

| 档 | 手段 | 边界 | 用在哪 |
|---|---|---|---|
| L1 | 临时 HOME + `env -i` + 独立 tmpdir | **无**：进程/网络/内核全共享，只换文件视角 | 配置复现、`install.sh` 演练、依赖版本对照 |
| L2 | `bwrap --unshare-all`（默认） | 文件 + 网络 + 命名空间 | 构建、测试、服务、不可信脚本 |
| L3 | 一次性容器（podman/docker） | 独立发行版与依赖树，共享内核 | 需要别的 distro / 依赖树 |
| L4 | libvirt/qemu VM | 独立内核、GUI、GPU | 整机复现、GUI 验证、性能对比 |

选满足任务的最低档；GUI、性能、“新电脑复现”一律 L4；拿不准用 L2。

## 工具

| 时机 | 命令 |
|---|---|
| 选档前 | `scripts/check-deps.sh`（`--tier L2` 单档，非零=不可用） |
| 进入后 | `scripts/probe.sh --expect L2`（失败非零；L4 需 `env=vm`） |
| 收尾 | `scripts/cleanup.sh --list`（只列残留，不删） |

平台：Linux/WSL 用 `scripts/*.sh`；Windows 原生任务用 PowerShell，见 [references/platform-windows.md](references/platform-windows.md)。

## 硬规则

1. 后端起不来（`bwrap` 缺失、podman 报错、VM 起不来）→ **停止并报告**；不得退回宿主继续跑，不得把未隔离写成已隔离。
2. 禁止“备份真实 HOME 再还原”式隔离；L1 也必须 `env -i` 起步。
3. 禁止在宿主 `/tmp`（常为 tmpfs，占 RAM）放大目录；用 `$PWD/.iso`（加 `.gitignore`）或 `~/.cache/`。
4. 容器/VM 内先探测安全组件：缺 `bwrap`/`socat` 时 `sandbox-runtime` 会静默关闭（实测）——容器边界仍在，但任务依赖逐命令策略时必须停止报告。
5. 用完清理：删临时目录、停容器、回滚或销毁一次性 VM、杀 Xvfb 等残留进程。

## 开工断言

进入隔离环境后先跑 `scripts/probe.sh --expect <档>`，把输出（含 `RESULT`）贴进报告。断言不通过即停，不要靠肉眼判断。

## 收尾

按 [references/report.md](references/report.md) 写报告；`scripts/cleanup.sh --list` 确认无残留。缺档位或缺断言 → 不算完成。

## 路由

| 场景 | 读 |
|---|---|
| L1 临时 HOME / 配置复现 | [references/l1-fakehome.md](references/l1-fakehome.md) |
| L2 bwrap / GPU / headless GUI | [references/l2-bwrap.md](references/l2-bwrap.md) |
| L3 容器 / 依赖树隔离 | [references/l3-container.md](references/l3-container.md) |
| L4 libvirt VM / GUI / 性能 | [references/l4-vm.md](references/l4-vm.md) |
| 断言清单与失效模式 | [references/verify.md](references/verify.md) |
| 报告模板 | [references/report.md](references/report.md) |
| 依赖与安装 | [references/dependencies.md](references/dependencies.md) |
| 实测记录 | [references/tested.md](references/tested.md) |
| Windows / WSL | [references/platform-windows.md](references/platform-windows.md) |
