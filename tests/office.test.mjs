import test from "node:test";
import assert from "node:assert/strict";
import { copyFileSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { parse } from "yaml";
import { root, run } from "./helpers.mjs";

const names = ["docx", "pptx", "xlsx", "pdf"];
const config = parse(readFileSync(path.join(root, "skills.yaml"), "utf8"));
const required = process.env.OFFICE_TESTS === "1" || process.env.GITHUB_ACTIONS === "true";

test("standalone skills use identical OOXML and chart helpers", () => {
	for (const [file, owners] of [
		["package_io.py", ["docx", "pptx", "xlsx"]],
		["validate.py", ["docx", "pptx", "xlsx"]],
		["chart_data.py", ["xlsx", "pptx"]],
		["chart_edit.py", ["docx", "pptx"]],
	]) {
		const [first, ...rest] = owners.map(name => readFileSync(path.join(root, "skills", name, "scripts", file), "utf8"));
		for (const content of rest) assert.equal(content, first, file);
	}
});

for (const name of names) {
	const dir = path.join(root, "skills", name);
	test(name + " installs from the local source alone and remains discoverable in pi", () => {
		const sources = config.npx.filter(e => !e.skills?.length || e.skills.includes(name));
		assert.deepEqual(sources.map(e => e.source), ["."]);
		assert.ok(!sources[0].uv_skills?.includes(name));
		const md = readFileSync(path.join(dir, "SKILL.md"), "utf8");
		const data = parse(md.split(/^---\r?$/m)[1]);
		assert.equal(data.name, name);
		assert.equal(data.license, "MIT");
		assert.ok(!data["disable-model-invocation"]);
		const firstSection = md.split(/^## /m)[1];
		for (const term of ["小改", "马上看", "完整验证", "一次性交付"]) assert.ok(firstSection.includes(term), term);
		const policy = parse(readFileSync(path.join(dir, "agents", "openai.yaml"), "utf8"));
		assert.equal(policy.policy.allow_implicit_invocation, false);
		for (const [, link] of md.matchAll(/\]\(((?:references|scripts)\/[^)]+)\)/g)) {
			const [file, heading] = link.split("#");
			const content = readFileSync(path.join(dir, file), "utf8");
			assert.ok(content.length);
			if (heading) assert.ok(content.includes("## " + heading), link);
		}
	});

	test(name + " round trip in a standalone build directory", t => {
		const cwd = mkdtempSync(path.join(os.tmpdir(), "office test-"));
		t.after(() => rmSync(cwd, { recursive: true, force: true }));
		const env = { ...process.env, PYTHONUTF8: "1", PYTHONDONTWRITEBYTECODE: "1" };
		if (!required) Object.assign(env, { UV_OFFLINE: "1", npm_config_offline: "true" });
		function execute(cmd, args, setup = false) {
			const r = run(cmd, args, { cwd, env, timeout: 120000 });
			if (!required && setup && (r.status === null || /ENOTCACHED|offline|network.*disabled|not found in the cache/i.test(r.stderr))) {
				t.skip("optional dependencies unavailable offline; set OFFICE_TESTS=1 to provision");
				return false;
			}
			assert.equal(r.status, 0, r.stdout + r.stderr);
			return true;
		}
		if (!execute("uv", ["lock", "--check", "--no-config", "--offline", "--project", dir], true)) return;
		if (["docx", "pptx"].includes(name)) {
			for (const file of ["package.json", "package-lock.json", "scripts/create.cjs"]) {
				copyFileSync(path.join(dir, file), path.join(cwd, path.basename(file)));
			}
			const npm = process.env.npm_execpath ? [process.execPath, process.env.npm_execpath] : ["npm"];
			if (!execute(npm[0], [...npm.slice(1), "ci", "--ignore-scripts", "--no-audit", "--no-fund"], true)) return;
			execute(process.execPath, ["create.cjs", "sample." + name]);
			if (name === "pptx") {
				execute(process.execPath, ["-e", `
					const Deck = require("pptxgenjs");
					const save = require("./create.cjs");
					const deck = new Deck();
					for (let i = 1; i <= 4; ++i) {
						const slide = deck.addSlide();
						slide.addText("Title "+i, {x:1, y:1, w:5, h:0.5});
						slide.addTable([["Area","Items"],["East",String(i)]], {x:1, y:2, w:5, h:1});
						slide.addNotes("Notes "+i);
					}
					save(deck, "multi.pptx").catch(e => { console.error(e); process.exitCode = 1; });
				`]);
			}
		}
		const uv = ["run", "--isolated", "--frozen", "--no-build", "--no-python-downloads", "--project", dir, "python"];
		if (name === "pdf" && env.OFFICE_TESSDATA) uv.splice(1, 0, "--extra", "ocr");
		if (!execute("uv", [...uv, "-V"], true)) return;
		if (name === "pptx") {
			const extra = env.OFFICE_SCHEMAS ? ["--schemas", env.OFFICE_SCHEMAS] : [];
			execute("uv", [...uv, path.join(dir, "scripts/validate.py"), "multi.pptx", ...extra]);
			execute("uv", [...uv, path.join(dir, "scripts/deck.py"), "multi.pptx", "--check"]);
		}
		execute("uv", [...uv, path.join(root, "tests", "office.py"), name]);
	});
}
