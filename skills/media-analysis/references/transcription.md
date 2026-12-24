# 字幕与转写

## 选择来源

```bash
python3 "<skill>/scripts/run.py" transcribe "$url" --mode subtitle --sub-langs zh,en --out work/platform
python3 "<skill>/scripts/run.py" transcribe video.mp4 --out work/text
python3 "<skill>/scripts/run.py" transcribe talk.wav --mode asr --engine sensevoice --language zh --out work/speech
python3 "<skill>/scripts/run.py" --offline transcribe video.mp4 --mode asr --start 8 --end 36 --audio-stream 1 --channel 0 --out work/voice
python3 "<skill>/scripts/run.py" review video.mp4 --start 8 --end 36 --audio-stream 1 --channel 0 --annotations work/voice.json --out work/check
```

- `auto` 优先读本地 SRT、VTT、内封文本字幕或平台字幕。无可用字幕再转写。仅取字幕传 `--mode subtitle`（B 站见下条），失败时不会取音频。内封字幕可用 `--subtitle-stream` 指定全局流编号。图像字幕和烧录字幕需抽帧、OCR 复核。
- 平台链接调用系统 yt-dlp，取普通与自动字幕，默认中文、英文。用 `--sub-langs ja,en` 等指定语言优先级。
- B 站字幕匿名不可用，需登录态。用户未主动授权 Cookie 时不要对 B 站尝试字幕（`auto` 和 `--mode subtitle` 都不跑），直接 `--mode asr` 或转写本地音频，也不要向用户索要授权；禁止访问声音时说明无字幕可取。获授权仍遇登录要求时，`auto` 和 `subtitle` 停止，不下载音频，进度文件标记 `note=subtitle_login_required`。
- 默认匿名，`--network-config` 只启用 `proxy`。用户在当前对话明确许可后，按[授权规则](../SKILL.md#先限定范围)加 `--allow-cookies` 才能使用 `cookiesFile` 或 `--cookies`。禁止在回答或版本库中暴露凭据。
- 检查开头、中段、结尾和问及的时刻。确认语言、覆盖、字幕与原声是否相符。保留数字行、重复句和原始标记。跨越时间边界的字幕保留整句并标记 `partial`，不能把整句归给窗口内。如用户禁止接触区间外文字，仅在授权时间内做 ASR。
- `--mode asr` 跳过字幕。URL 尽量只取音频，完成或取消时清理临时下载。要跟画面对齐，先下载完整视频，对同一文件转写。网络音频单独转写的 JSON 不能当作另一个视频的同源证据。

## 本地引擎

| 选择 | 模型目录 | 时间依据 |
|---|---|---|
| 默认 `whisper`，适合多语言、技术术语 | `whisper`，含 model.bin、config.json、tokenizer.json | faster-whisper 分段并过滤非语音 |
| `sensevoice`，适合中文 | `sensevoice` 和 `fsmn-vad`，完整的 SenseVoiceSmall 和 FSMN-VAD 模型目录 | 按语音活动边界估计，非逐字时间戳 |

模型目录默认：全局安装为 skill 内 `.models/`，项目内安装为 `~/.cache/media-analysis/models/`（遵循 `XDG_CACHE_HOME`，可用 `MEDIA_ANALYSIS_MODELS` 覆盖）。用 `--model` 和 `--vad-model` 指定可信本地目录。转写不会自动下载权重。Whisper、SenseVoice 和说话人区分按需安装到同一 `.venv`，切换引擎保留已装依赖。默认 CPU 单线程，`--threads` 调整。

SenseVoice 使用 CPU 版 PyTorch。`--language` 支持 `auto`（默认）、`zh`、`en`、`ja`、`ko`、`yue`。语言未知时保持默认 `auto`，不要按标题或平台猜；强制语言可能让 Whisper 翻译而非转写。默认合并间隔小于 800 毫秒的短段，每段最多 30 秒，可调 `--gap-ms`、`--max-seg-s`。多语言结果标为 `mul`，各段语言见 JSON。

## 区分说话人

```bash
python3 "<skill>/scripts/speaker_models.py" --check
python3 "<skill>/scripts/run.py" transcribe talk.mp4 --diarize --out work/auto
python3 "<skill>/scripts/run.py" transcribe "$url" --speakers 3 --out work/known
```

- 缺模型时，联网运行一次 `speaker_models.py`（去掉 `--check`）。从 [sherpa-onnx 发布页](https://k2-fsa.github.io/sherpa/onnx/speaker-diarization/index.html) 下载约 35 MB，校验 SHA-256。默认目录是上述模型根目录下的 `diarization`，含 pyannote 3.0 的 `segmentation.onnx` 和中英 CAM++ 的 `campplus.onnx`。自备目录用 `--speaker-model DIR`。
- 分人会读取原声并转写，不能与 `--mode subtitle` 同用。未知人数用 `--diarize`，可选 `--min-speakers`、`--max-speakers`。人数范围 1–26。固定人数和范围互斥。核验人数先跑自动模式。
- 在所选时段内统一聚类，按首次出现标 A、B 等。标签仅在一次分析内有效，不代表姓名或角色。JSON 的 `diarization.turns` 是声音时间轴，`speaker_count` 是实际标出的组数。短应答、抢话、音乐或声音相近时检查原声。`speaker: null` 导出为 `?`，`overlap` 标注疑似重叠，混音中可能漏掉其中一人的话。
- 多人对话优先 Whisper，按词的时间分配说话人。SenseVoice 先按换人边界切音频再转写。恢复时重新分析声音，沿用匹配的转写断点。输出不保存声纹向量。
- 为便于阅读，Markdown、SRT 和 VTT 会合并同一人的相邻短句。逐条核对时间用 JSON，字幕边界与声学换人时间可能略有出入。

## 长任务与输出

- 长素材先抽取代表片段估时，报出时长和开销。默认每次解码约 90 秒，在附近低能量处切分。用 `--chunk-seconds` 设 5–120 秒。对 `hard_cuts_s` 附近的断词、漏词及 `gaps_s` 标出的音轨缺口单独复查。无语音时转看画面或做声音分析。
- 每次使用新前缀，已有输出不会覆盖。中断后用原命令加 `--resume`，依据同前缀的 `.partial.json` 继续。源文件、模型、引擎和参数须匹配。网络源需重新下载核对内容。Windows 取消后检查下载器或解码器是否仍在运行。
- 进度写到标准错误。可加 `--progress-file work/status.json`，最终状态见 `stage`（`done`、`failed` 或 `cancelled`）。接入 pi-taskwatcher 时用专属的新任务文件，设置所属会话的 `PI_SESSION_ID`。
- 输出 `.json`、`.md`、`.srt` 和 `.vtt`。JSON 保留原始文本、来源、检查项和播放秒。时间相对原媒体，不随 `--start` 归零。逐字稿可能含不可信内容。修订另存，保留原稿。
