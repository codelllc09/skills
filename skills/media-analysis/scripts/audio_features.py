"""Per-channel features for audio_signal.py. Decode serially, keeping only reduced spectra."""
import csv
import json
import math
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from scipy.ndimage import median_filter
from scipy.signal import find_peaks, get_window

from media_io import Audio
from audio_signal import check_bands, fail, parse_bands, parse_channel


def spectrum_blocks(cmd, length, hop):
    """Centered periodic Hann windows, matching audio_signal.stft_env at t < duration."""
    window = get_window("hann", length)
    window /= window.sum()
    batch = 128 * hop
    tail = np.zeros(length // 2, np.float32)
    total = emitted = 0
    with tempfile.TemporaryFile() as err, subprocess.Popen(
        cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err
    ) as proc:
        while True:
            chunk = proc.stdout.read(batch * 4)
            samples = np.frombuffer(chunk, "<f4")
            total += len(samples)
            joined = np.concatenate((tail, samples))
            final = len(samples) < batch
            if final:
                joined = np.pad(joined, (0, length // 2))
            count = min((len(joined) - length) // hop + 1, (total-emitted+hop-1)//hop)
            if count > 0:
                frames = np.lib.stride_tricks.sliding_window_view(joined, length)[::hop][:count]
                yield np.abs(np.fft.rfft(frames * window, axis=1))
                emitted += count * hop
            if final:
                break
            tail = joined[count*hop:].copy()
        if proc.wait():
            err.seek(0)
            fail("error: ffmpeg: " + err.read().decode(errors="replace")[-400:])
    if not total:
        fail("error: empty audio stream")


def extract(cmd, length, hop, masks):
    return reduce_spectra(spectrum_blocks(cmd, length, hop), masks)


def reduce_spectra(blocks, masks):
    selected = np.logical_or.reduce(masks)
    previous = None
    reduced = []
    for amplitude in blocks:
        a = amplitude[:, selected]
        if previous is None:
            previous = a[:1]
        rise = np.maximum(0, np.diff(a, axis=0, prepend=previous))
        # A cut-off tone leaks into neighboring bins. Exclude net power drops
        # so the spectral spread at the trailing edge does not create an onset.
        power_in_band = np.linalg.norm(a, axis=1)
        falling = np.diff(power_in_band, prepend=np.linalg.norm(previous)) < 0
        previous = a[-1:].copy()
        flux = np.linalg.norm(rise, axis=1)
        flux[falling] = 0
        power = amplitude**2
        bands = [10 * np.log10(power[:, m].sum(axis=1) + 1e-12) for m in masks]
        reduced.append(np.column_stack([flux, *bands]))
    return np.vstack(reduced)


def transients(values, dt, length, rate, min_interval, floor):
    """Positive spectral flux relative to a local median and median deviation."""
    flux = values[:, 0]
    width = min(501, max(5, round(0.3 / dt) | 1))
    median = median_filter(flux, size=width, mode="nearest")
    mad = median_filter(abs(flux - median), size=width, mode="nearest")
    # A small relative floor rejects periodic window leakage from steady tones.
    level = 10 ** (values[:, 1:].max(axis=1) / 20)
    threshold = median + np.maximum(6 * mad, 0.02 * level)
    candidates = find_peaks(flux, height=threshold)[0]
    # Ignore artificial boundaries caused by zero padding the first/last windows.
    trim = math.ceil(length / 2 / rate / dt)
    candidates = candidates[(candidates >= trim) & (candidates < len(flux) - trim)]
    candidates = candidates[values[candidates, 1:].max(axis=1) >= floor]
    # Non-maximum suppression only across peaks that passed all gates.
    nearby = max(0, math.ceil(min_interval / dt) - 1)
    blocked = np.zeros(len(flux), dtype=bool)
    detected = np.zeros(len(flux), dtype=bool)
    for i in candidates[np.argsort(-flux[candidates])]:
        if not blocked[i]:
            detected[i] = True
            blocked[max(0, i-nearby):i+nearby+1] = True
    return detected


def features(args):
    if not (64 <= args.nperseg <= 16384 and args.nperseg % 4 == 0 and args.rate <= 384000):
        fail("error: require --nperseg divisible by four in 64..16384 and --rate <= 384000")
    if not math.isfinite(args.min_db) or not 0 < args.min_interval <= 60:
        fail("error: require finite --min-db and --min-interval in (0,60]")
    bands = parse_bands(args.bands)
    audio = Audio(args.input, args.audio_stream, args.start, args.end)
    check_bands(audio, args.rate, bands)
    channels, original_rate = audio.channels, audio.rate
    chosen = list(range(channels)) if args.channel == "all" else [parse_channel(args.channel)]
    names = [f"db_{lo:g}_{hi:g}" for lo, hi in bands]
    if len(set(names)) != len(names) or len(names) > 64:
        fail("error: use at most 64 distinct frequency bands")
    freq = np.fft.rfftfreq(args.nperseg, 1 / args.rate)
    masks = [(freq >= lo) & (freq < hi) for lo, hi in bands]
    if not all(m.any() for m in masks):
        fail("error: band has no frequency bins; increase --nperseg")
    hop = args.nperseg // 4
    dt = hop / args.rate
    report = dict(source_id=audio.source.id, audio_stream=audio.stream["index"], start=audio.start,
                  rate=args.rate, source_rate=original_rate, source_channels=channels,
                  bands_hz=bands, nperseg=args.nperseg, hop_s=dt, min_db=args.min_db,
                  min_interval_s=args.min_interval, channels=[])
    dest = Path(args.out + ".csv")
    summary = Path(args.out + ".json")
    if Path(args.input).resolve() in (dest.resolve(), summary.resolve()):
        fail("error: --out would overwrite input")
    commands = [audio.command(args.rate, ch) for ch in chosen]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["channel", "time", "flux", *names, "transient"])
        for ch, cmd in zip(chosen, commands):
            values = extract(cmd, args.nperseg, hop, masks)
            if not np.isfinite(values).all():
                fail("error: invalid audio samples")
            peaks = transients(values, dt, args.nperseg, args.rate, args.min_interval, args.min_db)
            for i, row in enumerate(values):
                writer.writerow([ch, audio.start + i*dt, *row, int(peaks[i])])
            events = [{"time": float(audio.start + i*dt), "flux": float(values[i, 0]),
                       "strongest_band": names[int(np.argmax(values[i, 1:]))]}
                      for i in np.flatnonzero(peaks)]
            report["channels"].append(dict(channel=ch, frames=len(values), events=events,
                                           max_db=dict(zip(names, values[:, 1:].max(axis=0).tolist()))))
            print(f"channel={ch} frames={len(values)} transients={len(events)}")
    summary.write_text(json.dumps(report, allow_nan=False, indent=1) + "\n", encoding="utf-8")
