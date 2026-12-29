# XLSX 第三轮

基线 `e23afd3`。2026-12-29。仅测虚构样表，不计新榜单分。

## 原生 Excel

Windows 11，Excel 16.0.20625.20254，PowerShell 7.7.1。两次均在非交互会话 0 的新桌面运行。以进程和桌面核对 Excel 窗口，安全模式、禁宏、链接不更新。只读打开、重算、另存再开，退出后回传副本。

L6 初始合计 36、均值 12。倍率改为 3 后为 54、18。保留 19 位编号、文本框、字重及共享组 D2:D4。原生保存把组号从 5 改为 0，图表点为 9、18、27。旧验收误放行共享组展开、点值 18 改为 99，现均拦截。仅验此版本及样表。

Windows 直接运行 `uv run --isolated --frozen --no-build --no-python-downloads --project skills/xlsx python tests/office/xlsx/native.py`。同会话有 Excel 时停止，不接管现有实例。缺 Windows、PowerShell 或 Excel 返回 77。

分机验收用上条命令加 `--prepare 新目录`。仅复制生成的 `fixture.xlsx`、`native.ps1`、`native_desktop.cs` 到独立临时目录，在其中运行 `pwsh -NoProfile -NonInteractive -File ./native.ps1 -Digest <上步摘要>`。核对退出码和 `native.json`，取回 `roundtrip.xlsx` 后用首条命令加 `--verify 副本路径`。清理两端临时文件，勿提交原生副本或其中的路径信息。
