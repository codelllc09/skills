import test from "node:test";
import { check } from "./run.mjs";

test("xlsx catches mismatched headers, duplicate columns and unbound Excel tables",
	t => check(t, "guards", "table_cases.py"));
