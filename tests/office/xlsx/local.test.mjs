import test from "node:test";
import { check } from "./run.mjs";

test("xlsx edits plain lists and merged headings without an engine", t => check(t, "text", "local.py"));
test("xlsx skips recalculation only when a label cannot affect cached formulas", t => check(t, "labels", "local.py"));
test("xlsx changes only the selected column widths, including grouped columns", t => check(t, "width", "local.py"));
test("xlsx escalates dependent edits and rejects ambiguous targets", t => check(t, "guards", "local.py"));
test("xlsx refreshes digit labels and sparse scatter points without an engine", t => check(t, "charts", "local.py"));
test("xlsx detects stale points outside the usual chart folder", t => check(t, "nested", "local.py"));
