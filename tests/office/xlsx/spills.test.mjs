import test from "node:test";
import { check } from "./run.mjs";

test("xlsx checks dynamic array anchors, metadata and every declared spill cell",
	t => check(t, "structure", "spill_cases.py"));
test("xlsx edits an independent label next to spills and respects hidden array dependencies",
	t => check(t, "labels", "spill_cases.py"));
test("xlsx detects stale FILTER, UNIQUE, SORT, SEQUENCE and spill summaries from literal inputs",
	t => check(t, "caches", "spill_cases.py"));
