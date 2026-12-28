import test from "node:test";
import assert from "node:assert/strict";
import { ps1, run } from "./helpers.mjs";

test("probe.ps1 live on a Windows host", { skip: process.platform !== "win32" ? "windows only" : false }, () => {
	const base = ["-NoProfile", "-File", ps1];
	const r = run("powershell", base);
	assert.equal(r.status, 0, r.stdout + r.stderr);
	assert.match(r.stdout, /^platform=windows$/m);
	const env = ((r.stdout.match(/^env=(.+)$/m) || [])[1] || "").trim();
	assert.ok(env, r.stdout);
	const expect = env === "windows-host" ? "windows-host" : "L4";
	const r2 = run("powershell", [...base, "-Expect", expect]);
	assert.equal(r2.status, expect === "L4" ? 1 : 0, r2.stdout + r2.stderr);
	assert.match(r2.stdout, new RegExp(`RESULT=${expect === "L4" ? "FAIL" : "PASS"} tier=${expect}`));
});
