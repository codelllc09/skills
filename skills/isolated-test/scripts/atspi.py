"""One semantic action on one window of an isolated-test GTK application."""
import argparse
import json
import os
from pathlib import Path
import time
import sys

p = argparse.ArgumentParser(allow_abbrev=False)
p.add_argument("--pid", type=int, required=True, help="PID inside the instance")
p.add_argument("--window", required=True, help="exact accessible title")
p.add_argument("--started", type=int, help="process start tick from --identify")
p.add_argument("--role", help="AT-SPI role, e.g. text or push_button")
p.add_argument("--name", help="exact accessible name")
p.add_argument("--wait", type=float, default=5)
op = p.add_mutually_exclusive_group(required=True)
op.add_argument("--identify", action="store_true", help="wait for the window and return its process start tick")
op.add_argument("--tree", action="store_true", help="list roles and names for this window")
op.add_argument("--ready", action="store_true")
op.add_argument("--fill", help="synthetic text, with read-back")
op.add_argument("--click", action="store_true", help="send one semantic click")
a = p.parse_args()
if not (0 < a.wait <= 60 and a.pid > 1 and a.window and (a.tree or a.identify or a.role)):
    p.error("expected PID, window, role for an action, and 0 < wait <= 60")
if (a.click or a.fill is not None) and a.started is None:
    p.error("--started is required for input")
if (Path(__file__).resolve().parent != Path("/__iso")
        or os.getenv("ISO_DISPLAY_MODE") not in ("x11", "wayland", "nested")
        or os.getenv("XDG_RUNTIME_DIR") != "/run/iso/runtime"
        or not os.getenv("DBUS_SESSION_BUS_ADDRESS", "").startswith("unix:")
        or "AT_SPI_BUS_ADDRESS" in os.environ):
    sys.exit("requires a private isolated-test display and bus")
try:
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi as A, GLib
except (ImportError, ValueError):
    sys.exit("PyGObject with Atspi 2.0 required in the test environment")

A.set_timeout(500, 1000)
A.init()
role = getattr(A.Role, a.role.upper().replace("-", "_"), None) if a.role else None
if not (a.tree or a.identify) and not isinstance(role, A.Role):
    p.error("unknown role")


def process_start():
    return int(Path(f"/proc/{a.pid}/stat").read_bytes().rsplit(b") ", 1)[1].split()[19])


def children(node):
    for n in range(node.get_child_count()):
        child = node.get_child_at_index(n)
        if child:
            yield child


def controls(window):
    pending = [window]
    for seen in range(512):
        if not pending:
            return
        node = pending.pop()
        yield node
        if seen + len(pending) + node.get_child_count() >= 512:
            sys.exit("control tree too large; use app-specific selectors")
        pending.extend(children(node))
    if pending:
        sys.exit("control tree too large; use app-specific selectors")


def visible(node):
    states = node.get_state_set()
    if states.contains(A.StateType.DEFUNCT):
        return False
    return all(states.contains(s) for s in (A.StateType.SHOWING, A.StateType.VISIBLE, A.StateType.SENSITIVE))


def find_target():
    windows = [w for app in children(A.get_desktop(0)) if app.get_process_id() == a.pid
               for w in children(app) if w.get_name() == a.window]
    if len(windows) > 1:
        sys.exit("ambiguous window")
    if not windows or not visible(windows[0]):
        return None
    if a.tree or a.identify:
        return windows[0]
    matches = [c for c in controls(windows[0]) if c.get_role() == role
               and (a.name is None or c.get_name() == a.name)]
    if len(matches) > 1:
        sys.exit("ambiguous control")
    if matches and visible(matches[0]):
        return matches[0]
    return None


def confirm(node, start, deadline):
    if (time.monotonic() >= deadline or start != process_start() or node.get_process_id() != a.pid
            or not visible(node) or time.monotonic() >= deadline):
        sys.exit("target lost or action deadline reached")


def run():
    start = process_start()
    if a.started is not None and start != a.started:
        sys.exit("stale process identity")
    deadline = time.monotonic() + a.wait
    while time.monotonic() < deadline:
        try:
            node = find_target()
        except GLib.Error:
            # A bus owner may register before exporting its window. Never retry input.
            node = None
        if node is not None:
            break
        time.sleep(0.05)
    else:
        sys.exit("window or unique enabled control not ready")
    if not (a.tree or a.identify) and find_target() != node:
        sys.exit("control identity changed")
    confirm(node, start, deadline)
    if a.identify:
        print(start)
    elif a.tree:
        for child in controls(node):
            print(json.dumps({"role": child.get_role().value_nick, "name": child.get_name(),
                              "ready": visible(child)}, ensure_ascii=False))
    elif a.fill is not None:
        if not node.get_state_set().contains(A.StateType.EDITABLE):
            sys.exit("not editable")
        confirm(node, start, deadline)
        if not node.set_text_contents(a.fill):
            sys.exit("fill refused")
        if A.Text.get_text(node, 0, -1) != a.fill:
            sys.exit("read-back mismatch")
        print("value_verified=yes")
    elif a.click:
        actions = [i for i in range(node.get_n_actions()) if node.get_action_name(i) == "click"]
        confirm(node, start, deadline)
        if len(actions) != 1 or not node.do_action(actions[0]):
            sys.exit("click unavailable or refused")
        print("click_sent=yes")
    else:
        print("control_ready=yes")


try:
    run()
except (GLib.Error, OSError, IndexError):
    sys.exit("application or accessibility endpoint unavailable")
