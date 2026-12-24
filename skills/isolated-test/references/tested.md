# 实测记录

环境：Fedora 45，内核 7.3.6，8 核 / 15 GB；bubblewrap 0.13.1、socat、podman 6.2.0、libvirt 12.6.0。日期 2026-11-29。

| 档 | 用例 | 结果 |
|---|---|---|
| L1 | 假 HOME + `env -i`，写入文件并跑 probe | `HOME_ISOLATED`；`home_entries≤2`；写入落在假 HOME |
| L2 | bwrap 绑 cwd，跑 probe、写 cwd、写 `/usr`、看 GPU（2026-11-29 旧模板） | `pid1=bwrap`、`egress=blocked`、`/usr` 只读、`renderD128` 可见、cwd 可写 |
| L2 | 2026-12-24：`run-l2.sh` 只读源码 + 可写 run 目录 | `RESULT=PASS`；写 cwd 失败、写 run 目录成功、`home != host_home` 通过 |
| L3 | podman + 基础镜像，断网 + cap-drop，跑 probe | `pid1=bash`、`egress=blocked`、`rootfs=overlay`；`bwrap/socat` 缺失，触发硬检查 |
| L3 | SELinux 主机直接挂载目录 | `Permission denied`；加 `--security-opt label=disable` 后正常 |
| L4 | `virsh list` + `guest-ping` + `guest-exec` 只读命令 | 内核 6.18.64 与宿主不同；`egress=blocked`；guest-exec 以 root 运行 |
| 工具 | `check-deps.sh` / `probe --expect` / `cleanup --list` | 四档依赖检测通过；L1/L2/L3 断言 `PASS`，错误档位 `rc=1`；cleanup 无残留 |
| 平台识别 | 宿主 / bwrap / 容器 | `env=host` / `env=bwrap` / `env=container`，L2/L3 断言按 `env` 判定 |
| Windows | Windows 11 家庭版，PS 5.1 + 7.6.5 | `env=windows-host`；`sandbox/hyperv=unavailable`；`wsl=ok:2`；`windows-host` PASS，`L4/L2/L1` 按预期 FAIL，坏档位 rc=2 |
| Windows | 2026-12-24 Windows 原生实机（Git Bash + Node 22.20） | `npm run check`：79 tests（39 pass / 40 skip / 0 fail）；`cleanup.sh`/`probe.sh` 在 Git Bash 按预期 rc=2；`probe.ps1` live PASS |
| 测试套件 | `npm test`（node:test，79 例；2026-12-24：74 pass / 5 skip / 0 fail） | 契约夹具全绿；L1/L2 真跑（含 `run-l2.sh`）；L3 需 `ISO_TEST_IMAGE`；Windows 实机用例在 CI 跑 |

未覆盖：WSL 内实测；Windows Sandbox / Hyper-V / VirtualBox / VMware / Sandboxie-Plus 环境（测试机为家庭版）；L4 快照/回滚与 GUI 验证（避免扰动既有测试机）；L3 正向路径（镜像内装 bwrap）未测：容器内嵌套 bwrap 需额外 seccomp/userns 权限；macOS 后端未测。

## 结论

- 四档在当前机器上均可启动（L4 只测通道）。
- 两处由实测补进文档：SELinux 挂载要 `--security-opt label=disable`；基础镜像普遍缺 `bwrap/socat`，必须按硬检查停止。
