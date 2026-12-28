# L4 · 有独立状态的来宾

用在必须开机、登录、重启、验证系统服务或需要独立内核的测试。此 Skill 不自动接管、启动、停止、删除或恢复任何 VM。

## 准入与身份

1. 明确授权的连接 URI、域 UUID、用途、允许的状态变化和恢复方式。只读盘点也可能激活服务。没有授权，不连接系统实例，不复用现成机器。
2. 核对宿主负载、KVM 实际加速、来宾 RAM 全额及附加开销、磁盘余量。TCG 不满足高风险隔离要求。
3. 固定只读基镜像和格式，每轮独立差分盘、域 UUID、MAC、NVRAM 与 vTPM 状态。默认无网卡、共享目录、宿主设备、剪贴板或文件重定向。联网时明确来宾网络与允许目标，NAT 和桥接均不能证明等同宿主网络。
4. 记录宿主实例 ID、启动轮次和独立登记的来宾固件 UUID，两种 UUID 未必一致。发新随机挑战，要求同一受控通道的当次回答带回挑战、来宾启动标识和下列探针结果。拒绝旧响应、错机和仅凭机型或内核判断。探针本身只核对来宾身份线索。

```bash
bash "$GUEST_PROBE" --expect L4 --network isolated --guest-id "$EXPECTED_FIRMWARE_UUID" --workspace "$GUEST_INPUT"
```

上例适用于无网卡来宾，另核对虚拟硬件。获准联网时去掉断网参数，单独验证网络范围。固件标识不可读时停止，授权的只读身份检查与普通用户业务执行分开。来宾自报不能抵抗被控制的来宾。

## 差分盘与恢复

仅对获准且未使用的模板操作。新建私有目录，目标文件必须不存在，避免覆盖。QEMU 11.1.3 示例，旧版先查 `qemu-img create --help` 确认 backing format 选项。禁止操作运行中或归属不明的镜像。

```bash
set -eu
[[ $BASE == /* && -f $BASE && $DIR == /* && -d $DIR && -O $DIR && ! -L $DIR ]]
disk="$DIR/overlay.qcow2"
[[ ! -e $disk && ! -L $disk ]]
qemu-img create -f qcow2 -b "$BASE" -B "$BASE_FORMAT" "$disk"
qemu-img info --backing-chain --output=json -f qcow2 "$disk"
```

核对整条路径、摘要、格式与虚拟大小后才可挂到专用域。一次性方案关机、确认域释放磁盘并导出证据后，按登记移除本轮资源。重建新差分盘验证基线。只有需要持久测试机且回滚获得授权时才用快照。

- 记录原开关机状态、快照树、覆盖的磁盘与外部状态，建立数据哨兵及业务基线。按已批准方式暂停来宾写入或关机，创建并验证检查点。
- 测试必须确认哨兵发生了预期变化。回滚会丢弃后续修改，先导出证据，再核对域和检查点身份。恢复后重新挑战、检查原哨兵、业务基线、磁盘链及最终开关机状态。
- 删除快照不会恢复原状。回滚不等于删除。恢复失败或不明时保留现场和恢复点，报告最后已知状态。不得强关机、删域、删盘或自行重试破坏性动作。

## 命令、桌面与文件

- QGA `guest-ping` 只证明通道。`guest-exec` 返回 PID 后限时轮询 `guest-exec-status`，核对退出码、信号、截断与输出。协议没有通用 uid/gid 切换参数，先查实际用户。超时不代表来宾进程已停。
- 在已授权的普通用户登录会话中启动测试驱动。确认桌面会话、显示和控件归属。VNC/SPICE 优先私有 socket 和无窗口客户端，关闭重定向。锁屏、授权框、无 surface、响应陈旧或交互失败时停下，按 [GUI 流程](gui.md)分项验收。
- 使用来宾内本轮目录，文件逐块传输，依据 EOF、计数和真实偏移推进。外层核对[长度、摘要与解码](verify.md)，保全后只清本轮文件。传输不足或恢复未验证均需单列。

依据见 [QGA 协议](https://www.qemu.org/docs/master/interop/qemu-ga-ref.html#command-guest-exec-status)、[libvirt 显示配置](https://www.libvirt.org/formatdomain.html#graphical-framebuffers) 和 [virsh 快照语义](https://www.libvirt.org/manpages/virsh.html#snapshot-revert)。
