import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import path from "node:path";

const skill = path.resolve(import.meta.dirname, "../../../skills/xlsx");
const suite = path.join(import.meta.dirname, "round1.py");
const required = process.env.OFFICE_TESTS === "1" || process.env.GITHUB_ACTIONS === "true";

function check(t, task) {
	const env = { ...process.env, PYTHONDONTWRITEBYTECODE: "1", PYTHONUTF8: "1" };
	if (!required) env.UV_OFFLINE = "1";
	const result = spawnSync("uv", ["run", "--isolated", "--frozen", "--no-build", "--no-python-downloads",
		"--project", skill, "python", suite, task], { env, encoding: "utf8", timeout: 120000 });
	if (!required && (result.error?.code === "ENOENT" ||
		/offline|not found in the cache|network.*disabled/i.test(result.stderr))) {
		return t.skip("uv or cached XLSX dependencies unavailable");
	}
	assert.equal(result.status, 0, [result.stdout, result.stderr, result.error?.message].filter(Boolean).join("\n"));
}

test("xlsx trial distinguishes cached empty text, blank, zero and false", t => check(t, "cache"));
test("xlsx column formatting preserves identifiers, rich text, drawings and caches", t => check(t, "style"));
test("xlsx rejects external, macro and pivot parts before conversion", t => check(t, "blocked"));
test("xlsx trial rejects a wrong reference and a constant with the same initial result",
	{ skip: process.env.OFFICE_RENDER !== "1" && "set OFFICE_RENDER=1 for LibreOffice" }, t => check(t, "trial"));
