# Windows、WSL2 与 macOS

先确定被测对象。服务、注册表、COM、PowerShell 模块和原生 Windows GUI 要在目标 Windows 内测。WSL 只能验证相应 Linux 环境。

## Windows 原生

使用 Windows PowerShell 5.1 或 PowerShell 7。`$S` 指来宾中本 Skill 的位置。探针不探测外部服务或磁盘可写性。使用本机普通文件和目录，拒绝 UNC、非文件系统提供程序、网络驱动器和重解析点。

```powershell
& {
    $ErrorActionPreference = "Stop"
    $proof = @(& "$S\scripts\probe.ps1" -Expect L4 -GuestId $ExpectedFirmwareId -Workspace $InputDir)
    if ($LASTEXITCODE -ne 0 -or $proof[0] -ne "source=live" -or $proof[-1] -ne "RESULT=PASS tier=L4") {
        throw "Guest verification failed"
    }
    $proof
}
```

- `windows-host` 只做主机识别。`windows-sandbox`、`hyperv`、`vm` 或通用 `L4` 要与独立清单的产品 UUID 相符，配合[本轮挑战与恢复核验](l4-vm.md)。不要从待核对探针反取期望值。无法独立绑定时记录未验证。`-From` 只做回放。
- **Pro 等支持的版本**　已有授权专用 Hyper-V 来宾时，按 VMId 用 [PowerShell Direct](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/powershell-direct) 建立命令会话，传输、校验、执行后释放本次会话。产品 UUID 与 VMId 分别核对。检查点创建、恢复和删除分开授权。GUI 需来宾内普通用户交互会话，用 UI Automation 验控件，拒绝宿主焦点和剪贴板重定向。
- **Windows Sandbox**　先确认支持且没有他人会话。按[配置文档](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/windows-sandbox-configure-using-wsb-file)显式禁用网络、剪贴板、音视频输入和打印机重定向，确需联网再单独授权。映射只读的最小输入，输出只映射本轮空目录。禁止映射真实用户资料。缺少可靠实例身份、桌面隔离或结果回传时停止。
- **Windows 11 Home**　不假定 Sandbox 或完整 Hyper-V 可用。可评估已获准的专用 VirtualBox 或 VMware 来宾、无头显示和来宾工具。Sandboxie 只报告实际应用级边界，不宣称 L4。
- CI 或非 Windows 上的回放不能验证 Windows 机器识别、策略或 GUI。Git Bash 只用于夹具，不承担 Linux 实测。

## WSL2

先选明发行版，再在该发行版的 Linux 文件系统中按 L2 或 L3 重新隔离。排除 Windows 挂载盘、互操作、宿主 PATH、WSLg、显示和剪贴板通道，必要条件无法证明就停。共享网络指启动器所在环境，不能推断与 Windows 网络完全相同。不修改 WSL 配置。[WSL 互操作](https://learn.microsoft.com/en-us/windows/wsl/filesystems) · [WSLg](https://learn.microsoft.com/en-us/windows/wsl/tutorials/gui-apps)

## macOS

无原生启动器。Linux 容器只验 Linux 用户空间。原生测试需单独规划受支持且获准的来宾与桌面，不能改用用户当前会话。
