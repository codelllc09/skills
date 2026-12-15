# 音频信号与音画对齐

## 抽取与特征

```bash
ffmpeg -loglevel error -threads 1 -i in.mp4 -vn -ac 1 -ar 22050 -f s16le -y work/audio.raw
```

```python
z = np.fromfile('work/audio.raw', '<i2').astype('f')
from scipy.signal import stft
freq, tau, spec = stft(z, fs, nperseg=..., noverlap=...)
sp = 20 * np.log10(abs(spec) + 1e-4)
band = sp[(freq > lo) & (freq < hi)].mean(0)   # 例：1.3–4.2 kHz、5.2–9.7 kHz
# 平滑用 scipy.ndimage.gaussian_filter1d，再做包络/差分
```

互相关（找音频特征与运动特征的时延）：

```python
for lag in np.arange(-0.5, 0.51, 0.01):
    shifted = np.interp(t + lag, tau, band)
    r = np.corrcoef(motion_sel, shifted[sel])[0, 1]
```

报最大相关与其 lag；这只是“对齐/同步”的证据，不是因果证明。

## 适用边界

- 语音转文字用宿主 `transcribe`（SenseVoice/Whisper，本地 CPU）；不要用 STFT 猜语音内容。
- `transcribe` 不覆盖非语音声（摩擦、敲击、环境声）；这些只能做频谱/能量/时间对齐分析。
- 强音 ≠ 关键动作。先核对峰值时段对应的画面动作（接触/离开/移动），再做时延比较。

## audio_signal.py

```bash
python <skill>/scripts/audio_signal.py probe in.mp4 --spectrogram spec.png --bands "500-2000,2000-4000,4000-8000" --band-plot bp.png --json probe.json
python <skill>/scripts/audio_signal.py align in.mp4 --signal track.csv --signal-cols time,x --band 4000-8000 --max-lag 0.5 --step 0.01 --out align.png --json align.json
```

- `probe` 输出 `duration/rate/rms_dbfs/peak_dbfs`、窗口 RMS 表（默认 0.5s）、频带 mean/max dB。`--spectrogram` 看非语音声（摩擦/敲击）在何频段；语音内容仍用 `transcribe`。
- `align` 定义：`r(τ) = corr(signal(t), audio_env(t+τ))`。`best_lag>0` 表示音频滞后信号，`<0` 表示音频超前信号；`n` 是参与相关的时间点数。
- `--signal` 支持 CSV（表头含 time+x，或 `--signal-cols`）与 `.npy`（2 列 = t,v；`--signal-cols` 用整数下标）；`.npy` 或无表头 CSV ≥4 列时默认按 track 布局取 (1,2)，普通 `t,v` 多列表请显式 `--signal-cols 0,1`；`lk`/`flow`/`cotracker` 的多点长表（含 point 列）会被拒绝。
- 相关 ≠ 因果；周期信号会隔一个周期出多峰，校准用非周期素材（如单脉冲）。

## 对齐检查

- 音画独立采样：先求 lag（采样点 → 秒），确认小于一帧或可解释。
- 用已知区间的素材验证：同一动作在音频与视觉信号的时间差是否稳定。
- 做消融：把音频特征置零重跑主流程并比对输出文件 SHA-256；一致 = 音频没有进入最终结果，如实写。`ablate.py zero` 可把 `track.csv` 对应 `.npy` 的特征列置零（`--cols 2` 等），`ablate.py compare` 比较两份输出。
