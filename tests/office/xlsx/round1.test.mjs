import test from "node:test";
import { check } from "./run.mjs";

test("xlsx trial distinguishes cached empty text, blank, zero and false", t => check(t, "cache"));
test("xlsx column formatting preserves identifiers, rich text, drawings and caches", t => check(t, "style"));
test("xlsx rejects external, macro and pivot parts before conversion", t => check(t, "blocked"));
test("xlsx trial rejects a wrong reference and a constant with the same initial result",
	{ skip: process.env.OFFICE_RENDER !== "1" && "set OFFICE_RENDER=1 for LibreOffice" }, t => check(t, "trial"));
