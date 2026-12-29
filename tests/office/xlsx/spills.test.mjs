import test from "node:test";
import { check } from "./run.mjs";

test("xlsx checks dynamic array anchors, metadata and every declared spill cell",
	t => check(t, "structure", "spill_cases.py"));
test("xlsx edits an independent label next to spills and respects hidden array dependencies",
	t => check(t, "labels", "spill_cases.py"));
test("xlsx detects stale FILTER, UNIQUE, SORT, SEQUENCE and spill summaries from literal inputs",
	t => check(t, "caches", "spill_cases.py"));
test("xlsx recalculates FILTER results for a status cell and a fixed text criterion",
	t => check(t, "criteria", "spill_cases.py"));
test("xlsx expands, shrinks and clears verified spills without losing formulas or identifiers",
	t => check(t, "resize", "spill_cases.py"));
test("xlsx keeps single and double column spills correct through all 64 selections",
	t => check(t, "selections", "spill_cases.py"));
test("xlsx refuses spill collisions, stale baselines, mixed formulas and unknown bounds",
	t => check(t, "guard_edits", "spill_cases.py"));
