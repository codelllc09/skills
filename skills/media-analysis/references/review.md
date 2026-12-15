# 联合浏览

## 定位与复查

```bash
python <skill>/scripts/review.py in.mp4 --start 0 --end 180 --page-seconds 30 --audio-stream 1 --channel 0 --annotations in.vtt --reuse --out work/p1
```

- 一次最多 60 秒。把 JSON 的 `next_s` 传给下次的 `--start`，保留总终点并换输出前缀。页边界可能切断事件，重点处用重叠窗口复查。`--reuse` 在文件身份、参数、标注内容和 PNG 校验值匹配时复用本页。身份基于路径、大小和时间属性，固定内容另用 `media_probe.py --sha256`。
- 默认每秒 2 次采样，以小图像素变化筛选切换和运动，在显著变化与强起音附近按 12 次/秒复查。可调 `--fps` 和 `--detail-fps`。变焦、曝光变化会误报，稀疏采样可能漏掉短事件或局部微动。缩小 `--crop`、提高采样率或用 [clip_view.py](video-cv.md) 逐帧核验。细采样无法复现的渐变保留原时间区间，标记为 `scale=coarse`。图中最多显示 `--max-frames` 张代表帧。
- PNG 上方编号对应变化曲线上的竖线。橙线标起音，灰带标音轨缺口，底部各轨标注时间区间，文字与分类见 JSON 的 `cues`。画面变化发生在 `from_s` 和 `time_s` 之间。`nearest_visual` 只关联 ±0.5 秒内最近候选，差值是事件起点减去画面采样时刻。正值表示声音或标注较晚。关联不能证明同步或因果，时延用[独立信号](audio-signal.md)复测。
- 只看画面时传 `--no-audio`，禁用音频与外部标注。无可用音轨时音频字段为 null。默认混音可能抵消信号，必要时按声道分开运行。

## 本地标注

```bash
python <skill>/scripts/listen.py subtitles in.srt --out work/sub.json
python <skill>/scripts/listen.py speech in.mp4 --start 0 --end 30 --model <本地模型目录> --out work/speech.json
python <skill>/scripts/listen.py events in.mp4 --start 0 --end 30 --model <本地模型文件> --labels <类别表> --out work/events.json
python <skill>/scripts/review.py in.mp4 --end 30 --annotations work/speech.json --annotations work/events.json --out work/full
```

- `subtitles` 读取 UTF-8 SRT 或 WebVTT，也可直接传给 `--annotations`。字幕沿用其原始时间，须自行核对版本、起点与内容。
- `speech` 需 speech 依赖及本地 faster-whisper 模型目录，含模型、配置和 tokenizer.json。CPU int8，默认混音，语言可用 `--language zh` 指定。短片、重叠说话、背景噪声和静音都可能造成误识别。
- `events` 需 events 依赖及可信的 [YAMNet ONNX](https://huggingface.co/audiomagic/yamnet-onnx) 文件与匹配的 yamnet_class_map.csv。输入为 16 kHz 一维波形，输出为 521 类分数。按[模型参数](https://github.com/tensorflow/models/blob/master/research/audioset/yamnet/params.py)每 480 ms 取一窗，实际支持区间 975 ms。默认逐声道保留前三类，末窗可能补零。分数只用于筛查，不能当作事件确切起点。完全落入音频缺口的推理结果会被丢弃。部分重叠的标注带 `overlap_gap`，不关联画面。
- 两种推理均要求显式本地路径，单次最多 120 秒。可将权重放在 skill 的 `.models/`。标注和浏览须使用同一原文件、流和兼容声道，避免重截音频造成时间漂移。
