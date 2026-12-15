---
name: media-analysis
description: "分析本地视频和音频，支持抽帧、自适应目标跟踪、轨迹重建、透视校正、多声道频谱分析、瞬态检测和音画对齐。"
license: MIT
metadata:
  short-description: 本地抽帧、运动跟踪、音画对齐与验证
---

# 本地媒体分析

## 先定证据范围

- 用户限定时间、画面区域或音轨时，先隔离再查看。用 `--crop` 或 `--roi` 限定区域，禁用音频时加 `--no-audio`。盲测前若已接触排除的信息，说明影响。
- 核对画面细节时，选遮挡少的清晰帧，在原始分辨率下对照相邻帧。分析声音时，比较目标时段与背景时段。
- 区分直接观测、模型估计和推测。目标不可见时，说明实际跟踪了什么、推算依赖哪些假设。

## 快速开始

将 `<skill>` 换成当前 SKILL.md 所在目录，`python` 换成已有环境的解释器。输出写到任务工作目录。先查负载，重操作前估算用时、CPU 和内存，先试短片。长视频分段，可设 `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENCV_FFMPEG_THREADS=1` 限制线程。结束清理临时文件。

```bash
python <skill>/scripts/media_probe.py in.mp4
python <skill>/scripts/clip_view.py in.mp4 --start 0 --end 3 --frames 6 --crop 0,0,640,240 --out work/view.png --no-audio
```

坐标为显示帧像素 `x,y,w,h`，上例矩形仅示意。用宿主读图工具检查 PNG，回到源分辨率量坐标。没有视觉能力时报告数值或交付帧页。允许音频时去掉 `--no-audio` 可取同区间 WAV，有播放能力再试听。没有宿主视频插件也能执行。

## 按问题选工具

| 任务 | 路径 |
|---|---|
| 定位事件、核对画面细节 | [抽帧与跟踪](references/video-cv.md) · FFmpeg/ffprobe + Python。无 OpenCV 时用 `frame_sheet.py` |
| 跟踪、遮挡后重定位、多帧联合优化 | [轨迹与校准](references/motion.md) · 单目标从 `track.py auto` 开始。已有 CSV 可用 `motion_trace.py → traj_render.py` |
| 拟合直边、校正平面透视 | [图像几何](references/geometry.md) · `geometry.py` 可同步变换轨迹坐标 |
| 分声道分析频带、定位瞬态、测量音画时延 | [音频对齐与对照](references/audio-signal.md) · `audio_signal.py features` 先检查各声道，`align` 复核时延。语音内容用可用的转写工具 |
| 判断重建是否可信、某路输入是否有贡献 | [验证与汇报](references/evidence-discipline.md) · 对照同一数值输出，必要时用 `ablate.py` 比哈希 |
| 常规追踪失败、考虑其他算法 | [选型记录](references/algorithm-notes.md) · 可选模型另有依赖、下载和许可限制 |

视觉计算用 OpenCV、NumPy，联合优化和频谱分析另需 SciPy，绘图需 Matplotlib。交付时附关键时间点或区间、测量值和证据路径，说明误差、数据缺失和各路信号对结论的实际影响。
