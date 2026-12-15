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
- `transcribe` 不覆盖非语音声（笔尖摩擦、敲击、环境声）；这些只能做频谱/能量/时间对齐分析。
- 强音 ≠ 落笔。先核对峰值时段对应的画面动作（抬笔/移动/落笔），再做时延比较。

## 对齐检查

- 音画独立采样：先求 lag（采样点 → 秒），确认小于一帧或可解释。
- 用已知区间的素材验证：同一动作在音频与视觉信号的时间差是否稳定。
- 做消融：把音频特征置零重跑主流程并比对输出文件 SHA-256；一致 = 音频没有进入最终结果，如实写。
