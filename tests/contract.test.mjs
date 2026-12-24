import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { root, sh, ps1, checkDeps, cleanup, fixture, run, bashOk, psRunner } from "./helpers.mjs";

const shCases = [
	["host.txt", "L1", 1],
	["fakehome.txt", "L1", 0],
	["host.txt", "L2", 1],
	["bwrap.txt", "L2", 0],
	["host.txt", "L3", 1],
	["container.txt", "L3", 0],
	["host.txt", "L4", 1],
	["vm.txt", "L4", 0],
];

for (const [file, tier, rc] of shCases) {
	test(`probe.sh ${file} --expect ${tier} -> rc ${rc}`, { skip: bashOk ? false : "bash not found" }, () => {
		const r = run("bash", [sh, "--from", fixture(file), "--expect", tier]);
		assert.equal(r.status, rc, `${r.stdout}\n${r.stderr}`);
		assert.match(r.stdout, new RegExp(`RESULT=(PASS|FAIL) tier=${tier}`));
	});
}

test("probe.sh emits the required keys", { skip: bashOk ? false : "bash not found" }, () => {
	const r = run("bash", [sh, "--from", fixture("bwrap.txt")]);
	assert.equal(r.status, 0, r.stderr);
	for (const key of ["platform", "env", "pid1", "home", "home_entries", "home_writable", "egress", "bwrap"]) {
		assert.match(r.stdout, new RegExp(`^${key}=`, "m"), `missing ${key}`);
	}
});

test("probe.sh rejects a bad tier", { skip: bashOk ? false : "bash not found" }, () => {
	assert.equal(run("bash", [sh, "--from", fixture("host.txt"), "--expect", "XX"]).status, 2);
});

test("probe.sh --workspace reports path presence", { skip: process.platform === "win32" ? "probe.sh rejects Windows native" : bashOk ? false : "bash not found" }, () => {
	const r = run("bash", [sh, "--workspace", root]);
	assert.equal(r.status, 0, r.stderr);
	assert.match(r.stdout, /^workspace=present$/m);
	const missing = path.join(root, "no-such-iso-workspace");
	const r2 = run("bash", [sh, "--workspace", missing]);
	assert.equal(r2.status, 0, r2.stderr);
	assert.match(r2.stdout, /^workspace=absent$/m);
});

test("probe.sh --expect L2 rejects host home leak", { skip: bashOk ? false : "bash not found" }, () => {
	const dir = mkdtempSync(path.join(os.tmpdir(), "iso-contract-"));
	try {
		const src = readFileSync(fixture("bwrap.txt"), "utf8");
		const bad = path.join(dir, "leak.txt");
		writeFileSync(bad, src.replace("home=/tmp", "home=/srv/host-home") + "host_home=/srv/host-home\n");
		const r = run("bash", [sh, "--from", bad, "--expect", "L2"]);
		assert.equal(r.status, 1, r.stdout);
		assert.match(r.stdout, /home differs from host FAIL/);
		const good = path.join(dir, "good.txt");
		writeFileSync(good, src + "host_home=/srv/host-home\n");
		assert.equal(run("bash", [sh, "--from", good, "--expect", "L2"]).status, 0);
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
});

test("probe.sh --expect L2 rejects large home and non-tmpfs root", { skip: bashOk ? false : "bash not found" }, () => {
	const dir = mkdtempSync(path.join(os.tmpdir(), "iso-contract-"));
	try {
		const src = readFileSync(fixture("bwrap.txt"), "utf8");
		const bad = path.join(dir, "bad.txt");
		writeFileSync(bad, src.replace("home_entries=0", "home_entries=9").replace("rootfs=tmpfs", "rootfs=btrfs"));
		const r = run("bash", [sh, "--from", bad, "--expect", "L2"]);
		assert.equal(r.status, 1, r.stdout);
		assert.match(r.stdout, /L2 home_entries<=5 FAIL/);
		assert.match(r.stdout, /L2 rootfs=tmpfs FAIL/);
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
});

test("probe.sh rejects a missing fixture", { skip: bashOk ? false : "bash not found" }, () => {
	assert.equal(run("bash", [sh, "--from", fixture("nope.txt"), "--expect", "L1"]).status, 2);
});

test("check-deps.sh rejects a bad tier", { skip: bashOk ? false : "bash not found" }, () => {
	assert.equal(run("bash", [checkDeps, "--tier", "L9"]).status, 2);
});

const skipCleanup = process.platform === "win32" ? "cleanup.sh rejects Windows native" : bashOk ? false : "bash not found";

test("cleanup.sh --list prints all sections", { skip: skipCleanup }, () => {
	const r = run("bash", [cleanup, "--list"]);
	assert.equal(r.status, 0, r.stderr);
	for (const section of ["dirs:", "containers:", "processes:", "snapshots:"]) {
		assert.match(r.stdout, new RegExp(`^${section}`, "m"), `missing ${section}`);
	}
});

test("cleanup.sh finds canonical/marked iso dirs and removes them with --rm", { skip: skipCleanup }, () => {
	const dir = mkdtempSync(path.join(os.tmpdir(), "iso-cleanup-"));
	const cache = path.join(dir, "cache");
	const proj = path.join(dir, "proj");
	try {
		for (const d of [path.join(cache, "iso-a"), path.join(cache, "mytemp"), path.join(cache, "iso-other"), path.join(proj, ".iso")]) {
			mkdirSync(d, { recursive: true });
			writeFileSync(path.join(d, "f.txt"), "x");
		}
		writeFileSync(path.join(cache, "iso-a", ".iso-marker"), "");
		writeFileSync(path.join(cache, "mytemp", ".iso-marker"), "");
		const env = { PATH: process.env.PATH, HOME: dir, XDG_CACHE_HOME: cache, PWD: proj, ISO_ROOT: "" };
		const r = run("bash", [cleanup, "--list"], { cwd: proj, env });
		assert.equal(r.status, 0, r.stderr);
		for (const name of ["iso-a", "mytemp", "iso-other", "\\.iso"]) {
			assert.match(r.stdout, new RegExp(name), r.stdout);
		}
		const r2 = run("bash", [cleanup, "--rm"], { cwd: proj, env });
		assert.equal(r2.status, 0, r2.stderr);
		for (const d of [path.join(cache, "iso-a"), path.join(cache, "mytemp"), path.join(proj, ".iso")]) {
			assert.equal(existsSync(d), false, `should remove ${d}`);
		}
		assert.equal(existsSync(path.join(cache, "iso-other")), true, "unmarked cache dir must not be removed");
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
});

test("cleanup.sh --rm protects protected paths, skips symlinks and finds depth-3 markers", { skip: skipCleanup }, () => {
	const dir = mkdtempSync(path.join(os.tmpdir(), "iso-cleanup-safe-"));
	const home = path.join(dir, "home");
	const cache = path.join(dir, "cache");
	const proj = path.join(dir, "proj");
	const shared = path.join(dir, "shared");
	const deep = path.join(cache, "root", "run.1");
	try {
		for (const d of [home, cache, proj, shared, deep]) mkdirSync(d, { recursive: true });
		for (const d of [home, cache, shared, deep]) writeFileSync(path.join(d, "keep.txt"), "x");
		writeFileSync(path.join(cache, ".iso-marker"), "");
		symlinkSync(shared, path.join(cache, "iso-link"));
		const base = { PATH: process.env.PATH, HOME: home, XDG_CACHE_HOME: cache, PWD: proj };
		for (const root of [home + "/", cache + "/", shared]) {
			const r = run("bash", [cleanup, "--rm"], { cwd: proj, env: { ...base, ISO_ROOT: root } });
			assert.equal(r.status, 0, r.stderr);
			assert.equal(existsSync(path.join(home, "keep.txt")), true, `home survived ISO_ROOT=${root}`);
			assert.equal(existsSync(path.join(cache, "keep.txt")), true, `cache survived ISO_ROOT=${root}`);
			assert.equal(existsSync(path.join(shared, "keep.txt")), true, `unmarked ISO_ROOT survived ${root}`);
		}
		writeFileSync(path.join(deep, ".iso-marker"), "");
		const listed = run("bash", [cleanup, "--list"], { cwd: proj, env: { ...base, ISO_ROOT: "" } });
		assert.match(listed.stdout, /root\/run\.1/, listed.stdout);
		const removed = run("bash", [cleanup, "--rm"], { cwd: proj, env: { ...base, ISO_ROOT: "" } });
		assert.equal(removed.status, 0, removed.stderr);
		assert.equal(existsSync(deep), false, "depth-3 marked run dir removed");
		assert.equal(existsSync(path.join(cache, "root")), true, "unmarked parent kept");
		assert.equal(existsSync(shared), true, "symlink target kept");
		assert.equal(existsSync(path.join(cache, "iso-link")), true, "symlink itself kept");
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
});

const psCases = [
	["windows-host.txt", "windows-host", 0],
	["windows-host.txt", "L4", 1],
	["windows-host.txt", "L1", 1],
	["windows-sandbox.txt", "windows-sandbox", 0],
	["windows-sandbox.txt", "L4", 0],
	["windows-host.txt", "L2", 1],
];

const ps = psRunner();
for (const [file, tier, rc] of psCases) {
	test(`probe.ps1 ${file} -Expect ${tier} -> rc ${rc}`, { skip: ps ? false : "PowerShell not found" }, () => {
		const r = run(ps.cmd, [...ps.prefix, "-File", ps1, "-From", fixture(file), "-Expect", tier]);
		assert.equal(r.status, rc, `${r.stdout}\n${r.stderr}`);
		assert.match(r.stdout, new RegExp(`RESULT=(PASS|FAIL) tier=${tier}`));
	});
}

test("probe.sh rejects Windows-native live probe", { skip: process.platform !== "win32" ? "windows only" : bashOk ? false : "bash not found" }, () => {
	const r = run("bash", [sh]);
	assert.equal(r.status, 2, r.stdout + r.stderr);
	assert.match(r.stderr, /probe\.ps1/);
});

test("check-deps.sh marks Windows-native tiers unsupported", { skip: process.platform !== "win32" ? "windows only" : bashOk ? false : "bash not found" }, () => {
	const r = run("bash", [checkDeps, "--tier", "L1"]);
	assert.equal(r.status, 1, r.stdout + r.stderr);
	assert.match(r.stdout, /platform=windows/);
	assert.match(r.stdout, /L1=unsupported:windows-native/);
	const r2 = run("bash", [checkDeps]);
	assert.equal(r2.status, 0, r2.stderr);
	assert.match(r2.stdout, /L1=unsupported:windows-native/);
});

test("probe.ps1 rejects a bad tier", { skip: ps ? false : "PowerShell not found" }, () => {
	assert.equal(run(ps.cmd, [...ps.prefix, "-File", ps1, "-From", fixture("windows-host.txt"), "-Expect", "XX"]).status, 2);
});

test("probe.ps1 -Workspace asserts workspace=present", { skip: ps ? false : "PowerShell not found" }, () => {
	const r = run(ps.cmd, [...ps.prefix, "-File", ps1, "-From", fixture("windows-host.txt"), "-Expect", "windows-host", "-Workspace", "C:\\work"]);
	assert.equal(r.status, 1, r.stdout + r.stderr);
	assert.match(r.stdout, /RESULT=FAIL tier=windows-host/);
	assert.match(r.stdout, /workspace=present FAIL/);
});
