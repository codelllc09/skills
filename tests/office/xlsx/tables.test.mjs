import test from "node:test";
import { check } from "./run.mjs";

test("xlsx catches mismatched headers, duplicate columns and unbound Excel tables",
	t => check(t, "guards", "table_cases.py"));
test("xlsx qualifies current-row references only in temporary formulas",
	t => check(t, "prepare", "table_cases.py"));
test("xlsx edits unrelated labels in templates with calculated columns and cross-sheet spills",
	t => check(t, "labels", "table_cases.py"));
test("xlsx synchronizes a changed or cleared totals label with the Excel table definition",
	{ skip: process.env.OFFICE_RENDER !== "1" && "set OFFICE_RENDER=1 for LibreOffice" },
	t => check(t, "totals", "table_cases.py"));
test("xlsx renames simple table headers locally and rejects ambiguous references",
	t => check(t, "rename", "table_cases.py"));
test("xlsx updates only the intended table, including its calculated column, defined name and dependent sheets",
	{ skip: process.env.OFFICE_RENDER !== "1" && "set OFFICE_RENDER=1 for LibreOffice" },
	t => check(t, "linked", "table_cases.py"));
test("xlsx recalculates table rows and totals without rewriting the source formulas",
	{ skip: process.env.OFFICE_RENDER !== "1" && "set OFFICE_RENDER=1 for LibreOffice" },
	t => check(t, "recalc", "table_cases.py"));
