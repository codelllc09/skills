import test from "node:test";
import assert from "node:assert/strict";
import { ps1, run } from "./helpers.mjs";

test("probe.ps1 live on a Windows host", { skip: process.platform !== "win32" ? "windows only" : false }, () => {
	const r = run("powershell", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1, "-Expect", "windows-host"]);
	assert.equal(r.status, 0, r.stdout + r.stderr);
	assert.match(r.stdout, /RESULT=PASS tier=windows-host/);
});
