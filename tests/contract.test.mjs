import test from "node:test";
import assert from "node:assert/strict";
import { sh, ps1, checkDeps, cleanup, fixture, run, bashOk, psRunner } from "./helpers.mjs";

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

test("probe.sh rejects a missing fixture", { skip: bashOk ? false : "bash not found" }, () => {
	assert.equal(run("bash", [sh, "--from", fixture("nope.txt"), "--expect", "L1"]).status, 2);
});

test("check-deps.sh rejects a bad tier", { skip: bashOk ? false : "bash not found" }, () => {
	assert.equal(run("bash", [checkDeps, "--tier", "L9"]).status, 2);
});

test("cleanup.sh --list prints all sections", { skip: bashOk ? false : "bash not found" }, () => {
	const r = run("bash", [cleanup, "--list"]);
	assert.equal(r.status, 0, r.stderr);
	for (const section of ["dirs:", "containers:", "processes:", "snapshots:"]) {
		assert.match(r.stdout, new RegExp(`^${section}`, "m"), `missing ${section}`);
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
