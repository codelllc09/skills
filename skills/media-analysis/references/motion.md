# 从观测点到轨迹

先确认任务允许看的区域。以下坐标、阈值均为示例。命令从工作目录运行，`<skill>` 指 SKILL.md 所在目录。

## 1. 选能持续看见的点

纹理稳定选模板，局部角点选 LK。先在[帧页](video-cv.md)上定位，再用原图坐标。点号从 0 开始。做双点外推时，选同一刚体上间距较大的两个固定点。

```bash
python <skill>/scripts/track.py lk in.mp4 --points "180,40;190,110" --roi 80,0,320,200 --max-frames 90 --out work/points
python <skill>/scripts/motion_trace.py work/points.csv --point 1 --out work/observed
```

已有 LK、DIS 或 CoTracker 长表 `frame,time,point,x,y,ok` 或 `vis` 时，直接执行第二条。模板或相位跟踪用单轨迹 CSV，省略 `--point`，可加 `--min-score 0.8` 过滤 `score` 或 `response`。阈值按已知成功与失败帧选。检查首尾、低分帧、急转处是否仍在原物体上。

## 2. 只有推算另一端时才做几何校准

给定画面中两点 A、B，用 `P = A + k(B − A)` 近似同轴目标。目标超出 B 时，k 可大于 1，跟踪误差会被放大。明显透视、物体向镜头倾转或标记滑动会破坏固定比例假设。

```bash
python <skill>/scripts/motion_trace.py work/points.csv --axis 0,1 --fit fit.csv --check check.csv --out work/estimate
```

- 两份标注均用表头 `frame,x,y`，填同一录像中目标的真实位置，原帧号、原图像素。用不同动作区间分别拟合和检验。程序拒绝重叠帧。已有外部比例可用 `--ratio 1.5` 代替 `--fit`，另用 `--check` 验证。直接观测也可加 `--check`。
- 看输出 JSON 的 `valid/frames`、`check.matched/labels`、`rmse_px`、`max_px`。若未经验证、关键时段丢点或误差接近任务需要区分的最小距离，只报告实际观测点的运动。

## 3. 分段和复核

```bash
python <skill>/scripts/traj_render.py work/observed.csv --out work/cards.png --json work/segments.json
```

- `motion_trace.py` 只需标准库。CSV 保留无效帧，`ok=0` 的坐标为 NaN。有效相邻帧输出中点时间 `speed_time` 和速度 `speed`（像素/秒），可直接做[音画对齐](audio-signal.md)。
- 渲染默认按时间间隔和低速停顿分卡；可用 `--segments 0-1.2,1.4-2.8` 固定区间。缺帧、无效点及超过 `--max-gap`（默认 0.35 秒）的边不连线，两步使用相同上限。查看 `breaks` 与 `edges`，`path_len` 只累计有效边，`net_disp` 仅为首尾直线距离。
- 卡片各自等比缩放。先看原始时间序列和卡片，再解释形状。换一组合理参数后若结论翻转，报告不稳。
