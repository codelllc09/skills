# 依赖与资源

从受信任的 Shell 启动。宿主脚本用系统工具，项目工具只供目标程序选择。以本机版本、帮助和最小运行结果为准。同机不同外层沙箱的能力可能不同。

```bash
bash "$S/scripts/check-deps.sh"
bash "$S/scripts/check-deps.sh" --tier L2 --network isolated
```

无参数列清单，某档缺失不影响清单退出码。指定 `--tier` 时检查该档。参数错误返回 2，不可用返回 1。默认不联系 Podman、Docker 或 libvirt，不探公网。

| 场景 | 需要与检查 |
|---|---|
| L1/L2 | Linux 或 WSL2、Bash、GNU 常用工具、`/usr/bin/python3` ≥3.9 标准库、procfs、可用私有目录。运行器和清理使用 Python 的目录 FD、文件锁、进程回收与 JSON，无需安装包 |
| L2 | bubblewrap、timeout。预检尝试短命命名空间。需要同网就明确带 `--network host`。真实启动还需状态 FD、保活锁、私有 PID、IPC、挂载和相符的网络证据。只读输入需 `--ro-bind-fd`，外部写目录需 `--bind-fd` |
| 独立显示 | 对 L2 加 `--display x11`、`wayland` 或 `nested`。仅预查程序。显示认证、合成器往返、控件或截图需进入实例验证，见 [GUI](gui.md) |
| L3 | 逐个列出容器客户端。仅获准后用 `--tier L3 --connect --backend podman` 查询本地 Podman，或用 `--backend docker` 查询本机 `/var/run/docker.sock`。只联系指定后端，可能初始化服务 |
| L4 | 默认仅查 virsh。`--tier L4 --connect` 只读查询用户会话，可能激活服务，先确认范围。连通不代表有可用或获准的机器 |

`unusable:network-namespace` 提示外层可能限制网络命名空间。其他失败按实际错误核对用户命名空间、容器策略、AppArmor、SELinux、工具选项及挂载权限。禁止为了过检自动共享网络、提权、关闭策略、安装软件或修改系统设置。

## 预算

- 先看 `nproc`、`free -m`、`df -Th` 和当前负载，计入并发、浏览器子进程、来宾配置上限及宿主开销。遵守用户的资源红线，超预算就降载或等待。
- L1/L2 默认在 `$XDG_CACHE_HOME/isolated-test`，未设置时用 `$HOME/.cache/isolated-test`。`ISO_ROOT` 可指定其父目录，必须是绝对物理路径，清理时沿用。选私有、本地、有余量的磁盘，避开项目树、同步盘、共享写目录和 tmpfs。
- 项目、交付目录和运行区彼此独立，含绑定挂载别名。挂载源或登记路径中的 `run.` 加 32 位小写十六进制及对应 `.json` 名称保留给运行器。不要移动、替换或挂载运行目录。挂载检查只覆盖当前命名空间，跨实例使用须另验占用。
- 保留测试需记录大小与期限。CPU 亲和性、单文件限制和超时无法替代硬配额。需硬限制时使用已配置的 cgroup 或容器并核验实际生效值，不改宿主策略。
