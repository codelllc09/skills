import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const scripts = path.join(root, "skills", "media-analysis", "scripts");
const probe = path.join(scripts, "media_probe.py");
const sheet = path.join(scripts, "frame_sheet.py");
const clipView = path.join(scripts, "clip_view.py");
const audioSignal = path.join(scripts, "audio_signal.py");
const track = path.join(scripts, "track.py");
const trajRender = path.join(scripts, "traj_render.py");
const ablate = path.join(scripts, "ablate.py");
const cotracker = path.join(scripts, "cotracker_track.py");

function run(cmd, args) {
	const r = spawnSync(cmd, args, { encoding: "utf8" });
	return { status: r.status, stdout: r.stdout || "", stderr: r.stderr || "" };
}

function pickPython() {
	for (const c of ["python3", "python"]) {
		if (run(c, ["-c", "import sys"]).status === 0) return c;
	}
	return null;
}

function pickPythonWith(imports) {
	const venvPy = path.join(os.homedir(), ".virtualenvs/main", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
	const ciVenvPy = path.join(root, ".ci-venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
	const cands = [process.env.MEDIA_ANALYSIS_PY, venvPy, ciVenvPy, "python3", "python"].filter(Boolean);
	for (const c of cands) {
		if (run(c, ["-c", `import ${imports}`]).status === 0) return c;
	}
	return null;
}

const py = pickPython();
const ffmpegOk = run("ffmpeg", ["-version"]).status === 0;
const needFfmpeg = py ? (ffmpegOk ? false : "ffmpeg not found") : "python not found";
const cvPy = pickPythonWith("cv2, numpy");
const sciPy = pickPythonWith("numpy, scipy, matplotlib");
const plotPy = pickPythonWith("numpy, matplotlib");
const npPy = pickPythonWith("numpy");
const skPy = pickPythonWith("numpy, scipy, skimage, cv2");
const torchPy = process.env.COTRACKER_TEST === "1" ? pickPythonWith("torch, numpy, cv2") : null;
const needCv = cvPy ? needFfmpeg : "cv2/numpy python not found";
const needSci = sciPy ? needFfmpeg : "numpy/scipy/matplotlib python not found";
const needPlot = plotPy ? false : "numpy/matplotlib python not found";
const needNp = npPy ? false : "numpy python not found";
const needSki = skPy ? needFfmpeg : "numpy/scipy/scikit-image/cv2 python not found";

function pngSize(file) {
	const b = readFileSync(file);
	assert.equal(b.subarray(1, 4).toString("ascii"), "PNG");
	return [b.readUInt32BE(16), b.readUInt32BE(20)];
}

function makeSample(dir) {
	const mp4 = path.join(dir, "sample.mp4");
	const r = run("ffmpeg", [
		"-loglevel", "error",
		"-f", "lavfi", "-i", "testsrc=duration=1:size=64x48:rate=10",
		"-f", "lavfi", "-i", "sine=frequency=440:duration=1",
		"-shortest", "-c:v", "mpeg4", "-c:a", "aac", "-y", mp4,
	]);
	assert.equal(r.status, 0, r.stderr);
	return mp4;
}

function makeMovingSample(dir) {
	const code = `
import numpy as np, cv2, os
os.makedirs("mf", exist_ok=True)
for i in range(10):
    im = np.full((48, 64, 3), 40, np.uint8)
    im[16:32, 10 + 3 * i:26 + 3 * i] = (200, 180, 160)
    im[18:22, 12 + 3 * i:20 + 3 * i] = (50, 60, 220)
    cv2.imwrite(f"mf/f{i:02d}.png", im)
`;
	const g = spawnSync(cvPy, ["-c", code], { cwd: dir, encoding: "utf8" });
	assert.equal(g.status, 0, g.stderr);
	const mp4 = path.join(dir, "moving.mp4");
	const r = run("ffmpeg", ["-loglevel", "error", "-framerate", "10", "-i", path.join(dir, "mf", "f%02d.png"), "-c:v", "mpeg4", "-q:v", "2", "-y", mp4]);
	assert.equal(r.status, 0, r.stderr);
	return mp4;
}

test("media_probe.py --help", { skip: py ? false : "python not found" }, () => {
	assert.equal(run(py, [probe, "--help"]).status, 0);
});

test("new media-analysis scripts answer --help", { skip: py ? false : "python not found" }, () => {
	for (const s of [clipView, audioSignal, track, trajRender, ablate, cotracker]) {
		assert.equal(run(py, [s, "--help"]).status, 0, s);
	}
});

test("frame_sheet.py rejects missing mode and bad args", { skip: py ? false : "python not found" }, () => {
	for (const args of [
		["in.mp4", "--out", "out.png"],
		["in.mp4", "--out", "out.png", "--times", "0", "--crop", "1,2,3"],
		["in.mp4", "--out", "out.png", "--fps", "0"],
		["in.mp4", "--out", "out.png", "--fps", "-1"],
		["in.mp4", "--out", "out.png", "--fps", "nan"],
		["in.mp4", "--out", "out.png", "--times", "-1"],
		["in.mp4", "--out", "out.png", "--times", "nan"],
	]) {
		assert.equal(run(py, [sheet, ...args]).status, 2, args.join(" "));
	}
	const many = Array.from({ length: 49 }, (_, i) => String(i)).join(",");
	const limited = run(py, [sheet, "in.mp4", "--out", "out.png", "--times", many]);
	assert.equal(limited.status, 2);
	assert.match(limited.stderr, /exceed --max-frames/);
});

test("frame_sheet.py reports missing ffmpeg without a traceback", { skip: py && process.platform === "linux" ? false : "needs python on linux" }, () => {
	const abs = run(py, ["-c", "import sys; print(sys.executable)"]).stdout.trim();
	const dir = mkdtempSync(path.join(os.tmpdir(), "media-nofmpeg-"));
	try {
		const r = spawnSync(
			abs,
			[sheet, path.join(dir, "in.mp4"), "--times", "0", "--out", path.join(dir, "out.png")],
			{ encoding: "utf8", cwd: dir, env: { PATH: "" } },
		);
		assert.notEqual(r.status, 0);
		assert.match(r.stderr, /cannot run ffmpeg/);
		assert.doesNotMatch(r.stderr, /Traceback/);
		const p = spawnSync(abs, [probe], { encoding: "utf8", cwd: dir, env: { PATH: "" } });
		assert.equal(p.status, 1);
		assert.match(p.stdout, /ffmpeg MISSING/);
		assert.match(p.stdout, /ffmpeg\/ffprobe missing/);
		assert.doesNotMatch(p.stderr, /Traceback/);
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
});

test("media_probe.py reports generated video streams", { skip: needFfmpeg }, () => {
	const dir = mkdtempSync(path.join(os.tmpdir(), "media-probe-"));
	try {
		const mp4 = makeSample(dir);
		const r = run(py, [probe, mp4]);
		assert.equal(r.status, 0, r.stderr);
		assert.match(r.stdout, /video mpeg4 64x48/);
		assert.match(r.stdout, /audio aac/);
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
});

test("media_probe.py fails cleanly on a missing file and a directory", { skip: needFfmpeg }, () => {
	const r = run(py, [probe, path.join(os.tmpdir(), "no-such-media-xyz.mp4")]);
	assert.notEqual(r.status, 0);
	assert.match(r.stdout, /file not found/);
	const dir = mkdtempSync(path.join(os.tmpdir(), "media-probe-dir-"));
	try {
		const d = run(py, [probe, dir, "--sha256"]);
		assert.notEqual(d.status, 0);
		assert.match(d.stdout, /not a regular file/);
		assert.doesNotMatch(d.stderr, /Traceback/);
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
});

test("frame_sheet.py builds a PNG from times and from fps", { skip: needFfmpeg }, () => {
	const dir = mkdtempSync(path.join(os.tmpdir(), "frame-sheet-"));
	try {
		const mp4 = makeSample(dir);
		const out = path.join(dir, "sheet.png");
		const r = run(py, [sheet, mp4, "--times", "0,0.5", "--cols", "2", "--width", "64", "--out", out]);
		assert.equal(r.status, 0, r.stderr);
		assert.ok(existsSync(out));
		assert.ok(statSync(out).size > 0);
		const out2 = path.join(dir, "sheet2.png");
		const r2 = run(py, [sheet, mp4, "--fps", "2", "--cols", "2", "--width", "64", "--out", out2]);
		assert.equal(r2.status, 0, r2.stderr);
		assert.ok(existsSync(out2));
		assert.match(r2.stdout, /frames=2 /);
		const cropped = path.join(dir, "crop.png");
		const rc = run(py, [sheet, mp4, "--times", "0", "--crop", "0,0,32,48", "--width", "64", "--cols", "1", "--out", cropped]);
		assert.equal(rc.status, 0, rc.stderr);
		assert.deepEqual(pngSize(cropped), [80, 112]);
		const past = path.join(dir, "past.png");
		const r3 = run(py, [sheet, mp4, "--times", "0,5", "--out", past]);
		assert.notEqual(r3.status, 0);
		assert.match(r3.stderr, /no frame at 5s|command failed/);
		assert.ok(!existsSync(past));
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
});

test("clip_view.py builds a timestamped sheet and clipped WAV", { skip: needCv }, () => {
	const dir = mkdtempSync(path.join(os.tmpdir(), "clip-view-"));
	try {
		const mp4 = makeSample(dir);
		const out = path.join(dir, "clip.png");
		const r = run(cvPy, [clipView, mp4, "--start", "0", "--end", "0.8", "--frames", "4", "--crop", "0,0,32,48", "--width", "64", "--cols", "2", "--out", out]);
		assert.equal(r.status, 0, r.stderr);
		assert.match(r.stdout, /frames=4 .*audio=.*clip\.wav/);
		assert.ok(existsSync(out));
		assert.ok(existsSync(path.join(dir, "clip.wav")));
		const out2 = path.join(dir, "clip2.png");
		const r2 = run(cvPy, [clipView, mp4, "--start", "0", "--end", "0.5", "--fps", "4", "--out", out2, "--no-audio"]);
		assert.equal(r2.status, 0, r2.stderr);
		assert.match(r2.stdout, /audio=none/);
		assert.ok(existsSync(out2));
		assert.ok(!existsSync(path.join(dir, "clip2.wav")));
		const out3 = path.join(dir, "clip3.png");
		const wav3 = path.join(dir, "custom.wav");
		const r3 = run(cvPy, [clipView, mp4, "--start", "0", "--end", "0.5", "--frames", "2", "--out", out3, "--audio-out", wav3]);
		assert.equal(r3.status, 0, r3.stderr);
		assert.ok(existsSync(wav3));
		for (const bad of [
			["--start", "0.5", "--end", "0.2"],
			["--start", "0", "--end", "0.5", "--frames", "0"],
			["--start", "0", "--end", "0.5", "--fps", "-1"],
		]) {
			assert.equal(run(cvPy, [clipView, mp4, ...bad, "--out", out]).status, 2, bad.join(" "));
		}
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
});

test("track.py template/phase/lk recover a known moving patch", { skip: needCv }, () => {
	const dir = mkdtempSync(path.join(os.tmpdir(), "track-"));
	try {
		const mp4 = makeMovingSample(dir);
		const out = path.join(dir, "tpl");
		const r = run(cvPy, [track, "template", mp4, "--template", "0,10,16,16,16", "--roi", "0,0,64,48", "--out", out]);
		assert.equal(r.status, 0, r.stderr);
		assert.match(r.stdout, /frames=10 /);
		const rows = readFileSync(out + ".csv", "utf8").trim().split(/\r?\n/);
		assert.equal(rows[0], "frame,time,x,y,score,angle");
		const last = rows[rows.length - 1].split(",").map(Number);
		assert.ok(Math.abs(last[2] - 45) < 1.2, `x=${last[2]}`);
		assert.ok(Math.abs(last[3] - 24) < 1.2, `y=${last[3]}`);
		assert.ok(last[4] > 0.8);
		assert.ok(existsSync(out + ".npy") && existsSync(out + ".png"));
		const rot = path.join(dir, "rot");
		const rr = run(cvPy, [track, "template", mp4, "--template", "0,10,16,16,16", "--roi", "0,0,64,48", "--rotate", "-3,3,3", "--max-frames", "3", "--out", rot]);
		assert.equal(rr.status, 0, rr.stderr);
		assert.match(readFileSync(rot + ".csv", "utf8"), /frame,time,x,y,score,angle/);
		const ph = path.join(dir, "ph");
		const rp = run(cvPy, [track, "phase", mp4, "--roi", "0,0,64,48", "--max-frames", "4", "--out", ph]);
		assert.equal(rp.status, 0, rp.stderr);
		const phRows = readFileSync(ph + ".csv", "utf8").trim().split(/\r?\n/);
		const phLast = phRows[phRows.length - 1].split(",").map(Number);
		assert.ok(phLast[2] > 35, `phase x=${phLast[2]}`);
		const lk = path.join(dir, "lk");
		const rl = run(cvPy, [track, "lk", mp4, "--grid", "22,24,34,24,6", "--roi", "0,0,64,48", "--max-frames", "4", "--out", lk]);
		assert.equal(rl.status, 0, rl.stderr);
		assert.match(rl.stdout, /points=3 /);
		const lkCells = readFileSync(lk + ".csv", "utf8").trim().split(/\r?\n/).slice(1).map((r) => r.split(","));
		const f3 = lkCells.filter((c) => Number(c[0]) === 3 && Number(c[5]) === 1).map((c) => Number(c[3])).sort((a, b) => a - b);
		assert.equal(f3.length, 3);
		assert.ok(Math.abs(f3[1] - 37) < 0.6, `lk median x=${f3[1]}`);
		const fl = path.join(dir, "flow");
		const rf = run(cvPy, [track, "flow", mp4, "--points", "18,24", "--roi", "0,0,64,48", "--out", fl]);
		assert.equal(rf.status, 0, rf.stderr);
		assert.match(rf.stdout, /points=1 /);
		const flRows = readFileSync(fl + ".csv", "utf8").trim().split(/\r?\n/).slice(1).map((r) => r.split(","));
		const flLast = flRows[flRows.length - 1];
		assert.ok(Math.abs(Number(flLast[3]) - 45) < 0.8, `flow x=${flLast[3]}`);
		assert.ok(Math.abs(Number(flLast[4]) - 24) < 0.8, `flow y=${flLast[4]}`);
		const bad = run(cvPy, [track, "template", mp4, "--template", "0,60,16,16,16", "--out", path.join(dir, "bad")]);
		assert.notEqual(bad.status, 0);
		assert.match(bad.stderr, /exceeds frame/);
		assert.doesNotMatch(bad.stderr, /Traceback/);
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
});

test("track.py phase --method skimage improves subpixel accuracy", { skip: needSki }, () => {
	const dir = mkdtempSync(path.join(os.tmpdir(), "tracksk-"));
	try {
		const mp4 = makeMovingSample(dir);
		const out = path.join(dir, "phsk");
		const r = run(skPy, [track, "phase", mp4, "--roi", "0,0,64,48", "--method", "skimage", "--max-frames", "6", "--out", out]);
		assert.equal(r.status, 0, r.stderr);
		assert.match(r.stdout, /method=skimage .* x=32\.0\.\./);
		const badUp = run(skPy, [track, "phase", mp4, "--roi", "0,0,64,48", "--method", "skimage", "--upsample", "101", "--out", out]);
		assert.equal(badUp.status, 2);
		const rows = readFileSync(out + ".csv", "utf8").trim().split(/\r?\n/).slice(1).map((x) => x.split(",").map(Number));
		const last = rows[rows.length - 1];
		assert.ok(Math.abs(last[2] - 47) < 0.3, `skimage phase x=${last[2]}`);
		assert.ok(existsSync(out + ".png"));
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
});

test("cotracker_track.py tracks a synthetic point", { skip: process.env.COTRACKER_TEST !== "1" ? "set COTRACKER_TEST=1 to run (needs torch + ~100MB weights)" : ((torchPy && cvPy) ? false : "torch/cv2 python not found") }, () => {
	const dir = mkdtempSync(path.join(os.tmpdir(), "cotracker-"));
	try {
		const mp4 = makeMovingSample(dir);
		const out = path.join(dir, "ct");
		const r = run(torchPy, [cotracker, mp4, "--points", "18,24", "--frames", "10", "--threads", "2", "--out", out]);
		assert.equal(r.status, 0, r.stderr);
		assert.match(r.stdout, /frames=10 points=1 /);
		const rows = readFileSync(out + ".csv", "utf8").trim().split(/\r?\n/).slice(1).map((x) => x.split(","));
		const last = rows[rows.length - 1];
		assert.equal(Number(last[0]), 9);
		assert.ok(Math.abs(Number(last[3]) - 45) < 1.0, `cotracker x=${last[3]}`);
		assert.ok(Math.abs(Number(last[4]) - 24) < 1.0, `cotracker y=${last[4]}`);
		assert.ok(Number(last[5]) > 0.5, `cotracker vis=${last[5]}`);
		assert.ok(existsSync(out + ".png"));
		const out2 = path.join(dir, "ct2");
		const r2 = run(torchPy, [cotracker, mp4, "--points", "18,24", "--start", "0.2", "--frames", "5", "--threads", "2", "--out", out2]);
		assert.equal(r2.status, 0, r2.stderr);
		const rows2 = readFileSync(out2 + ".csv", "utf8").trim().split(/\r?\n/).slice(1).map((x) => x.split(","));
		assert.equal(Number(rows2[0][0]), 2);
		assert.ok(Math.abs(Number(rows2[0][1]) - 0.2) < 1e-6, `start time=${rows2[0][1]}`);
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
});

test("audio_signal.py probe and align", { skip: needSci }, () => {
	const dir = mkdtempSync(path.join(os.tmpdir(), "audio-sig-"));
	try {
		const mp4 = makeSample(dir);
		const spec = path.join(dir, "spec.png");
		const rp = run(sciPy, [audioSignal, "probe", mp4, "--bands", "300-600,2000-4000", "--spectrogram", spec]);
		assert.equal(rp.status, 0, rp.stderr);
		assert.match(rp.stdout, /rms_dbfs=-?\d/);
		assert.match(rp.stdout, /band 300-600Hz/);
		assert.ok(existsSync(spec));
		const code = `
import numpy as np, wave
sr = 16000
t = np.arange(int(sr * 2.0)) / sr
A = np.exp(-((t - 1.0) / 0.3) ** 2)
x = (0.6 * A * np.sin(2 * np.pi * 440 * t) * 32767).astype("<i2")
with wave.open("mod.wav", "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(x.tobytes())
ts = np.arange(0.2, 1.8, 0.02)
vs = 20 * np.log10(np.exp(-((ts - 0.2 - 1.0) / 0.3) ** 2) + 1e-4)
with open("motion.csv", "w") as f:
    f.write("time,x\\n")
    for a, b in zip(ts, vs):
        f.write(f"{a:.3f},{b:.4f}\\n")
np.save("motion4.npy", np.stack([np.arange(len(ts)), ts, vs, np.zeros(len(ts))], axis=1))
`;
		const g = spawnSync(sciPy, ["-c", code], { cwd: dir, encoding: "utf8" });
		assert.equal(g.status, 0, g.stderr);
		const out = path.join(dir, "align.png");
		const ra = run(sciPy, [audioSignal, "align", path.join(dir, "mod.wav"), "--signal", path.join(dir, "motion.csv"), "--band", "300-600", "--max-lag", "0.6", "--step", "0.01", "--out", out]);
		assert.equal(ra.status, 0, ra.stderr);
		const m = ra.stdout.match(/best_lag=([+-]?[\d.]+)s r=([-\d.]+)/);
		assert.ok(m, ra.stdout);
		assert.ok(Math.abs(Number(m[1]) + 0.2) < 0.08, `lag=${m[1]}`);
		assert.ok(Number(m[2]) > 0.8, `r=${m[2]}`);
		assert.ok(existsSync(out));
		const rn = run(sciPy, [audioSignal, "align", path.join(dir, "mod.wav"), "--signal", path.join(dir, "motion4.npy"), "--band", "300-600", "--max-lag", "0.6", "--step", "0.01"]);
		assert.equal(rn.status, 0, rn.stderr);
		const mn = rn.stdout.match(/best_lag=([+-]?[\d.]+)s r=([-\d.]+)/);
		assert.ok(mn, rn.stdout);
		assert.ok(Math.abs(Number(mn[1]) - Number(m[1])) < 0.011, `npy lag=${mn[1]} csv lag=${m[1]}`);
		const badBand = run(sciPy, [audioSignal, "align", path.join(dir, "mod.wav"), "--signal", path.join(dir, "motion.csv"), "--band", "foo"]);
		assert.equal(badBand.status, 2);
		assert.doesNotMatch(badBand.stderr, /Traceback/);
		const badLag = run(sciPy, [audioSignal, "align", path.join(dir, "mod.wav"), "--signal", path.join(dir, "motion.csv"), "--band", "300-600", "--max-lag", "nan"]);
		assert.equal(badLag.status, 2);
		const hugeLag = run(sciPy, [audioSignal, "align", path.join(dir, "mod.wav"), "--signal", path.join(dir, "motion.csv"), "--band", "300-600", "--max-lag", "100", "--step", "0.0001"]);
		assert.equal(hugeLag.status, 2);
		assert.match(hugeLag.stderr, /lag grid too large/);
		const lkCsv = path.join(dir, "lk.csv");
		writeFileSync(lkCsv, "frame,time,point,x,y,ok\n0,0,0,1,2,1\n0,0,1,3,4,1\n");
		const lkRun = run(sciPy, [audioSignal, "align", path.join(dir, "mod.wav"), "--signal", lkCsv, "--band", "300-600"]);
		assert.notEqual(lkRun.status, 0);
		assert.match(lkRun.stderr, /point/);
		assert.doesNotMatch(lkRun.stderr, /Traceback/);
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
});

test("traj_render.py segments a synthetic track", { skip: needPlot }, () => {
	const dir = mkdtempSync(path.join(os.tmpdir(), "traj-"));
	try {
		const code = `
import numpy as np
t = np.arange(0, 2.6, 0.05)
x = np.piecewise(t, [t < 1.0, (t >= 1.0) & (t < 1.6), t >= 1.6], [lambda tt: 40 * tt, 40.0, lambda tt: 40 + 40 * (tt - 1.6)])
y = np.sin(t * 3) * 3
np.save("synth.npy", np.stack([np.arange(len(t)), t, x, y], axis=1))
`;
		const g = spawnSync(plotPy, ["-c", code], { cwd: dir, encoding: "utf8" });
		assert.equal(g.status, 0, g.stderr);
		const png = path.join(dir, "cards.png");
		const json = path.join(dir, "seg.json");
		const r = run(plotPy, [trajRender, path.join(dir, "synth.npy"), "--out", png, "--json", json]);
		assert.equal(r.status, 0, r.stderr);
		assert.match(r.stdout, /segments=2 /);
		assert.ok(existsSync(png));
		assert.equal(JSON.parse(readFileSync(json, "utf8")).length, 2);
		const rseg = run(plotPy, [trajRender, path.join(dir, "synth.npy"), "--out", path.join(dir, "cards_seg.png"), "--segments", "0-1.0,1.6-2.5"]);
		assert.equal(rseg.status, 0, rseg.stderr);
		assert.match(rseg.stdout, /segments=2 /);
		const lkCsv = path.join(dir, "lk.csv");
		writeFileSync(lkCsv, "frame,time,point,x,y,ok\n0,0,0,1,2,1\n0,0,1,3,4,1\n");
		const rlk = run(plotPy, [trajRender, lkCsv, "--out", path.join(dir, "bad.png")]);
		assert.notEqual(rlk.status, 0);
		assert.match(rlk.stderr, /point/);
		assert.doesNotMatch(rlk.stderr, /Traceback/);
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
});

test("ablate.py zeroes columns and compares hashes", { skip: needNp }, () => {
	const dir = mkdtempSync(path.join(os.tmpdir(), "ablate-"));
	try {
		const code = `import numpy as np\nnp.save("mat.npy", np.arange(12.0).reshape(3, 4))\n`;
		const g = spawnSync(npPy, ["-c", code], { cwd: dir, encoding: "utf8" });
		assert.equal(g.status, 0, g.stderr);
		const z = run(npPy, [ablate, "zero", path.join(dir, "mat.npy"), path.join(dir, "mat_zero.npy"), "--cols", "1,2"]);
		assert.equal(z.status, 0, z.stderr);
		assert.match(z.stdout, /zeroed=6 /);
		const same = run(npPy, [ablate, "compare", path.join(dir, "mat.npy"), path.join(dir, "mat.npy")]);
		assert.match(same.stdout, /identical True/);
		const diff = run(npPy, [ablate, "compare", path.join(dir, "mat.npy"), path.join(dir, "mat_zero.npy")]);
		assert.match(diff.stdout, /identical False/);
		assert.match(diff.stdout, /a_sha256=[0-9a-f]{64}/);
		const plain = path.join(dir, "mat_zero_plain");
		const zp = run(npPy, [ablate, "zero", path.join(dir, "mat.npy"), plain, "--cols", "1,2"]);
		assert.equal(zp.status, 0, zp.stderr);
		assert.ok(existsSync(plain));
		const diffp = run(npPy, [ablate, "compare", path.join(dir, "mat.npy"), plain]);
		assert.match(diffp.stdout, /identical False/);
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
});
