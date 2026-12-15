#!/usr/bin/env python3
"""Audio signal analysis: level/band/spectrogram probe and audio-vs-motion alignment."""
from media_io import Audio, protect
import argparse
import csv
import json
import math
import os
import sys

if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8")
            except Exception:
                pass


def fail(msg, code=1):
    sys.stderr.write(msg.rstrip() + "\n")
    raise SystemExit(code)


def ensure_parent(path):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)


def require(mods):
    import importlib
    out = {}
    for name in mods:
        try:
            out[name] = importlib.import_module(name)
        except Exception as exc:
            fail(f"error: missing {name} ({exc}); run with the venv python that has numpy/scipy/matplotlib")
    return out


def parse_channel(value):
    if value == "mix":
        return value
    if not value.isdecimal():
        raise argparse.ArgumentTypeError("channel must be mix or a zero-based channel number")
    return int(value)


def stft_env(x, rate, nperseg, band):
    mods = require(["numpy", "scipy.signal"])
    np = mods["numpy"]
    stft = mods["scipy.signal"].stft
    if not 64 <= nperseg <= 65536:
        fail("error: --nperseg must be in 64..65536")
    length = len(x)
    if length < nperseg:
        x = np.pad(x, (0, nperseg-length))
    noverlap = nperseg - max(1, nperseg // 4)
    try:
        f, t, Z = stft(x, fs=rate, nperseg=nperseg, noverlap=noverlap)
    except Exception as exc:
        fail(f"error: STFT failed ({exc}); audio too short ({len(x)} samples at {rate} Hz?)")
    # Discard window centers outside the source, even when the last hop is partial.
    count = (length + nperseg - noverlap - 1) // (nperseg - noverlap)
    t = t[:count]
    P = np.abs(Z[:, :count]) ** 2
    lo, hi = band
    sel = (f >= lo) & (f < hi)
    if not sel.any():
        fail(f"error: band {lo:g}-{hi:g} Hz has no bins (nperseg={nperseg}, nyquist={rate / 2:g})")
    env_db = 10 * np.log10(P[sel].sum(axis=0) + 1e-12)
    return f, t, P, env_db


def spectrogram_extent(t, f, rate, nperseg):
    # imshow takes outer pixel edges, while STFT returns bin centers.
    half_hop = (nperseg // 4) / (2 * rate)
    half_bin = rate / (2 * nperseg)
    return [t[0] - half_hop, t[-1] + half_hop, f[0] - half_bin, f[-1] + half_bin]


def audio_coverage(times, centers):
    # Midpoint and lag arithmetic can move an endpoint by a few ulps.
    return (times >= centers[0] - 1e-9) & (times <= centers[-1] + 1e-9)


def parse_band(text):
    lo, _, hi = text.partition("-")
    try:
        lo, hi = float(lo), float(hi)
    except ValueError:
        raise argparse.ArgumentTypeError("band must be LO-HI in Hz, e.g. 4000-8000")
    if not (math.isfinite(lo) and math.isfinite(hi)) or lo < 0 or hi <= lo:
        raise argparse.ArgumentTypeError("band must satisfy 0 <= LO < HI")
    return lo, hi


def parse_bands(text):
    try:
        bands = [parse_band(p.strip()) for p in text.split(",") if p.strip()]
    except argparse.ArgumentTypeError as exc:
        raise SystemExit(f"error: {exc}")
    if not bands:
        raise SystemExit("error: --bands is empty")
    return bands


def check_bands(audio, rate, bands):
    if any(hi > min(audio.rate, rate) / 2 for _, hi in bands):
        fail("error: bands exceed source or decoded Nyquist frequency")


def band_envelope(path, rate, nperseg, band, channel="mix", stream=None, start=0, end=None):
    audio = Audio(path, stream, start, end)
    check_bands(audio, rate, [band])
    x = audio.samples(rate, channel).astype("f8")
    _, t, _, db = stft_env(x, rate, nperseg, band)
    t += audio.start
    db[~audio.valid_centers(t, nperseg / (2*rate))] = float("nan")
    return t, db


def dbfs(v):
    return 20 * math.log10(max(float(v), 1e-12))


def pyplot():
    mpl = require(["matplotlib"])["matplotlib"]
    mpl.use("Agg")
    return require(["matplotlib.pyplot"])["matplotlib.pyplot"]


def activity(samples, rate, audio, threshold=-50):
    """Separate window-level activity from onsets, including audio already active at t=0."""
    import numpy as np

    hop = max(1, round(rate * .01))
    starts = np.arange(0, len(samples), hop)
    lengths = np.minimum(hop, len(samples) - starts)
    power = np.add.reduceat(np.square(samples, dtype=np.float64), starts) / lengths
    centers = audio.start + (starts + lengths / 2) / rate
    active = (power >= 10 ** (threshold / 10)) & audio.valid_centers(centers, hop / (2 * rate))
    edges = np.flatnonzero(np.diff(active.astype(np.int8), prepend=0, append=0))
    bounds = np.minimum(edges * hop, len(samples))
    spans = np.round(audio.start + bounds.reshape(-1, 2) / rate, 9)
    return dict(threshold_dbfs=threshold, window_s=hop/rate, intervals_s=spans.tolist(),
                active_at_start=bool(active[0]), active_at_end=bool(active[-1]))


def probe(args):
    np = require(["numpy"])["numpy"]
    bands = parse_bands(args.bands) if args.bands else []
    audio = Audio(args.input, args.audio_stream, args.start, args.end)
    check_bands(audio, args.rate, bands)
    x = audio.samples(args.rate, args.channel).astype("f8")
    sr = args.rate
    dur = len(x) / sr
    rms = float(np.sqrt(np.mean(x ** 2))) if len(x) else 0.0
    peak = float(np.max(np.abs(x))) if len(x) else 0.0
    print(f"duration={dur:.3f}s rate={sr} rms_dbfs={dbfs(rms):.1f} peak_dbfs={dbfs(peak):.1f}")

    win = max(0.02, args.win)
    w = max(1, int(round(win * sr)))
    windows = []
    for i in range(0, len(x), w):
        seg = x[i:i + w]
        if len(seg) < w // 2:
            break
        windows.append({"start": round(audio.start + i / sr, 6), "end": round(audio.start + (i + len(seg)) / sr, 6),
                        "rms_dbfs": round(dbfs(float(np.sqrt(np.mean(seg ** 2)))), 1)})
    for row in windows[:args.table_limit]:
        print(f"win {row['start']:6.2f}-{row['end']:6.2f}s  rms {row['rms_dbfs']:6.1f} dBFS")
    if len(windows) > args.table_limit:
        print(f"... ({len(windows) - args.table_limit} more windows)")

    result = {"start": audio.start, "gaps_s": audio.gaps, "audio_stream": audio.stream["index"], "duration": dur, "rate": sr, "channel": args.channel, "rms_dbfs": round(dbfs(rms), 2),
              "peak_dbfs": round(dbfs(peak), 2), "window": win, "windows": windows, "bands": {}}

    result["activity"] = activity(x, sr, audio)
    nperseg = args.nperseg
    band_envs = []
    if args.bands or args.spectrogram or args.band_plot:
        f, t, P, _ = stft_env(x, sr, nperseg, (0.0, sr / 2 + 1))
        t += audio.start
        if args.spectrogram:
            ensure_parent(args.spectrogram)
            plt = pyplot()
            fig, ax = plt.subplots(figsize=(14, 4.5), layout="constrained")
            db = 10 * np.log10(P + 1e-12)
            im = ax.imshow(db, aspect="auto", origin="lower", extent=spectrogram_extent(t, f, sr, nperseg),
                           vmin=-110, vmax=-30, cmap="magma")
            ax.set_xlabel("time (s)")
            ax.set_ylabel("frequency (Hz)")
            ax.set_xlim(audio.start, audio.start + dur)
            ax.set_ylim(0, min(args.fmax or sr / 2, sr / 2))
            ax.set_title(f"STFT magnitude (nperseg={nperseg})")
            fig.colorbar(im, ax=ax, label="dB")
            fig.savefig(os.path.abspath(args.spectrogram), dpi=110)
            plt.close(fig)
            print(f"spectrogram={os.path.abspath(args.spectrogram)}")
        for lo, hi in bands:
            sel = (f >= lo) & (f < hi)
            if not sel.any():
                fail(f"error: band {lo:g}-{hi:g} Hz has no bins")
            env = 10 * np.log10(P[sel].sum(axis=0) + 1e-12)
            band_envs.append((lo, hi, env))
            result["bands"][f"{lo:g}-{hi:g}"] = {
                "mean_db": round(float(env.mean()), 2), "max_db": round(float(env.max()), 2),
            }
            print(f"band {lo:g}-{hi:g}Hz mean_db={env.mean():.1f} max_db={env.max():.1f}")
        if args.band_plot and band_envs:
            ensure_parent(args.band_plot)
            plt = pyplot()
            fig, ax = plt.subplots(figsize=(14, 4), layout="constrained")
            for lo, hi, env in band_envs:
                ax.plot(t, env, label=f"{lo:g}-{hi:g} Hz", linewidth=0.8)
            ax.set_xlabel("time (s)")
            ax.set_ylabel("band power (dB)")
            ax.legend()
            ax.grid(alpha=0.3)
            fig.savefig(os.path.abspath(args.band_plot), dpi=110)
            plt.close(fig)
            print(f"band_plot={os.path.abspath(args.band_plot)}")

    if args.json:
        ensure_parent(args.json)
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=1)
    return 0


def read_signal(path, cols_spec):
    np = require(["numpy"])["numpy"]
    if path.lower().endswith(".npy"):
        arr = np.load(path, allow_pickle=False)
        if arr.ndim != 2 or arr.shape[1] < 2:
            fail("error: --signal .npy must be an NxK array (K>=2)")
        ti, vi = (0, 1)
        if arr.shape[1] >= 4:
            ti, vi = (1, 2)  # track.py layout: frame,time,x,...
        if cols_spec:
            names = [c.strip() for c in cols_spec.split(",")]
            if len(names) != 2:
                fail("error: --signal-cols needs two comma-separated columns")
            try:
                ti, vi = int(names[0]), int(names[1])
            except ValueError:
                fail("error: --signal-cols for .npy must be two integer column indices")
        if ti < 0 or vi < 0 or ti >= arr.shape[1] or vi >= arr.shape[1]:
            fail(f"error: --signal-cols {ti},{vi} out of range for .npy with {arr.shape[1]} columns")
        if ti == vi:
            fail("error: use distinct --signal-cols for time and value")
        t, v = arr[:, ti].astype(float), arr[:, vi].astype(float)
    else:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            rows = [r for r in csv.reader(fh) if r and any(c.strip() for c in r)]
        if not rows:
            fail("error: --signal file is empty")
        def is_num(s):
            try:
                float(s)
                return True
            except ValueError:
                return False
        header = None if all(is_num(c) for c in rows[0]) else rows[0]
        if header and "channel" in header:
            ci = header.index("channel")
            if len({r[ci] for r in rows[1:] if len(r) > ci}) > 1:
                fail("error: multiple channels in --signal CSV; export one channel first")
            if not cols_spec:
                fail("error: channel features require --signal-cols time,flux or time,db_LO_HI")
        if header and "point" in [h.strip().lower() for h in header]:
            fail("error: --signal CSV is a multi-point LK table (has a 'point' column); filter one point first")
        body = rows[1:] if header else rows
        ti, vi = (1, 2) if (header is None and len(rows[0]) >= 4) else (0, 1)
        if cols_spec:
            names = [c.strip() for c in cols_spec.split(",")]
            if len(names) != 2:
                fail("error: --signal-cols needs two comma-separated columns")
            if header:
                for nm in names:
                    if nm not in header:
                        fail(f"error: column {nm!r} not in {header}")
                ti, vi = header.index(names[0]), header.index(names[1])
            else:
                try:
                    ti, vi = int(names[0]), int(names[1])
                except ValueError:
                    fail("error: --signal-cols must be names (csv with header) or integer indices")
        elif header:
            cand = {h.strip().lower(): i for i, h in enumerate(header)}
            for name in ("time", "t"):
                if name in cand:
                    ti = cand[name]
                    break
            for name in ("x", "value", "v"):
                if name in cand:
                    vi = cand[name]
                    break
        if ti == vi or min(ti, vi) < 0:
            fail("error: use distinct nonnegative --signal-cols for time and value")
        flags = [header.index(k) for k in ("ok", "vis") if header and k in header]
        t, v = [], []
        for r in body:
            if len(r) <= max(ti, vi, *flags):
                continue
            try:
                if not all(float(r[i]) > 0.5 for i in flags):
                    continue
                time, value = float(r[ti]), float(r[vi])
            except ValueError:
                continue
            t.append(time)
            v.append(value)
        t, v = np.array(t), np.array(v)
    ok = np.isfinite(t) & np.isfinite(v)
    t, v = t[ok], v[ok]
    if len(t) < 8:
        fail("error: --signal needs at least 8 finite (t, value) rows")
    order = np.argsort(t)
    return t[order], v[order]


def align(args):
    np = require(["numpy"])["numpy"]
    band = args.band
    audio = Audio(args.input, args.audio_stream, args.start, args.end)
    ta, env = band_envelope(audio.source, args.rate, args.nperseg, band, args.channel,
                            audio.stream["index"], args.start, args.end)
    ts, vs = read_signal(args.signal, args.signal_cols)

    # Limit both evidence sources before shifting, including what gets plotted.
    keep = ts >= args.start
    if args.end is not None:
        keep &= ts < args.end
    if args.time_range:
        a, _, b = args.time_range.partition(",")
        try:
            a, b = float(a), float(b)
            if not (math.isfinite(a) and math.isfinite(b) and a < b):
                raise ValueError
            keep &= (ts >= a) & (ts < b)
        except ValueError:
            raise SystemExit("error: --time-range must be A,B in seconds")
    ts, vs = ts[keep], vs[keep]
    if not len(ts):
        fail("error: no signal in requested time range")
    lo, hi = ts[0], ts[-1]

    radius = int(math.floor(args.max_lag / args.step + 1e-9))
    lags = np.arange(-radius, radius + 1) * args.step
    rs = []
    ns = []
    for lag in lags:
        interpolated = np.interp(ts + lag, ta, env)
        m = audio_coverage(ts + lag, ta) & np.isfinite(interpolated)
        n = int(m.sum())
        if n < 8:
            rs.append(float("nan"))
            ns.append(n)
            continue
        av = interpolated[m]
        sv = vs[m]
        if np.ptp(sv) == 0 or np.ptp(av) == 0:
            rs.append(float("nan"))
            ns.append(n)
            continue
        rs.append(float(np.corrcoef(sv, av)[0, 1]))
        ns.append(n)
    rs = np.array(rs)
    if max(ns) < 8:
        fail("error: no lag has 8 overlapping samples; check the time origins and --max-lag")
    if np.all(~np.isfinite(rs)):
        fail("error: correlation is undefined (constant signal or audio envelope)")
    best = int(np.nanargmax(rs))
    best_lag = float(lags[best])
    best_r = float(rs[best])
    print(f"band={band[0]:g}-{band[1]:g}Hz max_lag={args.max_lag:g}s step={args.step:g}s "
          f"best_lag={best_lag:+.3f}s r={best_r:.3f} n={ns[best]}")
    if args.json:
        ensure_parent(args.json)
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"audio_stream": audio.stream["index"], "channel": args.channel, "band": list(band), "best_lag_s": best_lag, "r": best_r, "n": ns[best],
                       "max_lag_s": args.max_lag, "step_s": args.step,
                       "lags": lags.tolist(), "n_curve": ns,
                       "r_curve": [round(float(v), 4) if np.isfinite(v) else None for v in rs]},
                      fh, ensure_ascii=False, allow_nan=False)
    if args.out:
        ensure_parent(args.out)
        plt = pyplot()
        fig, axs = plt.subplots(3, 1, figsize=(14, 8), layout="constrained")
        axs[0].plot(ts, vs, linewidth=0.8)
        axs[0].set_ylabel("signal")
        axs[0].set_xlim(lo, hi)
        axs[0].grid(alpha=0.3)
        axs[0].set_title(f"audio band {band[0]:g}-{band[1]:g} Hz vs {os.path.basename(args.signal)}")
        axs[1].plot(ta - best_lag, env, linewidth=0.8, color="tab:orange")
        axs[1].set_xlim(lo, hi)
        axs[1].set_ylabel("band dB")
        axs[1].grid(alpha=0.3)
        axs[2].plot(lags, rs, linewidth=0.9)
        axs[2].axvline(best_lag, color="red", linewidth=0.8)
        axs[2].set_xlabel("lag applied to audio (s)")
        axs[2].set_ylabel("Pearson r")
        axs[2].grid(alpha=0.3)
        axs[2].set_title(f"best lag {best_lag:+.3f}s  r={best_r:.3f}")
        fig.savefig(os.path.abspath(args.out), dpi=110)
        plt.close(fig)
        print(f"out={os.path.abspath(args.out)}")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Audio level, per-channel features, transient detection and alignment.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("probe", help="RMS/peak, window table, spectrogram, band energies")
    p.add_argument("input", help="audio/video file")
    p.add_argument("--rate", type=int, default=16000, help="decode sample rate (default 16000)")
    p.add_argument("--win", type=float, default=0.5, help="RMS window seconds (default 0.5)")
    p.add_argument("--table-limit", type=int, default=60, help="max window rows printed (default 60)")
    p.add_argument("--nperseg", type=int, default=512, help="STFT segment length (default 512)")
    p.add_argument("--spectrogram", help="write STFT spectrogram PNG here")
    p.add_argument("--fmax", type=float, help="upper frequency limit for spectrogram plot (Hz)")
    p.add_argument("--bands", help='comma-separated band list, e.g. "500-2000,2000-4000,4000-8000"')
    p.add_argument("--band-plot", help="write band envelope plot PNG here")
    p.add_argument("--json", help="write probe summary JSON here")
    p.set_defaults(func=probe)

    a = sub.add_parser("align", help="cross-correlate an audio band envelope with a motion/feature series")
    a.add_argument("input", help="audio/video file")
    a.add_argument("--signal", required=True, help="CSV/NPY series (t, value), e.g. track.py CSV with --signal-cols time,x")
    a.add_argument("--signal-cols", help="columns for t,value: CSV names or integer indices (default time,x; .npy or no-header CSV >=4 cols: 1,2)")
    a.add_argument("--band", required=True, type=parse_band, help="band LO-HI in Hz, e.g. 4000-8000")
    a.add_argument("--rate", type=int, default=16000, help="decode sample rate (default 16000)")
    a.add_argument("--nperseg", type=int, default=512, help="STFT segment length (default 512)")
    a.add_argument("--max-lag", type=float, default=0.5, help="search +/- lag seconds (default 0.5)")
    a.add_argument("--step", type=float, default=0.01, help="lag step seconds (default 0.01)")
    a.add_argument("--time-range", help="restrict overlap to A,B seconds")
    a.add_argument("--out", help="write alignment plot PNG here")
    a.add_argument("--json", help="write alignment result JSON here")
    a.set_defaults(func=align)

    for parser in (p, a):
        parser.add_argument("--channel", type=parse_channel, default="mix", help="mix (default) or zero-based channel")
    f = sub.add_parser("features", help="independent per-channel band power and spectral flux peaks")
    f.add_argument("input")
    f.add_argument("--channel", default="all", help="all (default), mix or a zero-based channel")
    f.add_argument("--rate", type=int, default=16000)
    f.add_argument("--nperseg", type=int, default=512, help="STFT samples per window, hop is a quarter window")
    f.add_argument("--bands", required=True, help="comma-separated Hz intervals, e.g. 100-500,500-3500")
    f.add_argument("--min-interval", type=float, default=0.05, help="minimum spacing between peaks in seconds")
    f.add_argument("--min-db", type=float, default=-65, help="minimum in-band power for an event")
    f.add_argument("--out", required=True, help="prefix for CSV features and JSON events")
    for parser in (p, a, f):
        parser.add_argument("--audio-stream", type=int, help="global audio stream index")
        parser.add_argument("--start", type=float, default=0, help="first playback second")
        parser.add_argument("--end", type=float, help="exclusive playback end")
    args = ap.parse_args()
    protect([args.input, getattr(args, "signal", None)],
            [getattr(args, key, None) for key in ("json", "out", "spectrogram", "band_plot")])
    if args.rate <= 0:
        ap.error("--rate must be positive")
    if args.cmd == "features":
        from audio_features import features
        return features(args)
    if args.cmd == "probe":
        if args.fmax is not None and (not math.isfinite(args.fmax) or args.fmax <= 0):
            ap.error("--fmax must be positive and finite")
        if args.win <= 0 or not math.isfinite(args.win):
            ap.error("--win must be positive")
        if args.nperseg < 64:
            ap.error("--nperseg must be >= 64")
        if args.table_limit < 1:
            ap.error("--table-limit must be >= 1")
        if args.band_plot and not args.bands:
            ap.error("--band-plot requires --bands")
    else:
        if not (math.isfinite(args.max_lag) and math.isfinite(args.step)) or args.max_lag < 0 or args.step <= 0:
            ap.error("--max-lag must be a finite number >= 0 and --step a finite number > 0")
        if int(round(2 * args.max_lag / args.step)) + 1 > 5000:
            ap.error("lag grid too large (>5000 lags): lower --max-lag or raise --step")
        if args.nperseg < 64:
            ap.error("--nperseg must be >= 64")
    return args.func(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:
        sys.stderr.write(f"error: {exc}\n")
        sys.exit(1)
