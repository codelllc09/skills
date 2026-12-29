// Copy the published browser builds. Plot uses the same d3 global as custom figures.
import { readFileSync, readdirSync, mkdirSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";
import { strict as assert } from "node:assert";

const here = fileURLToPath(new URL(".", import.meta.url));
const dest = join(here, "../../skills/visualize/assets/vendor");
const read = path => readFileSync(path, "utf8").replaceAll("\r\n", "\n");
const { packages } = JSON.parse(read(join(here, "package-lock.json")));
const builds = [
	["d3", "d3", "d3.min.js"],
	["plot", "@observablehq/plot", "plot.umd.min.js"],
	["echarts", "echarts", "echarts.min.js"],
];
const check = process.argv.includes("--check");
if (!check) mkdirSync(dest, { recursive: true });

for (const [file, root, entry] of builds) {
	const deps = new Set();
	function visit(name) {
		if (deps.has(name) || (name === "d3" && root === "@observablehq/plot")) return;
		deps.add(name);
		const pkg = packages["node_modules/" + name];
		assert(pkg?.integrity, "Missing lock entry for " + name);
		for (const dep of Object.keys(pkg.dependencies ?? {})) visit(dep);
	}
	visit(root);
	const notices = [];
	for (const name of [...deps].sort()) {
		const dir = join(here, "node_modules", name);
		const pkg = JSON.parse(read(join(dir, "package.json")));
		assert.equal(pkg.version, packages["node_modules/" + name].version, name);
		const licenses = readdirSync(dir).filter(f =>
			/^(license(?:\.mit)?|notice|copying|copyright|unlicense)(\.(md|txt))?$/i.test(f)).sort();
		assert(licenses.length, "Missing license for " + name);
		notices.push([name + " " + pkg.version + " (" + pkg.license + ")",
			...licenses.map(f => read(join(dir, f)).trimEnd())].join("\n"));
	}
	const script = read(join(here, "node_modules", root, "dist", entry)).trimEnd();
	const notice = notices.join("\n\n").replaceAll("*/", "* /").replace(/[ \t]+$/gm, "");
	const data = script + "\n/*! " + notice + " */\n";
	assert(!/<\/script|<!--/i.test(data), "Unsafe inline script in " + root);
	const output = join(dest, file + ".js");
	if (check) assert.equal(read(output) === data, true, file + ".js differs from the locked build");
	else writeFileSync(output, data);
	console.log(file, packages["node_modules/" + root].version, Buffer.byteLength(data), "bytes");
}
