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

逐时间点抽帧用 `scripts/frame_sheet.py --times a,b,c`；长命令可后台 + 日志，别阻塞；每步看 `vmstat`/`free`。

## OpenCV 骨架

- 读帧：`cap = cv2.VideoCapture(path, cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 1])`；逐帧 `cap.read()`，用 `cap.get(cv2.CAP_PROP_POS_MSEC)/1000` 取时间。
- 模板匹配：`cv2.matchTemplate` + 峰值附近抛物线亚像素拟合；模板选目标上稳定纹理（标签/边缘），避开会被遮挡的部分。
- 光流：`cv2.calcOpticalFlowPyrLK(prev_gray, gray, pts, None, winSize=(19,19), maxLevel=2, minEigThreshold=...)`；对网格采样点做，再用最小二乘拟合刚体/仿射/局部运动。
- 倾斜/尺度归一化：`cv2.remap` 采样旋转后的矩形；用目标两侧边缘校正角度，别假设“杆转动=笔尖位移”。
- 细化：`cv2.findTransformECC` 或模板梯度 + 最小二乘优化（`scipy.optimize` / 稀疏线性求解）。
- 盲区：遮挡、出画、深度方向（单目 2D 投影）都会丢信息；写明缺失维度，别用未校准几何假设补出一个“字形”。

## 轨迹绘图

- `LineCollection` + `turbo` colormap 按时间着色；散点标起终点；`ax.set_aspect('equal')`。
- 按时间窗分段画小图，每段单独缩放便于看形状。
- 存 `work/*.npy` 供复算；输出图用 `read` 自查后再下结论。
- 中文字体先 `fc-list :lang=zh` 查可用字体，避免缺字乱码。

## 可复算

- 写清从原始视频到图的命令/脚本链；中间产物带文件名。
- 任何“从图看出来的结论”先在数值表验证（耗时、幅度、分段边界）。
