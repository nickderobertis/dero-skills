// Chooses the next lockstep release of every package this repository publishes, and
// moves every published manifest and CHANGELOG.md to it, before
// scripts/release-propose.sh opens or updates the release pull request.
//
// The contract is references/releasing.md's "Lockstep across many manifests" in the
// create-repo skill:
//   - A published project is an Nx project whose root holds a Cargo package not
//     marked `publish = false`, a package.json that is not `private`, or a pyproject.toml with a [project] uv
//     does not mark `package = false`: the packages .github/release-published-paths
//     was derived from, found again on every run so a package added later counts.
//   - Each Conventional Commit since the tag of the current version (`vX.Y.Z`,
//     from the root Cargo.toml) that Nx says affects a published project decides a
//     level: `feat` a minor; `fix`, `perf`, `refactor` and `build` a patch; a `!` or
//     a BREAKING CHANGE footer a major from 1.0 and a minor before it.
//   - With RELEASE_PLZ naming a release-plz binary, its `update` decides one more
//     level for the crates; what it wrote is discarded, so it never masks a stronger
//     level another package's commit decided.
//   - The release is the strongest of every level, and every manifest moves to it.
//
// Usage: bun scripts/release-select.mjs
//   RELEASE_PLZ  optional release-plz binary whose decision joins the others.
//
// Records `X.Y.Z` or `none` in target/release-proposal and the new CHANGELOG.md
// section in target/release-notes.md. One line on success. Exit codes: 0 every
// manifest is at the proposed version, or nothing proposed one; 1 a step failed;
// 2 invalid invocation.
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const LEVELS = ['none', 'patch', 'minor', 'major'];
const RELEASE_TYPES = { feat: 'minor', fix: 'patch', perf: 'patch', refactor: 'patch', build: 'patch' };
const GROUPS = { feat: 'Added', fix: 'Fixed', perf: 'Performance', refactor: 'Other', build: 'Other' };
const VERSION_RE = /^(\d+)\.(\d+)\.(\d+)$/;
// The same directories published_paths() leaves out: test fixtures publish nothing.
const UNPUBLISHED_PARTS = new Set(['node_modules', 'target', '.git', 'tests', 'fixtures', '.venv']);

function fail(problem, next, status = 1) {
  process.stderr.write(`release-select: ${problem}; ${next}\n`);
  process.exit(status);
}

const root = fileURLToPath(new URL('..', import.meta.url));

function run(command, args, problem, next, env = {}) {
  const done = spawnSync(command, args, { cwd: root, encoding: 'utf8', env: { ...process.env, ...env } });
  if (done.error || done.status !== 0) {
    process.stderr.write(`${done.stdout ?? ''}${done.stderr ?? ''}${done.error ? `${done.error.message}\n` : ''}`);
    fail(`${problem} (output above)`, next);
  }
  return done.stdout;
}

const git = (args, problem, next) => run('git', args, problem, next);

function readToml(relative) {
  try {
    return Bun.TOML.parse(readFileSync(join(root, relative), 'utf8'));
  } catch (error) {
    fail(`${relative} is not readable TOML (${error.message})`, 'fix it, then rerun');
  }
}

function readJson(relative) {
  try {
    return JSON.parse(readFileSync(join(root, relative), 'utf8'));
  } catch (error) {
    fail(`${relative} is not readable JSON (${error.message})`, 'fix it, then rerun');
  }
}

// The lockstep version: [workspace.package], or the root crate's own.
function lockstepVersion() {
  if (!existsSync(join(root, 'Cargo.toml'))) {
    fail('there is no root Cargo.toml to read the lockstep version from', 'run it in a composed Rust workspace', 2);
  }
  const cargo = readToml('Cargo.toml');
  const version = cargo.workspace?.package?.version ?? cargo.package?.version;
  if (typeof version !== 'string' || !VERSION_RE.test(version)) {
    fail(`the root Cargo.toml states version ${JSON.stringify(version)}, not X.Y.Z`, 'set [workspace.package] version to the released version');
  }
  return version;
}

function levelOf(message, major) {
  const subject = message.split('\n', 1)[0];
  const parsed = /^([a-z]+)(\([^)]*\))?(!)?: \S/.exec(subject);
  if (!parsed) return 'none';
  if (parsed[3] || /^BREAKING[ -]CHANGE: /m.test(message.slice(subject.length))) {
    return major >= 1 ? 'major' : 'minor';
  }
  return RELEASE_TYPES[parsed[1]] ?? 'none';
}

const stronger = (a, b) => (LEVELS.indexOf(b) > LEVELS.indexOf(a) ? b : a);

function bump(version, level) {
  const [, major, minor, patch] = VERSION_RE.exec(version).map(Number);
  if (level === 'major') return `${major + 1}.0.0`;
  if (level === 'minor') return `${major}.${minor + 1}.0`;
  return `${major}.${minor}.${patch + 1}`;
}

function levelBetween(before, after) {
  const [a, b] = [before, after].map((v) => VERSION_RE.exec(v).slice(1).map(Number));
  if (b[0] !== a[0]) return 'major';
  if (b[1] !== a[1]) return 'minor';
  return b[2] !== a[2] ? 'patch' : 'none';
}

// Each published project's manifests, by Nx project name.
function publishedProjects() {
  mkdirSync(join(root, 'target'), { recursive: true });
  const graphFile = join(root, 'target', 'release-graph.json');
  run('bunx', ['nx', 'graph', `--file=${graphFile}`], 'nx could not write the project graph', 'fix what it reports (just bootstrap installs the workspace)', { NX_DAEMON: 'false' });
  const nodes = readJson('target/release-graph.json')?.graph?.nodes;
  rmSync(graphFile, { force: true });
  if (!nodes || typeof nodes !== 'object') fail('nx wrote a project graph without graph.nodes', 'rerun `bunx nx graph --file=graph.json` and read what it wrote');
  const published = new Map();
  for (const [name, node] of Object.entries(nodes)) {
    const projectRoot = node?.data?.root;
    if (typeof projectRoot !== 'string') fail(`nx names project ${name} without a root`, 'rerun `bunx nx show project ' + name + '`');
    if (projectRoot.split('/').some((part) => UNPUBLISHED_PARTS.has(part))) continue;
    const at = (file) => (projectRoot === '.' || projectRoot === '' ? file : `${projectRoot}/${file}`);
    const manifests = [];
    // `publish = false` is published_paths()'s rule too: such a crate ships nothing.
    const crate = existsSync(join(root, at('Cargo.toml'))) ? readToml(at('Cargo.toml')).package : undefined;
    if (crate && crate.publish !== false) {
      manifests.push({ kind: 'cargo', path: at('Cargo.toml') });
    }
    if (existsSync(join(root, at('package.json')))) {
      const data = readJson(at('package.json'));
      if (data.private !== true && typeof data.name === 'string') manifests.push({ kind: 'npm', path: at('package.json') });
    }
    if (existsSync(join(root, at('pyproject.toml')))) {
      const data = readToml(at('pyproject.toml'));
      if (data.project && data.tool?.uv?.package !== false) manifests.push({ kind: 'python', path: at('pyproject.toml') });
    }
    if (manifests.length) published.set(name, manifests);
  }
  if (!published.size) {
    fail('no Nx project publishes a package (a Cargo crate, a non-private package.json or a pyproject.toml [project])', "give each published package's directory a project.json, or check `bunx nx show projects`");
  }
  return published;
}

function affectsPublished(published, base, head) {
  const answer = run('bunx', ['nx', 'show', 'projects', '--affected', `--base=${base}`, `--head=${head}`, '--json'], `nx could not name the projects affected between ${base} and ${head}`, 'fix what it reports (just bootstrap installs the workspace)', { NX_DAEMON: 'false' });
  let names;
  try {
    names = JSON.parse(answer);
  } catch {
    names = null;
  }
  if (!Array.isArray(names) || !names.every((n) => typeof n === 'string')) {
    process.stderr.write(answer);
    fail(`nx's answer for the projects affected between ${base} and ${head} is not a JSON array of names (above)`, `run \`bunx nx show projects --affected --base=${base} --head=${head} --json\` and fix what it prints beside the array`);
  }
  return names.some((name) => published.has(name));
}

// The version a Cargo manifest states itself, or undefined where it inherits one.
function statedCargoVersion(path) {
  const data = readToml(path);
  const version = path === 'Cargo.toml' ? (data.workspace?.package?.version ?? data.package?.version) : data.package?.version;
  return typeof version === 'string' && VERSION_RE.test(version) ? version : undefined;
}

// release-plz's own level for the crates — the strongest move it made in the root or any
// published crate stating its own version — with everything it wrote put back.
function releasePlzLevel(binary, published) {
  const crates = [...published.values()].flat().filter((m) => m.kind === 'cargo' && m.path !== 'Cargo.toml');
  const before = new Map(['Cargo.toml', ...crates.map((m) => m.path)].map((path) => [path, statedCargoVersion(path)]));
  const untracked = () => new Set(git(['ls-files', '--others', '--exclude-standard', '-z'], 'git could not list untracked files', 'rerun inside the checkout').split('\0').filter(Boolean));
  const existing = untracked();
  const done = spawnSync(binary, ['update'], { cwd: root, encoding: 'utf8' });
  if (done.error) fail(`RELEASE_PLZ ('${binary}') is not runnable (${done.error.message})`, 'install the release-plz .github/ci-tool-versions pins, or unset RELEASE_PLZ', 2);
  if (done.status !== 0) {
    process.stderr.write(`${done.stdout}${done.stderr}`);
    fail('release-plz could not decide the next version (output above)', `fix what it reports (a v${before.get('Cargo.toml')} tag missing from this clone, say)`);
  }
  let level = 'none';
  for (const [path, was] of before) {
    const now = statedCargoVersion(path);
    if (was && now) level = stronger(level, levelBetween(was, now));
  }
  git(['checkout', '--', '.'], 'git could not restore what release-plz wrote', 'restore the checkout (git checkout -- .) and rerun');
  for (const path of untracked()) if (!existing.has(path)) rmSync(join(root, path), { force: true });
  return level;
}

function setTomlVersion(path, table, version) {
  const lines = readFileSync(join(root, path), 'utf8').split('\n');
  let inside = false;
  let set = false;
  for (const [index, line] of lines.entries()) {
    const header = /^\s*\[([^\[\]]+)\]\s*(#.*)?$/.exec(line);
    if (header || /^\s*\[\[/.test(line)) inside = Boolean(header) && header[1].trim() === table;
    else if (inside && /^version\s*=\s*"[^"]*"/.test(line)) {
      lines[index] = line.replace(/^version\s*=\s*"[^"]*"/, `version = "${version}"`);
      set = true;
    }
  }
  if (set) writeFileSync(join(root, path), lines.join('\n'));
  return set;
}

function moveManifests(published, version) {
  if (!setTomlVersion('Cargo.toml', readToml('Cargo.toml').workspace?.package ? 'workspace.package' : 'package', version)) {
    fail('the root Cargo.toml has no literal `version = "..."` line to move', 'state the lockstep version there');
  }
  for (const manifests of published.values()) {
    for (const { kind, path } of manifests) {
      if (kind === 'cargo') {
        // A crate stating `version.workspace = true` moves with the root.
        if (path !== 'Cargo.toml') setTomlVersion(path, 'package', version);
        continue;
      }
      if (kind === 'npm') {
        const text = readFileSync(join(root, path), 'utf8');
        const data = JSON.parse(text);
        data.version = version;
        const indent = /^\{\r?\n([ \t]+)/.exec(text)?.[1] ?? '  ';
        writeFileSync(join(root, path), `${JSON.stringify(data, null, indent)}\n`);
        continue;
      }
      const project = readToml(path).project;
      if (project.dynamic?.includes('version')) continue; // Its build backend reads it from elsewhere.
      if (!setTomlVersion(path, 'project', version)) {
        fail(`${path} states no literal [project] version`, 'state one, or list `version` in [project] dynamic');
      }
    }
  }
  if (existsSync(join(root, 'Cargo.lock'))) {
    run('cargo', ['update', '--workspace', '--offline', '--quiet'], 'cargo could not move Cargo.lock to the new version', 'run `cargo update --workspace` and fix what it reports');
  }
  // The repository's own hook for what no manifest says: lockfiles, cross-package pins.
  if (existsSync(join(root, 'scripts', 'set-version.sh'))) {
    run('bash', ['scripts/set-version.sh', version], `scripts/set-version.sh could not move the rest of the tree to ${version}`, 'fix what it reports, restore the checkout (git checkout -- .) and rerun');
  }
  for (const manifests of published.values()) {
    for (const { kind, path } of manifests) {
      const stated = kind === 'npm' ? readJson(path).version : kind === 'cargo' ? readToml(path).package.version : readToml(path).project.version;
      if (typeof stated === 'string' && stated !== version) fail(`${path} still states ${stated} after the move to ${version}`, 'fix the manifest by hand, then rerun');
    }
  }
}

function writeChangelog(tag, version, commits) {
  const groups = {};
  for (const { type, scope, text, breaking } of commits) {
    const line = `- ${scope ? `*(${scope})* ` : ''}${breaking ? '[**breaking**] ' : ''}${text}`;
    (groups[GROUPS[type] ?? 'Other'] ??= []).push(line);
  }
  const today = new Date().toISOString().slice(0, 10);
  let section = `## [${version}] - ${today}\n`;
  for (const group of Object.keys(groups).sort()) section += `\n### ${group}\n\n${groups[group].join('\n')}\n`;
  if (!Object.keys(groups).length) section += `\nThe crates release-plz versioned since ${tag}.\n`;
  const path = join(root, 'CHANGELOG.md');
  const current = existsSync(path) ? readFileSync(path, 'utf8') : '# Changelog\n';
  const at = current.search(/^## /m);
  const updated = at === -1 ? `${current.replace(/\n*$/, '\n')}\n${section}` : `${current.slice(0, at)}${section}\n${current.slice(at)}`;
  writeFileSync(path, updated);
  return section;
}

function record(proposal, notes = '') {
  mkdirSync(join(root, 'target'), { recursive: true });
  writeFileSync(join(root, 'target', 'release-proposal'), `${proposal}\n`);
  writeFileSync(join(root, 'target', 'release-notes.md'), notes);
}

if (process.argv.length > 2) fail(`it takes no arguments and received ${process.argv.length - 2}`, 'run it bare', 2);
if (git(['status', '--porcelain', '--untracked-files=no'], 'git could not read the checkout', 'run it inside the checkout').trim()) {
  fail('the checkout has uncommitted changes to tracked files', 'commit or restore them (git checkout -- .), then rerun');
}

const before = lockstepVersion();
const tag = `v${before}`;
if (spawnSync('git', ['rev-parse', '--quiet', '--verify', `refs/tags/${tag}`], { cwd: root }).status !== 0) {
  // The run that merges a release pull request cuts its tag through the forge's API
  // first, so origin has it and this clone, checked out before it existed, does not.
  git(['fetch', '--quiet', '--no-tags', 'origin', `refs/tags/${tag}:refs/tags/${tag}`], `the last release's tag ${tag} is not in this clone, and origin did not serve it`, `fetch it (git fetch --tags), or cut the ${tag} release if it never was`);
}

const published = publishedProjects();
const major = Number(VERSION_RE.exec(before)[1]);
let level = 'none';
const selected = [];
if (affectsPublished(published, tag, 'HEAD')) {
  const commits = git(['rev-list', '--reverse', '--no-merges', `${tag}..HEAD`], `git could not list the commits since ${tag}`, 'fetch the full history (git fetch --unshallow)').split('\n').filter(Boolean);
  for (const commit of commits) {
    const message = git(['log', '-1', '--format=%B', commit], `git could not read commit ${commit}`, 'repair the checkout (git fsck)');
    const commitLevel = levelOf(message, major);
    if (commitLevel === 'none' || !affectsPublished(published, `${commit}^`, commit)) continue;
    level = stronger(level, commitLevel);
    const [, type, scope, bang, text] = /^([a-z]+)(?:\(([^)]*)\))?(!)?: (.*)/.exec(message.split('\n', 1)[0]);
    selected.push({ type, scope, text, breaking: Boolean(bang) || /^BREAKING[ -]CHANGE: /m.test(message) });
  }
}
const releasePlz = process.env.RELEASE_PLZ;
const plzLevel = releasePlz ? releasePlzLevel(releasePlz, published) : 'none';
level = stronger(level, plzLevel);

if (level === 'none') {
  record('none');
  console.log(`release-select: nothing proposes a release; every manifest stays at ${before}`);
  process.exit(0);
}
const next = bump(before, level);
moveManifests(published, next);
const notes = writeChangelog(tag, next, selected);
record(next, notes);
console.log(`release-select: every published manifest moved from ${before} to ${next} (${level}; release-plz alone: ${plzLevel})`);
