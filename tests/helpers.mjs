import { spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
export const scripts = path.join(root, "skills", "isolated-test", "scripts");
export const sh = path.join(scripts, "probe.sh");
export const ps1 = path.join(scripts, "probe.ps1");
export const checkDeps = path.join(scripts, "check-deps.sh");
export const cleanup = path.join(scripts, "cleanup.sh");
export const fixture = (name) => path.join(root, "tests", "fixtures", name);

export function run(cmd, args, opts = {}) {
	const r = spawnSync(cmd, args, { encoding: "utf8", ...opts });
	return { status: r.status, stdout: r.stdout || "", stderr: r.stderr || "" };
}

function works(cmd, args) {
	const r = spawnSync(cmd, args, { encoding: "utf8" });
	return r.status === 0;
}

export const bashOk = works("bash", ["-c", "exit 0"]);
export const pwshOk = works("pwsh", ["-NoProfile", "-Command", "exit 0"]);

export function psRunner() {
	if (pwshOk) return { cmd: "pwsh", prefix: ["-NoProfile"] };
	if (process.platform === "win32" && works("powershell", ["-NoProfile", "-Command", "exit 0"])) {
		return { cmd: "powershell", prefix: ["-NoProfile", "-ExecutionPolicy", "Bypass"] };
	}
	return null;
}
