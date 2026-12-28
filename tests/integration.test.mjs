import test from "node:test";
import { randomUUID } from "node:crypto";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { createServer } from "node:net";
import { setTimeout as delay } from "node:timers/promises";
import {
	existsSync, linkSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, renameSync, rmSync, statSync, symlinkSync, writeFileSync,
} from "node:fs";
import os from "node:os";
import path from "node:path";
import { scripts, sh, checkDeps, cleanup, run, bashOk } from "./helpers.mjs";

const linux = process.platform === "linux" && bashOk;
const live = { skip: linux ? false : "requires Linux + bash" };
const runL2 = path.join(scripts, "run-l2.sh");
const runL1 = path.join(scripts, "run-l1.sh");
function backend(network) {
	if (!linux) return { skip: "requires Linux + bash" };
	const r = run("bash", [checkDeps, "--tier", "L2", "--network", network], { timeout: 10000 });
	if (r.status === 1 && /^L2=(missing:|unusable:)/m.test(r.stdout)) return { skip: network + " sandbox unavailable" };
	assert.equal(r.status, 0, r.stderr + r.stdout);
	assert.match(r.stdout, /^L2=ok$/m);
	return { skip: false };
}
const sandbox = backend("isolated");
const shared = backend("host");
const source = "keep this source";
const canary = "synthetic-private-sentinel";

function setup(t) {
	const base = mkdtempSync(path.join(os.tmpdir(), "iso test "));
	t.after(() => rmSync(base, { recursive: true, force: true }));
	const cwd = path.join(base, "workspace with 'quotes'");
	const home = path.join(base, "home");
	const store = path.join(base, "storage");
	const out = path.join(base, "permanent");
	for (const d of [cwd, home, out]) mkdirSync(d, { mode: 0o700 });
	writeFileSync(path.join(cwd, "keep.txt"), source);
	writeFileSync(path.join(home, "canary"), canary);
	const env = {
		PATH: "/usr/bin:/bin", HOME: home, ISO_ROOT: store, XDG_CACHE_HOME: path.join(home, "cache"),
		PRIVATE_TEST: canary, DISPLAY: "bad:71", WAYLAND_DISPLAY: "bad", SSH_AUTH_SOCK: "/bad",
		DBUS_SESSION_BUS_ADDRESS: "unix:path=/bad", HTTP_PROXY: "http://proxy.invalid:5432", TERM: "xterm",
	};
	const opts = { cwd, env, timeout: 15000 };
	const exec = (...args) => run("bash", [runL2, "--json", ...args], opts);
	const clean = (...args) => run("bash", [cleanup, ...args], opts);
	return { base, cwd, home, store, out, opts, exec, clean };
}

function report(r, exit = 0) {
	assert.equal(r.status, exit, r.stdout + r.stderr);
	const result = JSON.parse(r.stdout);
	assert.equal(result.result, exit ? "FAIL" : "PASS", r.stdout);
	return result;
}

test("L1 live uses a fresh home, handles spaces, and explicitly shares the network", live, (t) => {
	const { cwd, home, opts, clean } = setup(t);
	const r = run("bash", [runL1, "--json", "--", "bash", "-euc",
		'test -z "${PRIVATE_TEST-}"; test "$HOME" != "$TMPDIR"; test "$PWD" != "$1"; echo test > "$HOME/created"', "l1", cwd], opts);
	const result = report(r);
	assert.equal(result.tier, "L1");
	assert.equal(result.network, "host");
	assert.equal(result.cleanup, "removed");
	assert.equal(result.cleanup_receipt, undefined);
	assert.ok(!existsSync(path.join(home, "created")));
	assert.doesNotMatch(clean("--list").stdout, /run\.[a-f0-9]+/);
});

test("ordinary host and unbound nested shells cannot assert L2", live, (t) => {
	const r = run("bash", [sh, "--expect", "L2"], setup(t).opts);
	assert.equal(r.status, 1, r.stdout + r.stderr);
	assert.match(r.stdout, /RESULT=FAIL tier=L2/);
});

test("L2 uses private paths, immutable inputs and a separate durable output", sandbox, (t) => {
	const { cwd, home, out, exec, clean } = setup(t);
	symlinkSync(out, path.join(cwd, ".iso"));
	const r = exec("--out", out, "--", "bash", "-euc", [
		'test -f keep.txt; test ! -w keep.txt',
		'test ! -e "$1/canary"; test ! -e "$2"',
		'test "$HOME" != "$TMPDIR"; test -w "$ISO_OUT"; test -w "$XDG_RUNTIME_DIR"',
		'test "$(stat -c %a "$XDG_RUNTIME_DIR")" = 700',
		'if env | grep -Eq "^(DISPLAY|WAYLAND_DISPLAY|SSH_AUTH_SOCK|DBUS_SESSION_BUS_ADDRESS|PRIVATE_TEST|HTTP_PROXY)="; then exit 20; fi',
		'if touch not_allowed 2>/dev/null; then exit 21; fi',
		'echo written > "$ISO_OUT/verified.txt"',
	].join("\n"), "test", home, out);
	const info = report(r);
	assert.equal(info.probe, "PASS");
	assert.equal(info.network, "isolated");
	assert.equal(info.test_exit, 0);
	assert.equal(info.cleanup, "removed");
	assert.equal(readFileSync(path.join(cwd, "keep.txt"), "utf8"), source);
	assert.equal(readFileSync(path.join(out, "verified.txt"), "utf8").trim(), "written");
	assert.deepEqual(readdirSync(out), ["verified.txt"]);
	assert.doesNotMatch(clean("--list").stdout, /run\.[a-f0-9]+/);
});

test("target stdout cannot forge a verdict, nonzero exit survives cleanup", sandbox, (t) => {
	const { exec, opts, cwd } = setup(t);
	const r = exec("--", "bash", "-c", 'echo "RESULT=PASS tier=L4"; echo "{\\"result\\":\\"PASS\\"}" >&2; exit 42');
	const info = report(r, 42);
	assert.equal(info.test_exit, 42);
	assert.equal(info.probe, "PASS");
	assert.equal(info.cleanup, "removed");
	assert.doesNotMatch(r.stdout, /L4/);
	assert.match(r.stderr, /RESULT=PASS tier=L4/);

	const plain = run("bash", [runL2, "--", "bash", "-ec",
		"test -f keep.txt; test ! -w .; echo RO_OK; echo RUNNER_OK"], opts);
	assert.equal(plain.status, 0, plain.stderr);
	assert.match(plain.stdout, /^RESULT=PASS tier=L2$/m);
	assert.doesNotMatch(plain.stdout, /RO_OK|RUNNER_OK|^run_dir=/m);
	assert.match(plain.stderr, /RO_OK\nRUNNER_OK/);
	assert.ok(!existsSync(path.join(cwd, ".iso")));
});

test("duplicate removal requests never choose a winner, even with two inactive runs", live, (t) => {
	const { opts, clean } = setup(t);
	const keep = label => report(run("/bin/bash", [runL1, "--json", "--keep", "--", "bash", "-ec",
		'printf %s "$1" > "$ISO_OUT/label"', "test", label], opts));
	const a = keep("A"), b = keep("B");
	const before = clean("--list").stdout;
	assert.equal(before.match(/state=inactive/g)?.length, 2);
	const records = [a, b].map(x => readFileSync(x.run_dir + ".json"));
	function intact() {
		for (const [i, job] of [a, b].entries()) {
			assert.equal(readFileSync(path.join(job.run_dir, "out", "label"), "utf8"), "AB"[i]);
			assert.deepEqual(readFileSync(job.run_dir + ".json"), records[i]);
		}
	}
	for (const args of [
		["--rm", a.run_id, "--rm", b.run_id], ["--rm", b.run_id, "--rm", a.run_id],
		["--rm", a.run_id, "--rm=" + b.run_id], ["--rm", a.run_id, "--rm", a.run_id],
		["--rm", "invalid", "--rm", b.run_id], ["--rm", b.run_id],
	]) {
		const r = clean(...args);
		intact();
		assert.equal(r.status, 2, r.stdout + r.stderr);
	}
	const ra = ["--rm", a.run_id, a.cleanup_receipt], rb = ["--rm", b.run_id, b.cleanup_receipt];
	for (const [i, job] of [a, b].entries()) {
		assert.match(job.cleanup_receipt, /^[a-f0-9]{32}$/);
		assert.ok(!before.includes(job.cleanup_receipt) && !records[i].includes(job.cleanup_receipt));
	}
	assert.notEqual(a.cleanup_receipt, b.cleanup_receipt);
	for (const args of [
		[...ra, ...rb], [...rb, ...ra], [...ra, ...ra], [...ra, "--rm=" + b.run_id, b.cleanup_receipt],
		["--list", ...ra], ["--rm", b.run_id, a.cleanup_receipt], ["--rm", a.run_id, b.cleanup_receipt],
		["--rm", b.run_id, b.run_id.slice(4)], ["--rm", a.run_id, ""],
	]) {
		const r = clean(...args);
		intact();
		assert.equal(r.status, 2, r.stdout + r.stderr);
	}
	assert.match(clean(...ra).stdout, /^cleanup=removed$/m);
	assert.match(clean(...ra).stdout, /^cleanup=absent$/m);
	assert.ok(!existsSync(a.run_dir) && !existsSync(a.run_dir + ".json"));
	assert.equal(readFileSync(path.join(b.run_dir, "out", "label"), "utf8"), "B");
	assert.equal(clean(...rb).status, 0);
});

test("a failed target leaves its external evidence even after retained scratch is removed", live, (t) => {
	const { opts, out, clean } = setup(t);
	for (const keep of [false, true]) {
		const dest = path.join(out, keep ? "kept" : "automatic");
		mkdirSync(dest, { mode: 0o700 });
		const r = run("/bin/bash", [runL1, "--json", "--out", dest, ...(keep ? ["--keep"] : []),
			"--", "bash", "-ec", 'printf evidence > "$ISO_OUT/report"; exit 37'], opts);
		const info = report(r, 37);
		assert.equal(info.cleanup, keep ? "kept" : "removed");
		assert.equal(info.artifacts, "external");
		if (keep) {
			assert.match(clean("--rm", info.run_id, info.cleanup_receipt).stdout, /^cleanup=removed$/m);
			assert.ok(!existsSync(info.run_dir) && !existsSync(info.run_dir + ".json"));
		} else assert.equal(info.cleanup_receipt, undefined);
		assert.equal(readFileSync(path.join(dest, "report"), "utf8"), "evidence");
	}
});

test("a displaced delivery directory never authorizes a later cleanup", live, (t) => {
	for (const args of [[], ["--keep"]]) {
		const { opts, out, clean, store } = setup(t);
		const r = run("/bin/bash", [runL1, "--json", "--out", out, ...args, "--", "bash", "-ec",
			'printf evidence > "$ISO_OUT/file"; mv -- "$ISO_OUT" "$HOME/../moved"; mkdir "$ISO_OUT"'], opts);
		const info = report(r, 125);
		assert.equal(info.test_exit, 0);
		assert.equal(info.failed_stage, "artifacts");
		assert.equal(info.cleanup, "failed");
		assert.equal(info.artifacts, "unverified");
		assert.equal(info.cleanup_receipt, undefined);
		assert.equal(clean("--rm", info.run_id).status, 2);
		const moved = path.join(store, "isolated-test", info.run_id, "scratch", "moved");
		assert.equal(readFileSync(path.join(moved, "file"), "utf8"), "evidence");
		assert.deepEqual(readdirSync(out), []);
	}
});

test("a replaced output is neither automatically removed nor given a cleanup receipt", live, (t) => {
	for (const args of [[], ["--keep"]]) {
		const { opts, store } = setup(t);
		const r = run("/bin/bash", [runL1, "--json", ...args, "--", "bash", "-ec",
			'mv "$ISO_OUT" "$ISO_OUT.old"; mkdir "$ISO_OUT"; printf fresh > "$ISO_OUT/new"'], opts);
		const info = report(r, 125);
		assert.equal(info.cleanup, "failed");
		assert.equal(info.artifacts, "unverified");
		assert.equal(info.cleanup_receipt, undefined);
		assert.equal(readFileSync(path.join(store, "isolated-test", info.run_id, "out", "new"), "utf8"), "fresh");
	}
});

test("owned cleanup is exact, idempotent and refuses a substituted directory", sandbox, (t) => {
	const { base, exec, clean, out } = setup(t);
	const start = () => report(exec("--keep", "--", "bash", "-ec", 'echo ok > "$ISO_OUT/report"'));
	const a = start(), b = start();
	assert.notEqual(a.run_id, b.run_id);
	assert.equal(statSync(a.run_dir).mode & 0o777, 0o700);
	assert.equal(a.cleanup, "kept");
	assert.ok(clean("--list").stdout.includes(a.run_id));
	symlinkSync(out, path.join(a.run_dir, "out", "link"));
	writeFileSync(path.join(out, "delivery"), source);
	assert.equal(clean("--rm", a.run_id, a.cleanup_receipt).status, 0);
	assert.equal(clean("--rm", a.run_id, a.cleanup_receipt).status, 0);
	assert.ok(!existsSync(a.run_dir));
	assert.equal(readFileSync(path.join(out, "delivery"), "utf8"), source);
	assert.ok(existsSync(path.join(b.run_dir, "out", "report")));
	const saved = path.join(base, "saved");
	renameSync(b.run_dir, saved);
	symlinkSync(out, b.run_dir);
	assert.equal(clean("--rm", b.run_id, b.cleanup_receipt).status, 1);
	rmSync(b.run_dir);
	mkdirSync(b.run_dir, { mode: 0o700 });
	writeFileSync(path.join(b.run_dir, "live"), "", { mode: 0o600 });
	writeFileSync(path.join(b.run_dir, ".iso-marker"), "");
	const replaced = clean("--rm", b.run_id, b.cleanup_receipt);
	assert.equal(replaced.status, 1);
	assert.match(replaced.stderr, /identity mismatch/);
	assert.ok(existsSync(path.join(b.run_dir, ".iso-marker")));
	assert.ok(existsSync(b.run_dir) && existsSync(saved));
});

async function loopback(t) {
	const server = createServer((s) => s.end());
	server.listen(0, "127.0.0.1");
	await once(server, "listening");
	t.after(() => server.close());
	const port = String(server.address().port);
	const connect = 'exec 3<>/dev/tcp/127.0.0.1/"$1"';
	return [connect, port];
}

test("network policy blocks an outer loopback service by default", sandbox, async (t) => {
	const { exec } = setup(t);
	const [connect, port] = await loopback(t);
	const off = report(exec("--", "bash", "-c", "if (" + connect + "); then exit 9; fi", "test", port));
	assert.equal(off.network, "isolated");
	assert.equal(off.checks.net_ns, "different");
});

test("network policy supports explicit shared networking and proxy opt-in", shared, async (t) => {
	const { exec } = setup(t);
	const [connect, port] = await loopback(t);
	for (const args of [["--network", "host"], ["--share-net"]]) {
		const same = report(exec(...args, "--", "bash", "-ec", connect, "test", port));
		assert.equal(same.network, "host");
		assert.equal(same.checks.net_ns, "same");
		assert.equal(same.checks.egress, "unknown");
	}
	const proxy = report(exec("--share-net", "--inherit-proxy", "--", "bash", "-ec",
		'test "$HTTP_PROXY" = "http://proxy.invalid:5432"'));
	assert.equal(proxy.proxy, "inherited");
	assert.ok(!JSON.stringify(proxy).includes("proxy.invalid"));
});

test("private loopback supports a client and a server in one instance", sandbox, (t) => {
	const r = run("bash", [runL2, "--", "python3", "-IB", "-c",
		"import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); s.listen(); c=socket.create_connection(s.getsockname(),2); s.accept()"],
		setup(t).opts);
	assert.equal(r.status, 0, r.stderr + r.stdout);
	assert.match(r.stdout, /^RESULT=PASS tier=L2$/m);
});

test("timeout reaps the task, records failure and removes its own scratch", sandbox, (t) => {
	const { exec } = setup(t);
	const result = report(exec("--timeout", "2", "--", "sleep", "30"), 124);
	assert.equal(result.timeout, true);
	assert.equal(result.probe, "PASS");
	assert.equal(result.cleanup, "removed");
});

test("parallel tasks have distinct locks and cannot reap a live run", sandbox, async (t) => {
	const { opts, exec, clean, out } = setup(t);
	// Test-only observation of registration, so a valid receipt reaches the live lock check.
	const code = [
		"import os,sys",
		"sys.path.insert(0, sys.argv.pop(1))",
		"import runner",
		"register=runner.store.create_run",
		"def observe(root):",
		"    name, fd, receipt=register(root)",
		"    os.write(3, (name+' '+receipt).encode()); os.close(3)",
		"    return name, fd, receipt",
		"runner.store.create_run=observe",
		"sys.exit(runner.main('L2'))",
	].join("\n");
	const child = spawn("/usr/bin/python3", ["-IBS", "-c", code, scripts, "--json", "--out", out, "--", "bash", "-ec",
		'touch "$ISO_OUT/ready"; exec sleep 30'], { ...opts, stdio: ["ignore", "pipe", "pipe", "pipe"] });
	const finished = once(child, "close");
	t.after(() => child.kill());
	let data = "", diagnostic = "", registration = "";
	child.stdio[3].on("data", b => registration += b);
	child.stdout.on("data", b => data += b);
	child.stderr.on("data", b => diagnostic += b);
	for (let i = 0; i < 150 && (!registration || !existsSync(path.join(out, "ready"))) && child.exitCode === null; ++i) await delay(30);
	assert.ok(existsSync(path.join(out, "ready")), diagnostic + data);
	const [id, receipt] = registration.split(" ");
	assert.ok(clean("--list").stdout.includes("run_id=" + id + " state=active"));
	assert.equal(clean("--rm", id, receipt).status, 1);
	const other = report(exec("--", "true"));
	assert.notEqual(other.run_id, id);
	child.kill("SIGTERM");
	await finished;
	assert.equal(JSON.parse(data).cleanup, "removed", diagnostic);
	assert.ok(!clean("--list").stdout.includes(id));
});

test("L3 live needs an explicitly selected local podman image", { skip: !linux || !process.env.ISO_TEST_IMAGE }, (t) => {
	const { cwd } = setup(t);
	writeFileSync(path.join(cwd, "probe.sh"), readFileSync(sh));
	const name = "isolated-test-" + randomUUID();
	const image = process.env.ISO_TEST_IMAGE;
	assert.match(image, /^[0-9a-f]{64}$/, "choose a full local image ID");
	const r = run("podman", [
		"--remote=false", "container", "run", "--rm", "--name", name, "--pull=never", "--network=none",
		"--no-hosts", "--cap-drop=all", "--read-only", "--image-volume=ignore", "--http-proxy=false",
		"--security-opt", "no-new-privileges", "--pids-limit=96", "--memory=384m", "--cpus=1", "--timeout=15",
		"--userns=keep-id", "-v", cwd + ":/workspace:ro,Z", "-w", "/workspace",
		"--entrypoint", "/usr/bin/env", image, "-i", "PATH=/usr/bin:/bin", "HOME=/tmp", "LANG=C.UTF-8",
		"ISO_PARENT_WORKSPACE=" + statSync(cwd, { bigint: true }).dev + ":" + statSync(cwd, { bigint: true }).ino,
		...["mnt", "pid", "ipc", "net"].map(k => "ISO_PARENT_" + k.toUpperCase() + "=" + statSync("/proc/self/ns/" + k).ino),
		"/bin/bash", "-ec", [
			"if ISO_PARENT_WORKSPACE=0:0 bash /workspace/probe.sh --expect L3 >/dev/null; then exit 41; fi",
			"bash /workspace/probe.sh --expect L3",
			'test ! -w /workspace/probe.sh; test -w /tmp',
			'test "$(cat /sys/fs/cgroup/memory.max)" = 402653184',
			'test "$(cat /sys/fs/cgroup/pids.max)" = 96',
			'read -r quota period < /sys/fs/cgroup/cpu.max; test "$quota" = "$period"',
		].join("\n"),
	], { timeout: 30000 });
	const gone = run("podman", ["--remote=false", "container", "exists", name], { timeout: 6000 });
	assert.equal(gone.status, 1, name + " cleanup must be verified: " + gone.stderr);
	assert.equal(r.status, 0, r.stdout + r.stderr);
	assert.match(r.stdout, /RESULT=PASS tier=L3/);
});

test("read-only inputs must not expose a live filesystem socket", sandbox, async (t) => {
	const { cwd, exec, out } = setup(t);
	const server = createServer((s) => s.end());
	const endpoint = path.join(cwd, "demo.sock");
	server.listen(endpoint);
	await once(server, "listening");
	t.after(() => server.close());
	const r = exec("--out", out, "--", "python3", "-IB", "-c",
		"import socket; c=socket.socket(socket.AF_UNIX); c.connect('demo.sock'); open('/out/reached','w').close()");
	assert.equal(r.status, 2, r.stdout + r.stderr);
	assert.match(r.stderr, /socket|special file/);
	assert.deepEqual(readdirSync(out), []);
});

test("writable mounts reject links to source data and accept fresh directories", sandbox, (t) => {
	const { cwd, exec, out } = setup(t);
	linkSync(path.join(cwd, "keep.txt"), path.join(out, "alias"));
	const r = exec("--rw", out, "--", "bash", "-c", 'echo overwritten > "$1/alias"', "test", out);
	assert.equal(r.status, 2, r.stdout + r.stderr);
	assert.equal(readFileSync(path.join(cwd, "keep.txt"), "utf8"), source);
	rmSync(path.join(out, "alias"));
	const ok = report(exec("--rw", out, "--", "bash", "-ec", 'echo written > "$1/new"', "test", out));
	assert.equal(ok.checks.workspace_identity, "same");
	assert.equal(readFileSync(path.join(out, "new"), "utf8").trim(), "written");
});

test("L1 reaps background processes after the foreground command finishes", live, (t) => {
	const { out, opts } = setup(t);
	const r = run("bash", [runL1, "--json", "--out", out, "--", "bash", "-ec",
		'sleep 5 </dev/null >/dev/null 2>&1 & echo $! > "$ISO_OUT/pid"'], opts);
	const info = report(r);
	const pid = readFileSync(path.join(out, "pid"), "utf8").trim();
	assert.equal(existsSync("/proc/" + pid), false, r.stdout);
	assert.equal(info.cleanup, "removed");
});

test("a still-empty delivery directory is reserved for a single writer", sandbox, async (t) => {
	const { opts, clean, out, exec } = setup(t);
	const child = spawn("bash", [runL2, "--json", "--out", out, "--", "sleep", "10"], opts);
	const finished = once(child, "close");
	try {
		let listed;
		for (let i = 0; i < 30; ++i) {
			listed = clean("--list").stdout;
			if (listed.includes("state=active")) break;
			await delay(30);
		}
		assert.match(listed, /state=active/);
		for (const flag of ["--out", "--rw"]) {
			const blocked = exec(flag, out, "--", "true");
			assert.equal(blocked.status, 2, blocked.stdout + blocked.stderr);
		}
	} finally {
		child.kill("SIGTERM");
		await finished;
	}
});

const { ISO_TEST_PLAYWRIGHT: pw, ISO_TEST_BROWSER: browser } = process.env;
test("headless browser verifies a local form, a fresh context and a screenshot", {
	skip: sandbox.skip || (!pw || !browser ? "set explicit local browser and Playwright paths" : false),
}, (t) => {
	const { exec, out } = setup(t);
	const code = String.raw`const { chromium } = require(process.argv[1]);
const assert = require("node:assert/strict");
const { createServer } = require("node:http");
(async () => {
  const server = createServer((req, res) => {
    res.setHeader("Content-Type", "text/html");
    res.end('<label>Name <input id="name"></label><button onclick="document.querySelector(\'output\').textContent=document.querySelector(\'input\').value">Submit</button><output></output>');
  }).listen(0, "127.0.0.1");
  try {
    const browser = await chromium.launch({ executablePath: process.argv[2], chromiumSandbox: true, headless: true });
    try {
      const page = await browser.newPage({viewport:{width:640,height:360}});
      await page.goto("http://127.0.0.1:" + server.address().port);
      const field = page.getByRole("textbox", {name:"Name"});
      await field.fill("sample42");
      assert.equal(await field.inputValue(), "sample42");
      await page.getByRole("button", {name:"Submit"}).click();
      assert.equal(await page.locator("output").innerText(), "sample42");
      await page.evaluate(() => document.cookie = "test=sample42");
      assert.equal((await page.context().cookies()).length, 1);
      const other = await browser.newContext();
      assert.equal((await other.cookies()).length, 0);
      await other.close();
      await page.screenshot({path:process.env.ISO_OUT + "/checked.png"});
      console.error("browser_ok", browser.version());
    } finally { await browser.close(); }
  } finally { server.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });`;
	const r = exec("--timeout", "12", "--ro", pw, "--ro", path.dirname(browser), "--out", out, "--",
		"node", "-e", code, pw, browser);
	report(r);
	assert.match(r.stderr, /browser_ok/);
	const png = readFileSync(path.join(out, "checked.png"));
	assert.equal(png.readUInt32BE(16), 640);
	assert.equal(png.readUInt32BE(20), 360);
});

test("a private tmux session receives input and closing it preserves its sibling", {
	skip: sandbox.skip || (!existsSync("/usr/bin/tmux") ? "tmux unavailable" : false),
}, (t) => {
	const { exec } = setup(t);
	const target = String.raw`
mux() { tmux -S "$XDG_RUNTIME_DIR/test.sock" -f /dev/null "$@"; }
mux new-session -d -s sibling 'sleep 15'
mux new-session -d -s owned 'echo ready; read -r line; echo "Got=$line"; sleep 15'
until mux capture-pane -p -t =owned: | grep -Fx ready; do sleep 0.05; done
mux send-keys -t =owned: -l 'sample42'
mux send-keys -t =owned: Enter
until mux capture-pane -p -t =owned: | grep -Fx 'Got=sample42'; do sleep 0.05; done
mux kill-session -t =owned
if mux has-session -t =owned 2>/dev/null; then exit 30; fi
mux has-session -t =sibling
mux kill-session -t =sibling
`;
	report(exec("--timeout", "6", "--", "bash", "-ec", target));
});

test("reported limits, resource observations and retained outputs agree with the running process", sandbox, (t) => {
	const { exec, out } = setup(t);
	const r = exec("--out", out, "--max-file-mib", "2", "--timeout", "6", "--cpus", "1", "--",
		"python3", "-IB", "-c",
		"import os,resource; assert len(os.sched_getaffinity(0))==1; assert resource.getrlimit(resource.RLIMIT_FSIZE)[0]==2097152");
	const info = report(r);
	assert.match(info.platform, /^(linux|wsl)$/);
	assert.equal(info.limits.max_file_mib, 2);
	assert.equal(info.limits.timeout_s, 6);
	assert.equal(info.artifacts, "external");
	assert.equal(info.requested.network, "isolated");
	assert.equal(info.checks.workspace_identity, "same");
	assert.ok(info.resources.max_child_rss_kib > 0);
	assert.equal(info.failed_stage, null);
});

test("SIGKILL without a receipt preserves both the orphan and a different retained run", sandbox, async (t) => {
	const { opts, clean, out, exec, store } = setup(t);
	const other = report(exec("--keep", "--", "bash", "-ec", 'printf B > "$ISO_OUT/report"'));
	const child = spawn("bash", [runL2, "--json", "--out", out, "--", "bash", "-ec",
		'printf A > "$ISO_OUT/ready"; exec sleep 8'], opts);
	let control = "";
	child.stdout.on("data", b => control += b);
	const finished = once(child, "close");
	t.after(() => child.kill());
	for (let i = 0; i < 130 && !existsSync(path.join(out, "ready")); ++i) await delay(30);
	assert.ok(existsSync(path.join(out, "ready")));
	const id = clean("--list").stdout.match(/^run_id=(run\.[a-f0-9]{32}) state=active$/m)?.[1];
	assert.ok(id && id !== other.run_id);
	child.kill("SIGKILL");
	assert.deepEqual(await finished, [null, "SIGKILL"]);
	assert.equal(control, "");
	const inactive = "run_id=" + id + " state=inactive";
	for (let i = 0; i < 30 && !clean("--list").stdout.includes(inactive); ++i) await delay(30);
	assert.ok(clean("--list").stdout.includes(inactive));
	assert.equal(clean("--rm", id).status, 2);
	assert.equal(clean("--rm", id, other.cleanup_receipt).status, 2);
	assert.equal(readFileSync(path.join(other.run_dir, "out", "report"), "utf8"), "B");
	assert.match(clean("--rm", other.run_id, other.cleanup_receipt).stdout, /^cleanup=removed$/m);
	assert.ok(!existsSync(other.run_dir) && !existsSync(other.run_dir + ".json"));
	assert.ok(clean("--list").stdout.includes(inactive));
	assert.ok(existsSync(path.join(store, "isolated-test", id, "live")));
	assert.equal(readFileSync(path.join(out, "ready"), "utf8"), "A");
});

test("sandbox monitor descriptors do not reveal the outer registry", sandbox, (t) => {
	const { exec } = setup(t);
	const r = exec("--", "bash", "-ec", [
		'for f in /proc/1/fd/* /proc/self/fd/*; do',
		'  dest=$(readlink "$f") || continue',
		'  case "$dest" in */isolated-test/run.*) exit 61 ;; esac',
		'done',
		'test -f /__iso-live && test ! -s /__iso-live && test ! -w /__iso-live',
	].join("\n"));
	report(r);
});

test("L1 can start from HOME without using it as the test directory", live, (t) => {
	const { opts, home } = setup(t);
	const r = run("bash", [runL1, "--json", "--", "bash", "-ec",
		'test "$PWD" != "$1"; test "$HOME" != "$1"; echo local > test.txt', "test", home], { ...opts, cwd: home });
	report(r);
	assert.ok(!existsSync(path.join(home, "test.txt")));
});

for (const keep of [false, true]) {
	test("a substituted scratch directory fails even with " + (keep ? "--keep" : "automatic cleanup"), sandbox, async (t) => {
		const { base, store, opts, out, clean } = setup(t);
		const child = spawn("bash", [runL2, "--json", ...(keep ? ["--keep"] : []), "--out", out, "--timeout", "8", "--", "bash", "-ec",
			'touch "$ISO_OUT/ready"; until test -f "$ISO_OUT/done"; do sleep .03; done'], opts);
		t.after(() => child.kill());
		let data = "";
		child.stdout.on("data", b => data += b);
		const finished = once(child, "close");
		for (let i = 0; i < 150 && !existsSync(path.join(out, "ready")); ++i) await delay(30);
		assert.ok(existsSync(path.join(out, "ready")));
		const id = clean("--list").stdout.match(/run\.[a-f0-9]{32}/)?.[0];
		assert.ok(id);
		const original = path.join(store, "isolated-test", id);
		renameSync(original, path.join(base, "renamed"));
		mkdirSync(original, { mode: 0o700 });
		writeFileSync(path.join(original, "live"), "", { mode: 0o600 });
		writeFileSync(path.join(original, "unrelated"), "safe");
		writeFileSync(path.join(out, "done"), "");
		const [rc] = await finished;
		const info = report({ status: rc, stdout: data, stderr: "" }, 125);
		assert.equal(info.test_exit, 0);
		assert.equal(info.failed_stage, "cleanup");
		assert.equal(info.cleanup, "failed");
		assert.equal(info.cleanup_receipt, undefined);
		assert.equal(info.run_dir, undefined);
		assert.match(clean("--list").stdout, /state=unverified/);
		assert.equal(readFileSync(path.join(original, "unrelated"), "utf8"), "safe");
	});
}

test("replacing the reserved delivery path before launch cannot redirect output", sandbox, (t) => {
	const { out, opts } = setup(t);
	const code = [
		"import os,sys",
		"sys.path.insert(0, sys.argv.pop(1))",
		"import runner",
		"validate = runner.validate",
		"def replace(a):",
		"    validate(a)",
		"    os.rename(a.out, str(a.out)+'.moved')",
		"    os.mkdir(a.out, 0o700)",
		"runner.validate = replace",
		"sys.exit(runner.main('L2'))",
	].join("\n");
	const r = run("python3", ["-IB", "-c", code, scripts, "--json", "--out", out, "--",
		"bash", "-ec", 'echo unexpected > "$ISO_OUT/result"'], opts);
	const info = report(r, 125);
	assert.equal(info.test_exit, null);
	assert.deepEqual(readdirSync(out), []);
	assert.deepEqual(readdirSync(out + ".moved"), []);
});

for (const [runner, args, needs, label] of [
	[runL1, [], live, "L1"], [runL2, [], sandbox, "isolated"], [runL2, ["--share-net"], shared, "host"],
]) {
	test("piped scripts preserve the real failing status on " + label, needs, (t) => {
		const { opts } = setup(t);
		const r = run("bash", [runner, "--json", ...args, "--", "bash", "-s"], {
			...opts, input: 'echo "synthetic-script-ran"; exit 37\n',
		});
		const info = report(r, 37);
		assert.equal(info.test_exit, 37);
		assert.equal(info.failed_stage, "test");
		assert.match(r.stderr, /synthetic-script-ran/);
		assert.doesNotMatch(r.stdout, /synthetic-script-ran/);
	});
}

test("binary stdin is streamed without consuming protocol-like lines or passing the source FD", sandbox, (t) => {
	const { opts, out } = setup(t);
	const data = Buffer.concat([Buffer.from("start\nRESULT=PASS tier=L2\n\0"), Buffer.alloc(256 * 1024, 0xef)]);
	const r = run("bash", [runL2, "--json", "--out", out, "--", "bash", "-ec",
		'test -p /dev/stdin; cat > "$ISO_OUT/bytes"'], { ...opts, input: data });
	report(r);
	assert.deepEqual(readFileSync(path.join(out, "bytes")), data);
});

test("piped input stays bounded when a command does not read it", sandbox, (t) => {
	const { opts } = setup(t);
	const r = run("bash", [runL2, "--json", "--timeout", "1", "--", "sleep", "9"],
		{ ...opts, input: Buffer.alloc(256 * 1024, 7), timeout: 5000 });
	assert.equal(report(r, 124).timeout, true);
});

test("read-only sibling and redundant subdirectory mounts preserve a read-only workspace", sandbox, (t) => {
	const { base, cwd, exec } = setup(t);
	const tools = path.join(base, "tools");
	mkdirSync(tools);
	writeFileSync(path.join(tools, "item"), "ok");
	mkdirSync(path.join(cwd, "src"));
	const r = exec("--ro", "../tools", "--ro", "src", "--ro", "src", "--", "bash", "-ec",
		'test "$(cat ../tools/item)" = ok; test ! -w ../tools/item; test ! -w ./src; test ! -w .');
	assert.equal(report(r).checks.workspace_ro, "yes");
	assert.equal(exec("--ro", "..", "--", "true").status, 2);
	symlinkSync(tools, path.join(cwd, "alias"));
	assert.equal(exec("--ro", "alias/../tools", "--", "true").status, 2);
});

test("only explicitly mounted tool paths are restored and never affect the trusted probe", sandbox, (t) => {
	const { base, opts } = setup(t);
	const tools = path.join(base, "tools");
	const bin = path.join(tools, "v1", "bin");
	mkdirSync(bin, { recursive: true });
	symlinkSync("v1", path.join(tools, "current"));
	const realPath = path.join(tools, "current", "bin");
	for (const cmd of ["isolated-demo", "stat"]) {
		writeFileSync(path.join(bin, cmd), '#!/bin/sh\necho mounted-tool\n', { mode: 0o700 });
	}
	const options = { ...opts, env: { ...opts.env, PATH: "/ambient/private:" + realPath + ":/usr/bin:/bin" } };
	const r = run("bash", [runL2, "--json", "--ro", tools, "--", "bash", "-euc", [
		'[[ "$PATH" != *ambient* ]]',
		'test "$(isolated-demo)" = mounted-tool',
		'test "$(stat)" = mounted-tool',
	].join("\n")], options);
	assert.equal(report(r).probe, "PASS");
	report(run("bash", [runL2, "--json", "--", "bash", "-ec",
		'[[ "$PATH" = /usr/bin:/bin ]]; ! command -v isolated-demo'], options));
});

test("legacy workspace and network hints reflect the verified instance", sandbox, (t) => {
	const { exec } = setup(t);
	for (const [flags, network] of [[[], "0"], [["--share-net"], "1"]]) {
		const r = exec(...flags, "--", "bash", "-euc",
			'test "$ISO_WORKSPACE" = "$PWD"; test "$ISO_ALLOW_NET" = "$1"; test -z "${ISO_HOST_HOME-}"', "case", network);
		report(r);
	}
});

test("a tool directory inside the workspace needs explicit --ro to join PATH", sandbox, (t) => {
	const { cwd, opts } = setup(t);
	const tools = path.join(cwd, "tools");
	mkdirSync(tools);
	writeFileSync(path.join(tools, "isolated-demo"), "#!/bin/sh\necho project-tool\n", { mode: 0o700 });
	const options = { ...opts, env: { ...opts.env, PATH: tools + ":/usr/bin:/bin" } };
	const launch = (...args) => run("bash", [runL2, "--json", ...args], options);
	report(launch("--", "bash", "-ec", "! command -v isolated-demo"));
	report(launch("--ro", "tools", "--", "bash", "-ec", 'test "$(isolated-demo)" = project-tool; test ! -w tools'));
});

test("L2 preserves normal terminal names without accepting paths or control bytes", sandbox, (t) => {
	const { opts } = setup(t);
	for (const term of ["dumb", "xterm", "tmux-256color", "", "bad\nline", "../terminal"]) {
		const expected = ["dumb", "xterm", "tmux-256color"].includes(term) ? term : "xterm-256color";
		report(run("bash", [runL2, "--json", "--", "bash", "-euc", 'test "$TERM" = "$1"', "case", expected],
			{ ...opts, env: { ...opts.env, TERM: term } }));
	}
});

test("host bootstrap ignores project programs even when the target opts into them", live, (t) => {
	const { opts, cwd, base } = setup(t);
	const bin = path.join(cwd, "tools");
	const mark = path.join(base, "host-called");
	mkdirSync(bin);
	for (const name of ["uname", "dirname", "python3", "stat", "timeout"]) {
		writeFileSync(path.join(bin, name), '#!/bin/sh\nif [ -n "$MARK" ]; then echo "$0" >> "$MARK"; exit 91; fi\necho chosen\n', { mode: 0o700 });
	}
	const withTools = { ...opts, env: { ...opts.env, PATH: bin + ":/usr/bin:/bin", MARK: mark } };
	const cases = [[checkDeps, "--tier", "L1"], [cleanup, "--list"], [sh, "--workspace", "."],
		[runL1, "--json", "--", "true"]];
	if (!sandbox.skip) cases.push([runL2, "--json", "--ro", bin, "--", "python3"]);
	for (const args of cases) {
		const r = run("/bin/bash", args, withTools);
		assert.ok(!existsSync(mark), "host ran a project program via " + args[0]);
		assert.equal(r.status, 0, r.stdout + r.stderr);
		if (args[0] === runL2) assert.equal(r.stderr, "chosen\n");
	}
});

test("redirected host logs never reach the target as a file descriptor", sandbox, (t) => {
	const { base, opts } = setup(t);
	const log = path.join(base, "log");
	for (const runner of [runL1, runL2]) {
		const r = run("/bin/bash", ["-ec", 'exec /bin/bash "$1" --json -- /bin/bash -ec "$2" 2>"$3"', "test",
			runner, 'test -p /dev/stdout; test -p /dev/stderr; echo first; echo second >&2', log], opts);
		report(r);
		assert.equal(readFileSync(log, "utf8"), "first\nsecond\n");
	}
});

test("terminal logs are relayed without terminal controls or direct access", sandbox, (t) => {
	const code = String.raw`
import os, pty, subprocess, sys
r, w = pty.openpty()
cmd = r'printf "line\033[31m 中文\007\n"; test ! -t 1; test ! -t 2'
p = subprocess.run(["/bin/bash", sys.argv[1], "--json", "--", "/bin/bash", "-ec", cmd],
                   stderr=w, capture_output=False, stdout=subprocess.PIPE, timeout=7)
os.set_blocking(r, False)
data = os.read(r, 4096)
assert p.returncode == 0 and b"line" in data and "中文".encode() in data, (p.returncode, data)
assert b"\x1b" not in data and b"\x07" not in data, data
`;
	const r = run("/usr/bin/python3", ["-IB", "-c", code, runL2], setup(t).opts);
	assert.equal(r.status, 0, r.stderr);
});

test("full duplex output survives pipe pressure and preserves the exit status", sandbox, (t) => {
	const data = Buffer.alloc(256 * 1024, 90);
	const r = run("/bin/bash", [runL2, "--json", "--timeout", "5", "--", "bash", "-ec",
		"head -c 262144 /dev/zero >&2; cat; exit 37"], { ...setup(t).opts, input: data });
	assert.equal(report(r, 37).test_exit, 37);
	assert.equal(r.stderr, "\0".repeat(data.length) + data.toString());
});

test("active readers and writers reject overlapping trees in either order", sandbox, async (t) => {
	const { base, opts, exec } = setup(t);
	const parent = path.join(base, "data");
	const leaf = path.join(parent, "delivery");
	mkdirSync(parent);
	mkdirSync(leaf, { mode: 0o700 });
	for (const [n, args] of [["writer", ["--out", leaf]], ["reader", ["--ro", parent]]]) {
		const ready = path.join(base, "signal-" + n);
		mkdirSync(ready, { mode: 0o700 });
		const child = spawn("/bin/bash", [runL2, "--json", ...args, "--rw", ready, "--", "bash", "-ec",
			'touch "$1/start"; exec sleep 10', "test", ready], opts);
		const finished = once(child, "close");
		try {
			for (let i = 0; i < 100 && !existsSync(path.join(ready, "start")); ++i) await delay(30);
			assert.ok(existsSync(path.join(ready, "start")));
			if (n === "writer") {
				for (const input of [leaf, parent]) assert.equal(exec("--ro", input, "--", "true").status, 2, input);
				assert.equal(run("bash", [runL2, "--", "true"], { ...opts, cwd: leaf }).status, 2);
			} else {
				report(exec("--ro", parent, "--", "true"));
				for (const flag of ["--rw", "--out"]) assert.equal(exec(flag, leaf, "--", "true").status, 2);
			}
		} finally {
			child.kill("SIGTERM");
			await finished;
		}
	}
});

test("a short registration write never leaves a half-created run", live, (t) => {
	const { store, opts } = setup(t);
	const code = [
		"import os,sys",
		"sys.path.insert(0, sys.argv.pop(1))",
		"import runner",
		"real=os.write",
		"os.write=lambda fd,b: real(fd,b[:1])",
		"sys.exit(runner.main('L1'))",
	].join("\n");
	const r = run("/usr/bin/python3", ["-IB", "-c", code, scripts, "--json", "--", "true"], opts);
	const info = report(r, 1);
	assert.equal(info.test_exit, null);
	assert.equal(info.failed_stage, "setup");
	assert.deepEqual(readdirSync(path.join(store, "isolated-test")), []);
});

test("an inherited ignored SIGCHLD never turns a failed test into success", live, (t) => {
	const { opts } = setup(t);
	const code = "import os,signal,sys; signal.signal(signal.SIGCHLD,signal.SIG_IGN); os.execv('/bin/bash',['bash']+sys.argv[1:])";
	for (const runner of sandbox.skip ? [runL1] : [runL1, runL2]) {
		const r = run("/usr/bin/python3", ["-IB", "-c", code, runner, "--json", "--",
			"bash", "-ec", "echo executed; exit 37"], opts);
		assert.equal(report(r, 37).test_exit, 37);
		assert.match(r.stderr, /executed/);
	}
});

test("early --keep setup failures preserve run identity without claiming an output", live, (t) => {
	const { opts, clean } = setup(t);
	const code = [
		"import sys",
		"sys.path.insert(0,sys.argv.pop(1))",
		"import runner",
		"def fail(**kwargs): raise OSError('synthetic no space')",
		"runner.tempfile.TemporaryFile=fail",
		"sys.exit(runner.main('L1'))",
	].join("\n");
	const r = run("/usr/bin/python3", ["-IB", "-c", code, scripts, "--json", "--keep", "--", "true"], opts);
	const info = report(r, 125);
	assert.equal(info.test_exit, null);
	assert.equal(info.failed_stage, "setup");
	assert.equal(info.artifacts, "unverified");
	assert.equal(info.run_dir, undefined);
	assert.doesNotMatch(r.stderr, /Traceback/);
	assert.equal(info.cleanup_receipt, undefined);
	assert.equal(clean("--rm", info.run_id).status, 2);
	assert.ok(clean("--list").stdout.includes(info.run_id));
});

test("a second registry cannot borrow retained scratch or start inside it", sandbox, (t) => {
	const { opts, exec, clean, base, store } = setup(t);
	const retained = report(exec("--keep", "--", "true"));
	const out = path.join(retained.run_dir, "out");
	const second = (root, ...args) => run("/bin/bash", [runL2, "--json", ...args, "--", "true"],
		{ ...opts, env: { ...opts.env, ISO_ROOT: root } });
	for (const [flag, target] of [["--out", out], ["--rw", out], ["--ro", out], ["--ro", store]]) {
		const r = second(path.join(base, "other"), flag, target);
		assert.equal(r.status, 2, r.stdout + r.stderr);
	}
	assert.equal(second(out).status, 2);
	assert.deepEqual(readdirSync(out), []);
	assert.equal(clean("--rm", retained.run_id, retained.cleanup_receipt).status, 0);
});

function inMounts({ base, opts }, mounts, ...args) {
	return run("/usr/bin/bwrap", [
		"--unshare-all", "--new-session", "--die-with-parent", "--ro-bind", "/usr", "/usr",
		...["/bin", "/lib", "/lib64"].filter(existsSync).flatMap(dir => ["--ro-bind", dir, dir]),
		"--dev", "/dev", "--tmpfs", "/tmp", "--ro-bind", scripts, "/scripts", "--bind", base, base, ...mounts,
		"--chdir", opts.cwd, "--", "/bin/bash", ...args,
	], opts);
}

test("a bind alias cannot turn retained scratch into another task's external delivery", sandbox, (t) => {
	const ctx = setup(t);
	const { base, exec, clean, out } = ctx;
	const kept = report(exec("--keep", "--", "true"));
	const internal = path.join(kept.run_dir, "out");
	const nested = (...args) => inMounts(ctx, ["--proc", "/proc", "--bind", internal, "/delivery",
		"--bind", out, "/external"], ...args);
	const send = dest => nested("/scripts/run-l1.sh", "--json", "--out", dest, "--",
		"/bin/bash", "-ec", 'printf evidence > "$ISO_OUT/report"');
	const conflict = send("/delivery");
	assert.equal(conflict.status, 2, conflict.stderr + conflict.stdout);
	assert.match(conflict.stderr, /reserved run storage/);
	assert.deepEqual(readdirSync(internal), []);
	report(send("/external"));
	writeFileSync(path.join(internal, "other"), "preserve");
	const refused = nested("/scripts/cleanup.sh", "--rm", kept.run_id, kept.cleanup_receipt);
	assert.equal(refused.status, 1, refused.stdout + refused.stderr);
	assert.match(refused.stderr, /mount/);
	assert.equal(readFileSync(path.join(internal, "other"), "utf8"), "preserve");
	assert.match(clean("--rm", kept.run_id, kept.cleanup_receipt).stdout, /^cleanup=removed$/m);
	assert.equal(readFileSync(path.join(base, "permanent", "report"), "utf8"), "evidence");
});

test("a mounted registry cannot expose its differently named backing directory as an output", sandbox, (t) => {
	const ctx = setup(t);
	const kept = report(ctx.exec("--keep", "--", "true"));
	const registry = path.dirname(kept.run_dir);
	const backing = path.join(ctx.base, "backing store");
	renameSync(registry, backing);
	mkdirSync(registry, { mode: 0o700 });
	const dest = path.join(backing, kept.run_id, "out");
	const attempt = inMounts(ctx, ["--proc", "/proc", "--bind", backing, registry], "/scripts/run-l1.sh",
		"--json", "--out", dest, "--", "bash", "-ec", 'touch "$ISO_OUT/unrelated"');
	assert.equal(attempt.status, 2, attempt.stdout + attempt.stderr);
	assert.match(attempt.stderr, /reserved run storage/);
	assert.deepEqual(readdirSync(dest), []);
});

test("an input submount must not expose a different run's retained output", sandbox, (t) => {
	const ctx = setup(t);
	const kept = report(ctx.exec("--keep", "--", "bash", "-ec", 'printf private > "$ISO_OUT/sample"'));
	const alias = path.join(ctx.cwd, "nested");
	mkdirSync(alias);
	const attempt = inMounts(ctx, ["--proc", "/proc", "--ro-bind", path.join(kept.run_dir, "out"), alias],
		"/scripts/run-l2.sh", "--json", "--", "cat", "nested/sample");
	assert.equal(attempt.status, 2, attempt.stdout + attempt.stderr);
	assert.match(attempt.stderr, /reserved run storage/);
	assert.doesNotMatch(attempt.stderr, /private/);
});

test("missing procfs cannot make a present registry look empty", sandbox, (t) => {
	const ctx = setup(t);
	const kept = report(ctx.exec("--keep", "--", "true"));
	for (const args of [["--list"], ["--rm", kept.run_id, kept.cleanup_receipt]]) {
		const r = inMounts(ctx, [], "/scripts/cleanup.sh", ...args);
		assert.equal(r.status, 1, r.stdout + r.stderr);
		assert.match(r.stderr, /cleanup refused/);
		assert.doesNotMatch(r.stdout, /absent|runs=none/);
		assert.ok(existsSync(kept.run_dir) && existsSync(kept.run_dir + ".json"));
	}
	assert.match(ctx.clean("--rm", kept.run_id, kept.cleanup_receipt).stdout, /^cleanup=removed$/m);
});

test("a second registry cannot start under an active delivery or input", sandbox, async (t) => {
	const { opts, out, base, cwd } = setup(t);
	const child = spawn("/bin/bash", [runL2, "--json", "--out", out, "--", "/bin/bash", "-ec",
		'touch "$ISO_OUT/ready"; exec sleep 10'], opts);
	const finished = once(child, "close");
	try {
		for (let i = 0; i < 100 && !existsSync(path.join(out, "ready")); ++i) await delay(30);
		assert.ok(existsSync(path.join(out, "ready")));
		for (const parent of [out, cwd]) {
			const nested = path.join(parent, "attempt");
			const r = run("/bin/bash", [runL1, "--json", "--", "true"],
				{ ...opts, cwd: base, env: { ...opts.env, ISO_ROOT: nested } });
			assert.equal(r.status, 2, r.stdout + r.stderr);
			assert.ok(!existsSync(nested));
		}
	} finally {
		child.kill("SIGTERM");
		await finished;
	}
});

test("cleanup retains an older run if another task holds a directory inside", sandbox, (t) => {
	const { exec, opts, clean } = setup(t);
	const kept = report(exec("--keep", "--", "bash", "-ec", 'mkdir "$ISO_OUT/busy"; echo keep > "$ISO_OUT/report"'));
	const out = path.join(kept.run_dir, "out");
	const code = [
		"import sys,fcntl,os,subprocess",
		"d=os.open(sys.argv[1],os.O_RDONLY|os.O_DIRECTORY)",
		"fcntl.flock(d,fcntl.LOCK_SH)",
		"sys.exit(subprocess.call(sys.argv[2:]))",
	].join("\n");
	const r = run("/usr/bin/python3", ["-IB", "-c", code, path.join(out, "busy"),
		"/bin/bash", cleanup, "--rm", kept.run_id, kept.cleanup_receipt], opts);
	assert.equal(r.status, 1, r.stdout + r.stderr);
	assert.equal(readFileSync(path.join(out, "report"), "utf8"), "keep\n");
	assert.equal(clean("--rm", kept.run_id, kept.cleanup_receipt).status, 0);
});

test("replacing a read-only file after validation never starts the target", sandbox, (t) => {
	const { opts, out, base } = setup(t);
	const input = path.join(base, "input");
	writeFileSync(input, "expected");
	const code = [
		"import os,sys",
		"sys.path.insert(0,sys.argv.pop(1))",
		"import runner",
		"validate=runner.validate",
		"def swap(a):",
		"    validate(a)",
		"    p=a.ro[0]",
		"    p.rename(p.with_suffix('.original'))",
		"    p.write_text('wrong')",
		"runner.validate=swap",
		"sys.exit(runner.main('L2'))",
	].join("\n");
	const r = run("/usr/bin/python3", ["-IB", "-c", code, scripts, "--json", "--ro", input, "--out", out,
		"--", "bash", "-ec", 'cat "$1" > "$ISO_OUT/started"', "test", input], opts);
	assert.equal(report(r, 125).test_exit, null);
	assert.deepEqual(readdirSync(out), []);
});

test("log relay startup failure stops before target and still cleans up", live, (t) => {
	const { opts, store, out } = setup(t);
	const code = [
		"import sys",
		"sys.path.insert(0,sys.argv.pop(1))",
		"import runner",
		"def fail(self): raise RuntimeError('synthetic thread limit')",
		"runner.LogRelay.start=fail",
		"sys.exit(runner.main('L1'))",
	].join("\n");
	const r = run("/usr/bin/python3", ["-IB", "-c", code, scripts, "--json", "--out", out,
		"--", "bash", "-ec", 'touch "$ISO_OUT/wrong"'], opts);
	const info = report(r, 125);
	assert.equal(info.test_exit, null);
	assert.equal(info.cleanup, "removed");
	assert.deepEqual(readdirSync(out), []);
	assert.deepEqual(readdirSync(path.join(store, "isolated-test")), []);
});

test("a repeated scalar option cannot silently change output, limits or display", live, (t) => {
	const { base, opts, out } = setup(t);
	const dest = path.join(base, "other");
	mkdirSync(dest, { mode: 0o700 });
	for (const args of [
		["--out", out, "--out", dest], ["--timeout", "1", "--timeout", "999"],
		["--display", "x11", "--display", "none"], ["--cpus", "1", "--cpus", "2"],
	]) {
		const r = run("bash", [runL2, ...args, "--", "true"], opts);
		assert.equal(r.status, 2, args + r.stdout + r.stderr);
	}
});

test("cancellation survives a parent that blocked SIGTERM", live, async (t) => {
	const code = "import os,signal,sys; signal.pthread_sigmask(signal.SIG_BLOCK,[signal.SIGTERM]); os.execv('/bin/bash',['bash']+sys.argv[1:])";
	for (const runner of sandbox.skip ? [runL1] : [runL1, runL2]) {
		const { opts, out } = setup(t);
		const child = spawn("/usr/bin/python3", ["-IB", "-c", code, runner, "--json", "--out", out, "--", "bash", "-ec",
			'touch "$ISO_OUT/ready"; sleep 2; touch "$ISO_OUT/continued"'], opts);
		const finished = once(child, "close");
		let stdout = "", stderr = "";
		child.stdout.on("data", b => stdout += b);
		child.stderr.on("data", b => stderr += b);
		try {
			for (let i = 0; i < 150 && !existsSync(path.join(out, "ready")); ++i) await delay(20);
			assert.ok(existsSync(path.join(out, "ready")), stdout + stderr);
			child.kill("SIGTERM");
			const [status] = await finished;
			assert.equal(report({ status, stdout, stderr }, 143).cleanup, "removed");
			assert.ok(!existsSync(path.join(out, "continued")));
		} finally {
			if (child.exitCode === null) child.kill("SIGKILL");
			await finished;
		}
	}
});
