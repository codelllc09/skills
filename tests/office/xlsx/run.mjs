import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import path from "node:path";

const skill = path.resolve(import.meta.dirname, "../../../skills/xlsx");
const required = process.env.OFFICE_TESTS === "1" || process.env.GITHUB_ACTIONS === "true";

export function check(t, task, script = "round1.py") {
	const suite = path.join(import.meta.dirname, script);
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
