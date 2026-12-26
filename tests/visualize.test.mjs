import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { parse } from "yaml";
import { bashOk, root, run } from "./helpers.mjs";

const py = ["python3", "python"].find(cmd => run(cmd, ["-V"]).status === 0);
const src = path.join(root, "skills", "visualize");

test("visualize ships the skill and license without creating an environment", {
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
	assert.ok(existsSync(path.join(dest, "assets", "runtime.css")));
	assert.ok(existsSync(path.join(dest, "assets", "runtime.js")));
	assert.ok(existsSync(path.join(dest, "references", "widgets", "calendar.md")));
	assert.ok(existsSync(path.join(dest, "templates", "dashboard.html")));
	assert.ok(existsSync(path.join(dest, "references", "runtime-api.md")));
	const template = run(py, ["-ISB", path.join(dest, "scripts", "render.py"), path.join(dest, "templates", "dashboard.html"), "--check"], { cwd, env });
	assert.equal(template.status, 0, template.stderr);
	writeFileSync(path.join(cwd, "data.csv"), "date,region,channel,orders,revenue,refunds\n2026-01-01,East,Web,2,100.5,2.1\n");
	const made = run(py, ["-ISB", path.join(dest, "scripts", "make_dashboard.py"), "data.csv", "made.fragment.html"], { cwd, env });
	assert.equal(made.status, 0, made.stderr);
	assert.match(readFileSync(path.join(cwd, "made.fragment.html"), "utf8"), /2026-01-01,East,Web,2,100\.5,2\.1/);

	writeFileSync(path.join(cwd, "fragment.html"), '<div id="example"><p id="lead">plot</p></div>');
	const checked = run(py, ["-ISB", path.join(dest, "scripts", "render.py"), "fragment.html", "--check"], { cwd, env });
	assert.equal(checked.status, 0, checked.stderr);
	const html = run(py, ["-ISB", path.join(dest, "scripts", "render.py"), "fragment.html", "out.html"], { cwd, env });
	assert.equal(html.status, 0, html.stderr);
	const page = readFileSync(path.join(cwd, "out.html"), "utf8");
	assert.match(page, /<div id="example">/);
	assert.match(page, /viz-carousel/);
	assert.match(page, /VizCharts/);
	assert.doesNotMatch(page, /<iframe\b/);
	assert.equal(existsSync(path.join(dest, ".venv")), false);

	writeFileSync(path.join(cwd, "bad.html"), '<!doctype html><html><body><div id="a"></div></body></html>');
	const badDoc = run(py, ["-ISB", path.join(dest, "scripts", "render.py"), "bad.html", "--check"], { cwd, env });
	assert.notEqual(badDoc.status, 0);
	writeFileSync(path.join(cwd, "bad.html"), '<div id="a"><span id="a"></span><p id="missing-ref"></p></div><script>document.getElementById("nope")</script>');
	const badRef = run(py, ["-ISB", path.join(dest, "scripts", "render.py"), "bad.html", "--check"], { cwd, env });
	assert.notEqual(badRef.status, 0);
	assert.match(badRef.stderr, /duplicate id|missing id/);

	for (const pattern of ["../outside", ".venv/*", "vendor/**/*.py"]) {
		writeFileSync(path.join(dest, "install-files.txt"), pattern);
		const bad = sync(dest, path.join(cwd, "other"));
		assert.notEqual(bad.status, 0);
		assert.match(bad.stderr, /invalid install pattern/);
		assert.equal(existsSync(path.join(cwd, "other")), false);
	}
});

test("visualize runtime is valid JavaScript", { skip: run("node", ["-v"]).status === 0 ? false : "needs node" }, () => {
	const result = run("node", ["--check", path.join(src, "assets", "runtime.js")]);
	assert.equal(result.status, 0, result.stderr);
});

test("visualize launcher commands and interpreter isolation", { skip: py ? false : "needs Python" }, () => {
	const result = run(py, ["-IB", path.join(root, "tests", "visualize.py")]);
	assert.equal(result.status, 0, result.stderr);
});
