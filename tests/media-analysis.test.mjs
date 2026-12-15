import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, rmSync, statSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const scripts = path.join(root, "skills", "media-analysis", "scripts");
const probe = path.join(scripts, "media_probe.py");
const sheet = path.join(scripts, "frame_sheet.py");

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

const py = pickPython();
const ffmpegOk = run("ffmpeg", ["-version"]).status === 0;
const needFfmpeg = py ? (ffmpegOk ? false : "ffmpeg not found") : "python not found";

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

test("media_probe.py --help", { skip: py ? false : "python not found" }, () => {
	assert.equal(run(py, [probe, "--help"]).status, 0);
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
		const past = path.join(dir, "past.png");
		const r3 = run(py, [sheet, mp4, "--times", "0,5", "--out", past]);
		assert.notEqual(r3.status, 0);
		assert.match(r3.stderr, /no frame at 5s/);
		assert.ok(!existsSync(past));
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
});
