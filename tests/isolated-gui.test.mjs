import test from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import os from "node:os";
import { run, scripts, checkDeps, bashOk } from "./helpers.mjs";

const runner = path.join(scripts, "run-l2.sh");
function needs(mode, check) {
	if (process.platform !== "linux" || !bashOk) return { skip: "requires Linux" };
	const ready = run("bash", [checkDeps, "--tier", "L2", "--display", mode], { timeout: 8000 });
	if (ready.status === 1 && /L2=(missing:|unusable:)/.test(ready.stdout)) return { skip: mode + " sandbox unavailable" };
	assert.equal(ready.status, 0, ready.stderr + ready.stdout);
	const tools = run("/bin/bash", ["-ec", check], { timeout: 4000, env: { PATH: "/usr/bin:/bin" } });
	assert.notEqual(tools.status, null, "GUI dependency probe failed to complete");
	return { skip: tools.status === 0 ? false : "missing optional tools for " + mode };
}

function start(t, mode, code, ...args) {
	const base = mkdtempSync(path.join(os.tmpdir(), "iso-gui-"));
	t.after(() => rmSync(base, { recursive: true, force: true }));
	const cwd = path.join(base, "source");
	const out = path.join(base, "delivery");
	for (const d of [cwd, out]) mkdirSync(d, { mode: 0o700 });
	const env = {
		PATH: "/usr/bin:/bin", HOME: base, ISO_ROOT: path.join(base, "runs"),
		DISPLAY: "wrong:77", WAYLAND_DISPLAY: "wrong", NIRI_SOCKET: "/bad", AT_SPI_BUS_ADDRESS: "wrong",
		XAUTHORITY: "/bad", DBUS_SESSION_BUS_ADDRESS: "unix:path=/bad", XDG_RUNTIME_DIR: "/bad",
	};
	const expected = typeof code === "string" ? 0 : code.expected;
	const child = spawn("bash", [runner, "--json", "--display", mode, "--timeout", "14", "--out", out, "--",
		"bash", "-euo", "pipefail", "-c", code.script ?? code, "test", ...args], { env, cwd, timeout: 20000 });
	let stdout = "", stderr = "";
	child.stdout.on("data", x => stdout += x);
	child.stderr.on("data", x => stderr += x);
	return once(child, "close").then(([rc]) => {
		const log = stdout + stderr.split("\n").filter(x => !/^(dbus-daemon|MESA|\(zenity|\(\/usr)/.test(x)).join("\n").slice(-3600);
		assert.equal(rc, expected, log);
		const info = JSON.parse(stdout);
		assert.equal(info.checks.display_ready, mode, log);
		assert.equal(info.test_exit, 0);
		assert.equal(info.checks.display_alive, expected ? "no" : "yes", log);
		assert.equal(info.cleanup, "removed");
		assert.deepEqual(readdirSync(path.join(env.ISO_ROOT, "isolated-test")), []);
		return { out, log };
	});
}

const privateSession = String.raw`
[[ ! -v NIRI_SOCKET && ! -v AT_SPI_BUS_ADDRESS ]]
[[ "$DBUS_SESSION_BUS_ADDRESS" == unix:* && "$DBUS_SESSION_BUS_ADDRESS" != *bad* ]]
test "$XDG_RUNTIME_DIR" = /run/iso/runtime
`;

const x11 = needs("x11", "command -v import; python3 -IB -c 'import ctypes, tkinter; ctypes.CDLL(\"libXtst.so.6\")'");
test("X11 rejects an unauthenticated client, then delivers real input, scroll and a shortcut", x11, async (t) => {
	const { out } = await start(t, "x11", privateSession + String.raw`
[[ "$DISPLAY" =~ ^:[0-9]+$ ]]
test -S "/tmp/.X11-unix/X$(echo "$DISPLAY" | cut -c2-)"
[[ ! -v WAYLAND_DISPLAY ]]
if XAUTHORITY=/dev/null xdpyinfo >/dev/null 2>&1; then exit 90; fi
python3 -IB - <<'PY'
import ctypes as c
import tkinter as t
import os, subprocess
x, xt = c.CDLL('libX11.so.6'), c.CDLL('libXtst.so.6')
x.XOpenDisplay.restype = c.c_void_p
d = c.c_void_p(x.XOpenDisplay(None))
assert d.value
root = t.Tk()
root.geometry('320x220+0+0')
entry = t.Entry(root)
entry.pack(pady=10)
events = []
items = t.Listbox(root, height=4)
items.insert('end', *range(30))
items.pack()
root.bind('<Control-s>', lambda e: events.append('save'))
button = t.Button(root, text='Submit', command=lambda: events.append(entry.get()))
button.pack()
root.update()
entry.focus_force()
root.update()
assert entry.focus_get() == entry
def snap(name):
    subprocess.run(['import', '-window', 'root', os.environ['ISO_OUT']+'/'+name+'.png'], check=True, timeout=3)
def key(sym, down):
    code = x.XKeysymToKeycode(d, sym)
    assert code and xt.XTestFakeKeyEvent(d, code, down, 0)
snap('before')
for sym in b'ok42':
    key(sym, 1)
    key(sym, 0)
key(0xffe3, 1)
key(ord('s'), 1)
key(ord('s'), 0)
key(0xffe3, 0)
for b, target in ((5, items), (1, button)):
    assert xt.XTestFakeMotionEvent(d, -1, target.winfo_rootx()+8, target.winfo_rooty()+8, 0)
    for state in (1, 0):
        assert xt.XTestFakeButtonEvent(d, b, state, 0)
x.XSync(d, 0)
root.update()
assert events == ['save', 'ok42'], events
assert items.yview()[0] > 0, items.yview()
snap('after')
root.destroy()
PY
`);
	const before = readFileSync(path.join(out, "before.png"));
	const after = readFileSync(path.join(out, "after.png"));
	assert.equal(after.subarray(1, 4).toString(), "PNG");
	assert.ok(after.length > 1000 && !before.equals(after));
});

const gtk = "command -v zenity; python3 -IB -c 'import gi; gi.require_version(\"Atspi\", \"2.0\"); from gi.repository import Atspi'";
const form = privateSession + String.raw`
[[ ! -v DISPLAY && ! -v XAUTHORITY ]]
test "$GDK_BACKEND" = wayland
test -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY"
env -u ISO_X_DISPLAY -u ISO_X_AUTHORITY GSK_RENDERER=cairo zenity --entry --title=IsoExample --text=Value --ok-label=Submit > "$ISO_OUT/answer" &
pid=$!
select_form() { python3 -IB /__iso/atspi.py --pid "$pid" --window IsoExample "$@"; }
started=$(select_form --identify)
control() { select_form --started "$started" "$@"; }
control --tree
if select_form --started 0 --role text --fill bad 2>"$TMPDIR/error"; then exit 42; fi
grep -F "stale process identity" "$TMPDIR/error"
if control --role push_button --click 2>"$TMPDIR/error"; then exit 43; fi
grep -F "ambiguous control" "$TMPDIR/error"
if control --role text --name Missing --wait 0.35 --fill danger 2>"$TMPDIR/error"; then exit 44; fi
grep -F "not ready" "$TMPDIR/error"
control --role text --name Value --fill "$1"
if [[ -v ISO_X_DISPLAY ]]; then
    DISPLAY=$ISO_X_DISPLAY XAUTHORITY=$ISO_X_AUTHORITY import -window root "$ISO_OUT/screen.png"
fi
control --role push_button --name Submit --click
wait "$pid"
test "$(cat "$ISO_OUT/answer")" = "$1"
if control --role text --wait 0.2 --fill again 2>"$TMPDIR/error"; then exit 45; fi
grep -F "application or accessibility endpoint unavailable" "$TMPDIR/error"
`;

test("two identically named Wayland forms are isolated and checked independently", needs("wayland", gtk), async (t) => {
	const results = await Promise.allSettled(["alpha42", "bravo99"].map(value => start(t, "wayland", form, value)));
	for (const result of results) if (result.status === "rejected") throw result.reason;
	assert.deepEqual(results.map(r => readFileSync(path.join(r.value.out, "answer"), "utf8").trim()), ["alpha42", "bravo99"]);
});

test("nested Weston keeps the Wayland target off X11 and exposes a private pixel source", needs("nested", gtk + "; command -v import; command -v identify"), async (t) => {
	const { out } = await start(t, "nested", form, "nested42");
	const file = path.join(out, "screen.png");
	assert.ok(existsSync(file));
	const image = run("identify", ["-format", "%w %h %k", file]);
	assert.equal(image.status, 0, image.stderr);
	const [width, height, colors] = image.stdout.split(" ").map(Number);
	assert.ok(width >= 640 && height >= 400 && colors > 5, image.stdout);
});

test("unexpected loss of the private X server fails even after a successful target", needs("x11", "true"), async (t) => {
	await start(t, "x11", { expected: 125, script: privateSession + String.raw`
number=$(echo "$DISPLAY" | cut -c2-)
[[ "$number" =~ ^[0-9]+$ && "$ISO_DISPLAY_MODE" = x11 && -f /__iso/entry.sh ]]
xpid=
for p in $(cat "/proc/$PPID/task/$PPID/children"); do
    if [[ "$(cat "/proc/$p/comm")" = Xvfb ]]; then xpid=$p; fi
done
[[ "$xpid" =~ ^[0-9]+$ && "$(cat "/proc/$xpid/comm")" = Xvfb ]]
kill -TERM "$xpid"
for i in {1..50}; do [[ -e "/proc/$xpid" ]] || exit 0; sleep 0.04; done
exit 55
` });
});

test("private displays execute the requested program even if a shell helper has its name", x11, (t) => {
	const base = mkdtempSync(path.join(os.tmpdir(), "iso-gui-cli-"));
	t.after(() => rmSync(base, { recursive: true, force: true }));
	const cwd = path.join(base, "source");
	const tools = path.join(base, "tools");
	for (const d of [cwd, tools]) mkdirSync(d, { mode: 0o700 });
	writeFileSync(path.join(tools, "alive"), "#!/bin/sh\necho actual-program\nexit 37\n", { mode: 0o700 });
	const r = run("/bin/bash", [runner, "--json", "--display", "x11", "--ro", tools, "--", "alive"], {
		cwd, timeout: 12000, env: { HOME: base, ISO_ROOT: path.join(base, "store"), PATH: tools + ":/usr/bin:/bin" },
	});
	assert.equal(r.status, 37, r.stderr + r.stdout);
	assert.equal(JSON.parse(r.stdout).test_exit, 37);
	assert.match(r.stderr, /actual-program/);
});

test("a delayed accessibility lookup cannot submit after the action deadline", {
	skip: process.platform !== "linux" || !existsSync("/usr/bin/python3"),
}, () => {
	// Exercise the driver's real decision logic with a deterministic clock and no bus.
	const code = String.raw`
import ast, pathlib, sys
from types import SimpleNamespace as NS
tree=ast.parse(pathlib.Path(sys.argv[1]).read_text())
tree.body=[n for n in tree.body if isinstance(n, ast.FunctionDef)]
exec(compile(tree, "atspi-test", "exec"))
a=NS(pid=2, started=1, wait=1.0, tree=False, identify=False, fill=None, click=True)
sent=[]
now=[0]
def slow_lookup(*args):
    now[0]=2
    return "click"
target=NS(get_process_id=lambda:2, get_n_actions=lambda:1, get_action_name=slow_lookup,
          do_action=lambda i:sent.append(i) or True)
time=NS(monotonic=lambda:now[0])
GLib=NS(Error=OSError)
find_target=lambda:target
process_start=lambda:1
visible=lambda node:True
try:
    run()
except SystemExit as e:
    assert "deadline" in str(e) or "target lost" in str(e), str(e)
else:
    raise AssertionError("late action was accepted")
assert sent==[], sent
`;
	const r = run("/usr/bin/python3", ["-IB", "-c", code, path.join(scripts, "atspi.py")], { timeout: 5000 });
	assert.equal(r.status, 0, r.stdout + r.stderr);
});

test("a disconnected Wayland endpoint fails even if the compositor process survives", needs("wayland", "true"), async (t) => {
	await start(t, "wayland", { expected: 125, script: privateSession + String.raw`
[[ "$ISO_DISPLAY_MODE" == wayland && "$WAYLAND_DISPLAY" == wayland-iso ]]
test -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY"
mv -- "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" "$XDG_RUNTIME_DIR/offline"
` });
});
