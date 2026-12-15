import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { parse } from "yaml";
import { bashOk, root, run } from "./helpers.mjs";

const py = ["python3", "python"].find(cmd => run(cmd, ["-V"]).status === 0);
const src = path.join(root, "skills", "visualize");

test("visualize ships the diagrams, lanes and license without creating an environment", {
	skip: bashOk && py ? false : "needs Bash and Python",
}, t => {
	const config = parse(readFileSync(path.join(root, "skills.yaml"), "utf8"));
	assert.ok(config.npx.find(e => e.source === ".").uv_skills.includes("visualize"));
	const cwd = mkdtempSync(path.join(os.tmpdir(), "visualize install-"));
	t.after(() => rmSync(cwd, { recursive: true, force: true }));
	const dest = path.join(cwd, "installed");
	const env = { ...process.env, PI_SKILLS_PY: py, UV_OFFLINE: "1", UV_NO_PYTHON_DOWNLOADS: "1" };
	const sync = (from, to) => run("bash", [path.join(root, "install.sh"), "--sync-uv-skill", from, to], { cwd, env });
	const result = sync(src, dest);
	assert.equal(result.status, 0, result.stderr);
	const tracked = run("git", ["ls-files", "-z", "--", "."], { cwd: src });
	assert.equal(tracked.status, 0, tracked.stderr);
	for (const file of tracked.stdout.split("\0").filter(Boolean)) {
		if (existsSync(path.join(src, file))) {
			assert.deepEqual(readFileSync(path.join(dest, file)), readFileSync(path.join(src, file)), file);
		}
	}
	const diagram = path.join(dest, "vendor", "diagram-design");
	const svg = run(py, ["-ISB", path.join(diagram, "scripts", "export_svg.py"), "--system-fonts",
		path.join(diagram, "assets", "example-architecture.html"), "diagram.svg"], { cwd, env });
	assert.equal(svg.status, 0, svg.stderr);
	assert.match(readFileSync(path.join(cwd, "diagram.svg"), "utf8"), /<svg\b/);
	writeFileSync(path.join(cwd, "fragment.html"), '<div id="example">plot</div>');
	const html = run(py, ["-ISB", path.join(dest, "scripts", "render.py"), "fragment.html", "out.html"], { cwd, env });
	assert.equal(html.status, 0, html.stderr);
	assert.match(readFileSync(path.join(cwd, "out.html"), "utf8"), /<iframe\b/);
	assert.equal(existsSync(path.join(dest, ".venv")), false);

	for (const pattern of ["../outside", ".venv/*", "vendor/**/*.py"]) {
		writeFileSync(path.join(dest, "install-files.txt"), pattern);
		const bad = sync(dest, path.join(cwd, "other"));
		assert.notEqual(bad.status, 0);
		assert.match(bad.stderr, /invalid install pattern/);
		assert.equal(existsSync(path.join(cwd, "other")), false);
	}
});

test("visualize dependency groups and interpreter isolation", { skip: py ? false : "needs Python" }, () => {
	const result = run(py, ["-IB", path.join(root, "tests", "visualize.py")]);
	assert.equal(result.status, 0, result.stderr);
});
