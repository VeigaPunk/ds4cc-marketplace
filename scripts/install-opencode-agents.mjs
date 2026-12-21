#!/usr/bin/env node

import {
  chmod,
  lstat,
  mkdir,
  readFile,
  readdir,
  rename,
  unlink,
  writeFile,
} from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const AGENT_FILE = /^([a-z0-9]+(?:-[a-z0-9]+)*)\.agent\.md$/;
const FRONTMATTER = /^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)([\s\S]*)$/;
const PORTABILITY = `## OpenCode portability

Use OpenCode's available subagent and messaging mechanisms. Claude-specific API names in the source profile are protocol concepts, not required APIs: if a named facility is unavailable, perform the described posture inline and return the result through the current host. The external \`xask\` command is required only for profiles that invoke cross-model delegation; install it separately and ensure it is on \`PATH\`.

`;
const GODSPEED_DISPATCH_CONTRACT = `## Godspeed dispatch contract

Godspeed is inherited. Delegation is transitive. Every delegated prompt MUST prepend the exact quintessential directive above, strip any existing terminal Godspeed marker, and append exactly one literal suffix \` | godspeed\`. This includes executor prompts; alternate suffixes are forbidden. Every delegate MUST repeat this directive, suffix, and capacity contract for prompts it delegates. Never reconstruct or abbreviate the directive.

Certified stack ceiling: <=64 concurrently spawned subagents. Effective availability is host-governed; this stack must not impose a smaller local cap.

`;
const ORCH_POSTURE = `## OpenCode orch mode

Assume the-judge posture and use the XBGST protocol for every task: name the axes, dispatch the relevant \`the-*\` subagents in parallel, cross-critique, distill, apply the Pareto filter, and continue until the frontier saturates or the user stops the run. Never delegate to OpenCode's built-in \`general\` or \`explore\` agents.

Load all three Godspeed sources before orchestrating: \`~/.agents/godspeed-core/directive.md\`, \`~/.agents/godspeed-core/filter.md\`, and \`~/.agents/godspeed-core/velocity.md\`. The judge alone owns \`filter.md\` and \`velocity.md\`. Prepend the canonical Godspeed directive to every local or cross-model delegation; deployed subagents load only the directive.

Your **FIRST dispatch MUST be \`the-planner\`**. Require it to load the \`wwkd\` skill before its Phase 0 data-walk, then use its skeleton as the baseline for axis naming and specialist dispatch. Do not substitute a built-in planning agent.

`;
const USAGE = "Usage: node scripts/install-opencode-agents.mjs (--global | --project <dir>) [--check | [--uninstall] [--dry-run] [--force]]";

function fail(message) {
  throw new Error(message);
}

function parseArgs(args) {
  let scope;
  let projectDir;
  let force = false;
  let dryRun = false;
  let check = false;
  let uninstall = false;

  for (let index = 0; index < args.length; index += 1) {
    const argument = args[index];
    if (argument === "--force") {
      if (force) fail("--force may only be specified once");
      force = true;
    } else if (argument === "--dry-run") {
      if (dryRun) fail("--dry-run may only be specified once");
      dryRun = true;
    } else if (argument === "--check") {
      if (check) fail("--check may only be specified once");
      check = true;
    } else if (argument === "--uninstall") {
      if (uninstall) fail("--uninstall may only be specified once");
      uninstall = true;
    } else if (argument === "--global") {
      if (scope) fail("specify exactly one of --global or --project <dir>");
      scope = "global";
    } else if (argument === "--project") {
      if (scope) fail("specify exactly one of --global or --project <dir>");
      const value = args[index + 1];
      if (!value || value.startsWith("--")) fail("--project requires a directory");
      scope = "project";
      projectDir = value;
      index += 1;
    } else {
      fail(`unknown argument: ${argument}`);
    }
  }

  if (!scope) fail("specify exactly one of --global or --project <dir>");
  if (check && (dryRun || uninstall || force)) {
    fail("--check cannot be combined with --dry-run, --uninstall, or --force");
  }
  return { check, dryRun, force, projectDir, scope, uninstall };
}

async function statOrNull(filePath) {
  try {
    return await lstat(filePath);
  } catch (error) {
    if (error.code === "ENOENT") return null;
    throw error;
  }
}

async function assertNoSymlinkComponents(targetPath) {
  const absolutePath = path.resolve(targetPath);
  const { root } = path.parse(absolutePath);
  const components = absolutePath.slice(root.length).split(path.sep).filter(Boolean);
  let current = root;

  for (const component of components) {
    current = path.join(current, component);
    const stats = await statOrNull(current);
    if (!stats) return;
    if (stats.isSymbolicLink()) fail(`refusing symlink path component: ${current}`);
  }
}

function parseAgent(source, filename, godspeedDirective) {
  const match = source.match(FRONTMATTER);
  if (!match) fail(`invalid YAML frontmatter in ${filename}`);

  const fields = new Map();
  for (const line of match[1].split(/\r?\n/)) {
    const field = line.match(/^([A-Za-z_][A-Za-z0-9_-]*):[ \t]*(.*)$/);
    if (!field) fail(`unsupported YAML frontmatter in ${filename}: ${line}`);
    if (fields.has(field[1])) fail(`duplicate ${field[1]} field in ${filename}`);
    fields.set(field[1], field[2]);
  }

  const filenameMatch = filename.match(AGENT_FILE);
  if (!filenameMatch) fail(`unsafe agent filename: ${filename}`);
  const name = fields.get("name");
  if (name !== filenameMatch[1]) fail(`filename/frontmatter name mismatch in ${filename}`);

  const description = fields.get("description");
  if (!description || description === "|" || description === ">") {
    fail(`missing or unsupported description in ${filename}`);
  }

  let body = match[2];
  body = body
    .replace(
      'Your **FIRST tool call MUST be `Skill(skill="wwkd")`**',
      'Your **FIRST action MUST load `wwkd`** using the host skill loader. If no loader is available, read `~/.claude/skills/wwkd/SKILL.md` or `~/.agents/skills/wwkd/SKILL.md` and apply that posture inline before planning',
    )
    .replaceAll('Skill("librarian", "discover <topic>")', 'the optional librarian skill for `discover <topic>`')
    .replaceAll("SendMessage", "Send through the host's available messaging mechanism")
    .replaceAll("TaskUpdate completed.", "If the host supports task-state updates, mark the task completed.")
    .replaceAll('`advisor()`', "the host's deep-reasoning facility (if available)")
    .replaceAll("godspeed-impl", "godspeed")
    .replaceAll("16-slot", "64-slot")
    .replaceAll("ceiling of 16", "ceiling of 64")
    .replaceAll("16 concurrently spawned subagents", "64 concurrently spawned subagents");

  return `---\ndescription: ${description}\nmode: subagent\n---\n\n${godspeedDirective}\n${GODSPEED_DISPATCH_CONTRACT}${PORTABILITY}${body.replace(/^\s+/, "")}`;
}

function createOrchAgent(judge) {
  return {
    name: "orch",
    content: judge.content
      .replace("mode: subagent", "mode: primary")
      .replace(PORTABILITY, `${PORTABILITY}${ORCH_POSTURE}`),
  };
}

async function loadAgents(sourceDir, godspeedDirective) {
  await assertNoSymlinkComponents(sourceDir);
  const sourceStats = await lstat(sourceDir);
  if (!sourceStats.isDirectory()) fail(`agent source is not a directory: ${sourceDir}`);

  const entries = await readdir(sourceDir, { withFileTypes: true });
  const sourceEntries = entries.filter((entry) => entry.name.endsWith(".agent.md"));
  if (sourceEntries.length === 0) fail(`no agent payloads found in ${sourceDir}`);

  const agents = [];
  for (const entry of sourceEntries.sort((left, right) => left.name.localeCompare(right.name))) {
    if (!AGENT_FILE.test(entry.name)) fail(`unsafe agent filename: ${entry.name}`);
    if (entry.isSymbolicLink() || !entry.isFile()) fail(`unsafe agent source: ${entry.name}`);

    const sourcePath = path.join(sourceDir, entry.name);
    const sourceStatsForFile = await lstat(sourcePath);
    if (sourceStatsForFile.isSymbolicLink() || !sourceStatsForFile.isFile()) {
      fail(`unsafe agent source: ${sourcePath}`);
    }

    const source = await readFile(sourcePath, "utf8");
    const name = entry.name.slice(0, -".agent.md".length);
    agents.push({ content: parseAgent(source, entry.name, godspeedDirective), name });
  }
  const judge = agents.find((agent) => agent.name === "the-judge");
  if (!judge) fail("the-judge agent is required for OpenCode orch mode");
  agents.push(createOrchAgent(judge));
  return agents;
}

async function loadTheNetShark(repositoryRoot, godspeedDirective) {
  const sourcePath = path.join(
    repositoryRoot,
    "marketplace",
    "plugins",
    "the-netsshark",
    "agents",
    "the-netsshark.agent.md",
  );
  const source = await readFile(sourcePath, "utf8");
  return [{ content: parseAgent(source, "the-netsshark.agent.md", godspeedDirective), name: "the-netsshark" }];
}

const EXA_EXPORT = "export OPENCODE_ENABLE_EXA=1";
const EXA_NOTE = "# Enable OpenCode Exa-backed websearch (managed by install-opencode-agents.mjs)";

function hasExaExport(content) {
  return content.split(/\r?\n/).includes(EXA_EXPORT);
}

function appendExaEnv(existing) {
  const padding = existing.endsWith("\n\n") || existing === "" ? "" : existing.endsWith("\n") ? "\n" : "\n\n";
  return `${existing}${padding}${EXA_NOTE}\n${EXA_EXPORT}\n`;
}

function removeExaEnv(existing) {
  const lines = [];
  let start = 0;
  for (let index = 0; index < existing.length; index += 1) {
    if (existing[index] !== "\n") continue;
    let content = existing.slice(start, index);
    if (content.endsWith("\r")) content = content.slice(0, -1);
    lines.push({ content, raw: existing.slice(start, index + 1) });
    start = index + 1;
  }
  if (start < existing.length) {
    lines.push({ content: existing.slice(start), raw: existing.slice(start) });
  }

  const removals = new Set();
  for (let index = 0; index + 1 < lines.length; index += 1) {
    if (lines[index].content !== EXA_NOTE || lines[index + 1].content !== EXA_EXPORT) continue;
    removals.add(index);
    removals.add(index + 1);
    if (index > 0 && lines[index - 1].content === "") removals.add(index - 1);
  }
  if (removals.size === 0) return existing;
  return lines.filter((_, index) => !removals.has(index)).map((line) => line.raw).join("");
}

async function atomicWrite(target, content, mode) {
  const temporary = path.join(
    path.dirname(target),
    `.${path.basename(target)}.${process.pid}.${Date.now()}.tmp`,
  );
  try {
    await writeFile(temporary, content, { encoding: "utf8", flag: "wx", mode: 0o600 });
    await chmod(temporary, mode);
    await rename(temporary, target);
  } finally {
    await unlink(temporary).catch((error) => {
      if (error.code !== "ENOENT") throw error;
    });
  }
}

async function readShellConfig(target) {
  const stats = await statOrNull(target);
  if (!stats) return null;
  if (stats.isSymbolicLink()) fail(`refusing symlink shell config: ${target}`);
  if (!stats.isFile()) fail(`shell config is not a regular file: ${target}`);
  return { existing: await readFile(target, "utf8"), mode: stats.mode & 0o7777 };
}

async function planExaEnvInstall(home) {
  const plan = [];
  for (const name of [".zshenv", ".bashrc"]) {
    const target = path.join(home, name);
    const current = await readShellConfig(target);
    if (!current) {
      plan.push({ action: "missing", target });
    } else if (hasExaExport(current.existing)) {
      plan.push({ action: "unchanged", target });
    } else {
      plan.push({ action: "write", content: appendExaEnv(current.existing), mode: current.mode, target });
    }
  }
  return plan;
}

async function planExaEnvUninstall(home) {
  const plan = [];
  for (const name of [".zshenv", ".bashrc"]) {
    const target = path.join(home, name);
    const current = await readShellConfig(target);
    if (!current) {
      plan.push({ action: "missing", target });
      continue;
    }
    const content = removeExaEnv(current.existing);
    if (content === current.existing) {
      plan.push({ action: "unchanged", target });
    } else {
      plan.push({ action: "write", content, mode: current.mode, target });
    }
  }
  return plan;
}

async function applyExaEnv(plan) {
  const lines = [];
  for (const action of plan) {
    if (action.action === "missing") {
      lines.push(`skipped ${action.target} (missing)`);
    } else if (action.action === "write") {
      await atomicWrite(action.target, action.content, action.mode);
      lines.push(`enabled OPENCODE_ENABLE_EXA in ${action.target}`);
    }
  }
  return lines;
}

async function resolveDestination(options) {
  if (options.scope === "project") {
    const projectRoot = path.resolve(options.projectDir);
    await assertNoSymlinkComponents(projectRoot);
    const stats = await lstat(projectRoot);
    if (!stats.isDirectory()) fail(`project path is not a directory: ${projectRoot}`);
    return path.join(projectRoot, ".opencode", "agents");
  }

  const configuredRoot = process.env.XDG_CONFIG_HOME || path.join(os.homedir(), ".config");
  if (!path.isAbsolute(configuredRoot)) fail("XDG_CONFIG_HOME must be an absolute path");
  return path.join(configuredRoot, "opencode", "agents");
}

async function preflight(agents, destinationDir, force) {
  await assertNoSymlinkComponents(destinationDir);
  const writes = [];

  for (const agent of agents) {
    const destination = path.join(destinationDir, `${agent.name}.md`);
    const stats = await statOrNull(destination);
    if (!stats) {
      writes.push({ ...agent, destination, previous: null });
      continue;
    }
    if (stats.isSymbolicLink() || !stats.isFile()) fail(`unsafe destination: ${destination}`);

    const existing = await readFile(destination, "utf8");
    if (existing === agent.content) continue;
    if (!force) fail(`destination exists with different content: ${destination} (use --force to replace)`);
    writes.push({ ...agent, destination, previous: existing });
  }
  return writes;
}

async function writeAgent(write) {
  if (write.previous === null) {
    await writeFile(write.destination, write.content, { encoding: "utf8", flag: "wx" });
    return;
  }

  const currentStats = await lstat(write.destination);
  if (currentStats.isSymbolicLink() || !currentStats.isFile()) {
    fail(`destination changed during install: ${write.destination}`);
  }
  const current = await readFile(write.destination, "utf8");
  if (current !== write.previous) fail(`destination changed during install: ${write.destination}`);
  await atomicWrite(write.destination, write.content, currentStats.mode & 0o7777);
}

async function preflightUninstall(agents, destinationDir, force) {
  await assertNoSymlinkComponents(destinationDir);
  const removals = [];

  for (const agent of agents) {
    const destination = path.join(destinationDir, `${agent.name}.md`);
    const stats = await statOrNull(destination);
    if (!stats) continue;
    if (stats.isSymbolicLink() || !stats.isFile()) fail(`unsafe destination: ${destination}`);

    const existing = await readFile(destination, "utf8");
    if (existing !== agent.content && !force) {
      fail(`destination exists with different content: ${destination} (use --force to remove)`);
    }
    removals.push({ destination });
  }
  return removals;
}

async function checkInstallation(options, agents, destinationDir) {
  await assertNoSymlinkComponents(destinationDir);
  const problems = [];

  for (const agent of agents) {
    const destination = path.join(destinationDir, `${agent.name}.md`);
    const stats = await statOrNull(destination);
    if (!stats) {
      problems.push(`missing ${destination}`);
      continue;
    }
    if (stats.isSymbolicLink() || !stats.isFile()) {
      problems.push(`different ${destination}`);
      continue;
    }
    const existing = await readFile(destination, "utf8");
    if (existing !== agent.content) problems.push(`different ${destination}`);
  }

  if (options.scope === "global") {
    const home = os.homedir();
    for (const name of [".zshenv", ".bashrc"]) {
      const target = path.join(home, name);
      const current = await readShellConfig(target);
      if (current && !hasExaExport(current.existing)) {
        problems.push(`missing OPENCODE_ENABLE_EXA in ${target}`);
      }
    }
  }

  if (problems.length === 0) {
    console.log(`Up to date: ${agents.length} agent files in ${destinationDir}`);
    return;
  }
  for (const problem of problems) console.log(problem);
  process.exitCode = 1;
}

async function main(options) {
  const repositoryRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
  const sourceDir = path.join(repositoryRoot, "marketplace", "plugins", "myagents", "agents");
  const godspeedDirective = await readFile(
    path.join(repositoryRoot, "marketplace", "plugins", "godspeed-core", "directive.md"),
    "utf8",
  );
  if (!godspeedDirective.endsWith("\n")) fail("canonical Godspeed directive must end with a newline");
  const destinationDir = await resolveDestination(options);
  const agents = [
    ...await loadAgents(sourceDir, godspeedDirective),
    ...await loadTheNetShark(repositoryRoot, godspeedDirective),
  ];

  if (options.check) {
    await checkInstallation(options, agents, destinationDir);
    return;
  }

  if (options.uninstall) {
    const removals = await preflightUninstall(agents, destinationDir, options.force);
    const exaPlan = options.scope === "global" ? await planExaEnvUninstall(os.homedir()) : null;
    if (options.dryRun) {
      for (const removal of removals) console.log(`would remove ${removal.destination}`);
      for (const action of exaPlan || []) {
        if (action.action === "write") console.log(`would write ${action.target}`);
      }
      console.log(`Would remove ${removals.length}; missing ${agents.length - removals.length}; destination ${destinationDir}`);
      return;
    }

    for (const removal of removals) await unlink(removal.destination);
    if (exaPlan) {
      for (const action of exaPlan) {
        if (action.action !== "write") continue;
        await atomicWrite(action.target, action.content, action.mode);
        console.log(`removed managed OPENCODE_ENABLE_EXA from ${action.target}`);
      }
    }
    console.log(`Removed ${removals.length}; missing ${agents.length - removals.length}; destination ${destinationDir}`);
    return;
  }

  const writes = await preflight(agents, destinationDir, options.force);
  const exaPlan = options.scope === "global" ? await planExaEnvInstall(os.homedir()) : null;
  if (options.dryRun) {
    for (const write of writes) console.log(`would write ${write.destination}`);
    for (const action of exaPlan || []) {
      if (action.action === "write") console.log(`would write ${action.target}`);
    }
    console.log(`Would install ${writes.length}; unchanged ${agents.length - writes.length}; destination ${destinationDir}`);
    return;
  }

  await mkdir(destinationDir, { recursive: true });
  await assertNoSymlinkComponents(destinationDir);
  const destinationStats = await lstat(destinationDir);
  if (!destinationStats.isDirectory()) fail(`destination is not a directory: ${destinationDir}`);

  for (const write of writes) await writeAgent(write);
  if (options.scope === "global") {
    for (const line of await applyExaEnv(exaPlan)) console.log(line);
  } else {
    console.log("Project scope leaves OPENCODE_ENABLE_EXA untouched; rerun with --global to enable it.");
  }
  console.log(`Installed ${writes.length}; unchanged ${agents.length - writes.length}; destination ${destinationDir}`);
}

const cliArguments = process.argv.slice(2);
if (cliArguments.length === 1 && (cliArguments[0] === "--help" || cliArguments[0] === "-h")) {
  console.log(USAGE);
} else {
  let options;
  try {
    options = parseArgs(cliArguments);
  } catch (error) {
    console.error(`Error: ${error.message}`);
    process.exitCode = 2;
  }
  if (options) {
    main(options).catch((error) => {
      console.error(`Error: ${error.message}`);
      process.exitCode = 1;
    });
  }
}
