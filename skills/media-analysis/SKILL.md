---
name: media-analysis
description: "本地视频/音频取证分析：逐帧抽取与裁切、OpenCV 光流/模板匹配/轨迹还原、音频 STFT 与音画对齐、校准与消融验证。用于从画面局部（含被遮挡、偏视角、目标不可见）还原运动轨迹，核对物体与人物动作，检验某路信号是否真参与结论；不做视频制作、普通图表或整片语义摘要。"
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

## 脚本（scripts/）

| 脚本 | 一句话 |
|---|---|
| `media_probe.py` | 元数据 + 依赖 + sha256 |
| `frame_sheet.py` | `--times` / `--fps` 抽帧拼图（无时间标签） |
| `clip_view.py` | 区间查看：`--start --end [--frames N\|--fps F] [--crop x,y,w,h]` → 带时间标签帧页 PNG + 区间 WAV（`<out>` 去扩展名 `.wav`，如 clip.png → clip.wav；`--no-audio` 关闭；无音轨时 stdout 报 `audio=none`） |
| `audio_signal.py` | `probe`：RMS/窗口表/频带/频谱图；`align --signal`：频带包络与运动序列互相关，报 `best_lag`、`r`、`n` |
| `track.py` | `template`：亚像素模板匹配（`--rotate A0,A1,STEP` 旋转搜索）；`phase`：相对首帧相位相关（`--method skimage --upsample 20` 更高亚像素精度，需 scikit-image）；`lk`：LK 特征点；`flow`：DIS 稠密光流点推进（`--points`/`--grid`，无需模板）→ `.npy/.csv/.png` |
| `cotracker_track.py` | 可选深度任意点跟踪（CoTracker3，需 torch，首次约 100 MB 权重，CC BY-NC 4.0）：`--points ... [--start S] [--frames N] [--roi ...]` → 长表 `frame,time,point,x,y,vis` |
| `traj_render.py` | 轨迹分段（停顿/时间间隙自动，或 `--segments a-b,c-d`）→ 每段卡片 PNG + 段统计 JSON |
| `ablate.py` | `zero`：数组列/行置零；`compare`：两文件 SHA-256 + `identical True/False` |

```bash
python <skill>/scripts/clip_view.py in.mp4 --start 1.0 --end 3.0 --frames 9 --crop x,y,w,h --out clip.png
python <skill>/scripts/audio_signal.py probe in.mp4 --spectrogram spec.png --bands "500-2000,2000-4000,4000-8000"
python <skill>/scripts/audio_signal.py align in.mp4 --signal track.csv --signal-cols time,x --band 4000-8000 --out align.png
python <skill>/scripts/track.py template in.mp4 --template 5.0,x,y,w,h --roi x,y,w,h --rotate -15,15,1.5 --out track
python <skill>/scripts/track.py phase in.mp4 --roi x,y,w,h --out drift
python <skill>/scripts/track.py phase in.mp4 --roi x,y,w,h --method skimage --out drift2
python <skill>/scripts/track.py lk in.mp4 --grid x0,y0,x1,y1,step --roi x,y,w,h --out flow
python <skill>/scripts/track.py flow in.mp4 --points "x,y" --roi x,y,w,h --out flow2
python <skill>/scripts/cotracker_track.py in.mp4 --points "x,y" --start 5 --frames 60 --out deep
python <skill>/scripts/traj_render.py track.csv --out cards.png --json seg.json
python <skill>/scripts/ablate.py zero features.npy zeroed.npy --cols 3,4
python <skill>/scripts/ablate.py compare out.baseline.png out.png
```

用 `read` 看图，不把大图 base64 塞进上下文。`track.py template/phase` 的 CSV（单轨迹，带表头）可直接喂 `traj_render.py` 与 `audio_signal.py align --signal-cols time,x`；`lk`/`flow` 的 CSV 是多点长表（含 `point` 列），不能这样喂。

## 资源纪律

- 每个重操作前声明预计耗时/CPU/内存（例：`预计 1–2 分钟，单核，额外内存低于 500 MB`）。
- 单线程：`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENCV_FFMPEG_THREADS=1`；ffmpeg `-threads 1 -filter_threads 1`；`nice -n 10` 起。
- 先看负载：`vmstat 1 2 | tail -1; free -m`（Windows 跳过）。不叠加多核全量任务。
- 临时帧/大矩阵放工作目录（如 `work/`），不放 `/tmp`（可能 tmpfs）；结束清理自己建的东西。
- 先估算帧数（时长×fps）与单帧内存，再决定逐帧还是抽样。

## 流程

| 步 | 做什么 | 产出/检查 |
|---|---|---|
| 0 音频 | 有音轨先 `audio_signal.py probe`（频谱/能量/静音）；语音用 `transcribe` 并保留时间戳；要“听”的区间用 `clip_view.py` 抽 WAV 留给人 | 频谱图、能量表、转写 |
| 1 探测 | `media_probe.py` + `clip_view.py` 看画质；明确目标是否可见（目标/接触点/关键区域是否出画或被遮挡） | 一句“可见/不可见”边界声明 |
| 2 隔离 | `crop` 只保留目标区域（`clip_view.py --crop`、`track.py --roi`）；要求排除背景/无关区域时绝不引入 | 裁切命令与坐标 |
| 3 抽样/逐帧 | 均匀抽样或逐帧读入；灰度存 memmap 便于复用 | `work/*.gray`、`*.npy` |
| 4 跟踪量化 | `track.py template/phase/lk/flow` 或 `cotracker_track.py` 或自写光流/ECC；输出时间序列（x/y/角/score；多点长表含 `ok`/`vis`） | 原始信号图 + 数值表 |
| 5 校准 | 用已知真值的素材或合成样本回代，量化重建误差（例：合成移动靶 `track.py template` 误差应 < 1px） | 误差数值；不达标不进入结论推断 |
| 6 音频对齐 | `audio_signal.py align`：音频频带包络 vs 运动特征，报 lag/r | 相关曲线、最大相关与滞后 |
| 7 分段/渲染 | `traj_render.py` 分段卡片 + JSON 统计；必要时调 `--segments` / `--min-speed` | 卡片图、seg.json |
| 8 消融 | `ablate.py zero` 置零一路特征（如音频列）→ 重跑渲染 → `ablate.py compare` | `identical True/False`；一致=该路未参与结论 |
| 9 产出 | 落盘图/表；结论带路径+数值+哈希；推测标“假设” | 可复核 |

**并行假设**：轨迹/语义多解时，可派 `subagent` 并行跑独立路线（几何重建 / 音频 / 字库匹配），各写各的子目录，最后统一校准与消融，别互相看结果。**交互式长任务**：需要持续 stdin/REPL 时用本机 `tmux`（`tmux new -d -s work`、`send-keys`、`capture-pane -p`）或 `tui-test`，别阻塞 bash。

## 硬规则

- 没做校准/消融前，不说“用上了录音/某特征”。`identical True` 就直说它没参与最终结果。
- 语义解释只能作为假设并列出依据轨迹；上下文先验不得入证据链。
- 明确区分画面内信息与画外推测量的重建：目标不可见时，任何轨迹都是假设。
- 大幅响度峰值常出现在动作切换而非接触瞬间；不做时域/频域核对不下结论。
- `audio_signal.py align` 的 lag 只证明同步，不证明因果；音频与视觉两路都要消融。
- 图、脚本、中间文件放工作目录；脚本不写死安装路径；结束清理临时文件。

## 参考

- [references/video-cv.md](references/video-cv.md)：ffmpeg 抽帧/裁切，`track.py` / `traj_render.py` / `clip_view.py` 用法与坑
- [references/audio-signal.md](references/audio-signal.md)：`audio_signal.py probe/align`、互相关语义与边界
- [references/evidence-discipline.md](references/evidence-discipline.md)：校准/消融协议（`ablate.py`）、汇报模板与翻车案例
- [references/algorithm-notes.md](references/algorithm-notes.md)：外源算法调研（GitHub/arXiv）、许可与本机实测选型
