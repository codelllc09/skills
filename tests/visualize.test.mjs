import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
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
	for (const file of ["charts.css", "charts.js", "vendor/d3.js", "vendor/plot.js", "vendor/echarts.js"]) {
		assert.deepEqual(readFileSync(path.join(dest, "assets", file)), readFileSync(path.join(src, "assets", file)));
	}
	const line = run(py, ["-ISB", path.join(dest, "scripts", "render.py"), "line.html", "--line", "-", "--mark", "max"],
		{ cwd, env, input: "time,m\n13:31,0\n13:29,8\n" });
	assert.equal(line.status, 0, line.stderr);
	const pageLibs = text => [...text.matchAll(/<script data-viz-lib="([a-z][a-z0-9]*)">/g)].map(match => match[1]);
	assert.deepEqual(pageLibs(readFileSync(path.join(cwd, "line.html"), "utf8")), ["d3", "plot"]);
	const raw = readFileSync(path.join(cwd, "line.fragment.html"), "utf8");
	assert.ok(raw.length < 1024);
	assert.match(raw, /VizCharts\.quick/);
	const dashboard = run(py, ["-ISB", path.join(dest, "scripts", "render.py"),
		path.join(dest, "templates", "dashboard.html"), "dash.html"], { cwd, env });
	assert.equal(dashboard.status, 0, dashboard.stderr);
	assert.deepEqual(pageLibs(readFileSync(path.join(cwd, "dash.html"), "utf8")), ["echarts"]);
	assert.ok(existsSync(path.join(dest, "references", "widgets", "calendar.md")));
	assert.ok(existsSync(path.join(dest, "templates", "dashboard.html")));
	assert.ok(existsSync(path.join(dest, "references", "runtime-api.md")));
	assert.ok(existsSync(path.join(dest, "references", "runtime-api-advanced.md")));
	assert.ok(existsSync(path.join(dest, "scripts", "pi-design.mjs")));
	const template = run(py, ["-ISB", path.join(dest, "scripts", "render.py"), path.join(dest, "templates", "dashboard.html"), "--check"], { cwd, env });
	assert.equal(template.status, 0, template.stderr);
	writeFileSync(path.join(cwd, "data.csv"), "date,region,channel,orders,revenue,refunds\n2026-01-01,East,Web,2,100.5,2.1\n");
	const made = run(py, ["-ISB", path.join(dest, "scripts", "make_dashboard.py"), "data.csv", "made.fragment.html"], { cwd, env });
	assert.equal(made.status, 0, made.stderr);
	const data = text => JSON.parse(text.match(/<script id="viz-data" type="application\/json">([\s\S]*?)<\/script>/)[1]);
	const madeText = readFileSync(path.join(cwd, "made.fragment.html"), "utf8");
	assert.deepEqual(data(madeText), [
		{ date: "2026-01-01", region: "East", channel: "Web", orders: 2, revenue: 100.5, refunds: 2.1 },
	]);

	for (const file of ["assets/figures.js", "assets/figures.css", "assets/analytics.js", "assets/analytics.css", "assets/geo.js", "assets/geo.css", "assets/linked.js", "assets/linked.css", "assets/procedures.js", "assets/procedures.css", "assets/operations.js", "assets/operations.css", "references/recipes.md", "scripts/make_explorer.py", "templates/explorer.html", "templates/app-starter.html"]) {
		assert.ok(existsSync(path.join(dest, file)), file);
	}
	writeFileSync(path.join(cwd, "package.json"), "{}");
	writeFileSync(path.join(cwd, "extra.csv"), 'date,private,region,channel,orders,revenue,refunds\n2026-01-01,keep-out,"A,</script>",Web,2,100.5,2.1\n');
	const sales = run(py, ["-ISB", path.join(dest, "scripts", "make_dashboard.py"), "extra.csv", "sales.html"], { cwd, env });
	assert.equal(sales.status, 0, sales.stderr);
	const salesText = readFileSync(path.join(cwd, "sales.html"), "utf8");
	assert.doesNotMatch(salesText, /keep-out|A,<\/script>/);
	assert.equal(data(salesText)[0].region, "A,</script>");
	const explore = run(py, ["-ISB", path.join(dest, "scripts", "make_explorer.py"), "extra.csv", "trend.html",
		"--trend", "orders", "--filter", "region", "--auto-dir", "--standalone"], { cwd, env });
	assert.equal(explore.status, 0, explore.stderr);
	const trend = readFileSync(path.join(cwd, "visualizations", "trend.fragment.html"), "utf8");
	assert.doesNotMatch(trend, /keep-out|A,<\/script>|"private"/);
	assert.match(trend, /"data":\[\["2026-01-01","A,\\u003c\/script\\u003e",2\]\]/);
	assert.ok(existsSync(path.join(cwd, "visualizations", "trend.html")));

	const feature = { type: "Feature", geometry: { type: "Point", coordinates: [11, 10] },
		properties: { name: "A</script>", value: 0, unrelated: "unused property" } };
	writeFileSync(path.join(cwd, "geo.json"), JSON.stringify(feature));
	const chart = (kind, args, input) => run(py, ["-ISB", path.join(dest, "scripts", "render.py"), "-", kind + ".html",
		"--kind", kind, ...args], { cwd, env, input });
	const map = chart("geo", ["--geojson", "geo.json"], "{}");
	assert.equal(map.status, 0, map.stderr);
	const mapSource = readFileSync(path.join(cwd, "geo.fragment.html"), "utf8");
	assert.doesNotMatch(mapSource, /A<\/script>|unused property/);
	assert.match(mapSource, /geojson:geoData/);
	const projected = chart("box", ["--csv", "extra.csv", "--columns", "orders"], "{series:[['A',csvRows.map(r=>+r.orders)]]}");
	assert.equal(projected.status, 0, projected.stderr);
	const boxSource = readFileSync(path.join(cwd, "box.fragment.html"), "utf8");
	assert.doesNotMatch(boxSource, /keep-out|2026-01-01|private/);
	assert.match(boxSource, /orders/);
	assert.notEqual(chart("box", ["--csv", "extra.csv", "--columns", "missing"], "{}").status, 0);

	writeFileSync(path.join(cwd, "fragment.html"), '<div id="example"><p id="lead">plot</p></div>');
	const checked = run(py, ["-ISB", path.join(dest, "scripts", "render.py"), "fragment.html", "--check"], { cwd, env });
	assert.equal(checked.status, 0, checked.stderr);
	const html = run(py, ["-ISB", path.join(dest, "scripts", "render.py"), "fragment.html", "out.html"], { cwd, env });
	assert.equal(html.status, 0, html.stderr);
	const page = readFileSync(path.join(cwd, "out.html"), "utf8");
	assert.match(page, /<div id="example">/);
	assert.match(page, /viz-carousel/);
	assert.doesNotMatch(page, /globalThis\.VizCharts/);
	assert.match(page, /initAnnotations/);
	assert.deepEqual(pageLibs(page), []);
	assert.doesNotMatch(page, /<iframe\b/);
	assert.equal(existsSync(path.join(dest, ".venv")), false);

	writeFileSync(path.join(cwd, "bad.html"), '<!doctype html><html><body><div id="a"></div></body></html>');
	const badDoc = run(py, ["-ISB", path.join(dest, "scripts", "render.py"), "bad.html", "--check"], { cwd, env });
	assert.notEqual(badDoc.status, 0);
	writeFileSync(path.join(cwd, "bad.html"), '<div id="a"><span id="a"></span><p id="missing-ref"></p></div><script>document.getElementById("nope")</script>');
	const badRef = run(py, ["-ISB", path.join(dest, "scripts", "render.py"), "bad.html", "--check"], { cwd, env });
	assert.notEqual(badRef.status, 0);
	assert.match(badRef.stderr, /duplicate id|missing id/);

	const assets = path.join(cwd, "assets");
	mkdirSync(assets);
	writeFileSync(path.join(assets, "pixel.png"), "png!");
	writeFileSync(path.join(assets, "clip.mp4"), "mp4!");
	const mediaFragment = '<div id="media"><img src="assets/pixel.png"><video poster="assets/pixel.png"><source src="assets/clip.mp4"></video></div>';
	writeFileSync(path.join(cwd, "media.html"), mediaFragment);
	const media = run(py, ["-ISB", path.join(dest, "scripts", "render.py"), "media.html", "media-out.html"], { cwd, env });
	assert.equal(media.status, 0, media.stderr);
	const mediaPage = readFileSync(path.join(cwd, "media-out.html"), "utf8");
	assert.match(mediaPage, /data:image\/png;base64,/);
	assert.match(mediaPage, /data:video\/mp4;base64,/);
	assert.match(mediaPage, /media-src data: blob: https:/);
	assert.equal(readFileSync(path.join(cwd, "media.html"), "utf8"), mediaFragment);
	writeFileSync(path.join(cwd, "missing.html"), '<img src="assets/none.png">');
	const missing = run(py, ["-ISB", path.join(dest, "scripts", "render.py"), "missing.html", "missing-out.html"], { cwd, env });
	assert.notEqual(missing.status, 0);
	assert.match(missing.stderr, /media file not found/);

	for (const pattern of ["../outside", ".venv/*", "vendor/**/*.py"]) {
		writeFileSync(path.join(dest, "install-files.txt"), pattern);
		const bad = sync(dest, path.join(cwd, "other"));
		assert.notEqual(bad.status, 0);
		assert.match(bad.stderr, /invalid install pattern/);
		assert.equal(existsSync(path.join(cwd, "other")), false);
	}
});

test("visualize series keeps only requested columns and renders again without the CSV", {
	skip: py ? false : "needs Python",
}, t => {
	const cwd = mkdtempSync(path.join(os.tmpdir(), "visualize series-"));
	t.after(() => rmSync(cwd, { recursive: true, force: true }));
	const series = run(py, ["-ISB", path.join(src, "scripts", "render.py"), "report.html",
		"--series", "-", "--columns", "time", "city", "--metric", "n", "Rate", "%",
		"--metric", "v", "Volume", " L", "--lang", "en"], {
		cwd, input: "time,city,n,v,private\n10,A,8,1,secret\n2,A,0,3,secret\n",
	});
	assert.equal(series.status, 0, series.stderr);
	assert.match(series.stdout, /report\.fragment\.html/);
	assert.match(series.stdout, /Rate max: A · 10 · 8(\.0)?%/);
	assert.match(series.stdout, /Volume max: A · 2 · 3(\.0)? L/);
	const fragment = readFileSync(path.join(cwd, "report.fragment.html"), "utf8");
	const report = readFileSync(path.join(cwd, "report.html"), "utf8");
	assert.ok(report.includes(fragment));
	assert.doesNotMatch(report, /data-viz-lib=/);
	assert.doesNotMatch(report, /secret|lucide\.min\.js|<script[^>]+ src=/);
	assert.ok(Buffer.byteLength(report) < 130_000);
	const replay = run(py, ["-ISB", path.join(src, "scripts", "render.py"), "report.fragment.html",
		"replay.html", "--title", "report"], { cwd });
	assert.equal(replay.status, 0, replay.stderr);
	assert.ok(readFileSync(path.join(cwd, "replay.html"), "utf8") === report);
});

test("visualize runtime is valid JavaScript", { skip: run("node", ["-v"]).status === 0 ? false : "needs node" }, () => {
	for (const asset of ["runtime.js", "charts.js", "vendor/d3.js", "vendor/plot.js", "vendor/echarts.js", "figures.js", "analytics.js", "geo.js", "linked.js", "procedures.js", "operations.js"]) {
		const result = run("node", ["--check", path.join(src, "assets", asset)]);
		assert.equal(result.status, 0, result.stderr);
	}
});

test("visualize Pi preview edits only an empty editor after confirmation", { skip: !py, timeout: 10000 }, async t => {
	const { default: design } = await import("../skills/visualize/scripts/pi-design.mjs");
	const cwd = mkdtempSync(path.join(os.tmpdir(), "viz-design-"));
	t.after(() => rmSync(cwd, { recursive: true, force: true }));
	writeFileSync(path.join(cwd, "fragment.html"), '<div data-tweak id="demo">Example</div>');
	const made = run(py, ["-ISB", path.join(src, "scripts/render.py"), "fragment.html", "my page.html"], { cwd });
	assert.equal(made.status, 0, made.stderr);
	let command, shutdown, message, editor = "", calls = 0;
	const ui = {
		notify(text) { message = text; },
		confirm: async () => false,
		getEditorText: () => editor,
		setEditorText(text) { editor = text; calls++; },
	};
	design({
		registerCommand(name, options) { assert.equal(name, "viz-design"); command = options.handler; },
		on(event, fn) { assert.equal(event, "session_shutdown"); shutdown = fn; },
	});
	t.after(() => shutdown());
	const open = async (file = '"my page.html"') => {
		await command(file, { cwd, ui, hasUI:true });
		return message.split("\n").at(-1);
	};
	assert.doesNotMatch(await open("fragment.html"), /127\.0\.0\.1/);
	const url = await open();
	assert.match(url, /^http:\/\/127\.0\.0\.1:\d+\/[a-f0-9]{48}$/);
	const { origin } = new URL(url);
	const response = await fetch(url);
	assert.equal(response.status, 200);
	assert.match(response.headers.get("content-security-policy"), /connect-src 'self'/);
	assert.match(await response.text(), /visualizeState\.writeDraft = async/);
	assert.doesNotMatch(readFileSync(path.join(cwd, "my page.html"), "utf8"), /visualizeState\.writeDraft = async/);
	assert.equal((await fetch(origin + "/fragment.html")).status, 404);
	const send = async (body, from = origin) => (await fetch(url + "/draft", {
		method:"POST", headers:{ Origin:from }, body,
	})).status;
	assert.equal(await send("draft", "null"), 403);
	assert.equal(await send("x".repeat(32769)), 413);
	assert.equal(await send("!command"), 422);
	assert.equal(await send("draft"), 403);
	assert.equal(calls, 0);
	editor = "existing";
	ui.confirm = async () => true;
	assert.equal(await send("overwrite"), 409);
	assert.equal(editor, "existing");
	editor = "";
	let ready, accept;
	const shown = new Promise(resolve => { ready = resolve; });
	ui.confirm = () => new Promise(resolve => { accept = resolve; ready(); });
	const pending = send("one");
	await shown;
	assert.equal(await send("two"), 409);
	editor = "typed while waiting";
	accept(true);
	assert.equal(await pending, 409);
	assert.equal(editor, "typed while waiting");
	editor = "";
	ui.confirm = async () => true;
	assert.equal(await send("採用 B\n4px → 8px"), 200);
	assert.equal(editor, "採用 B\n4px → 8px");
	assert.equal(calls, 1);
	editor = "";
	const next = await open();
	assert.notEqual(next, url);
	await assert.rejects(fetch(url));
	await open("stop");
	await assert.rejects(fetch(next));
	const last = await open();
	let received;
	const waiting = new Promise(resolve => { received = resolve; });
	ui.confirm = (_, __, {signal}) => new Promise(resolve => {
		signal.addEventListener("abort", () => resolve(true), { once:true });
		received();
	});
	const closing = fetch(last + "/draft", { method:"POST", headers:{ Origin:new URL(last).origin }, body:"late" });
	await waiting;
	shutdown();
	await assert.rejects(closing);
	assert.equal(calls, 1);
	assert.equal(editor, "");
});

test("visualize launcher commands and interpreter isolation", { skip: py ? false : "needs Python" }, () => {
	const result = run(py, ["-IB", path.join(root, "tests", "visualize.py")]);
	assert.equal(result.status, 0, result.stderr);
});
