---
name: media-analysis
description: "本地视频/音频取证分析：逐帧抽取与裁切、OpenCV 光流/模板匹配/轨迹还原、音频 STFT 与音画对齐、校准与消融验证。用于从画面局部（含笔尖不可见、被遮挡、纸面需排除）还原运动轨迹，核对笔迹/手部动作/物体运动，检验某路信号是否真参与结论；不做视频制作、普通图表或整片语义摘要。"
license: MIT
metadata:
  short-description: 视频/音频取证：抽帧·跟踪·消融验证
---

# media-analysis：本地视频/音频取证分析

用本机工具（ffmpeg/ffprobe + Python OpenCV/NumPy/SciPy + Matplotlib）做可复算的视觉/音频分析。产物是证据（数值、图、哈希），不是观感描述。

不适用：

- 生成/剪辑视频 → `video-decompiler` / `raea`
- 整片语义摘要、字幕转写 → 宿主视频/搜索工具、`transcribe`
- 普通数据图表 → `visualize`

## 先决与探测

动手前先跑（用带 cv2/numpy/scipy 的 Python 解释器，通常是项目或中央 venv 的 python；缺依赖时探测会提示）：

```bash
python <skill>/scripts/media_probe.py <media...>
```

打印元数据（分辨率/帧率/时长/音轨）、文件哈希（`--sha256`）与依赖状态（ffmpeg/ffprobe、cv2/numpy/scipy/matplotlib、内存）。缺依赖就报告，不要假设。

抽帧拼图：

```bash
python <skill>/scripts/frame_sheet.py <media> --times 1.5,3.0,4.5 --crop x,y,w,h --out sheet.png
python <skill>/scripts/frame_sheet.py <media> --fps 1 --cols 4 --width 480 --out sheet.png
```

用 `read` 看图，不把大图 base64 塞进上下文。

## 资源纪律

- 每个重操作前声明预计耗时/CPU/内存（例：`预计 1–2 分钟，单核，额外内存低于 500 MB`）。
- 单线程：`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENCV_FFMPEG_THREADS=1`；ffmpeg `-threads 1 -filter_threads 1`；`nice -n 10` 起。
- 先看负载：`vmstat 1 2 | tail -1; free -m`（Windows 跳过）。不叠加多核全量任务。
- 临时帧/大矩阵放工作目录（如 `work/`），不放 `/tmp`（可能 tmpfs）；结束清理自己建的东西。
- 先估算帧数（时长×fps）与单帧内存，再决定逐帧还是抽样。

## 流程

| 步 | 做什么 | 产出/检查 |
|---|---|---|
| 1 探测 | ffprobe 元数据 + 抽 3–5 帧看画质；明确目标是否可见（笔尖/接触点/文字区是否出画或被遮挡） | 一句“可见/不可见”边界声明 |
| 2 隔离 | `crop` 只保留目标区域；要求排除纸面/字迹时绝不引入 | 裁切命令与坐标 |
| 3 抽样/逐帧 | 均匀抽样或逐帧读入；灰度存 memmap 便于复用 | `work/*.gray`、`*.npy` |
| 4 跟踪量化 | 模板匹配初始化 → 光流/ECC/重采样细化；输出时间序列（x/y/角/尺度） | 原始信号图 + 数值表 |
| 5 音频 | 抽 PCM → STFT 频带/能量/互相关；只有语音转写才用 `transcribe` | 相关曲线、最大相关与滞后 |
| 6 校准 | 用已知答案的上一条素材或合成样本回代，量化重建误差 | 误差数值；不达标不进入语义推断 |
| 7 消融 | 把一路输入（音频特征等）置零/替换后重跑，比对输出 SHA-256 | `identical True/False`；一致=该路未参与结论 |
| 8 产出 | 落盘图/表；结论带路径+数值+哈希；推测标“假设” | 可复核 |

## 硬规则

- 没做校准/消融前，不说“用上了录音/某特征”。`identical True` 就直说它没参与最终结果。
- 语义猜测（猜字/猜内容）只能作为假设并列出依据轨迹；上下文（第几次测试、上次答案）不得入证据链。
- 明确区分画面内信息与画外推测量的重建：目标不可见时，任何轨迹都是假设。
- 大幅响度峰值常出现在抬笔/移动而非落笔；不做时域/频域核对不下结论。
- 图、脚本、中间文件放工作目录；脚本不写死安装路径；结束清理临时文件。

## 参考

- [references/video-cv.md](references/video-cv.md)：ffmpeg 抽帧/裁切/拼图，OpenCV 跟踪/光流/重采样，轨迹绘图骨架
- [references/audio-signal.md](references/audio-signal.md)：PCM 抽取、STFT 频带、互相关对齐与误判坑
- [references/evidence-discipline.md](references/evidence-discipline.md)：校准/消融协议、汇报模板与翻车案例
