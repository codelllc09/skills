import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import test from "node:test";

test("pdf placement, widget previews and printed appearances", t => {
	// Share compiled imports between CLI runs in this test only.
	const tmp = mkdtempSync(path.join(tmpdir(), "pdf-forms-"));
	t.after(() => rmSync(tmp, { recursive: true, force: true }));
	const env = { ...process.env, PYTHONUTF8: "1", TMPDIR: tmp, PYTHONPYCACHEPREFIX: path.join(tmp, "pyc") };
	delete env.PYTHONDONTWRITEBYTECODE;
	const required = env.OFFICE_TESTS === "1" || env.GITHUB_ACTIONS === "true";
	if (!required) env.UV_OFFLINE = "1";
	const dir = path.resolve(import.meta.dirname, "../../../skills/pdf");
	const result = spawnSync("uv", [
		"run", "--isolated", "--frozen", "--no-build", "--no-python-downloads",
		"--project", dir, "python", path.join(import.meta.dirname, "forms_test.py"),
	], { env, encoding: "utf8", timeout: 120000 });
	if (!required && (result.error?.code === "ENOENT" || /offline|not found in the cache/i.test(result.stderr))) {
		return t.skip("PDF dependencies unavailable offline");
	}
	assert.ifError(result.error);
	assert.equal(result.status, 0, result.stdout + result.stderr);
});
