import assert from "node:assert/strict";
import path from "node:path";
import test from "node:test";
import { spawnSync } from "node:child_process";
import { root } from "../../helpers.mjs";

function suite(t, script) {
	const required = process.env.OFFICE_TESTS === "1" || process.env.GITHUB_ACTIONS === "true";
	const args = ["run", "--isolated", "--frozen", "--no-build", "--no-python-downloads",
		"--project", path.join(root, "skills/pptx"), "python", "-B", "-X", "utf8",
		path.join(import.meta.dirname, script)];
	const env = { ...process.env, PYTHONDONTWRITEBYTECODE: "1", PYTHONUTF8: "1" };
	if (!required) Object.assign(env, { UV_OFFLINE: "1", npm_config_offline: "true" });
	const r = spawnSync("uv", args, { env, timeout: 120000, encoding: "utf8" });
	if (!required && (r.error?.code === "ENOENT" || /ENOTCACHED|offline|not found in the cache/i.test(r.stderr))) {
		return t.skip("offline dependencies unavailable");
	}
	assert.ifError(r.error);
	assert.equal(r.status, 0, r.stdout + r.stderr);
}

test("pptx defense edits preserve originals and reject ambiguous text and stale caches",
	t => suite(t, "checks.py"));
test("pptx local edits, complex objects, picture inheritance and section order",
	t => suite(t, "round2.py"));
test("pptx default report retains zeroes, three rules, neutral text and editable charts",
	t => suite(t, "styles.py"));
test("pptx slide jumps, master bindings, timings and transitions survive reordering",
	t => suite(t, "navigation.py"));
test("pptx native chart families retain their axes, labels and editable data",
	t => suite(t, "charts.py"));
test("pptx font checks distinguish missing families, missing glyphs and rendered substitutions",
	t => suite(t, "typography.py"));
test("pptx connectors retain both targets, connection sites and arrows after editing",
	t => suite(t, "connectors.py"));
test("pptx native drawing appends free coordinates and connects existing shapes on just one slide",
	t => suite(t, "drawing.py"));
test("pptx lays out selected objects with fixed sizes and rejects insufficient space",
	t => suite(t, "layout.py"));
test("pptx traces connector paths, checks line order and moves only independent labels",
	t => suite(t, "routes.py"));
test("pptx resolves template layers and samples reference styles without old copy",
	t => suite(t, "templates.py"));
test("pptx checks inherited links, notes, image content, plot types and numeric IDs",
	t => suite(t, "integrity.py"));
test("pptx distinguishes planned edits, formatting drift and slide order",
	t => suite(t, "differences.py"));
test("pptx checks and renders disjoint local edits using original slide numbers",
	t => suite(t, "selection.py"));
test("pptx rejects ambiguous slide maps, accepts alternative prefixes and isolates inherited findings",
	t => suite(t, "compatibility.py"));
