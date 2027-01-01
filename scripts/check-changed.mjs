import { execFileSync, spawnSync } from "node:child_process";
import { existsSync, readdirSync, writeSync } from "node:fs";

const paths = process.argv.slice(2);
const preview = paths[0] === "--dry-run";
if (preview) paths.shift();

function git(...args) {
  return execFileSync("git", ["--literal-pathspecs", ...args, "-z", "--", ...paths],
    { encoding: "utf8", stdio: ["ignore", "pipe", "inherit"] }).split("\0").filter(Boolean);
}

// Treat renames as deletion + addition so both owners are checked.
const diff = ["diff", "--name-only", "--no-renames"];
const changed = new Set([
  ...git(...diff, "--cached"), ...git(...diff), ...git("ls-files", "--others", "--exclude-standard"),
]);

const office = ["docx", "pptx", "xlsx", "pdf"];
const isolated = ["contract", "integration", "isolated-evidence", "isolated-gui", "windows"];
const frontmatter = new Set();
let allFrontmatter = false;
let remote = false;
let lock = false;
const suites = new Set();
const filters = new Map();

function add(...names) {
  for (const name of names) suites.add(`tests/${name}.test.mjs`);
}

function addOffice(name) {
  const dir = `tests/office/${name}`;
  const files = readdirSync(dir).filter(file => file.endsWith(".test.mjs"));
  if (!files.length) throw new Error(`No tests in ${dir}`);
  for (const file of files) suites.add(`${dir}/${file}`);
}

function select(name, prefix) {
  const file = `tests/${name}.test.mjs`;
  if (!filters.has(file)) filters.set(file, new Set());
  filters.get(file).add(prefix);
}

for (const file of changed) {
  const [dir, name, ...rest] = file.split("/");
  if (dir === "skills") {
    const part = rest.join("/");
    if (part === "SKILL.md" && existsSync(`skills/${name}`)) frontmatter.add(file);
    const docs = part.endsWith(".md") || part.startsWith("agents/");
    if (office.includes(name)) {
      if (docs) {
        select("office", name + " installs ");
        // This example is executed by tests/office/pptx/styles.py.
        if (file === "skills/pptx/references/default-design.md") select("office/pptx/defense", "pptx default report ");
      } else {
        select("office", name + " ");
        addOffice(name);
        if (/^scripts\/(package_io|validate|chart_data|chart_edit)\.py$/.test(part)) select("office", "standalone skills ");
      }
    } else if (name === "visualize") {
      if (docs) {
        select("visualize", "visualize ships ");
        if (["SKILL.md", "references/runtime-api.md"].includes(part)) {
          select("visualize", "visualize launcher ");
          select("visualize", "visualize series ");
        }
      } else add("visualize");
      if (["pyproject.toml", "uv.lock"].includes(part)) lock = true;
    } else if (name === "remote-ops") {
      remote = true;
    } else if (!docs) {
      if (name === "isolated-test") add(...isolated);
      else if (name === "media-analysis") add("media-analysis", "media-environment");
      else if (name === "git-guard") add("git-guard");
      else if (existsSync(`tests/${name}.test.mjs`)) add(name);
    }
  } else if (file === "tests/helpers.mjs") {
    add(...isolated, "media-environment", "visualize", "office", "office/docx/docx", "office/pptx/defense");
  } else if (file.startsWith("tests/fixtures/")) {
    add("contract");
  } else if (dir === "tests" && file.endsWith(".test.mjs")) {
    if (existsSync(file)) suites.add(file);
  } else if (file.startsWith("tests/office/") && office.includes(rest[0]) && !file.endsWith(".md")) {
    addOffice(rest[0]);
  } else if (["tests/office.py", "tests/office_regression.py"].includes(file)) {
    add("office");
  } else if (/^tests\/media_.*\.py$/.test(file)) {
    add("media-analysis");
  } else if (file === "tests/visualize.py" || file.startsWith("tools/visualize-libs/")) {
    add("visualize");
  } else if (["install.sh", "install.ps1"].includes(file)) {
    select("git-guard", "install[.]sh ");
    select("media-environment", "private uv skill ");
    select("media-environment", "install[.]sh ");
    select("visualize", "visualize ships ");
  } else if (["skills.yaml", "package-lock.json"].includes(file)) {
    for (const skill of office) select("office", skill + " installs ");
    select("visualize", "visualize ships ");
    if (file === "package-lock.json") allFrontmatter = true;
  } else if (file === "scripts/check-frontmatter.mjs") {
    allFrontmatter = true;
    add("check-changed");
  } else if (["scripts/check-changed.mjs", "package.json"].includes(file)) {
    add("check-changed");
  }
}

let count = 0;
function run(cmd, ...args) {
  count++;
  writeSync(1, `+ ${[cmd, ...args].join(" ")}\n`);
  if (preview) return;
  const result = spawnSync(cmd === "node" ? process.execPath : cmd, args, {
    stdio: "inherit", env: { ...process.env, REMOTE_OPS_LIVE: "0", PYTHONUTF8: "1" },
  });
  if (result.error) throw result.error;
  if (result.status !== 0) process.exit(result.status ?? 1);
}

if (allFrontmatter || frontmatter.size) run("node", "scripts/check-frontmatter.mjs", ...(allFrontmatter ? [] : frontmatter));
if (lock) run("uv", "lock", "--project", "skills/visualize", "--check", "--offline", "--no-config");
for (const [file, prefixes] of filters) {
  if (!suites.has(file)) run("node", "--test", `--test-name-pattern=^(${[...prefixes].join("|")})`, file);
}
if (suites.size) run("node", "--test", "--test-concurrency=1", ...suites);
if (remote) run("uv", "run", "--no-project", "--offline", "python", "-B", "-m", "unittest",
  "discover", "-s", "skills/remote-ops/tests", "-p", "test_remote_run*.py");
if (!count) writeSync(1, changed.size ? "No matching checks for these changes.\n" : "No changes in scope.\n");
