# 断言与失效模式

## 断言（开工先跑 `scripts/probe.sh --expect <档> --workspace "$PWD"`）

| 项 | 期望 |
|---|---|
| `platform` | `linux` / `wsl` / `windows` |
| `home` / `home_entries` / `home_writable` | 不在宿主家目录；L1 条目 ≤ 2 且可写；L2 条目 ≤ 5 且可写；L3 可能为 `/workspace` |
| `host_home` | 设了 `ISO_HOST_HOME` 时断言 `home != host_home`（L1-L3；`run-l2.sh` 自动设置） |
| `workspace` / `cwd` | 传 `--workspace <path>` 时断言存在（L1-L4）；L3 默认断言 `/workspace` 存在 |
| `env` | L1 `host`/`wsl`；L2 `bwrap`；L3 `container`；L4 `vm` |
| `kernel` | L4 与宿主不同（辅助证据） |
| `egress` | 默认 `blocked`；要联网必须写进报告 |
| `bwrap` / `socat` | 容器、VM 内必查 |
| `pid1` | L2 `bwrap`；L3 `bash`/容器 init；L4 `systemd` |
| `rootfs` | L2 `tmpfs`；L3 `overlay`；L4 VM 根文件系统 |

bwrap 绑定工作区会自动创建父目录 stub：`ls /home` 可能看到用户名，不能当隔离判据。

L2 断言含：`env=bwrap`、`pid1=bwrap`、`egress=blocked`（或 `--allow-net` skip）、`home_entries<=5`、`home_writable=yes`、`rootfs=tmpfs`、`workspace=present`（传了 `--workspace` 时）、`home != host_home`（传了 `ISO_HOST_HOME` 时）。

失效模式补充：`home_entries` 很大或 `home == host_home` 说明没换 HOME 或绑了宿主家目录；`rootfs` 非 `tmpfs` 说明根文件系统泄露。

## 已实测的失效模式

| 现象 | 原因 | 处置 |
|---|---|---|
| 容器内 `curl` 直接通、零审计 | 缺 `bwrap`/`socat`，sandbox-runtime 静默关闭 | 停止并报告；换镜像或装组件 |
| 假 HOME 仍写到真实配置 | 只换 `HOME`，工具读 `XDG_*` 或硬编码路径 | 一并重定向 `XDG_*`，`env -i` 起步 |
| GUI 数据全废 | X11/Wayland 后端不匹配（PGTK Emacs + Xvfb） | 用 weston headless 或程序原生导出 |
| 宿主内存被吃满 | 大目录放 `/tmp`（tmpfs） | 改用 `$PWD/.iso` 或 `~/.cache/iso` |
| 残留进程/容器 | 中途退出没 `trap` / `--rm` | 收尾 `cleanup.sh --list` 逐项清；目录残留可用 `--rm` |
| “隔离”其实共享宿主 | L1 被当成边界 | 报告写明“非安全边界” |

## 降级判定

后端不可用、组件缺失、`RESULT=FAIL` → 结论只能是“未完成隔离验证”；禁止写“已验证”。
