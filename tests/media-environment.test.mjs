import test from "node:test";
import assert from "node:assert/strict";
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { bashOk, root, run } from "./helpers.mjs";

const py = ["python3", "python"].find(cmd => run(cmd, ["-V"]).status === 0);
const skip = !bashOk || !py || run("uv", ["--version"]).status !== 0 ? "needs Bash, Python and uv" : false;
const scripts = path.join(root, "skills", "media-analysis", "scripts");

test("media tools request only the groups used by the selected mode", { skip: !py }, () => {
	const cases = {
		"media_probe": [], "frame_sheet": [], "motion_trace": [], "listen subtitles": [], "ablate compare": [],
		"ablate zero": ["array"], "audio_signal probe": ["array"],
		"audio_signal probe --bands=300-700": ["audio"],
		"audio_signal probe --spectrogram plot.png": ["audio", "plot"],
		"audio_signal features --out data": ["audio"],
		"audio_signal align": ["audio"], "audio_signal align --out=plot.png": ["audio", "plot"],
		"review --no-audio": ["video", "plot"], "review": ["video", "plot", "audio"],
		"traj_render": ["plot"], "traj_render --audio=in.wav": ["plot", "audio"],
		"enhance": ["video"], "enhance --ocr": ["video", "ocr"],
		"track auto": ["video", "refine"], "track phase": ["video", "plot"],
		"track phase --method=auto": ["video", "plot", "phase"],
		"track phase --method skimage": ["video", "plot", "phase"],
		"listen events": ["events"], "listen speech": ["speech"],
		"cotracker_track": ["video", "plot", "cotracker"],
		"cotracker_track --help": [], "track phase -h": [],
	};
	const r = run(py, ["-BS", "-c", `
import json, run, sys
def groups(tool, *args):
    return run.needed_extras(tool, args)
print(json.dumps({s: groups(*s.split()) for s in sys.argv[1:]}))
`, ...Object.keys(cases)], { cwd: scripts });
	assert.equal(r.status, 0, r.stderr);
	assert.deepEqual(JSON.parse(r.stdout), cases);
});

test("private uv skill creates its environment only on first use and preserves it on update", { skip }, t => {
	// Match the launcher's resolved root even when Windows TEMP uses an 8.3 alias.
	const cwd = realpathSync.native(mkdtempSync(path.join(os.tmpdir(), "media env-")));
	t.after(() => rmSync(cwd, { recursive: true, force: true }));
	const src = path.join(cwd, "src");
	const dest = path.join(cwd, "installed");
	const outside = path.join(cwd, "unrelated");
	const env = { ...process.env, PI_SKILLS_PY: py, UV_OFFLINE: "1", UV_NO_PYTHON_DOWNLOADS: "1", UV_PROJECT_ENVIRONMENT: outside };
	function check(cmd, args) {
		const r = run(cmd, args, { cwd, env, timeout: 30000 });
		assert.equal(r.status, 0, r.stderr);
		return r.stdout;
	}
	mkdirSync(path.join(src, "scripts"), { recursive: true });
	mkdirSync(path.join(src, "sensevoice", ".venv"), { recursive: true });
	for (const name of ["uv.lock", "pyproject.toml"]) {
		writeFileSync(path.join(src, "sensevoice", name), "optional project");
	}
	const entry = path.join(dest, "scripts", "run.py");
	copyFileSync(path.join(scripts, "run.py"), path.join(src, "scripts", "run.py"));
	copyFileSync(path.join(scripts, "media_io.py"), path.join(src, "scripts", "media_io.py"));
	writeFileSync(path.join(src, "SKILL.md"), "fixture");
	writeFileSync(path.join(src, "pyproject.toml"), '[project]\nname="fixture"\nversion="0.1"\nrequires-python=">=3.10"\n[project.optional-dependencies]\nvideo=[]\n');
	for (const name of ["media_probe.py", "clip_view.py"]) {
		writeFileSync(path.join(src, "scripts", name), "import sys, os, json\nprint(json.dumps([sys.prefix, os.getcwd()]))\n");
	}
	check("uv", ["lock", "--project", src, "--no-cache", "--offline", "--no-python-downloads"]);
	copyFileSync(path.join(root, "install.sh"), path.join(cwd, "install.sh"));
	const install = ["install.sh", "--sync-uv-skill", src, dest];
	check("bash", install);
	assert.equal(existsSync(path.join(dest, ".venv")), false);
	assert.equal(existsSync(path.join(dest, ".cache")), false);
	assert.equal(existsSync(path.join(dest, "sensevoice")), false);
	check("bash", install);
	assert.equal(existsSync(path.join(dest, ".venv")), false);
	const probe = JSON.parse(check(py, [entry, "--offline", "media_probe"]));
	assert.equal(path.resolve(probe[1]), cwd);
	assert.equal(existsSync(path.join(dest, ".venv")), false);
	const actual = JSON.parse(check(py, [entry, "--offline", "clip_view"]));
	assert.deepEqual(actual.map(x => path.resolve(x)), [path.join(dest, ".venv"), cwd]);
	assert.match(check(py, [entry, "--offline", "setup", "video"]), /^ready=/);
	assert.equal(existsSync(path.join(src, ".venv")), false);
	if (process.platform !== "win32") {
		symlinkSync(outside, path.join(src, ".venv"));
		const bad = run(py, [path.join(src, "scripts", "run.py"), "--offline", "setup"], { cwd, env });
		assert.notEqual(bad.status, 0);
		assert.match(bad.stderr, /external virtual environment/);
	}
	const preserved = [".venv", ".models", ".cache", "sensevoice/.venv"];
	for (const dir of preserved) {
		mkdirSync(path.join(dest, dir), { recursive: true });
		writeFileSync(path.join(dest, dir, "keep"), "local");
	}
	writeFileSync(path.join(src, "SKILL.md"), "updated");
	// Even a broken launcher must not run while installing or updating files.
	writeFileSync(path.join(src, "scripts", "run.py"), "raise SystemExit(1)\n");
	check("bash", install);
	assert.equal(readFileSync(path.join(dest, "SKILL.md"), "utf8"), "updated");
	for (const dir of preserved) {
		assert.equal(readFileSync(path.join(dest, dir, "keep"), "utf8"), "local");
	}
	assert.equal(existsSync(outside), false);
});

test("install.sh syncs local uv skills from the manifest and rejects redirected writes", {
	skip: !bashOk || !py || run(py, ["-c", "import yaml"]).status !== 0 ? "needs Bash, Python and PyYAML" : false,
}, t => {
	const cwd = mkdtempSync(path.join(os.tmpdir(), "install fixture-"));
	t.after(() => rmSync(cwd, { recursive: true, force: true }));
	const src = path.join(cwd, "skills", "fixture");
	const dest = path.join(cwd, "installed", "fixture");
	const env = { ...process.env, HOME: cwd, PI_SKILLS_PY: py, npm_config_offline: "true" };
	copyFileSync(path.join(root, "install.sh"), path.join(cwd, "install.sh"));
	writeFileSync(path.join(cwd, "skills.yaml"), JSON.stringify({
		target: "installed", npx: [{ source: ".", uv_skills: ["fixture"] }],
	}));
	mkdirSync(path.join(src, "scripts"), { recursive: true });
	for (const file of ["SKILL.md", "pyproject.toml", "uv.lock", "scripts/run.py"]) {
		writeFileSync(path.join(src, file), "fixture");
	}
	const install = () => run("bash", ["install.sh"], { cwd, env, timeout: 30000 });
	const first = install();
	assert.equal(first.status, 0, first.stderr);
	assert.equal(readFileSync(path.join(dest, "scripts", "run.py"), "utf8"), "fixture");
	assert.equal(existsSync(path.join(dest, ".venv")), false);
	if (process.platform !== "win32") {
		mkdirSync(path.join(src, "references"));
		writeFileSync(path.join(src, "references", "test.md"), "test");
		symlinkSync(cwd, path.join(dest, "references"));
		writeFileSync(path.join(src, "uv.lock"), "changed");
		const bad = install();
		assert.notEqual(bad.status, 0);
		assert.match(bad.stderr, /unexpected link/);
		assert.equal(existsSync(path.join(cwd, "test.md")), false);
		assert.equal(readFileSync(path.join(dest, "uv.lock"), "utf8"), "fixture");
	}
});
