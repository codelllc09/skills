import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { root, scripts, sh, ps1, checkDeps, cleanup, fixture, run, bashOk, psRunner } from "./helpers.mjs";

const linux = process.platform === "linux" && bashOk;
const shell = { skip: bashOk ? false : "bash unavailable" };
const live = { skip: linux ? false : "needs Linux + bash" };
const psCmd = psRunner()?.cmd;
const ps = psCmd && { cmd: psCmd, prefix: ["-NoProfile"] };
const power = { skip: ps ? false : "PowerShell unavailable" };
const guest = "12345678-1234-4321-9876-123456789abc";
const secret = "SYNTHETIC_ONLY_276";
const runL2 = path.join(scripts, "run-l2.sh");

function scratch(t) {
	const base = mkdtempSync(path.join(os.tmpdir(), "iso-contract-"));
	t.after(() => rmSync(base, { recursive: true, force: true }));
	return base;
}

function probe(file, ...args) {
	return run("bash", [sh, "--from", fixture(file), ...args], { timeout: 3000 });
}

for (const [file, tier, rc] of [
	["host.txt", "L1", 1], ["fakehome.txt", "L1", 0],
	["host.txt", "L2", 1], ["bwrap.txt", "L2", 0],
	["host.txt", "L3", 1], ["container.txt", "L3", 0],
	["host.txt", "L4", 1], ["vm.txt", "L4", 0],
]) {
	test("replay " + file + " as " + tier, shell, () => {
		const r = probe(file, "--expect", tier, ...(tier === "L4" ? ["--guest-id", guest] : []));
		assert.equal(r.status, rc, r.stdout + r.stderr);
		assert.match(r.stdout, /^source=replay$/m);
		assert.ok(r.stdout.includes("RESULT=" + (rc ? "FAIL" : "PASS") + " tier=" + tier));
	});
}

test("missing values, unknown tiers and missing replay files stop promptly", shell, () => {
	for (const [script, ...args] of [
		[sh, "--from"], [sh, "--workspace"], [sh, "--expect"], [sh, "--network"], [sh, "--guest-id"],
		[sh, "--from", "--expect", "L2"], [sh, "--expect", "XX"], [sh, "--from", fixture("missing.txt")],
		[checkDeps, "--tier"], [checkDeps, "--tier", "L9"], [runL2, "--ro"], [runL2, "--rw"],
	]) {
		const r = run("bash", [script, ...args], { timeout: 1800 });
		assert.equal(r.status, 2, script + " " + args + ": " + r.stderr.slice(0, 100));
	}
});

test("read-only probe never calls a public endpoint or prints ambient secrets", live, (t) => {
	const dir = scratch(t);
	const mark = path.join(dir, "called");
	for (const tool of ["curl", "podman", "virsh", "docker"]) {
		writeFileSync(path.join(dir, tool), '#!/bin/sh\ntouch "$MARK"\n', { mode: 0o755 });
	}
	const local = path.join(dir, "probe.sh");
	const source = readFileSync(sh, "utf8");
	const instrumented = source.replace(/^PATH=\/usr\/bin:\/bin$/m, 'PATH="$HOME:/usr/bin:/bin"');
	assert.notEqual(instrumented, source);
	writeFileSync(local, instrumented);
	const env = { PATH: dir + ":/usr/bin:/bin", HOME: dir, MARK: mark, PRIVATE_VALUE: secret };
	for (const [p, expected] of [[root, "present"], [mark, "absent"]]) {
		const r = run("bash", [local, "--workspace", p], { env, timeout: 3000 });
		assert.equal(r.status, 0, r.stderr);
		assert.match(r.stdout, new RegExp("^workspace=" + expected + "$", "m"));
		assert.match(r.stdout, /^egress=unknown$/m);
		assert.ok(!r.stdout.includes(secret) && !r.stdout.includes(dir));
	}
	assert.ok(!existsSync(mark));
});

test("missing, inconsistent or writable L2 evidence cannot pass", shell, (t) => {
	const tmp = scratch(t);
	const file = path.join(tmp, "bad.txt");
	const src = readFileSync(fixture("bwrap.txt"), "utf8");
	for (const [key, value] of [
		["platform", "windows"], ["env", "host"], ["home", ""], ["home_writable", "no"],
		["home_private", "no"], ["env_clean", "no"], ["workspace_identity", "different"], ["workspace", "absent"], ["workspace_ro", "no"],
		["mount_ns", "same"], ["pid_ns", "same"], ["ipc_ns", "unknown"],
		["net_ns", "same"], ["net_ns", "unknown"], ["loopback_only", "no"], ["egress", "open"],
	]) {
		const bad = src.replace(new RegExp("^" + key + "=.*$", "m"), key + "=" + value);
		assert.notEqual(bad, src, "field not covered: " + key);
		writeFileSync(file, bad);
		const r = run("bash", [sh, "--from", file, "--expect", "L2"]);
		assert.equal(r.status, 1, key + "\n" + r.stdout + r.stderr);
	}
	const home = src.match(/^home=(.+)$/m)[1];
	for (const [host, code] of [[home, 1], ["/distinct-host-home", 0]]) {
		writeFileSync(file, src.trimEnd() + "\nhost_home=" + host + "\n");
		const r = run("bash", [sh, "--from", file, "--expect", "L2"]);
		assert.equal(r.status, code, r.stdout + r.stderr);
		if (code) assert.match(r.stdout, /home differs from host FAIL/);
	}
	writeFileSync(file, src.replace("home_entries=0", "home_entries=99").replace("rootfs=tmpfs", "rootfs=overlay"));
	assert.equal(run("bash", [sh, "--from", file, "--expect", "L2"]).status, 0);
});

test("host network requires matching evidence, never an egress skip", shell, (t) => {
	const file = path.join(scratch(t), "host-net.txt");
	const src = readFileSync(fixture("bwrap.txt"), "utf8");
	writeFileSync(file, src.replace("net_ns=different", "net_ns=same")
		.replace("loopback_only=yes", "loopback_only=no").replace("egress=blocked", "egress=unknown"));
	assert.equal(run("bash", [sh, "--from", file, "--expect", "L2"]).status, 1);
	for (const args of [["--network", "host"], ["--allow-net"]]) {
		const r = run("bash", [sh, "--from", file, "--expect", "L2", ...args]);
		assert.equal(r.status, 0, r.stdout + r.stderr);
		assert.doesNotMatch(r.stdout, /egress=blocked| skip /);
		assert.equal(probe("bwrap.txt", "--expect", "L2", ...args).status, 1);
	}
});

test("nested policy must be verified separately and guest identity must match", shell, () => {
	assert.equal(probe("container.txt", "--expect", "L3", "--require-nested").status, 1);
	assert.equal(probe("vm.txt", "--expect", "L4").status, 1);
	assert.equal(probe("vm.txt", "--expect", "L4", "--guest-id", guest.replace("abc", "def")).status, 1);
	assert.equal(probe("vm.txt", "--expect", "L4", "--guest-id", guest, "--network", "isolated").status, 1);
});

test("cleanup never infers ownership from standard paths, markers or user IDs", live, (t) => {
	const dir = scratch(t);
	const cache = path.join(dir, "cache");
	const cwd = path.join(dir, "project");
	const folders = [path.join(cwd, ".iso"), path.join(cache, "iso"), path.join(cache, "pi-iso"),
		path.join(cache, "iso-task"), path.join(cache, "shared", "marked")];
	for (const d of folders) {
		mkdirSync(d, { recursive: true });
		writeFileSync(path.join(d, "delivery.png"), "keep");
		if (d.includes("task") || d.includes("marked")) writeFileSync(path.join(d, ".iso-marker"), "");
	}
	const env = { HOME: dir, PATH: "/usr/bin:/bin", XDG_CACHE_HOME: cache, ISO_ROOT: path.join(dir, "private") };
	const listed = run("bash", [cleanup, "--list"], { cwd, env });
	assert.equal(listed.status, 0, listed.stderr);
	assert.match(listed.stdout, /legacy/);
	assert.doesNotMatch(listed.stdout, /processes:|snapshots:|containers:/);
	for (const args of [["--rm"], ["--rm", "run." + "1".repeat(32)], ["--list", "--rm", "bad", "0".repeat(32)]]) {
		const r = run("bash", [cleanup, ...args], { cwd, env });
		assert.equal(r.status, 2, r.stdout + r.stderr);
	}
	for (const invalid of ["../project", folders[0], ".", ...folders.slice(1)]) {
		const r = run("bash", [cleanup, "--rm", invalid, "0".repeat(32)], { cwd, env });
		assert.equal(r.status, 2, r.stdout + r.stderr);
		assert.match(r.stderr, /matching cleanup_receipt/);
	}
	for (const d of folders) assert.ok(existsSync(path.join(d, "delivery.png")), d);
	assert.ok(!existsSync(env.ISO_ROOT), "listing must not create directories");
});

test("invalid requests never create host paths or follow links", live, (t) => {
	const dir = scratch(t);
	const cwd = path.join(dir, "project");
	const root = path.join(dir, "store");
	const victim = path.join(dir, "other");
	const link = path.join(dir, "alias");
	for (const d of [cwd, victim]) mkdirSync(d);
	symlinkSync(victim, link);
	symlinkSync(victim, path.join(cwd, ".iso"));
	const env = { HOME: dir, PATH: "/usr/bin:/bin", ISO_ROOT: root };
	for (const args of [
		["--no-probe"], ["--ro", path.join(dir, "absent")], ["--rw", cwd], ["--rw", dir],
		["--rw", path.join(dir, "missing")], ["--rw", link], ["--ro", "/run"], ["--ro", "/"],
		["--network", "bad"], ["--network", "isolated", "--share-net"], ["--inherit-proxy"],
		["--timeout", "0"], ["--network", "host", "--display", "x11"],
	]) {
		const r = run("bash", [runL2, ...args, "--", "/bin/true"], { cwd, env, timeout: 3000 });
		assert.equal(r.status, 2, args + ": " + r.stderr);
	}
	assert.ok(!existsSync(root) && !existsSync(path.join(dir, "missing")));
	const bad = { ...env, ISO_ROOT: path.join(link, "jobs") };
	assert.equal(run("bash", [runL2, "--", "/bin/true"], { cwd, env: bad }).status, 2);
	assert.ok(!existsSync(path.join(victim, "jobs")));
});

for (const [file, tier, rc] of [
	["windows-host.txt", "windows-host", 0], ["windows-host.txt", "L4", 1],
	["windows-host.txt", "L1", 1], ["windows-host.txt", "L2", 1],
	["windows-sandbox.txt", "windows-sandbox", 0], ["windows-sandbox.txt", "L4", 0],
]) {
	test("PowerShell replay " + file + " as " + tier, power, () => {
		const args = [...ps.prefix, "-File", ps1, "-From", fixture(file), "-Expect", tier];
		if (tier !== "windows-host") args.push("-GuestId", guest);
		const r = run(ps.cmd, args);
		assert.equal(r.status, rc, r.stdout + r.stderr);
		assert.match(r.stdout, /^source=replay$/m);
		assert.ok(r.stdout.includes("RESULT=" + (rc ? "FAIL" : "PASS") + " tier=" + tier));
	});
}

test("PowerShell rejects mismatched platforms, missing identity and invalid tiers", power, (t) => {
	const from = path.join(scratch(t), "wrong-platform.txt");
	writeFileSync(from, readFileSync(fixture("windows-host.txt"), "utf8").replace("platform=windows", "platform=linux"));
	const check = (...args) => run(ps.cmd, [...ps.prefix, "-File", ps1, ...args]);
	assert.equal(check("-From", from, "-Expect", "windows-host").status, 1);
	assert.equal(check("-From", fixture("windows-sandbox.txt"), "-Expect", "L4").status, 1);
	assert.equal(check("-From", fixture("windows-host.txt"), "-Expect", "XX").status, 2);
	if (process.platform !== "win32") {
		const r = check("-Expect", "windows-host");
		assert.equal(r.status, 2, r.stdout + r.stderr);
		assert.doesNotMatch(r.stdout, /RESULT=PASS/);
	}
});

test("Git Bash refuses native Windows execution", { skip: process.platform !== "win32" || !bashOk }, () => {
	assert.equal(run("bash", [sh]).status, 2);
	const r = run("bash", [checkDeps, "--tier", "L1"]);
	assert.equal(r.status, 1, r.stdout + r.stderr);
	assert.match(r.stdout, /L1=unsupported:windows-native/);
	assert.equal(run("bash", [checkDeps]).status, 0);
});

test("PowerShell recognizes a bound generic VM without emitting identifiers or paths", power, (t) => {
	const from = path.join(scratch(t), "vm.txt");
	const check = (...args) => run(ps.cmd, [...ps.prefix, "-File", ps1, "-From", from, "-Expect", "vm", ...args]);
	const saved = readFileSync(fixture("windows-sandbox.txt"), "utf8").replace("env=windows-sandbox", "env=vm");
	writeFileSync(from, saved);
	const r = check("-GuestId", guest.toUpperCase());
	assert.equal(r.status, 0, r.stdout + r.stderr);
	assert.match(r.stdout, /RESULT=PASS tier=vm/);
	assert.doesNotMatch(r.stdout, /Users|WDAG|12345678|guest_id/i);
	assert.equal(check("-GuestId", guest.slice(0, -1) + "0").status, 1);
	writeFileSync(from, saved + "\nenv=vm\n");
	assert.equal(check("-GuestId", guest).status, 2);
});

test("container private networking and nested tools need independent evidence", shell, (t) => {
	const file = path.join(scratch(t), "container.txt");
	const base = readFileSync(fixture("container.txt"), "utf8");
	const check = (...args) => run("bash", [sh, "--expect", "L3", "--from", file, ...args]);
	const privateNet = base.replace("loopback_only=yes", "loopback_only=no").replace("egress=blocked", "egress=unknown");
	writeFileSync(file, privateNet);
	assert.equal(check().status, 1);
	assert.equal(check("--network", "host").status, 1);
	assert.equal(check("--network", "private").status, 0);
	writeFileSync(file, base.replace(/^(socat|rg|bwrap)=.*/gm, "$1=present").replace(/^nested=.*/m, "") + "\nrg=present\nnested=verified\n");
	const r = check("--require-nested");
	assert.equal(r.status, 0, r.stdout + r.stderr);
});

test("dependency inventory contacts only the explicitly selected local runtime", live, (t) => {
	const dir = scratch(t);
	const mark = path.join(dir, "events");
	const env = { HOME: dir, PATH: dir + ":/usr/bin:/bin", MARK: mark, DOCKER_HOST: "tcp://invalid.invalid" };
	for (const tool of ["podman", "docker", "virsh"]) {
		writeFileSync(path.join(dir, tool), '#!/bin/sh\necho "${0##*/} $*" >> "$MARK"\nexit 1\n', { mode: 0o755 });
	}
	// Use a private copy whose trusted PATH is the fixture. Never contact real services.
	const inventory = path.join(dir, "check.sh");
	writeFileSync(inventory, readFileSync(checkDeps, "utf8").replace(/^PATH=\/usr\/bin:\/bin$/m, 'PATH="$HOME:/usr/bin:/bin"'));
	assert.match(readFileSync(inventory, "utf8"), /^PATH="\$HOME:\/usr\/bin:\/bin"$/m);
	const check = (...args) => run("/bin/bash", [inventory, ...args], { env, timeout: 8000 });
	assert.equal(check().status, 0);
	assert.match(check("--tier", "L4").stdout, /L4=ok:installed/);
	assert.equal(check("--connect").status, 2);
	assert.equal(check("--tier", "L3", "--connect").status, 2);
	assert.ok(!existsSync(mark));
	for (const backend of ["podman", "docker"]) {
		assert.equal(check("--tier", "L3", "--connect", "--backend", backend).status, 1);
	}
	assert.equal(check("--tier", "L4", "--connect").status, 1);
	assert.deepEqual(readFileSync(mark, "utf8").trim().split("\n"), [
		"podman --remote=false info", "docker --host unix:///var/run/docker.sock system info",
		"virsh --readonly -c qemu:///session list --all",
	]);
});

test("ambiguous network flags never launch or relax the requested scope", live, (t) => {
	const dir = scratch(t);
	for (const args of [["--network", "isolated", "--network", "host"], ["--network=isolated", "--network=host"]]) {
		assert.equal(run("bash", [checkDeps, "--tier", "L2", ...args], { cwd: dir }).status, 2);
		assert.equal(run("bash", [runL2, ...args, "--", "true"], {
			cwd: dir, env: { HOME: dir, PATH: "/usr/bin:/bin", ISO_ROOT: path.join(dir, "runs") },
		}).status, 2);
	}
});

test("L3 cannot pass with host IPC, PID or mount namespaces", shell, (t) => {
	const file = path.join(scratch(t), "shared.txt");
	const base = readFileSync(fixture("container.txt"), "utf8");
	for (const key of ["mount_ns", "pid_ns", "ipc_ns"]) {
		writeFileSync(file, base.replace(key + "=different", key + "=same"));
		const r = run("bash", [sh, "--from", file, "--expect", "L3"]);
		assert.equal(r.status, 1, r.stdout + r.stderr);
	}
});

test("PowerShell retains the original workspace diagnostic for callers", power, () => {
	const r = run(ps.cmd, [...ps.prefix, "-File", ps1, "-From", fixture("windows-host.txt"),
		"-Expect", "windows-host", "-Workspace", "C:\\work"]);
	assert.equal(r.status, 1);
	assert.match(r.stdout, /workspace=present FAIL/);
});

test("PowerShell replay accepts only local filesystem inputs", power, (t) => {
	const read = file => run(ps.cmd, [...ps.prefix, "-File", ps1, "-From", file], {
		env: { ...process.env, ISO_LOCAL_FIXTURE: "platform=windows" }, timeout: 5000,
	});
	assert.equal(read("Env:ISO_LOCAL_FIXTURE").status, 2);
	if (process.platform === "linux") {
		const name = path.join(scratch(t), "alias");
		symlinkSync(path.dirname(fixture("windows-host.txt")), name);
		assert.equal(read(path.join(name, "windows-host.txt")).status, 2);
	}
});

test("L3 replay rejects an unbound or mismatched workspace", shell, (t) => {
	const file = path.join(scratch(t), "workspace.txt");
	const src = readFileSync(fixture("container.txt"), "utf8").replace(/^workspace_identity=.*$/m, "");
	for (const id of ["", "workspace_identity=different"]) {
		writeFileSync(file, src.trimEnd() + "\n" + id + "\n");
		const r = run("bash", [sh, "--from", file, "--expect", "L3"]);
		assert.equal(r.status, 1, r.stdout);
		assert.match(r.stdout, /workspace_identity=same FAIL/);
	}
});

test("failed home evidence cannot turn into PASS after path redaction", shell, (t) => {
	const file = path.join(scratch(t), "redacted.txt");
	const input = readFileSync(fixture("bwrap.txt"), "utf8");
	const check = () => run("bash", [sh, "--from", file, "--expect", "L2"]);
	writeFileSync(file, input.trimEnd() + "\nhost_home=" + input.match(/^home=(.+)$/m)[1] + "\n");
	const bad = check();
	assert.equal(bad.status, 1);
	writeFileSync(file, bad.stdout);
	assert.equal(check().status, 1);
});

test("probe rejects repeated identity and evidence selectors", shell, () => {
	for (const extra of [
		["--guest-id", guest.replace("abc", "def"), "--guest-id", guest],
		["--workspace", "/first", "--workspace", "/second"],
		["--from", fixture("host.txt")],
	]) {
		assert.equal(probe("vm.txt", "--expect", "L4", ...extra).status, 2, String(extra));
	}
});
