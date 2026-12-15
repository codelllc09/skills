# 音频证据

音轨时间戳出现超过约 2 ms 的正向断档时，解码会补零以保留播放时间。检查 JSON 的 `gaps_s`，勿把补零当作现场静音。含断档的统计、转写和分类需回到原片核实。

`probe` 和 `review` 的 `activity.intervals_s` 按 10 ms 窗、−50 dBFS 阈值列出有声区间。首尾两窗另标记是否已有信号。连续背景声会连接多个事件，弱声可能低于阈值。区间数和起音数均需复核。

## 多声道、频带和瞬态

```bash
python3 "<skill>/scripts/run.py" audio_signal features in.mp4 --bands 100-500,500-2000,2000-7500 --out work/features
```

默认音轨逐声道处理。用 `--audio-stream` 指定全局流编号，声道编号从 0 开始。用 `--channel 1` 只取第二声道，`--channel mix` 对照混音。先检查各声道再决定是否合并，反相信号会相消。上限取源采样率和解码采样率较小者的一半。

- CSV 每声道、每窗一行，含中心时间、正向频谱通量 `flux`、各频带功率 `db_低频_高频` 和 `transient`。`ok=0` 表示分析窗与断档重叠。`flux` 需要连续两窗有效，否则留空。JSON 给出各声道峰值和候选起音。将特征表用作 `align --signal` 时，先导出单声道，指定 `--signal-cols time,flux` 或 `--signal-cols time,db_100_500`。
- 默认 16 kHz、512 点 Hann 窗、步长 128 点（8 ms）。检测依据所选频带并集的频谱上升量、局部中位数和绝对中位差，排除总能量下降的窗。最低频带功率 `--min-db -65`，最小峰间距 `--min-interval 0.05` 秒。首尾半窗、缓慢起音和相邻事件可能漏检。抽查原波形和画面。
- `probe`、`align` 和 `traj_render.py --audio` 默认混音。复核单声道时三处都传相同的 `--channel`、`--rate` 和 `--nperseg`。静音对照若仅保留一个声道，用 `--channel 0`。

## 能量与频带

```bash
python3 "<skill>/scripts/run.py" audio_signal probe in.mp4 --bands "500-2000,2000-4000,4000-7500" --spectrogram work/spec.png --band-plot work/bands.png --json work/probe.json
```

默认混音到单声道、16 kHz。RMS/峰值用 dBFS，频带用 STFT 功率 dB。选频带时比较已知接触、移动和环境声区间。频带上限不超过采样率一半。使用同一 `--rate` 和 `--nperseg` 做探测、对齐和渲染。`probe` 和 `align` 加载选定区间，长录音用 `--start` 与 `--end` 限制范围，`features` 分批处理。

## 时延

```bash
python3 "<skill>/scripts/run.py" audio_signal align in.mp4 --signal work/observed.csv --signal-cols speed_time,speed --band 4000-7500 --max-lag 0.5 --step 0.01 --out work/align.png --json work/align.json
```

- 先用 [motion_trace.py](motion.md) 生成速度表。普通 CSV 可指定 `--signal-cols time,x`，NPY 用列号。多点长表先选点。
- `--start` 和 `--end` 同时限定音频与信号，`--time-range A,B` 可进一步限定信号时间。区间均左闭右开。对齐定义为 `corr(signal(t), audio_dB(t + lag))`。正值表示声音较晚。报告峰值 r、lag、样本数 n，检查曲线是否多峰、顶在边界或只覆盖很短的重叠区。用另一区间复验。相关不足以证明接触。
- 同一文件的轨迹和音频均按播放时间计时，保留流起点差。分文件时核对各自起点。若原片轨迹配起于 3 秒的 WAV，同步事件在 WAV 中需减 3 秒。已从这两份数据直接估出的 lag 已包含原点差，别重复补偿。

## 录音是否改变了轨迹标记

```bash
python3 "<skill>/scripts/run.py" traj_render work/observed.csv --audio in.mp4 --band 4000-7500 --lag 0 --min-db -65 --out work/sound.png --json work/sound.json
ffmpeg -v error -threads 1 -filter_threads 1 -i in.mp4 -map 0:a:0 -vn -af volume=0 -ac 1 -ar 16000 -n work/silent.wav
python3 "<skill>/scripts/run.py" traj_render work/observed.csv --audio work/silent.wav --band 4000-7500 --lag 0 --min-db -65 --out work/control.png --json work/control.json
```

此例假设首条音轨从零开始。延迟音轨需校正独立 WAV 的时间原点。每条有效边取中点加 lag，频带功率达到阈值时画深色。对比两次 JSON 的 `edges`、`path_len`（视觉基线应相同）和 `audio.supported_edges`、`supported_path_len`（声音筛选结果）。超出音频范围计入 `unknown_edges`。音频只改变标记，轨迹坐标保持不变。判断事件识别是否更准仍需独立标注。
