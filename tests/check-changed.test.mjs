import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import test from "node:test";

const checker = join(import.meta.dirname, "../scripts/check-changed.mjs");

function repo(t) {
  const cwd = mkdtempSync(join(tmpdir(), "check changes-"));
  t.after(() => rmSync(cwd, { recursive: true, force: true }));
  const opts = { cwd, encoding: "utf8", stdio: ["ignore", "pipe", "inherit"] };
  const git = (...args) => execFileSync("git", args, opts);
  git("init", "-q");
  function write(file, content = "") {
    mkdirSync(dirname(join(cwd, file)), { recursive: true });
    writeFileSync(join(cwd, file), content);
  }
  const plan = (...paths) => execFileSync(process.execPath, [checker, "--dry-run", ...paths], opts);
  const env = { ...process.env };
  delete env.NODE_TEST_CONTEXT;
  const check = file => spawnSync(process.execPath, [checker, file], { cwd, env, stdio: "ignore" }).status;
  return { cwd, git, write, plan, check };
}

test("combine staged, unstaged and untracked changes, with optional path limits", t => {
  const { cwd, git, write, plan } = repo(t);
  assert.match(plan(), /No changes/);
  const file = "skills/git-guard/scripts/old name.sh";
  write(file);
  git("add", file);
  assert.match(plan(), /tests\/git-guard\.test/);
  write("skills/media-analysis/scripts/other.py");
  renameSync(join(cwd, file), join(cwd, "skills/media-analysis/scripts/new name.py"));
  write("skills/code-review/SKILL.md");
  const result = plan();
  assert.match(result, /tests\/git-guard\.test/);
  assert.match(result, /tests\/media-environment\.test/);
  assert.equal(result.match(/tests\/media-analysis\.test/g).length, 1);
  assert.equal(plan("skills/code-review").trim(), "+ node scripts/check-frontmatter.mjs skills/code-review/SKILL.md");
  assert.doesNotMatch(plan("skills/git-guard"), /media|frontmatter/);
});

test("Office guides check links without round trips, code adds only the owning suites", t => {
  const { write, plan } = repo(t);
  write("skills/docx/SKILL.md");
  write("skills/pptx/references/edit.md");
  assert.match(plan(), /\^\(docx installs \|pptx installs \) tests\/office\.test/);
  assert.doesNotMatch(plan(), /office\/|standalone|xlsx|pdf/);
  write("skills/pptx/scripts/chart_edit.py");
  write("tests/office/pptx/defense.test.mjs");
  const result = plan("skills/pptx");
  assert.match(result, /standalone skills /);
  assert.match(result, /tests\/office\/pptx\/defense\.test/);
  assert.doesNotMatch(result, /docx|xlsx|pdf/);
});

test("shared checks, offline Python and direct test changes stay scoped", t => {
  const { write, plan } = repo(t);
  write("install.sh");
  write("skills/remote-ops/bin/remote-run");
  write("tests/visualize.py");
  write("tests/office/xlsx/local.test.mjs");
  const result = plan();
  assert.match(result, /test_remote_run\*\.py/);
  assert.match(result, /tests\/office\/xlsx\/local\.test/);
  assert.match(result, /tests\/media-environment\.test/);
  assert.equal(result.match(/tests\/visualize\.test/g).length, 1);
  assert.doesNotMatch(result, /office\.test|media-analysis|integration|test_powershell_live/);
});

test("a failing selected case fails the check, an unrelated case in the same suite is skipped", t => {
  const { write, check } = repo(t);
  write("tests/office.test.mjs", `
    import test from "node:test";
    test("docx installs locally", () => {});
    test("pptx installs locally", () => { throw Error("broken"); });
  `);
  write("skills/docx/references/edit.md");
  write("skills/pptx/references/edit.md");
  assert.equal(check("skills/docx"), 0);
  assert.equal(check("skills/pptx"), 1);
});

test("frontmatter checks only the files passed to it", t => {
  const { cwd, write } = repo(t);
  const script = join(import.meta.dirname, "../scripts/check-frontmatter.mjs");
  const check = (...files) => spawnSync(process.execPath, [script, ...files], { cwd, stdio: "ignore" }).status;
  write("good/SKILL.md", "---\nname: good\ndescription: valid\n---\n");
  write("bad/SKILL.md", "missing frontmatter");
  assert.equal(check("good/SKILL.md"), 0);
  assert.equal(check("good/SKILL.md", "bad/SKILL.md"), 1);
});
