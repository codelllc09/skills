# 抽帧与视觉跟踪

## 看什么

1. 看 `media_probe.py` 的宽高、旋转、帧率、时长、音视频起点。旋转 90° 或 270° 时交换显示宽高。脚本矩形顺序为 `x,y,w,h`，FFmpeg 的 crop 为 `w:h:x:y`。盲测先限定安全矩形，给边界留余量。只在允许区域内选模板和跟踪点。
2. 缩略图先定位，再抽原尺寸裁切看局部。量坐标时扣掉帧页边距和标签，按缩放比例换算并加裁切原点。找遮挡最少的时刻，必要时前后各补一帧。增强图中的细节须回原帧核实。
3. `clip_view.py` 的图和标准输出标注实际采样时间，多个请求可能落在同一帧。看运动前核对帧间隔。视频脚本默认选首条视频流。

```bash
python <skill>/scripts/clip_view.py in.mp4 --start 1 --end 3 --frames 6 --crop 0,0,640,240 --width 640 --out work/view.png --no-audio
python <skill>/scripts/frame_sheet.py in.mp4 --times 1,1.5,2 --crop 0,0,640,240 --width 640 --out work/plain.png
```

两个脚本均支持 `--fps`，默认最多 48 帧。`frame_sheet.py` 仅需标准库和 FFmpeg 工具，无标签。`clip_view.py` 另需 OpenCV、NumPy，默认另存同名 WAV，可用 `--audio-out` 改名。只有 stdout 报告本次输出的音频才可用。

## 怎么跟踪

```bash
python <skill>/scripts/track.py template in.mp4 --template 1,180,60,36,32 --roi 80,0,320,200 --start 1 --max-frames 60 --out work/label
python <skill>/scripts/track.py phase in.mp4 --roi 80,0,320,200 --method cv2 --out work/drift
python <skill>/scripts/track.py lk in.mp4 --points "180,40;190,110" --roi 80,0,320,200 --out work/lk
python <skill>/scripts/track.py flow in.mp4 --grid 180,40,220,100,10 --roi 80,0,320,200 --out work/flow
```

- `--start` 与模板时间选首个不早于该时刻的解码帧。逐帧跳过前段以保留原帧号与时间。前段很长时先截短片并记录偏移。先限 `--max-frames`，确认目标没丢再扩展。
- `template` 取 `秒,x,y,w,h`，跟踪模板中心。匹配分数不等于正确概率。纹理不足、重复图案、遮挡会误匹配。旋转时可试 `--rotate=-15,15,1.5`，模板留边，计算量随搜索角度数增长。
- `phase` 相对首帧估计整块平移，输出为区域中心加位移。适合背景漂移，目标移动出区域或混入多个运动时不可靠。`--method skimage --upsample 20` 需 scikit-image，后续帧无有效 response。
- `lk` 用正反向误差检查角点，`flow` 用 DIS 光流推进，后者只检查是否出界。两者均用 `--points` 或 `--grid x0,y0,x1,y1,step`。失效点不会自动重新认领，需在可见时用 `--start` 重选。不要把 `ok=0` 的旧坐标算成静止。
- 输出同前缀 CSV、NPY、PNG。可用 [motion_trace.py](motion.md) 过滤坏点、估计端点、检查误差。追踪分数只说明局部匹配情况，无法验证估计的端点。
- 可选 `cotracker_track.py in.mp4 --points "180,40" --roi 80,0,320,200 --frames 40 --threads 1 --out work/deep`。需 torch，首次运行会通过 torch.hub 获取并执行外部代码、下载模型。仅在许可、联网和资源条件允许时使用，见[选型记录](algorithm-notes.md)。过滤 `vis=0`。

## 重复试算

反复分析同一短片可一次解码灰度 ROI，用 `np.memmap` 复用。先核对裁切边界，按实际字节数和时间戳核对帧数。避免用时长乘平均帧率生成时间轴。

```bash
ffmpeg -v error -threads 1 -filter_threads 1 -i in.mp4 -map 0:v:0 -vf "crop=640:240:0:0:exact=1,format=gray" -an -fps_mode passthrough -threads:v 1 -f rawvideo -n work/roi.gray
ffprobe -v error -threads 1 -select_streams v:0 -show_entries frame=best_effort_timestamp_time -of json in.mp4 > work/pts.json
```

```python
import json, numpy as np
frames = np.memmap("work/roi.gray", dtype="u1", mode="r").reshape(-1, 240, 640)
with open("work/pts.json") as f:
    t = np.array([float(v["best_effort_timestamp_time"]) for v in json.load(f)["frames"]])
assert len(t) == len(frames) and np.all(np.diff(t) > 0)
```
