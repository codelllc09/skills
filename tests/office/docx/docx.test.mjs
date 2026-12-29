import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { root, run } from "../../helpers.mjs";

test("docx native edits, preservation checks and benchmark accounting", t => {
	const cwd = mkdtempSync(path.join(os.tmpdir(), "docx edits-"));
	t.after(() => rmSync(cwd, {recursive: true, force: true}));
	const required = process.env.OFFICE_TESTS === "1" || process.env.GITHUB_ACTIONS === "true";
	const env = {...process.env, PYTHONDONTWRITEBYTECODE: "1", PYTHONUTF8: "1"};
	if (!required) env.UV_OFFLINE = "1";
	const cli = ["run", "--isolated", "--frozen", "--no-build", "--no-python-downloads",
		"--project", path.join(root, "skills/docx"), "python", "-X", "utf8"];
	const check = run("uv", [...cli, "-V"], {cwd, env, timeout: 120000});
	if (!required && (check.status === null || /offline|network.*disabled|not found in the cache/i.test(check.stderr))) {
		t.skip("optional uv dependencies unavailable offline");
		return;
	}
	assert.equal(check.status, 0, check.stderr);
	const result = run("uv", [...cli, "-m", "unittest", "discover", "-s", path.join(root, "tests/office/docx"),
		"-p", "test_*.py", "-v"],
		{cwd, env, timeout: 240000});
	assert.equal(result.status, 0, result.stdout + result.stderr);
	if (result.stderr.includes("skipped")) t.diagnostic(result.stderr);
});
