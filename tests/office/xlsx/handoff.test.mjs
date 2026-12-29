import test from "node:test";
import { check } from "./run.mjs";

test("xlsx imports quoted TSV as literal text and rejects lossy fields", t => check(t, "intake", "handoff.py"));
test("xlsx keeps escape-like identifiers literal in CSV, plain and rich text", t => check(t, "literals", "literals.py"));
test("xlsx reconciles rounded percentages and catches ambiguous reports", t => check(t, "reconcile", "handoff.py"));
test("xlsx converts static amounts to formulas with a shared exchange rate",
	{ skip: process.env.OFFICE_RENDER !== "1" && "set OFFICE_RENDER=1 for LibreOffice" }, t => check(t, "exchange", "handoff.py"));
