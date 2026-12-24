# 联合浏览

## 定位与复查

```bash
python3 "<skill>/scripts/run.py" review in.mp4 --start 0 --end 180 --page-seconds 30 --audio-stream 1 --channel 0 --annotations in.vtt --reuse --out work/p1
```

- 一次最多 60 秒。把 JSON 的 `next_s` 传给下次的 `--start`，保留总终点并换输出前缀。页边界可能切断事件，重点处用重叠窗口复查。`--reuse` 在文件身份、参数、标注内容和 PNG 校验值匹配时复用本页。身份基于路径、大小和时间属性，固定内容另用 `media_probe.py --sha256`。
- 默认逐帧比较最长边 128 像素的小图，只保留前一帧和每秒 2 张的概览网格。先裁切再缩小。快速浏览可用 `--sparse`，按 `--fps` 粗采并在变化和强起音附近用 `--detail-fps` 加密，可能漏掉短事件。渐变保留 `scale=coarse` 的原区间。
- `brief_changes_s` 记录间隔不超过 150 ms 的相邻突变。曝光、切镜也会触发。图中最多展示 `--max-frames` 张，优先保留首帧、首次短事件的起始帧和有变化时的末采样帧。对短事件用 [clip_view.py](video-cv.md) 指定 `--times` 复查邻帧。
- PNG 上方编号对应变化曲线上的竖线。橙线标起音，灰带标音轨缺口，底部各轨标注时间区间，文字与分类见 JSON 的 `cues`。画面变化发生在 `from_s` 和 `time_s` 之间。`nearest_visual` 只关联 ±0.5 秒内最近候选，差值是事件起点减去画面采样时刻。正值表示声音或标注较晚。关联不能证明同步或因果，时延用[独立信号](audio-signal.md)复测。
- 只看画面时传 `--no-audio`，禁用音频与外部标注。无可用音轨时音频字段为 null。默认混音可能抵消信号，必要时按声道分开运行。

## 本地标注

完整转写、平台及内封字幕用 [transcribe](transcription.md)。把生成的 JSON 传给 `--annotations`，保留来源校验。下列 `listen` 命令用于单独提取短时标注。

```bash
python3 "<skill>/scripts/run.py" listen subtitles in.srt --out work/sub.json
python3 "<skill>/scripts/run.py" listen speech in.mp4 --start 0 --end 30 --model <本地模型目录> --out work/speech.json
python3 "<skill>/scripts/run.py" listen events in.mp4 --start 0 --end 30 --model <本地模型文件> --labels <类别表> --out work/events.json
python3 "<skill>/scripts/run.py" review in.mp4 --end 30 --annotations work/speech.json --annotations work/events.json --out work/full
```

- `subtitles` 读取 UTF-8 SRT 或 WebVTT，也可直接传给 `--annotations`。字幕沿用其原始时间，须自行核对版本、起点与内容。
- `speech` 需 speech 依赖及本地 faster-whisper 模型目录，含模型、配置和 tokenizer.json。CPU int8，默认混音，语言可用 `--language zh` 指定。短片、重叠说话、背景噪声和静音都可能造成误识别。
- `events` 需 events 依赖及可信的 [YAMNet ONNX](https://huggingface.co/audiomagic/yamnet-onnx) 文件与匹配的 yamnet_class_map.csv。输入为 16 kHz 一维波形，输出为 521 类分数。按[模型参数](https://github.com/tensorflow/models/blob/master/research/audioset/yamnet/params.py)每 480 ms 取一窗，实际支持区间 975 ms。默认逐声道保留前三类，末窗可能补零。分数只用于筛查，不能当作事件确切起点。完全落入音频缺口的推理结果会被丢弃。部分重叠的标注带 `overlap_gap`，不关联画面。
- 两种推理均要求显式本地路径，单次最多 120 秒。可将权重放在模型目录（全局 `<skill>/.models/`；项目内 `~/.cache/media-analysis/models/`，遵循 `XDG_CACHE_HOME`）。标注和浏览须使用同一原文件、流和兼容声道，避免重截音频造成时间漂移。
