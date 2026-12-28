# GUI · 私有会话内完成操作与验收

每次运行包含应用和驱动。先声明需要语义操作、原始输入、截图或真实桌面。逐项记录显示就绪、进程启动、窗口出现、唯一控件可用、动作送达、业务结果和清理。每步设截止时间。无法确认目标时停止，不发送动作。

| 目标 | 首选 | 能证明什么 |
|---|---|---|
| 本地网页 | L2 + Playwright headless | 浏览器内表单、导航和截图。仅新建 Context 只能隔开站点状态 |
| X11 客户端 | `--display x11` | 私有 Xvfb、动态显示号、私有认证、禁 TCP。可做 AT-SPI、XTEST 和像素验证 |
| 原生 Wayland 客户端 | `--display wayland` | Weston headless、Pixman、Wayland 往返。优先 AT-SPI，不保证截图协议或物理输入 |
| Wayland 像素或指针 | `--display nested` | 私有 Xvfb 内运行 Weston X11 后端。被测客户端走 Wayland，驱动只对外层私有显示输入或截图 |
| 桌面集成、系统级快捷键、真实 niri、GPU | 匹配目标的专用桌面 | 无头 Weston 无法证明特定桌面或真实硬件行为 |

L2 不继承宿主显示、总线、SSH Agent、输入设备或剪贴板。三种显示均需独立网络和 dbus-run-session。X11 需 Xvfb、xauth、xdpyinfo，Wayland 需支持 Pixman、kiosk-shell 的 Weston 和 libwayland-client。嵌套用两套。严格桌面隔离时禁用共享网络，Linux 抽象套接字随网络命名空间共享。无头浏览器可按需显式同网。不能为了兼容接入真实桌面、个人浏览器、现有调试端口或开启前台回退。

## 浏览器

在新实例内启动测试服务器和驱动，使用回环临时端口。直接调用项目已有的 Playwright 库，探索任务可用本轮独立的 MCP stdio 进程。只挂匹配的运行库和浏览器目录，启用 Chromium 沙箱。按角色和名称定位，输入后读回，提交后核对业务状态，再按需截取页面区域。复核新 Context 不串用 Cookie，关闭页面、浏览器和服务。缺少浏览器时不下载、不传 `--no-sandbox`，不复用用户资料。

## GTK 示例

在干净的测试目录中用下列命令验证真实表单。示例还需 Zenity、PyGObject、AT-SPI 2。工具只在私有 L2 中运行。

```bash
bash "$S/scripts/check-deps.sh" --tier L2 --display wayland &&
bash "$S/scripts/run-l2.sh" --json --display wayland --timeout 20 -- bash -euc '
  GSK_RENDERER=cairo zenity --entry --title=IsoExample --text=Value \
    --ok-label=Submit > "$TMPDIR/answer" &
  pid=$!
  ui() { python3 -IB /__iso/atspi.py --pid "$pid" --window IsoExample "$@"; }
  start=$(ui --identify)
  ui --started "$start" --role text --name Value --fill sample42
  ui --started "$start" --role push_button --name Submit --click
  wait "$pid"
  test "$(cat "$TMPDIR/answer")" = sample42
'
```

- `--identify` 等待指定 PID 和精确标题，返回进程启动时刻。`--tree` 只列该窗口的名称和角色，可能含业务数据。`--ready` 检查唯一可用控件。默认等待 5 秒，可设 `--wait`。不唯一、失效或超限即停。
- `--fill` 仅传合成文本并核对读回值。`--click` 只发一次语义动作，需另外检查业务效果。语义赋值不能证明实际键盘事件。单实例转交、窗口重建或服务崩溃时重新核对归属，禁止盲重试提交。
- XTEST 或 xdotool 仅对私有显示。先核验唯一顶层窗口、焦点、遮挡、缩放和坐标。输入看实际值，快捷键看业务变化，滚动看列表位置。嵌套时给应用移除 `ISO_X_DISPLAY` 与 `ISO_X_AUTHORITY`，仅驱动临时设置 `DISPLAY=$ISO_X_DISPLAY XAUTHORITY=$ISO_X_AUTHORITY`。同一沙箱内的应用与驱动不互相隔离。
- 截图核对授权与命令日志，再验[传输完整性](verify.md)和预期内容。拒绝无 surface、权限错误和意外空白图。不要为截屏默认开启 Weston debug。只保留必要区域。虚拟显示关闭由启动器负责。
- L3/L4 可复用同一验收顺序，必须另建并验证自己的显示端点。未集成第三方桌面 MCP 后端。
