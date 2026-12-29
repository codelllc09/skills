import test from "node:test";
import { check } from "./run.mjs";

test("xlsx checks dynamic array anchors, metadata and every declared spill cell",
	t => check(t, "structure", "spill_cases.py"));
