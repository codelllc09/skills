import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync, writeFileSync, existsSync, symlinkSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { createHash } from "node:crypto";
import { run, scripts, bashOk } from "./helpers.mjs";

const linux = process.platform === "linux" && bashOk;
const dir = t => {
	const d = mkdtempSync(path.join(os.tmpdir(), "iso-evidence-"));
	t.after(() => rmSync(d, { recursive: true, force: true }));
	return d;
};
const digest = b => createHash("sha256").update(b).digest("hex");
const checker = path.join(scripts, "check-artifact.sh");
const verify = (file, src, ...opts) => run("bash", [checker, file, String(src.length), digest(src), ...opts], { timeout: 12000 });

test("a receipt requires complete bytes from the expected file", { skip: !linux }, (t) => {
	const file = path.join(dir(t), "a file");
	const bytes = Buffer.alloc(437665, 3);
	writeFileSync(file, bytes);
	assert.equal(verify(file, bytes).status, 0);
	symlinkSync(file, file + ".link");
	assert.equal(verify(file + ".link", bytes).status, 1);
	writeFileSync(file, bytes.subarray(0, 65536));
	assert.equal(verify(file, bytes).status, 1);
	writeFileSync(file, Buffer.alloc(bytes.length, 2));
	assert.equal(verify(file, bytes).status, 1);
});

test("PNG checks reject partial decoding and unexpected blank captures", {
	skip: !linux || !existsSync("/usr/bin/magick"),
}, (t) => {
	const d = dir(t);
	const file = path.join(d, "screen.png");
	const picture = kind => {
		const r = run("magick", ["-size", "128x80", kind, file], { cwd: d, env: { PATH: "/usr/bin:/bin", HOME: d } });
		assert.equal(r.status, 0, r.stderr);
		return readFileSync(file);
	};
	const valid = picture("gradient:");
	const ok = verify(file, valid, "128x80", "--nonuniform");
	assert.equal(ok.status, 0, ok.stdout + ok.stderr);
	assert.equal(verify(file, valid, "640x400").status, 1);
	const partial = valid.subarray(0, Math.floor(valid.length / 2));
	writeFileSync(file, partial);
	assert.equal(verify(file, partial, "128x80").status, 1);
	const flat = picture("xc:black");
	assert.equal(verify(file, flat, "128x80").status, 0, "blank is valid only if allowed by this test");
	assert.equal(verify(file, flat, "128x80", "--nonuniform").status, 1);
});

test("synthetic overlays preserve the base and detect a stale recovery without booting a VM", {
	skip: !linux || !existsSync("/usr/bin/qemu-io") || !existsSync("/usr/bin/qemu-img"),
}, (t) => {
	const cwd = dir(t);
	const opts = { cwd, env: { PATH: "/usr/bin:/bin", HOME: cwd }, timeout: 5000 };
	const image = (...args) => run("qemu-img", args, opts);
	const help = image("create", "--help");
	const backing = help.stdout.includes("-B BACKING_FMT") ? "-B" : "-F";
	const base = path.join(cwd, "base.raw");
	writeFileSync(base, Buffer.alloc(1024 * 1024, 0x35), { mode: 0o400 });
	const hash = digest(readFileSync(base));
	const make = file => {
		const r = image("create", "-q", "-f", "qcow2", "-b", base, backing, "raw", file);
		assert.equal(r.status, 0, r.stderr);
		const chain = JSON.parse(image("info", "--backing-chain", "--output=json", "-f", "qcow2", file).stdout);
		assert.deepEqual(chain.map(v => v.format), ["qcow2", "raw"]);
		assert.equal(chain[1].filename, base);
	};
	const compare = file => image("compare", "-q", "-f", "qcow2", "-F", "raw", file, base).status;
	make("during.qcow2");
	assert.equal(compare("during.qcow2"), 0);
	const changed = run("qemu-io", ["-f", "qcow2", "-c", "write -P 0x42 0 4096", "during.qcow2"], opts);
	assert.equal(changed.status, 0, changed.stderr);
	assert.equal(compare("during.qcow2"), 1, "reusing the dirty overlay must fail a recovery check");
	assert.equal(digest(readFileSync(base)), hash);
	make("after.qcow2");
	assert.equal(compare("after.qcow2"), 0);
	assert.equal(compare("during.qcow2"), 1, "keep the changed overlay available for diagnosis");
});

test("a receipt does not accept a symlinked parent", { skip: !linux }, (t) => {
	const root = dir(t);
	const bytes = Buffer.from("finished");
	writeFileSync(path.join(root, "result"), bytes);
	symlinkSync(root, path.join(root, "alias"));
	assert.equal(verify(path.join(root, "alias", "result"), bytes).status, 1);
});
