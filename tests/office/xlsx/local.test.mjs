import test from "node:test";
import { check } from "./run.mjs";

test("xlsx edits plain lists and merged headings without an engine", t => check(t, "text", "local.py"));
test("xlsx corrects one rich text run without changing another cell using it", t => check(t, "rich", "rich.py"));
test("xlsx skips recalculation only when a label cannot affect cached formulas", t => check(t, "labels", "local.py"));
test("xlsx distinguishes independent labels from hidden and shared references",
	t => check(t, "offline", "dependencies.py"));
test("xlsx recalculates a shared follower and its hidden dependent after a text input changes",
	{ skip: process.env.OFFICE_RENDER !== "1" && "set OFFICE_RENDER=1 for LibreOffice" },
	t => check(t, "live", "dependencies.py"));
test("xlsx distinguishes sheet-qualified shared references from quoted text and refuses unsafe repairs",
	t => check(t, "guards", "repair.py"));
test("xlsx expands only affected shared groups and recalculates mixed references",
	{ skip: process.env.OFFICE_RENDER !== "1" && "set OFFICE_RENDER=1 for LibreOffice" },
	t => check(t, "live", "repair.py"));
test("xlsx changes only the selected column widths, including grouped columns", t => check(t, "width", "local.py"));
test("xlsx escalates dependent edits and rejects ambiguous targets", t => check(t, "guards", "local.py"));
test("xlsx refreshes digit labels and sparse scatter points without an engine", t => check(t, "charts", "local.py"));
test("xlsx detects stale points outside the usual chart folder", t => check(t, "nested", "local.py"));
test("xlsx leaves unrelated series untouched and refreshes every chart using an edited cell",
	t => check(t, "chart-scope", "chart_scope.py"));
