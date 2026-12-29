import test from "node:test";
import { check } from "./run.mjs";

test("xlsx calendar dates honor the workbook epoch and remain distinct from text",
	t => check(t, "offline", "model_cases.py"));
test("xlsx verifies dates, fixed arrays, cross-sheet conditions, typed alarms and zero denominators",
	{ skip: process.env.OFFICE_RENDER !== "1" && "set OFFICE_RENDER=1 for LibreOffice" }, t => check(t, "live", "model_cases.py"));
