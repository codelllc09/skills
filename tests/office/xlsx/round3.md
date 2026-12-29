# XLSX 第三轮

基线 `e23afd3`。2026-12-29。仅测虚构样表，不计新榜单分。

## 原生 Excel

Windows 11，Excel 16.0.20625.20254，PowerShell 7.7.1。两次均在非交互会话 0 的新桌面运行。以进程和桌面核对 Excel 窗口，安全模式、禁宏、链接不更新。只读打开、重算、另存再开，退出后回传副本。

L6 初始合计 36、均值 12。倍率改为 3 后为 54、18。保留 19 位编号、文本框、字重及共享组 D2:D4。原生保存把组号从 5 改为 0，图表点为 9、18、27。旧验收误放行共享组展开、点值 18 改为 99，现均拦截。仅验此版本及样表。

Windows 直接运行 `uv run --isolated --frozen --no-build --no-python-downloads --project skills/xlsx python tests/office/xlsx/native.py`。同会话有 Excel 时停止，不接管现有实例。缺 Windows、PowerShell 或 Excel 返回 77。

分机验收用上条命令加 `--prepare 新目录`。仅复制生成的 `fixture.xlsx`、`native.ps1`、`native_desktop.cs` 到独立临时目录，在其中运行 `pwsh -NoProfile -NonInteractive -File ./native.ps1 -Digest <上步摘要>`。核对退出码和 `native.json`，取回 `roundtrip.xlsx` 后用首条命令加 `--verify 副本路径`。清理两端临时文件，勿提交原生副本或其中的路径信息。

## 复杂表的小改

用[第二轮命令](round2.md#重跑)复测。L6 原生副本改 E2 标题，原来需要重算，现仅 E2 变化。计算链、打印设置、图形和缓存保留。

`dependencies.py` 在带单引号的表上改 A1，隐藏表读取自己的 A1 时走局部，读取目标 A1、范围覆盖它或间接寻址时重算。共享组首格读 A2，末格读 A4。将 A4 从“丙”改为“复核样”后，LibreOffice 26.8.3.1 算得 1、1、3，共享组保留。

`chart_scope.py` 两图共用历史值。原来只改 A1 标题也会把两图的旧缓存 88 刷成 8。现改标题仅动工作表，改本期值或系列名仅更新第一张图对应引用，整表 `check` 仍报两处旧值。改共用输入则两图都更新。
