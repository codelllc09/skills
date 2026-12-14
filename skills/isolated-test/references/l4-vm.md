# L4：libvirt/qemu VM

唯一能提供独立内核、GUI、GPU 的档位；也是最贵的一档。Windows 原生 VM/Sandbox 路线见 [platform-windows.md](platform-windows.md)。

## 复用既有测试机（优先）

```bash
virsh -c qemu:///session list --all          # 找现成 VM；名字从环境读，不写死
virsh -c qemu:///session snapshot-create-as <vm> "before-<task>-$(date +%s)"
virsh -c qemu:///session qemu-agent-command <vm> '{"execute":"guest-ping"}'
```

执行命令走 guest agent：

```bash
virsh -c qemu:///session qemu-agent-command <vm> \
  '{"execute":"guest-exec","arguments":{"path":"/bin/sh","arg":["-lc","<command>"],"capture-output":true}}'
# 返回 pid 后轮询
virsh -c qemu:///session qemu-agent-command <vm> \
  '{"execute":"guest-exec-status","arguments":{"pid":<pid>}}'
```

- 先快照；结束 `snapshot-revert` 或删除域，确认无残留。
- `guest-exec` 默认以 root 运行；需要普通用户时用 `guest-exec` 的 `uid/gid` 或 `su - <user>`。
- 新建机器：`virt-install` + cloud-init；qcow2 放磁盘，别放 `/tmp`。

## GUI 与性能

- GUI：在 VM 的桌面会话里操作（guest-exec 调 xdotool/截图），不要在宿主抓屏。
- 性能：VM 数字只适合相对比较；绝对值受虚拟化影响，必要时用物理机对照并注明。
- GPU：需要 PCI 直通或 virgl；没有直通时不要拿 3D/GUI 性能下结论。

## 代价

启动与快照数秒到数十秒，磁盘 GB 级。只在前三档不够时用。
