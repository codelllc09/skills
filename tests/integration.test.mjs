import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { root, sh, checkDeps, run, bashOk } from "./helpers.mjs";

const linux = process.platform === "linux";
const needLinux = !linux || !bashOk ? "needs linux + bash" : false;

test("L1 live: fake HOME", { skip: needLinux }, () => {
	const dir = mkdtempSync(path.join(os.tmpdir(), "iso-l1-"));
	const box = path.join(dir, "box");
	const proj = path.join(dir, "proj");
	mkdirSync(box);
	mkdirSync(proj);
	writeFileSync(path.join(box, ".iso-marker"), "");
	try {
		const env = {
			PATH: process.env.PATH,
			HOME: box,
			XDG_CONFIG_HOME: path.join(box, ".config"),
			XDG_DATA_HOME: path.join(box, ".local", "share"),
			XDG_CACHE_HOME: path.join(box, ".cache"),
			TMPDIR: proj,
		};
		const r = run("bash", ["-lc", `"${sh}" --expect L1`], { env });
		assert.equal(r.status, 0, r.stdout + r.stderr);
		assert.match(r.stdout, /RESULT=PASS tier=L1/);
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
});

test("host fails L2", { skip: needLinux }, () => {
	const r = run("bash", [sh, "--expect", "L2"]);
	assert.equal(r.status, 1, r.stdout + r.stderr);
	assert.match(r.stdout, /RESULT=FAIL tier=L2/);
});

const l2 = run("bash", [checkDeps, "--tier", "L2"]);
test("L2 live: bubblewrap", { skip: needLinux || l2.status !== 0 ? "bwrap unavailable" : false }, () => {
	const args = [
		"--die-with-parent", "--unshare-all", "--new-session",
		"--ro-bind", "/usr", "/usr", "--ro-bind", "/etc", "/etc", "--ro-bind", "/sys", "/sys", "--proc", "/proc",
		"--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
		"--dev", "/dev", "--tmpfs", "/tmp",
		"--bind", root, root, "--chdir", root, "--setenv", "HOME", "/tmp",
		"--", "/bin/bash", "-c", `"${sh}" --expect L2`,
	];
	const r = run("bwrap", args);
	assert.equal(r.status, 0, r.stdout + r.stderr);
	assert.match(r.stdout, /RESULT=PASS tier=L2/);
});

const image = process.env.ISO_TEST_IMAGE;
const l3 = run("bash", [checkDeps, "--tier", "L3"]);
const l3podman = l3.stdout.includes("ok:podman");
test("L3 live: container", { skip: needLinux || !image || !l3podman ? "set ISO_TEST_IMAGE with podman" : false }, () => {
	const args = [
		"run", "--rm", "--network=none", "--cap-drop=all",
		"--security-opt", "no-new-privileges", "--security-opt", "label=disable",
		"--pids-limit=256", "--memory=2g", "--userns=keep-id",
		"-v", `${root}:/workspace:rw`, "-w", "/workspace",
		image, "bash", "-lc", "bash /workspace/skills/isolated-test/scripts/probe.sh --expect L3",
	];
	const r = run("podman", args);
	assert.equal(r.status, 0, r.stdout + r.stderr);
	assert.match(r.stdout, /RESULT=PASS tier=L3/);
});

test("check-deps L1 is available", { skip: process.platform === "win32" ? "windows uses probe.ps1" : !bashOk ? "bash not found" : false }, () => {
	assert.equal(run("bash", [checkDeps, "--tier", "L1"]).status, 0);
});
