# 视频与视觉追踪

## ffprobe / ffmpeg

探测：

```bash
ffprobe -v error -show_entries stream=codec_name,width,height,avg_frame_rate,r_frame_rate,start_time,duration,nb_frames,sample_rate,channels:format=duration,size -of compact input.mp4
ffprobe -v error -show_streams -show_format -of json input.mp4
```

抽帧拼图（固定 fps + 裁切 + tile）：

```bash
ffmpeg -loglevel error -threads 1 -filter_threads 1 -i in.mp4 -an \
  -vf "fps=1,crop=480:350:740:120,scale=336:-2,tile=5x2" -frames:v 1 -update 1 out.png
```

crop 参数顺序是 `w:h:x:y`（w=宽，h=高，x/y=左上角）。带旋转元数据的视频：ffprobe 报告的宽高是旋转前的，crop 坐标以实际抽帧（ffmpeg 自动旋转后的显示帧）为准，先抽帧量坐标。

逐帧灰度 memmap（单线程）：

```bash
OMP_NUM_THREADS=1 OPENCV_FFMPEG_THREADS=1 nice -n 12 ffmpeg -loglevel error \
  -threads 1 -filter_threads 1 -i in.mp4 \
  -vf "crop=720:660:870:70,format=gray" -an -fps_mode passthrough -threads:v 1 \
  -f rawvideo -y work/pen.gray
# `-fps_mode passthrough` 需 ffmpeg ≥ 5.1；4.x 改用 `-vsync 0`
```

```python
# n_frames = int(round(duration * fps))
im = np.memmap('work/pen.gray', dtype='u1', mode='r', shape=(n_frames, H, W))
```

抽音频：

```bash
ffmpeg -loglevel error -threads 1 -i in.mp4 -vn -ac 1 -ar 22050 -f s16le -y work/audio.raw
```

逐时间点抽帧用 `scripts/frame_sheet.py --times a,b,c`，区间带时间标签与音轨用 `scripts/clip_view.py`；长命令可后台 + 日志，别阻塞；每步看 `vmstat`/`free`。

## OpenCV 骨架

- 读帧：`cap = cv2.VideoCapture(path, cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 1])`；逐帧 `cap.read()`，用 `cap.get(cv2.CAP_PROP_POS_MSEC)/1000` 取时间。
- 模板匹配：`cv2.matchTemplate` + 峰值附近抛物线亚像素拟合；模板选目标上稳定纹理（标签/边缘），避开会被遮挡的部分。
- 光流：`cv2.calcOpticalFlowPyrLK(prev_gray, gray, pts, None, winSize=(19,19), maxLevel=2, minEigThreshold=...)`；对网格采样点做，再用最小二乘拟合刚体/仿射/局部运动。
- 倾斜/尺度归一化：`cv2.remap` 采样旋转后的矩形；用目标两侧边缘校正角度，别假设“一端转动 = 另一端位移”。
- 细化：`cv2.findTransformECC` 或模板梯度 + 最小二乘优化（`scipy.optimize` / 稀疏线性求解）。
- 盲区：遮挡、出画、深度方向（单目 2D 投影）都会丢信息；写明缺失维度，别用未校准几何假设补出一个“字形”。

## 轨迹绘图

- `LineCollection` + `turbo` colormap 按时间着色；散点标起终点；`ax.set_aspect('equal')`。
- 按时间窗分段画小图，每段单独缩放便于看形状。
- 存 `work/*.npy` 供复算；输出图用 `read` 自查后再下结论。
- 中文字体先 `fc-list :lang=zh` 查可用字体，避免缺字乱码。

## 脚本化工具（scripts/）

先试现成脚本，参数不满足再写 Python：

- `clip_view.py in.mp4 --start 1 --end 2.5 --frames 9 --crop x,y,w,h --out clip.png`：区间帧页（每帧带 `t=..s` 标签）+ 同区间 `<out 去扩展名>.wav`（例 `clip.png` → `clip.wav`，`--audio-out` 可改；16k mono，`--no-audio` 关闭，无音轨打印 `audio=none`）。帧数上限 `--max-frames` 默认 48；`--fps F` 替代 `--frames N`。
- `track.py template in.mp4 --template T,x,y,w,h --roi x,y,w,h [--rotate A0,A1,STEP] --out prefix`：模板从帧 T 取，抛物线亚像素；`--rotate` 逐角度旋转模板取最高分（慢：角度数 × 帧数 × matchTemplate）。输出 `.npy`（frame,time,x,y,score,angle）、`.csv`（同表头）与 `.png`。
- `track.py phase in.mp4 --roi x,y,w,h [--method cv2|skimage|auto] [--upsample 20] --out prefix`：每帧与首帧 Hanning 窗相位相关（相对首帧累积位移；大位移/内容变化时看 `response` 列，别盲信）。`cv2`（默认，快）亚像素误差实测可达 0.6 px；`skimage`（需 scikit-image）在合成平移靶上≤ 0.1 px，500×500 约 30 ms/帧，其 `response` 列为 nan。输出 x,y,response。
- `track.py lk in.mp4 --grid x0,y0,x1,y1,step | --points "x,y;x,y" [--roi ...] --out prefix`：LK 正反向校验；输出 long CSV（frame,time,point,x,y,ok）、`.npy` (N,K,5)，图上是有效点中位位移。`ok=0` 行的 x/y 沿用上一帧位置，下游必须按 `ok` 过滤。
- `track.py flow in.mp4 --points "x,y;x,y" | --grid ... [--roi ...] [--preset ultrafast|fast|medium] --out prefix`：DIS 稠密光流逐帧把点推进（邻域 3×3 流中位），无需模板；输出与 `lk` 同格式（ok=1 表示仍在 ROI 内）。合成平移靶实测误差 ≤ 0.02 px（64×48，10 帧），单线程 500×500 约 28 ms/帧。
- `traj_render.py track.csv --out cards.png [--segments a-b,c-d] [--json seg.json]`：读 track CSV/NPY（≥4 列按 frame,time,x,y；3 列按 t,x,y）；自动分段用 `--max-gap/--min-speed/--pause-min/--min-seg` 或显式 `--segments`；每段独立缩放（等比例），蓝=起点橙=终点。
- 坑：模板纹理不足会漂；ROI 出画/遮挡时 `score` 掉到 0.4 以下先当作丢失；亚像素拟合只在峰有明确邻域时可靠；`phase` 在目标位移接近 ROI 尺寸时失效；`--rotate` 用同尺寸画布旋转模板，非方形模板旋转后四角可能被裁（模板留边或做大些）。

## 可选深度跟踪（CoTracker3）

`cotracker_track.py in.mp4 --points "x,y;x,y" [--start S] [--frames 60] [--roi x,y,w,h] --out prefix`：Meta CoTracker3（arXiv:2410.11831，权重 CC BY-NC 4.0，不随本仓库分发）经 `torch.hub` 首次下载约 100 MB；无需模板，适合纹理变形/遮挡场景。输出 CSV `frame,time,point,x,y,vis`（vis 为上游在 0.9 处阈值化后的二值可见度，只有 0/1）。本机 CPU（4 线程）实测 480×480×40 帧 ≈ 13 s，合成平移靶 10 帧误差 ≤ 0.2 px。未安装 torch 时自动报错提示。

## 可复算

- 写清从原始视频到图的命令/脚本链；中间产物带文件名。
- 任何“从图看出来的结论”先在数值表验证（耗时、幅度、分段边界）。
