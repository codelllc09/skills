import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const scanner = path.join(root, "skills", "git-guard", "scripts", "scan_history.py");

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
const skip = !py ? "python not found" : run("git", ["--version"]).status === 0 ? false : "git not found";

const addr = (local, domain) => `${local}@${domain}`;

function scanRepo(files, authorEmail) {
	const dir = mkdtempSync(path.join(os.tmpdir(), "git-guard-scan-"));
	try {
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
