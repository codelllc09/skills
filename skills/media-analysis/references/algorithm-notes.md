# 外源算法调研与选型（2026-12 核对）

查证来源：GitHub API（stars/license/pushed_at）+ arXiv abs 页 + 本机实测（Intel i5-1145G7 8 线程 CPU、无 GPU；单线程 Python 3.14.7 / OpenCV 5.0.0 / NumPy 2.5.3）。数字为当时值。

## 已实测并接入

| 算法 / 库 | 来源与许可 | 本机实测 | 接入 |
|---|---|---|---|
| `skimage.registration.phase_cross_correlation(upsample_factor=20)` | scikit-image 0.26.0（BSD-3） | 6 帧 3 px/帧平移靶，最大误差 0.10 px，500×500 约 30 ms/帧 | `track.py phase --method skimage\|auto`，可选依赖 scikit-image |
| OpenCV DIS 稠密光流 | OpenCV 5.0.0（Apache-2.0 内置 `cv2.DISOpticalFlow`） | 平移靶（64×48 / 320×240）点推进误差 ≤ 0.02 px；单线程 500×500 约 28 ms/帧 | `track.py flow`（新子命令，零新依赖） |
| CoTracker3（offline） | arXiv:2410.11831；`facebookresearch/co-tracker` 5.2k★；权重 **CC BY-NC 4.0**（非商用）、~102 MB | CPU 4 线程：480×480×40 帧 13.1 s；合成平移靶 10 帧误差 ≤ 0.2 px；`torch.hub` 首次加载 25 s | 可选脚本 `cotracker_track.py`（不打包权重；需 torch） |

## 近期开源工作（未全部试跑）

| 工作 | 时间 / 论文 | 代码、许可、热度 | 依赖与本机可行性 |
|---|---|---|---|
| CoWTracker | 2026-02，arXiv:2602.04877 | `facebookresearch/cowtracker` 206★，FAIR Noncommercial Research License | 需 xformers/timm；高分辨率密集点跟踪 + 光流统一模型，GPU 倾向，CPU 未试 |
| MegaFlow | 2026，ECCV 2026，arXiv:2603.25739 | `cvg/megaflow` 168★，Apache-2.0 | torch≥2.7 + torchvision + pytorch-lightning + ViT 前置；零样本大位移光流/点跟踪，偏 GPU |
| FlowIt | 2026，BMVC 2026 Oral，arXiv:2603.28759 | `sadrasafa/FlowIt` 6★ | 研究代码，未试 |
| U²Flow | 2026，CVPR 2026 | `sunzunyi/U2FLOW` 28★，无 license 文件 | 无监督光流+不确定性；未试 |
| AllTracker | 2025，ICCV 2025，arXiv:2506.07310 | `aharley/alltracker` 443★，MIT | 高分辨率全像素密集跟踪；conda 环境 + 权重，未试 |
| SPOT | 2025，ICCV 2025，arXiv:2503.06471 | `DQiaole/SPOT` 15★，Apache-2.0 | 在线密集点跟踪（streaming memory），需权重 clip；未试 |
| SEA-RAFT | 2024，ECCV 2024 Oral，arXiv:2405.14793 | `princeton-vl/SEA-RAFT` 729★，BSD-3 | torch + torchvision + HF 权重；比 DIS 更准的大位移光流，需另装 torchvision |
| ruptures | 1.1.10，`deepcharles/ruptures` 2.1k★，BSD-2 | PELT 对速度序列试过：`l2` 能出停顿边界，但罚项需人工调，未明显优于现有阈值分段 | 未接入；需 changepoint 时再装 |

## 音频与音画同步

- SenseVoice 暂保留 FunASR 1.4.18。用模型自带的中、粤、日、韩、英样例和一段合成中文数字语音（共 35.64 秒）对比 [ONNX INT8](https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/blob/6a65851692da9706cbddfac66ea9b96ebb1dee21/model.int8.onnx)。单线程第二轮耗时 3.64 / 1.80 秒，主权重 936 / 239 MB。忽略标点和空格后 5 段一致，英文 `gold` 变为 `code`。样本太少，无法推断总体准确率。
- 音画同步学习：StreamSync（WACV 2025，`jvoas655/StreamSync`，MIT，仓库未放 checkpoint）；AS-Synchformer（BMVC 2025）。工程上更直接的是 GCC-PHAT/互相关（`audio_signal.py align` 已覆盖频带包络互相关，偏重 `band` 与确定性）。
- 音频特征：`librosa` 1.0.0 与 `soundfile` 在本机已装；`--spectrogram`/`--bands` 可用 onset/spectral flux 扩展（未接入）。

## 使用注意

- CoTracker3 权重为非商用许可，勿随仓库分发；首次运行自动下载到 torch hub cache。480×480×60 帧 CPU 约 20–30 s，长片请裁剪/抽样。
- `skimage` 的 `response` 列无意义（nan）；以位移曲线为准，必要时同时跑 `--method cv2` 看响应置信度。
- 光流点推进假设“点处纹理可跟踪”；均匀/过曝区域会漂移，用 `ok` 列与降采样检查。
