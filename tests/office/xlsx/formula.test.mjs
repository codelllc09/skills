import test from "node:test";
import { check } from "./run.mjs";

test("xlsx patches ordinary formulas without flattening shared groups or losing drawings", t => check(t, "draft", "formula.py"));
test("xlsx refuses grouped targets, unapproved values and unsupported formulas", t => check(t, "guards", "formula.py"));
test("xlsx native judge checks shared groups, hidden references, chart caches and rich text",
	t => check(t, "judge", "native_cases.py"));
test("xlsx rejects ambiguous text results and formulas inspecting temporary cell types",
	t => check(t, "guards", "multiline.py"));
test("xlsx keeps multiline inputs literal and cross-checks only ambiguous text caches",
	{ skip: process.env.OFFICE_RENDER !== "1" && "set OFFICE_RENDER=1 for LibreOffice" },
	t => check(t, "live", "multiline.py"));
test("xlsx recalculates corrected totals and responds to new inputs",
	{ skip: process.env.OFFICE_RENDER !== "1" && "set OFFICE_RENDER=1 for LibreOffice" }, t => check(t, "recalc", "formula.py"));
