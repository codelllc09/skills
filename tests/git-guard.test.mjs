import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { chmodSync, copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, statSync, symlinkSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const scripts = path.join(root, "skills", "git-guard", "scripts");
const scanner = path.join(scripts, "scan_history.py");

function run(cmd, args, opts = {}) {
	const r = spawnSync(cmd, args, { encoding: "utf8", ...opts });
	return { status: r.status, stdout: r.stdout || "", stderr: r.stderr || "" };
}

function pickPython() {
	for (const c of ["python3", "python"]) {
		if (run(c, ["-c", "import sys"]).status === 0) return c;
	}
	return null;
}

const py = pickPython();
const skip = !py ? "python not found" : run("git", ["--version"]).status === 0 ? false : "git not found";
function findGitBash() {
	if (process.platform !== "win32") return "bash";
	const execPath = run("git", ["--exec-path"]).stdout.trim();
	if (!execPath) return null;
	const gitRoot = path.resolve(execPath, "..", "..", "..");
	for (const rel of ["bin/bash.exe", "usr/bin/bash.exe"]) {
		const candidate = path.join(gitRoot, rel);
		if (existsSync(candidate)) return candidate;
	}
	return null;
}
const bashCmd = findGitBash();
const bashOk = !!bashCmd && run(bashCmd, ["-c", "exit 0"]).status === 0;
const bashSkip = skip || (bashOk ? false : "bash not available on this host");
const timeoutOk = bashOk && run(bashCmd, ["-c", "command -v timeout >/dev/null 2>&1"]).status === 0;
const gateSkip = bashSkip || (timeoutOk ? false : "timeout command not found");

const addr = (local, domain) => `${local}@${domain}`;
// 分片拼接，避免把 macOS 家目录字面量写进仓库自身（会被隐私门禁拦下）
const macUsers = "/Us" + "ers";
const macHome = (user) => `${macUsers}/${user}/work`;

function initRepo(files, authorEmail) {
	const dir = mkdtempSync(path.join(os.tmpdir(), "git-guard-scan-"));
	assert.equal(run("git", ["init", "-q", dir]).status, 0);
	for (const [name, content] of Object.entries(files)) {
		writeFileSync(path.join(dir, name), content);
	}
	assert.equal(run("git", ["-C", dir, "add", "-A"]).status, 0);
	const emptyHooks = path.join(dir, ".empty-hooks");
	mkdirSync(emptyHooks);
	const commit = run("git", [
		"-C", dir,
		"-c", "user.name=Test",
		"-c", `user.email=${authorEmail}`,
		"-c", "commit.gpgsign=false",
		"-c", `core.hooksPath=${emptyHooks}`,
		"commit", "-q", "-m", "test: fixture",
	]);
	assert.equal(commit.status, 0, commit.stdout + commit.stderr);
	return dir;
}

function scanRepo(files, authorEmail) {
	const dir = initRepo(files, authorEmail);
	try {
		return run(py, [scanner, dir, "--config", path.join(dir, "missing-config.json")]);
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
}

test("scan_history ignores RFC 2606/6761 placeholder emails", { skip }, () => {
	const content = [
		addr("private", "example.invalid"),
		`https://${addr("private", "example.invalid")}/video`,
		addr("user", "example.com"),
		addr("user", "mail.example.org"),
		addr("user", "sub.example.net"),
		addr("user", "demo.example"),
		addr("user", "demo.test"),
		addr("user", "host.localhost"),
	].join("\n") + "\n";
	const r = scanRepo({ "README.md": content }, addr("test", "example.com"));
	assert.equal(r.status, 0, r.stdout + r.stderr);
});

test("scan_history still flags lookalike non-reserved email domains", { skip }, () => {
	const content = [
		addr("user", "myexample.com"),
		addr("user", "example.com.evil.net"),
	].join("\n") + "\n";
	const r = scanRepo({ "README.md": content }, addr("test", "example.com"));
	assert.equal(r.status, 1, r.stdout + r.stderr);
	assert.match(r.stdout, /myexample\.com/);
	assert.match(r.stdout, /example\.com\.evil\.net/);
});

test("scan_history flags macOS home paths", { skip }, () => {
	const r = scanRepo({ "notes.md": `path is ${macHome("private")}\n` }, addr("test", "example.com"));
	assert.equal(r.status, 1, r.stdout + r.stderr);
	assert.match(r.stdout, /mac_home_path/);
	assert.ok(r.stdout.includes(`${macUsers}/private`), r.stdout);
});

test("scan_history fails closed on unknown --since revision", { skip }, () => {
	const dir = initRepo({ "README.md": "hello\n" }, addr("test", "example.com"));
	try {
		const bogus = "1".repeat(40);
		const r = run(py, [scanner, dir, "--config", path.join(dir, "missing-config.json"), "--since", bogus]);
		assert.equal(r.status, 2, r.stdout + r.stderr);
		assert.match(r.stderr, /invalid --since/);
		const head = run("git", ["-C", dir, "rev-parse", "HEAD"]).stdout.trim();
		const r2 = run(py, [scanner, dir, "--config", path.join(dir, "missing-config.json"), "--since", head, "--to", bogus]);
		assert.equal(r2.status, 2, r2.stdout + r2.stderr);
		assert.match(r2.stderr, /invalid --to/);
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
});

test("safe-rewrite validates replace/mailmap inputs", { skip: bashSkip }, () => {
	const dir = initRepo({ "README.md": "hello\n" }, addr("test", "example.com"));
	const home = mkdtempSync(path.join(os.tmpdir(), "git-guard-home-"));
	try {
		const env = { ...process.env, HOME: home };
		const safe = path.join(scripts, "safe-rewrite.sh");
		const runSw = (args) => run(bashCmd, [safe, "--note", "test", "--", "true", ...args], { cwd: dir, env });
		const file = (name, content) => {
			const p = path.join(home, name);
			writeFileSync(p, content);
			return p;
		};

		const empty = file("empty.txt", "\n");
		const rEmpty = runSw(["--replace-text", empty]);
		assert.equal(rEmpty.status, 1, rEmpty.stdout + rEmpty.stderr);

		const bad = file("bad.txt", "no separator\n");
		const rBad = runSw(["--replace-text", bad]);
		assert.equal(rBad.status, 1, rBad.stdout + rBad.stderr);
		assert.match(rBad.stdout + rBad.stderr, /==>/);

		const whitespace = file("ws.txt", "   \n");
		const rWs = runSw(["--replace-text", whitespace]);
		assert.equal(rWs.status, 1, rWs.stdout + rWs.stderr);

		const emptyOld = file("empty-old.txt", "==>new\n");
		const rEmptyOld = runSw(["--replace-text", emptyOld]);
		assert.equal(rEmptyOld.status, 1, rEmptyOld.stdout + rEmptyOld.stderr);

		const badMsg = file("bad-msg.txt", "no separator\n");
		const rMsg = runSw(["--replace-message", badMsg]);
		assert.equal(rMsg.status, 1, rMsg.stdout + rMsg.stderr);

		const emptyMm = file("empty-mailmap.txt", "# only comment\n");
		const rEmptyMm = runSw(["--mailmap", emptyMm]);
		assert.equal(rEmptyMm.status, 1, rEmptyMm.stdout + rEmptyMm.stderr);

		const badMm = file("bad-mailmap.txt", "no email\n");
		const rBadMm = runSw(["--mailmap", badMm]);
		assert.equal(rBadMm.status, 1, rBadMm.stdout + rBadMm.stderr);

		const good = file("good.txt", "hello==>hi\n");
		const rGood = runSw(["--replace-text", good]);
		assert.equal(rGood.status, 0, rGood.stdout + rGood.stderr);

		const goodMm = file("good-mailmap.txt", "New Name <new@example.com> <old@example.com>\n");
		const rGoodMm = runSw(["--mailmap", goodMm]);
		assert.equal(rGoodMm.status, 0, rGoodMm.stdout + rGoodMm.stderr);
	} finally {
		rmSync(dir, { recursive: true, force: true });
		rmSync(home, { recursive: true, force: true });
	}
});

test("safe-rewrite aborts when the mirror cannot be brought up to HEAD", { skip: bashSkip }, () => {
	const dir = initRepo({ "README.md": "hello\n" }, addr("test", "example.com"));
	const home = mkdtempSync(path.join(os.tmpdir(), "git-guard-home-"));
	try {
		const tools = path.join(dir, "tools");
		mkdirSync(tools);
		copyFileSync(path.join(scripts, "mirror.sh"), path.join(tools, "mirror.sh"));
		chmodSync(path.join(tools, "mirror.sh"), 0o755);
		const broken = path.join(home, "broken-mirror.git");
		mkdirSync(broken);
		const env = { ...process.env, HOME: home, HARDEN_MIRROR: broken };
		const r = run(bashCmd, [path.join(scripts, "safe-rewrite.sh"), "--allow-dirty", "--note", "test", "--", "true"], { cwd: dir, env });
		assert.equal(r.status, 1, r.stdout + r.stderr);
		assert.match(r.stdout + r.stderr, /镜像/);
	} finally {
		rmSync(dir, { recursive: true, force: true });
		rmSync(home, { recursive: true, force: true });
	}
});

test("mirror.sh sync reports failure when mirror is missing", { skip: bashSkip }, () => {
	const dir = initRepo({ "README.md": "hello\n" }, addr("test", "example.com"));
	const home = mkdtempSync(path.join(os.tmpdir(), "git-guard-home-"));
	try {
		const tools = path.join(dir, "tools");
		mkdirSync(tools);
		const mirror = path.join(tools, "mirror.sh");
		copyFileSync(path.join(scripts, "mirror.sh"), mirror);
		chmodSync(mirror, 0o755);
		const env = { ...process.env, HOME: home };
		const r = run(bashCmd, [mirror, "sync"], { cwd: dir, env });
		assert.equal(r.status, 1, r.stdout + r.stderr);

		const r2 = run(bashCmd, [mirror, "init"], { cwd: dir, env });
		assert.equal(r2.status, 0, r2.stdout + r2.stderr);
		const r3 = run(bashCmd, [mirror, "sync"], { cwd: dir, env });
		assert.equal(r3.status, 0, r3.stdout + r3.stderr);
	} finally {
		rmSync(dir, { recursive: true, force: true });
		rmSync(home, { recursive: true, force: true });
	}
});

test("ensure repairs only private standard hooks and leaves a healthy installation untouched", { skip: gateSkip }, t => {
	const home = mkdtempSync(path.join(os.tmpdir(), "guard-ensure-"));
	t.after(() => rmSync(home, { recursive: true, force: true }));
	const repo = path.join(home, "fixture");
	const hooks = path.join(repo, ".git", "hooks");
	const push = path.join(hooks, "pre-push");
	const staged = path.join(hooks, "pre-commit");
	const cfg = path.join(home, "ledger.json");
	const env = { ...process.env, HOME: home, GIT_CONFIG_NOSYSTEM: "1", GIT_CONFIG_GLOBAL: path.join(home, "empty"),
		GIT_GUARD_HOME: path.dirname(scripts), PRIVACY_CFG: cfg };
	writeFileSync(cfg, '{"repos":{}}');
	assert.equal(run("git", ["init", "-q", repo], { env }).status, 0);
	const check = (...flags) => {
		const r = run(bashCmd, [path.join(scripts, "install-hook.sh"), "--ensure", ...flags, repo], { env });
		const result = JSON.parse(r.stdout);
		assert.equal(r.status, result.ok ? 0 : 1, r.stderr);
		return result;
	};
	assert.equal(check().reason, "repaired");
	assert.equal(existsSync(staged), false);
	const original = readFileSync(push, "utf8");
	const stat = statSync(push);
	assert.deepEqual(check(), { index: 0, ok: true, reason: "" });
	assert.equal(statSync(push).ino, stat.ino);
	assert.equal(statSync(push).mtimeMs, stat.mtimeMs);
	assert.equal(check("--staged").reason, "repaired");
	const stagedOriginal = readFileSync(staged, "utf8");
	writeFileSync(staged, stagedOriginal.replace("|| exit 1", "|| exit 2"));
	assert.equal(check().reason, "repaired");
	assert.equal(readFileSync(staged, "utf8"), stagedOriginal);
	if (process.platform !== "win32") {
		chmodSync(push, 0o600);
		assert.equal(check().reason, "repaired");
		assert.equal(readFileSync(push, "utf8"), original);
	}
	for (const custom of ["#!/bin/sh\nexit 0\n", original.replace("|| exit 1", "|| exit 2") + "echo custom\n"]) {
		writeFileSync(push, custom);
		assert.equal(check().ok, false);
		assert.equal(readFileSync(push, "utf8"), custom);
	}
	rmSync(push);
	writeFileSync(cfg, "{");
	assert.equal(check().reason, "selftest_failed");
	assert.equal(existsSync(push), false);
	writeFileSync(cfg, '{"repos":{}}');
	assert.equal(run("git", ["-C", repo, "config", "core.hooksPath", "custom"], { env }).status, 0);
	assert.equal(check().reason, "missing");
	assert.equal(existsSync(path.join(repo, "custom")), false);
	assert.equal(existsSync(push), false);
});

test("install.sh checks registered repositories only on a changed Git Guard upgrade", {
	skip: gateSkip || process.platform === "win32" || run(py, ["-c", "import yaml"]).status !== 0,
}, t => {
	const home = mkdtempSync(path.join(os.tmpdir(), "guard-upgrade-"));
	t.after(() => rmSync(home, { recursive: true, force: true }));
	const repo = path.join(home, "private fixture");
	const hook = path.join(repo, ".git", "hooks", "pre-push");
	const cfg = path.join(home, "ledger.json");
	const bin = path.join(home, "bin");
	const installed = path.join(home, ".agents", "skills", "git-guard");
	const env = { ...process.env, HOME: home, GIT_CONFIG_NOSYSTEM: "1", GIT_CONFIG_GLOBAL: path.join(home, "empty"),
		GIT_GUARD_HOME: installed, PRIVACY_CFG: cfg, PI_SKILLS_PY: py, PATH: bin + path.delimiter + process.env.PATH };
	mkdirSync(bin);
	const git = (...args) => assert.equal(run("git", args, { env, cwd: home }).status, 0);
	git("init", "-q", ".");
	git("init", "-q", repo);
	const ledger = JSON.stringify({ repos: { a: { path: repo }, duplicate: { path: repo }, offline: { path: path.join(home, "absent") } } });
	writeFileSync(cfg, ledger);
	copyFileSync(path.join(root, "install.sh"), path.join(home, "install.sh"));
	mkdirSync(path.join(home, "skills"));
	symlinkSync(path.dirname(scripts), path.join(home, "skills", "git-guard"));
	writeFileSync(path.join(home, "skills.yaml"), JSON.stringify({ npx: [{ source: ".", skills: ["git-guard"] }] }));
	writeFileSync(path.join(bin, "npx"), '#!/bin/bash\nset -e\nmkdir -p "$GIT_GUARD_HOME"\ncp -R skills/git-guard/. "$GIT_GUARD_HOME/"\n', { mode: 0o755 });
	const install = () => {
		const r = run("bash", ["install.sh"], { env, cwd: home, timeout: 12000 });
		assert.equal(r.status, 0, r.stdout + r.stderr);
		assert.ok(!r.stdout.includes(repo));
		return r.stdout;
	};
	assert.doesNotMatch(install(), /checked=/);
	assert.doesNotMatch(install(), /checked=/);
	assert.ok(!existsSync(hook));
	writeFileSync(path.join(installed, "SKILL.md"), "old release");
	const upgraded = install();
	assert.match(upgraded, /checked=2/);
	assert.match(upgraded, /repaired/);
	assert.match(upgraded, /invalid_repo/);
	assert.ok(existsSync(hook));
	assert.equal(readFileSync(cfg, "utf8"), ledger);
	assert.doesNotMatch(install(), /checked=/);
});

test("install-hook verifies fresh and existing hooks without executing repository code", { skip: gateSkip }, t => {
	const home = mkdtempSync(path.join(os.tmpdir(), "git-guard-verify-"));
	t.after(() => rmSync(home, { recursive: true, force: true }));
	const repo = path.join(home, "target repo");
	const installer = path.join(scripts, "install-hook.sh");
	const cfg = path.join(home, "ledger.json");
	const env = { ...process.env, HOME: home, GIT_CONFIG_NOSYSTEM: "1", GIT_CONFIG_GLOBAL: path.join(home, "empty"),
		GIT_GUARD_HOME: path.dirname(scripts), PRIVACY_CFG: cfg };
	const git = (...args) => assert.equal(run("git", args, { cwd: home, env }).status, 0);
	git("init", "-q", repo);
	git("-C", repo, "config", "core.hooksPath", "custom hooks");
	const hooks = path.join(repo, "custom hooks");
	const hook = path.join(hooks, "pre-push");
	const call = (...args) => run(bashCmd, [installer, ...args], { cwd: home, env });
	function verify(reason, ...args) {
		const r = call("--verify", repo, ...args);
		assert.equal(r.status, reason ? 1 : 0, r.stdout + r.stderr);
		assert.deepEqual(JSON.parse(r.stdout), { index: 0, ok: !reason, reason });
		assert.equal(r.stderr, "");
	}
	verify("missing");
	assert.ok(!existsSync(hooks));
	env.OLDPWD = home;
	const dash = call("--verify", "-");
	assert.equal(dash.status, 1);
	assert.deepEqual(JSON.parse(dash.stdout), { index: 0, ok: false, reason: "invalid_repo" });
	for (let i = 0; i < 2; i++) {
		const r = call(repo);
		assert.equal(r.status, 1, r.stdout + r.stderr);
		assert.match(r.stderr, /selftest_failed/);
	}
	verify("selftest_failed");
	for (const bad of ["{", "[]", '{"repos":[]}', '{"identityRegex":["("]}']) {
		writeFileSync(cfg, bad);
		verify("selftest_failed");
	}
	writeFileSync(cfg, '{"repos":{}}');
	verify("");
	assert.equal(call(repo).status, 0);
	verify("pre-commit:missing", "--staged");
	assert.equal(call("--staged", repo).status, 0);
	verify("", "--staged");
	assert.equal(call("--verify", "--remove", repo).status, 2);
	const original = readFileSync(hook, "utf8");
	const other = path.join(home, "other");
	git("init", "-q", other);
	git("-C", repo, "config", "core.hooksPath", hooks);
	env.GIT_DIR = path.join(repo, ".git");
	assert.equal(JSON.parse(call("--verify", other).stdout).reason, "missing");
	assert.equal(call(other).status, 0);
	assert.ok(existsSync(path.join(other, ".git", "hooks", "pre-push")));
	delete env.GIT_DIR;
	git("-C", repo, "config", "core.hooksPath", "custom hooks");
	const delegate = path.join(repo, "tools", "privacy-gate.sh");
	mkdirSync(path.dirname(delegate));
	writeFileSync(delegate, "#!/bin/sh\ntouch executed\nexit 0\n", { mode: 0o755 });
	verify("delegate_unverified");
	assert.ok(!existsSync(path.join(repo, "executed")));
	copyFileSync(path.join(scripts, "privacy-gate.sh"), delegate);
	verify("");
	const localScan = path.join(repo, "tools", "scan_history.py");
	writeFileSync(localScan, "");
	verify("scanner_mismatch");
	rmSync(localScan);
	rmSync(delegate);
	const extra = original + "touch executed\n";
	writeFileSync(hook, extra);
	verify("");
	assert.ok(!existsSync(path.join(repo, "executed")));
	assert.equal(readFileSync(hook, "utf8"), extra);
	writeFileSync(hook, original.replace("\n", "\nexit 0\n"));
	verify("invalid_block");
	writeFileSync(hook, original.replace('|| exit 1', '|| exit 0'));
	verify("invalid_block");
	assert.equal(call(repo).status, 1);
	assert.equal(call("--refresh", repo).status, 0);
	assert.equal(readFileSync(hook, "utf8"), original);
	verify("");
	writeFileSync(hook, original + "if\n");
	verify("invalid_syntax");
	writeFileSync(hook, original);
	if (process.platform !== "win32") {
		chmodSync(hook, 0o644);
		verify("not_executable");
		chmodSync(hook, 0o755);
	}
	const batch = call("--verify", home, repo);
	assert.equal(batch.status, 1);
	assert.deepEqual(batch.stdout.trim().split(/\r?\n/).map(line => JSON.parse(line)), [
		{ index: 0, ok: false, reason: "invalid_repo" }, { index: 1, ok: true, reason: "" },
	]);
	env.GIT_GUARD_HOME = path.join(home, "absent");
	verify("runtime_missing");
	delete env.GIT_GUARD_HOME;
	const installed = path.join(home, ".agents", "skills", "git-guard", "scripts");
	mkdirSync(installed, { recursive: true });
	const gate = path.join(installed, "pre-push-privacy");
	copyFileSync(path.join(scripts, "pre-push-privacy"), gate);
	chmodSync(gate, 0o755);
	verify("selftest_failed");
	const installedScan = path.join(installed, "scan_history.py");
	for (const text of ["", "pass\n"]) {
		writeFileSync(installedScan, text);
		verify("scanner_mismatch");
		assert.equal(run(bashCmd, [gate, "--selftest"], { cwd: repo, env }).status, 1);
	}
	copyFileSync(scanner, installedScan);
	verify("");
	writeFileSync(gate, "#!/bin/sh\nexit 0\n");
	verify("runtime_mismatch");
});

test("install-hook preserves unsupported scripts and refuses ambiguous marker boundaries", { skip: gateSkip }, t => {
	const home = mkdtempSync(path.join(os.tmpdir(), "git-guard-preserve-"));
	t.after(() => rmSync(home, { recursive: true, force: true }));
	const repo = path.join(home, "repo");
	const cfg = path.join(home, "config.json");
	const env = { ...process.env, HOME: home, GIT_CONFIG_NOSYSTEM: "1", GIT_CONFIG_GLOBAL: path.join(home, "empty"),
		GIT_GUARD_HOME: path.dirname(scripts), PRIVACY_CFG: cfg };
	writeFileSync(cfg, '{"repos":{}}');
	assert.equal(run("git", ["init", "-q", repo], { env }).status, 0);
	assert.equal(run("git", ["-C", repo, "config", "core.hooksPath", "~/custom"], { env }).status, 0);
	const hooks = path.join(home, "custom");
	mkdirSync(hooks);
	const hook = path.join(hooks, "pre-push");
	const msg = path.join(hooks, "commit-msg");
	const call = (...args) => run(bashCmd, [path.join(scripts, "install-hook.sh"), ...args, repo], { cwd: home, env });
	const python = "#!/usr/bin/env python3\npass\n";
	writeFileSync(msg, python, { mode: 0o755 });
	assert.equal(call("--staged").status, 1);
	assert.equal(readFileSync(msg, "utf8"), python);
	assert.ok(!existsSync(hook));
	assert.ok(!existsSync(path.join(repo, "~")));
	writeFileSync(hook, "#!/bin/sh -e\necho original-code\n", { mode: 0o755 });
	assert.equal(call().status, 0);
	const valid = readFileSync(hook, "utf8");
	const end = valid.split("\n").find(line => line.startsWith("# <<<"));
	assert.ok(end);
	for (const bad of [valid.replace(end, ""), valid + end + "\n", valid.replace(end, "").replace("\n", "\n" + end + "\n")]) {
		writeFileSync(hook, bad);
		for (const flag of ["--verify", "--refresh", "--remove"]) {
			assert.equal(call(flag).status, 1, flag);
			assert.equal(readFileSync(hook, "utf8"), bad);
		}
	}
	writeFileSync(hook, valid);
	assert.equal(call("--remove").status, 0);
	assert.match(readFileSync(hook, "utf8"), /echo original-code/);
});

test("install-hook rejects non-root/bare/submodule paths and resolves a linked worktree to the main repo", { skip: gateSkip }, () => {
	const dir = initRepo({ "README.md": "hello\n" }, addr("test", "example.com"));
	const home = mkdtempSync(path.join(os.tmpdir(), "git-guard-home-"));
	try {
		const cfgDir = path.join(home, ".pi", "agent");
		mkdirSync(cfgDir, { recursive: true });
		writeFileSync(path.join(cfgDir, "privacy-scan.json"), JSON.stringify({ repos: {}, identityRegex: [], allowRegex: [] }));
		const env = { ...process.env, HOME: home, GIT_GUARD_HOME: path.dirname(scripts) };
		const installer = path.join(scripts, "install-hook.sh");
		rmSync(path.join(dir, ".git", "hooks", "pre-push"), { force: true });

		const ok = run(bashCmd, [installer, dir], { cwd: home, env });
		assert.equal(ok.status, 0, ok.stdout + ok.stderr);
		const hook = path.join(dir, ".git", "hooks", "pre-push");
		assert.equal(existsSync(hook), true);
		assert.ok(readFileSync(hook, "utf8").includes("privacy-gate"));
		if (process.platform !== "win32") assert.notEqual(statSync(hook).mode & 0o111, 0);

		const sub = path.join(dir, "sub");
		mkdirSync(sub);
		const rSub = run(bashCmd, [installer, sub], { cwd: home, env });
		assert.equal(rSub.status, 1, rSub.stdout + rSub.stderr);
		assert.match(rSub.stdout + rSub.stderr, /不是 git 仓库根目录/);
		assert.equal(existsSync(path.join(sub, ".git")), false);

		const bare = path.join(home, "bare.git");
		assert.equal(run("git", ["init", "-q", "--bare", bare]).status, 0);
		const rBare = run(bashCmd, [installer, bare], { cwd: home, env });
		assert.equal(rBare.status, 1, rBare.stdout + rBare.stderr);
		assert.match(rBare.stdout + rBare.stderr, /bare 仓/);

		const wt = path.join(home, "wt");
		const add = run("git", ["-C", dir, "worktree", "add", "-q", wt, "-b", "wtbranch"]);
		assert.equal(add.status, 0, add.stdout + add.stderr);
		rmSync(hook, { force: true });
		const rWt = run(bashCmd, [installer, wt], { cwd: home, env });
		assert.equal(rWt.status, 0, rWt.stdout + rWt.stderr);
		assert.match(rWt.stdout + rWt.stderr, /linked worktree/);
		assert.match(rWt.stdout + rWt.stderr, new RegExp(path.basename(dir)));
		assert.equal(run(bashCmd, [installer, "--verify", wt], { cwd: home, env }).status, 0);
		assert.equal(existsSync(hook), true);
		assert.ok(readFileSync(hook, "utf8").includes("privacy-gate"));

		const absHooks = path.join(dir, "tools", "hooks");
		mkdirSync(absHooks, { recursive: true });
		assert.equal(run("git", ["-C", dir, "config", "core.hooksPath", "tools/hooks"]).status, 0);
		const rRel = run(bashCmd, [installer, wt], { cwd: home, env });
		assert.equal(rRel.status, 1, rRel.stdout + rRel.stderr);
		assert.match(rRel.stdout + rRel.stderr, /相对 core\.hooksPath/);

		const rRef = run(bashCmd, [installer, "--refresh", wt], { cwd: home, env });
		assert.equal(rRef.status, 1, rRef.stdout + rRef.stderr);
		assert.match(rRef.stdout + rRef.stderr, /相对 core\.hooksPath/);

		const rRem = run(bashCmd, [installer, "--remove", wt], { cwd: home, env });
		assert.equal(rRem.status, 0, rRem.stdout + rRem.stderr);
		assert.doesNotMatch(rRem.stdout + rRem.stderr, /相对 core\.hooksPath/);

		assert.equal(run("git", ["-C", dir, "config", "core.hooksPath", absHooks]).status, 0);
		const rAbs = run(bashCmd, [installer, wt], { cwd: home, env });
		assert.equal(rAbs.status, 0, rAbs.stdout + rAbs.stderr);
		const absHook = path.join(absHooks, "pre-push");
		assert.equal(existsSync(absHook), true);
		assert.ok(readFileSync(absHook, "utf8").includes("privacy-gate"));
		const privateHooks = path.join(home, "wt-hooks");
		assert.equal(run("git", ["-C", dir, "config", "extensions.worktreeConfig", "true"]).status, 0);
		assert.equal(run("git", ["-C", wt, "config", "--worktree", "core.hooksPath", privateHooks]).status, 0);
		rmSync(absHook);
		const privateInstall = run(bashCmd, [installer, wt], { cwd: home, env });
		assert.equal(privateInstall.status, 0, privateInstall.stderr);
		assert.ok(existsSync(path.join(privateHooks, "pre-push")));
		assert.ok(!existsSync(absHook));

		const sep = path.join(home, "sep-repo");
		const sepInit = run("git", ["init", "-q", `--separate-git-dir=${path.join(home, "sep.git")}`, sep]);
		assert.equal(sepInit.status, 0, sepInit.stdout + sepInit.stderr);
		const rSep = run(bashCmd, [installer, sep], { cwd: home, env });
		assert.equal(rSep.status, 1, rSep.stdout + rSep.stderr);
		assert.match(rSep.stdout + rSep.stderr, /hooks/);
	} finally {
		rmSync(dir, { recursive: true, force: true });
		rmSync(home, { recursive: true, force: true });
	}
});

test("pre-push gate scans only new commits when the remote sha is known", { skip: gateSkip }, () => {
	const dir = initRepo({ "README.md": "hello\n" }, addr("test", "example.com"));
	const home = mkdtempSync(path.join(os.tmpdir(), "git-guard-home-"));
	try {
		writeFileSync(path.join(dir, "second.txt"), "world\n");
		assert.equal(run("git", ["-C", dir, "add", "-A"]).status, 0);
		const commit = run("git", [
			"-C", dir,
			"-c", "user.name=Test",
			"-c", `user.email=${addr("test", "example.com")}`,
			"-c", "commit.gpgsign=false",
			"-c", `core.hooksPath=${path.join(dir, ".empty-hooks")}`,
			"commit", "-q", "-m", "test: second",
		]);
		assert.equal(commit.status, 0, commit.stdout + commit.stderr);
		const cfg = path.join(home, "privacy-scan.json");
		writeFileSync(cfg, JSON.stringify({
			repos: { fixture: { path: realpathSync(dir), remotes: ["origin"], lastVerified: "x" } },
			identityRegex: [],
			allowRegex: [],
		}));
		const head = run("git", ["-C", dir, "rev-parse", "HEAD"]).stdout.trim();
		const prev = run("git", ["-C", dir, "rev-parse", "HEAD~1"]).stdout.trim();
		const refs = `refs/heads/main ${head} refs/heads/main ${prev}\n`;
		const env = {
			...process.env,
			HOME: home,
			PRIVACY_CFG: cfg,
			PRIVACY_SCAN: scanner,
			PRIVACY_LOG: path.join(home, "privacy-gate.log"),
		};
		const r = run(bashCmd, [path.join(scripts, "pre-push-privacy"), "origin", "file:///tmp/remote.git"], {
			cwd: dir,
			env,
			input: refs,
		});
		assert.equal(r.status, 0, r.stdout + r.stderr);
		assert.match(r.stdout, /增量/);
		assert.doesNotMatch(r.stdout, /全量扫描/);
	} finally {
		rmSync(dir, { recursive: true, force: true });
		rmSync(home, { recursive: true, force: true });
	}
});

test("pre-push gate uses the pushed ref as the incremental range upper bound", { skip: gateSkip }, () => {
	const dir = initRepo({ "README.md": "hello\n" }, addr("test", "example.com"));
	const home = mkdtempSync(path.join(os.tmpdir(), "git-guard-home-"));
	try {
		const first = run("git", ["-C", dir, "rev-parse", "HEAD"]).stdout.trim();
		assert.equal(run("git", ["-C", dir, "checkout", "-q", "-b", "feature"]).status, 0);
		writeFileSync(path.join(dir, "secret.md"), `path is ${macHome("private")}\n`);
		assert.equal(run("git", ["-C", dir, "add", "-A"]).status, 0);
		const commit = run("git", [
			"-C", dir,
			"-c", "user.name=Test",
			"-c", `user.email=${addr("test", "example.com")}`,
			"-c", "commit.gpgsign=false",
			"-c", `core.hooksPath=${path.join(dir, ".empty-hooks")}`,
			"commit", "-q", "-m", "test: secret",
		]);
		assert.equal(commit.status, 0, commit.stdout + commit.stderr);
		const tip = run("git", ["-C", dir, "rev-parse", "HEAD"]).stdout.trim();
		assert.equal(run("git", ["-C", dir, "checkout", "-q", "-"]).status, 0);
		const cfg = path.join(home, "privacy-scan.json");
		writeFileSync(cfg, JSON.stringify({
			repos: { fixture: { path: realpathSync(dir), remotes: ["origin"], lastVerified: "x" } },
			identityRegex: [],
			allowRegex: [],
		}));
		const refs = `refs/heads/feature ${tip} refs/heads/feature ${first}\n`;
		const env = {
			...process.env,
			HOME: home,
			PRIVACY_CFG: cfg,
			PRIVACY_SCAN: scanner,
			PRIVACY_LOG: path.join(home, "privacy-gate.log"),
		};
		const r = run(bashCmd, [path.join(scripts, "pre-push-privacy"), "origin", "file:///tmp/remote.git"], {
			cwd: dir,
			env,
			input: refs,
		});
		assert.equal(r.status, 1, r.stdout + r.stderr);
		assert.match(r.stdout, /增量/);
		assert.match(r.stdout, /mac_home_path/);
	} finally {
		rmSync(dir, { recursive: true, force: true });
		rmSync(home, { recursive: true, force: true });
	}
});

test("pre-push gate falls back to a full scan when the remote sha is unknown", { skip: gateSkip }, () => {
	const dir = initRepo({ "README.md": `path is ${macHome("private")}\n` }, addr("test", "example.com"));
	const home = mkdtempSync(path.join(os.tmpdir(), "git-guard-home-"));
	try {
		const cfg = path.join(home, "privacy-scan.json");
		writeFileSync(cfg, JSON.stringify({
			repos: { fixture: { path: realpathSync(dir), remotes: ["origin"], lastVerified: "x" } },
			identityRegex: [],
			allowRegex: [],
		}));
		const head = run("git", ["-C", dir, "rev-parse", "HEAD"]).stdout.trim();
		const refs = `refs/heads/main ${head} refs/heads/main ${"1".repeat(40)}\n`;
		const env = {
			...process.env,
			HOME: home,
			PRIVACY_CFG: cfg,
			PRIVACY_SCAN: scanner,
			PRIVACY_LOG: path.join(home, "privacy-gate.log"),
		};
		const r = run(bashCmd, [path.join(scripts, "pre-push-privacy"), "origin", "file:///tmp/remote.git"], {
			cwd: dir,
			env,
			input: refs,
		});
		assert.equal(r.status, 1, r.stdout + r.stderr);
		assert.match(r.stdout, /全量扫描/);
		assert.match(r.stdout, /mac_home_path/);
	} finally {
		rmSync(dir, { recursive: true, force: true });
		rmSync(home, { recursive: true, force: true });
	}
});

test("pre-push gate matches a linked worktree against the main repo registration", { skip: gateSkip }, () => {
	const dir = initRepo({ "README.md": "hello\n" }, addr("test", "example.com"));
	const home = mkdtempSync(path.join(os.tmpdir(), "git-guard-home-"));
	try {
		const cfg = path.join(home, "privacy-scan.json");
		writeFileSync(cfg, JSON.stringify({
			repos: { fixture: { path: realpathSync(dir), remotes: ["origin"], lastVerified: "x" } },
			identityRegex: [],
			allowRegex: [],
		}));
		const emptyHooks = path.join(home, "empty-hooks");
		mkdirSync(emptyHooks);
		const wt = path.join(home, "wt");
		assert.equal(run("git", ["-C", dir, "worktree", "add", "-q", wt, "-b", "feature"]).status, 0);
		writeFileSync(path.join(wt, "feature.txt"), "clean\n");
		assert.equal(run("git", ["-C", wt, "add", "-A"]).status, 0);
		const commit = run("git", [
			"-C", wt,
			"-c", "user.name=Test",
			"-c", `user.email=${addr("test", "example.com")}`,
			"-c", "commit.gpgsign=false",
			"-c", `core.hooksPath=${emptyHooks}`,
			"commit", "-q", "-m", "test: worktree",
		]);
		assert.equal(commit.status, 0, commit.stdout + commit.stderr);
		const first = run("git", ["-C", wt, "rev-parse", "HEAD~1"]).stdout.trim();
		const head = run("git", ["-C", wt, "rev-parse", "HEAD"]).stdout.trim();
		const refs = `refs/heads/feature ${head} refs/heads/feature ${first}\n`;
		const env = {
			...process.env,
			HOME: home,
			PRIVACY_CFG: cfg,
			PRIVACY_SCAN: scanner,
			PRIVACY_LOG: path.join(home, "privacy-gate.log"),
		};
		const r = run(bashCmd, [path.join(scripts, "pre-push-privacy"), "origin", "file:///tmp/remote.git"], {
			cwd: wt,
			env,
			input: refs,
		});
		assert.equal(r.status, 0, r.stdout + r.stderr);
		assert.match(r.stdout, /零发现/);
		const written = JSON.parse(readFileSync(cfg, "utf8"));
		assert.equal(written.repos.fixture.lastVerified, head);

		// 对称场景：配置登记的是 worktree 路径，从主仓 push（靠公共 gitdir 匹配）
		const cfg2 = path.join(home, "privacy-scan-wt.json");
		writeFileSync(cfg2, JSON.stringify({
			repos: { fixture: { path: realpathSync(wt), remotes: ["origin"], lastVerified: "x" } },
			identityRegex: [],
			allowRegex: [],
		}));
		const r2 = run(bashCmd, [path.join(scripts, "pre-push-privacy"), "origin", "file:///tmp/remote.git"], {
			cwd: dir,
			env: { ...env, PRIVACY_CFG: cfg2, GIT_DIR: path.join(dir, ".git") },
			input: refs,
		});
		assert.equal(r2.status, 0, r2.stdout + r2.stderr);
		assert.match(r2.stdout, /零发现/);
		assert.equal(JSON.parse(readFileSync(cfg2, "utf8")).repos.fixture.lastVerified, head);
	} finally {
		rmSync(dir, { recursive: true, force: true });
		rmSync(home, { recursive: true, force: true });
	}
});

test("mirror.sh in a linked worktree syncs to the main repo mirror", { skip: bashSkip }, () => {
	const dir = initRepo({ "README.md": "hello\n" }, addr("test", "example.com"));
	const home = mkdtempSync(path.join(os.tmpdir(), "git-guard-home-"));
	try {
		const env = { ...process.env, HOME: home };
		const emptyHooks = path.join(home, "empty-hooks");
		mkdirSync(emptyHooks);
		const tools = path.join(dir, "tools");
		mkdirSync(tools);
		const mirror = path.join(tools, "mirror.sh");
		copyFileSync(path.join(scripts, "mirror.sh"), mirror);
		chmodSync(mirror, 0o755);
		assert.equal(run("git", ["-C", dir, "add", "-A"]).status, 0);
		const c1 = run("git", [
			"-C", dir,
			"-c", "user.name=Test",
			"-c", `user.email=${addr("test", "example.com")}`,
			"-c", "commit.gpgsign=false",
			"-c", `core.hooksPath=${emptyHooks}`,
			"commit", "-q", "-m", "test: add mirror",
		]);
		assert.equal(c1.status, 0, c1.stdout + c1.stderr);
		const wt = path.join(home, "wt");
		assert.equal(run("git", ["-C", dir, "worktree", "add", "-q", wt, "-b", "feature"]).status, 0);
		// 从 linked worktree 初始化共享镜像：默认分支必须指向主仓分支
		const init = run(bashCmd, [path.join(wt, "tools", "mirror.sh"), "init"], { cwd: wt, env });
		assert.equal(init.status, 0, init.stdout + init.stderr);
		writeFileSync(path.join(wt, "wt.txt"), "world\n");
		assert.equal(run("git", ["-C", wt, "add", "-A"]).status, 0);
		const c2 = run("git", [
			"-C", wt,
			"-c", "user.name=Test",
			"-c", `user.email=${addr("test", "example.com")}`,
			"-c", "commit.gpgsign=false",
			"-c", `core.hooksPath=${emptyHooks}`,
			"commit", "-q", "-m", "test: worktree",
		]);
		assert.equal(c2.status, 0, c2.stdout + c2.stderr);
		const sync = run(bashCmd, [path.join(wt, "tools", "mirror.sh"), "sync"], { cwd: wt, env });
		assert.equal(sync.status, 0, sync.stdout + sync.stderr);
		const mainMirror = path.join(home, "backups", `${path.basename(dir)}.git`);
		assert.equal(existsSync(mainMirror), true);
		assert.equal(existsSync(path.join(home, "backups", "wt.git")), false);
		const head = run("git", ["-C", wt, "rev-parse", "HEAD"]).stdout.trim();
		assert.equal(run("git", ["-C", mainMirror, "cat-file", "-e", `${head}^{commit}`]).status, 0);
		const mainBranch = run("git", ["-C", dir, "rev-parse", "--abbrev-ref", "HEAD"]).stdout.trim();
		assert.equal(run("git", ["-C", mainMirror, "symbolic-ref", "--quiet", "HEAD"]).stdout.trim(), `refs/heads/${mainBranch}`);
	} finally {
		rmSync(dir, { recursive: true, force: true });
		rmSync(home, { recursive: true, force: true });
	}
});

test("pre-delete-check accepts a linked worktree path", { skip: bashSkip }, () => {
	const dir = initRepo({ "README.md": "hello\n" }, addr("test", "example.com"));
	const home = mkdtempSync(path.join(os.tmpdir(), "git-guard-home-"));
	try {
		const mirror = path.join(home, "backups", `${path.basename(dir)}.git`);
		mkdirSync(path.dirname(mirror), { recursive: true });
		assert.equal(run("git", ["init", "-q", "--bare", mirror]).status, 0);
		const head = run("git", ["-C", dir, "rev-parse", "HEAD"]).stdout.trim();
		assert.equal(run("git", ["-C", dir, "push", "--no-verify", "-q", mirror, `${head}:refs/heads/base`]).status, 0);
		const wt = path.join(home, "wt");
		assert.equal(run("git", ["-C", dir, "worktree", "add", "-q", wt, "-b", "feature"]).status, 0);
		const r = run(bashCmd, [path.join(scripts, "pre-delete-check.sh"), wt], {
			cwd: home,
			env: { ...process.env, HOME: home },
		});
		assert.notEqual(r.status, 2, r.stdout + r.stderr);
		assert.doesNotMatch(r.stdout + r.stderr, /不是 git 工作区/);
		assert.match(r.stdout + r.stderr, /linked worktree/);
		assert.match(r.stdout + r.stderr, /镜像已含 HEAD/);
	} finally {
		rmSync(dir, { recursive: true, force: true });
		rmSync(home, { recursive: true, force: true });
	}
});

test("install-hook and pre-delete-check distinguish submodules from linked worktrees", { skip: bashSkip }, () => {
	const subSrc = initRepo({ "README.md": "sub\n" }, addr("test", "example.com"));
	const sup = initRepo({ "README.md": "super\n" }, addr("test", "example.com"));
	const home = mkdtempSync(path.join(os.tmpdir(), "git-guard-home-"));
	try {
		const add = run("git", ["-C", sup, "-c", "protocol.file.allow=always", "submodule", "add", "-q", subSrc, "sub"]);
		assert.equal(add.status, 0, add.stdout + add.stderr);
		const sub = path.join(sup, "sub");
		const cfgDir = path.join(home, ".pi", "agent");
		mkdirSync(cfgDir, { recursive: true });
		writeFileSync(path.join(cfgDir, "privacy-scan.json"), JSON.stringify({ repos: {}, identityRegex: [], allowRegex: [] }));
		const env = { ...process.env, HOME: home };
		const r = run(bashCmd, [path.join(scripts, "install-hook.sh"), sub], { cwd: home, env });
		assert.equal(r.status, 1, r.stdout + r.stderr);
		assert.match(r.stdout + r.stderr, /子模块\/独立 gitdir/);
		const p = run(bashCmd, [path.join(scripts, "pre-delete-check.sh"), sub], { cwd: home, env });
		assert.notEqual(p.status, 2, p.stdout + p.stderr);
		assert.doesNotMatch(p.stdout + p.stderr, /linked worktree/);
	} finally {
		rmSync(sup, { recursive: true, force: true });
		rmSync(subSrc, { recursive: true, force: true });
		rmSync(home, { recursive: true, force: true });
	}
});

test("public_fork_baseline resolves configured remotes across worktrees but not subdirs", { skip }, () => {
	const dir = initRepo({ "README.md": "hello\n" }, addr("test", "example.com"));
	const home = mkdtempSync(path.join(os.tmpdir(), "git-guard-home-"));
	try {
		const wt = path.join(home, "wt");
		assert.equal(run("git", ["-C", dir, "worktree", "add", "-q", wt, "-b", "feature"]).status, 0);
		const cfg = path.join(home, "cfg.json");
		const code = "import sys,json; sys.path.insert(0, sys.argv[1]); import public_fork_baseline as p; cfg=json.load(open(sys.argv[2])); print(json.dumps(p._configured_remotes(cfg, sys.argv[3])))";
		writeFileSync(cfg, JSON.stringify({ repos: { fixture: { path: wt, remotes: ["origin"] } } }));
		const r = run(py, ["-c", code, scripts, cfg, dir]);
		assert.equal(r.status, 0, r.stdout + r.stderr);
		assert.deepEqual(JSON.parse(r.stdout.trim()), ["origin"]);
		const sub = path.join(wt, "sub");
		mkdirSync(sub);
		writeFileSync(cfg, JSON.stringify({ repos: { fixture: { path: sub, remotes: ["origin"] } } }));
		const r2 = run(py, ["-c", code, scripts, cfg, dir]);
		assert.equal(r2.status, 0, r2.stdout + r2.stderr);
		assert.deepEqual(JSON.parse(r2.stdout.trim()), []);
	} finally {
		rmSync(dir, { recursive: true, force: true });
		rmSync(home, { recursive: true, force: true });
	}
});

test("safe-rewrite refuses while multiple worktrees exist", { skip: bashSkip }, () => {
	const dir = initRepo({ "README.md": "hello\n" }, addr("test", "example.com"));
	const home = mkdtempSync(path.join(os.tmpdir(), "git-guard-home-"));
	try {
		const wt = path.join(home, "wt");
		assert.equal(run("git", ["-C", dir, "worktree", "add", "-q", wt, "-b", "feature"]).status, 0);
		const r = run(bashCmd, [path.join(scripts, "safe-rewrite.sh"), "--note", "test", "--", "true"], {
			cwd: dir,
			env: { ...process.env, HOME: home },
		});
		assert.equal(r.status, 1, r.stdout + r.stderr);
		assert.match(r.stdout + r.stderr, /worktree/);
		assert.equal(existsSync(path.join(home, "backups")), false);
	} finally {
		rmSync(dir, { recursive: true, force: true });
		rmSync(home, { recursive: true, force: true });
	}
});
