# 从观测点到轨迹

先确认任务允许看的区域。以下坐标、阈值均为示例。命令从工作目录运行，`<skill>` 指 SKILL.md 所在目录。

## 自适应单目标跟踪

先在首个处理帧指定目标矩形，给允许搜索的区域留出运动余量。矩形按原图 `x,y,w,h` 填写。首帧用 `--start` 选，先短测。

```bash
python3 "<skill>/scripts/run.py" track auto in.mp4 --target 180,60,36,32 --roi 80,0,320,200 --max-frames 90 --out work/auto
python3 "<skill>/scripts/run.py" motion_trace work/auto.csv --out work/observed
```

1. 角点充足时用正反向 LK 预测位置，在附近用首帧模板复核。角点少、光流不一致或局部匹配失败，改搜整个允许区域。默认相关分数至少 0.7，领先其他峰至少 0.06，用 `--min-score`、`--margin` 调节。
2. 丢失后或全域搜索结果大幅跳变时，连续两帧候选相近才恢复。待确认的帧保留缺口。模板固定，外观相似的目标仍可能混淆。回看重定位前后帧。
3. 对连续有效区间，用相隔 1、2、4 帧的光流位移和绝对观测联合求解，按残差降低冲突约束权重。不会跨丢点或超过 `--max-gap` 的间隔优化。缺乏有效约束时保留原坐标。

CSV 给出 `raw_x,raw_y`、优化后的 `x,y`、`ok`、`score`、`route`、`reason` 和超时间隔 `time_gap`。JSON 汇总覆盖率、切换原因、各帧距约束数和最大修正量。覆盖率含手选首帧，不能当准确率。`time_gaps` 频繁时核对帧率与 `--max-gap`。

| 观察 | 下一步 |
|---|---|
| `few_corners` 但模板稳定 | 可保留模板结果 |
| `ambiguous` 或错认相似目标 | 缩小可行区域、换更有辨识度的模板，仍有多解就保留缺口 |
| 连续低分、目标明显旋转或形变 | [旋转模板或多点光流](video-cv.md)，用同一批独立标注对比 |
| 平面透视变化明显 | 固定机位可做[透视校正](geometry.md)，变机位需逐段重新标定 |

## 多点跟踪与手动选点

纹理稳定选模板，局部角点选 LK。先在[帧页](video-cv.md)上定位，再用原图坐标。点号从 0 开始。做双点外推时，选同一刚体上间距较大的两个固定点。

```bash
python3 "<skill>/scripts/run.py" track lk in.mp4 --points "180,40;190,110" --roi 80,0,320,200 --max-frames 90 --out work/points
python3 "<skill>/scripts/run.py" motion_trace work/points.csv --point 1 --out work/observed
```

已有 LK、DIS 或 CoTracker 长表 `frame,time,point,x,y,ok` 或 `vis` 时，直接执行第二条。模板或相位跟踪用单轨迹 CSV，省略 `--point`，可加 `--min-score 0.8` 过滤 `score` 或 `response`。阈值按已知成功与失败帧选。检查首尾、低分帧、急转处是否仍在原物体上。

## 同轴端点校准

给定画面中两点 A、B，用 `P = A + k(B − A)` 近似同轴目标。目标超出 B 时，k 可大于 1，跟踪误差会被放大。明显透视、物体向镜头倾转或标记滑动会破坏固定比例假设。

```bash
python3 "<skill>/scripts/run.py" motion_trace work/points.csv --axis 0,1 --fit fit.csv --check check.csv --out work/estimate
```

- 两份标注均用表头 `frame,x,y`，填同一录像中目标的真实位置，原帧号、原图像素。用不同动作区间分别拟合和检验。程序拒绝重叠帧。已有外部比例可用 `--ratio 1.5` 代替 `--fit`，另用 `--check` 验证。直接观测也可加 `--check`。
- 看输出 JSON 的 `valid/frames`、`check.matched/labels`、`rmse_px`、`max_px`。若未经验证、关键时段丢点或误差接近任务需要区分的最小距离，只报告实际观测点的运动。

## 分段和复核

```bash
python3 "<skill>/scripts/run.py" traj_render work/observed.csv --out work/cards.png --json work/segments.json
```

- `motion_trace.py` 只需标准库。CSV 保留无效帧，`ok=0` 的坐标为 NaN。有效相邻帧输出中点时间 `speed_time` 和速度 `speed`（像素/秒），可直接做[音画对齐](audio-signal.md)。
- 渲染默认按时间间隔和低速停顿分卡；可用 `--segments 0-1.2,1.4-2.8` 固定区间。缺帧、无效点及超过 `--max-gap`（默认 0.35 秒）的边不连线，两步使用相同上限。查看 `breaks` 与 `edges`，`path_len` 只累计有效边，`net_disp` 仅为首尾直线距离。
- 卡片各自等比缩放。先看原始时间序列和卡片，再解释形状。换一组合理参数后若结论翻转，报告不稳。
