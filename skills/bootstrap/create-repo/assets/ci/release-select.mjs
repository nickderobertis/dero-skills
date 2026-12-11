// Chooses the next lockstep release of every package this repository publishes, and
// moves every published manifest and CHANGELOG.md to it, before
// scripts/release-propose.sh opens or updates the release pull request. The selection
// contract is references/releasing.md's "Selecting a mixed workspace's lockstep release
// level" in the create-repo skill.
//
// Usage: bun scripts/release-select.mjs
//   RELEASE_PLZ  optional release-plz binary whose `update` decision joins the others.
//
// Records `X.Y.Z` or `none` in target/release-proposal, the new CHANGELOG.md
// section in target/release-notes.md, and the files scripts/set-version.sh created in
// target/release-created. One line on success. Exit codes: 0 every
// manifest is at the proposed version, or nothing proposed one; 1 a step failed;
// 2 invalid invocation.
import { spawnSync } from 'node:child_process';
import { existsSync, lstatSync, mkdirSync, readFileSync, realpathSync, rmSync, writeFileSync } from 'node:fs';
import { isAbsolute, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const LEVELS = ['none', 'patch', 'minor', 'major'];
// Held to references/releasing.md's bump policy by the create-repo skill's tests/lockstep-release/.
const RELEASE_TYPES = new Map([['feat', 'minor'], ['fix', 'patch'], ['perf', 'patch'], ['refactor', 'patch'], ['build', 'patch']]);
const GROUPS = new Map([['feat', 'Added'], ['fix', 'Fixed'], ['perf', 'Performance'], ['refactor', 'Other'], ['build', 'Other']]);
const VERSION_RE = /^(\d+)\.(\d+)\.(\d+)$/;
// compose_repo_plan.py's published_paths() rules, per ecosystem; the skill's tests/lockstep-release/
// holds the two classifiers equal over one workspace.
const SKIPPED_PARTS = {
  cargo: new Set(['node_modules', 'target', '.git', 'tests', 'fixtures']),
  npm: new Set(['node_modules', '.git', 'tests', 'fixtures']),
  python: new Set(['node_modules', '.git', '.venv', 'tests', 'fixtures']),
};

function fail(problem, next, status = 1) {
  process.stderr.write(`release-select: ${problem}; ${next}\n`);
  process.exit(status);
}

const root = fileURLToPath(new URL('..', import.meta.url));
const realRoot = realpathSync(root);

// The absolute path of a file this reads or writes, refused where any symlink on the way to
// it — dangling or not — leads outside the checkout, so nothing outside is read or written.
function own(path) {
  let at = root;
  for (const part of path.split('/')) {
    at = join(at, part);
    let stat;
    try {
      stat = lstatSync(at);
    } catch {
      break;
    }
    if (!stat.isSymbolicLink()) continue;
    let real;
    try {
      real = relative(realRoot, realpathSync(at));
    } catch {
      real = '..';
    }
    if (real === '..' || real.startsWith(`..${sep}`) || isAbsolute(real)) {
      fail(`${path} resolves through a symlink out of the repository (${relative(root, at)})`, 'replace the symlink with the file itself');
    }
  }
  return join(root, path);
}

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
    // llmlint: ignore[scripts_runtime_independent] Node ships no TOML parser, and every manifest this reads but package.json is TOML; the composed release-plz.yml installs the pinned bun (oven-sh/setup-bun) and launches this as `bun scripts/release-select.mjs`, the shape's JS runner, so its parser is part of the runtime the consumer is given rather than a second, hand-written TOML grammar here.
    return Bun.TOML.parse(readFileSync(own(relative), 'utf8'));
  } catch (error) {
    fail(`${relative} is not readable TOML (${error.message})`, 'fix it, then rerun');
  }
}

function readJson(relative) {
  try {
    return JSON.parse(readFileSync(own(relative), 'utf8'));
  } catch (error) {
    fail(`${relative} is not readable JSON (${error.message})`, 'fix it, then rerun');
  }
}

const isObject = (value) => typeof value === 'object' && value !== null && !Array.isArray(value);

// A manifest's version: { version } where it states one, { inherits: true } where it takes
// the root's (`version.workspace = true`) or its build backend's (`dynamic`).
function manifestVersion(kind, path) {
  if (kind === 'npm') {
    const version = readJson(path).version;
    if (typeof version === 'string' && VERSION_RE.test(version)) return { version };
    fail(`${path} states version ${JSON.stringify(version)}, not X.Y.Z`, 'state the lockstep version there');
  }
  const data = readToml(path);
  if (kind === 'python') {
    const { project } = data;
    if (!isObject(project)) fail(`${path} has no [project] table`, 'add one, or stop publishing it');
    const dynamic = project.dynamic ?? [];
    if (!Array.isArray(dynamic) || !dynamic.every((field) => typeof field === 'string')) {
      fail(`${path} states [project] dynamic ${JSON.stringify(dynamic)}, not a list of field names`, 'make it a list of strings');
    }
    if (project.version === undefined && dynamic.includes('version')) return { inherits: true };
    if (typeof project.version === 'string' && VERSION_RE.test(project.version)) return { version: project.version };
    fail(`${path} states [project] version ${JSON.stringify(project.version)}, not X.Y.Z`, 'state the lockstep version, or list `version` in [project] dynamic');
  }
  const table = path === 'Cargo.toml' && isObject(data.workspace?.package) ? data.workspace.package : data.package;
  const version = table?.version;
  if (path !== 'Cargo.toml' && isObject(version) && version.workspace === true) return { inherits: true };
  if (typeof version === 'string' && VERSION_RE.test(version)) return { version };
  return fail(`${path} states version ${JSON.stringify(version)}, not X.Y.Z or \`version.workspace = true\``, 'state the lockstep version there');
}

function lockstepVersion() {
  if (!existsSync(join(root, 'Cargo.toml'))) {
    fail('there is no root Cargo.toml to read the lockstep version from', 'run it in a composed Rust workspace', 2);
  }
  return manifestVersion('cargo', 'Cargo.toml').version;
}

function levelOf(message, major) {
  const subject = message.split('\n', 1)[0];
  const parsed = /^([a-z]+)(\([^)]*\))?(!)?: \S/.exec(subject);
  if (!parsed) return 'none';
  if (parsed[3] || /^BREAKING[ -]CHANGE: /m.test(message.slice(subject.length))) {
    return major >= 1 ? 'major' : 'minor';
  }
  return RELEASE_TYPES.get(parsed[1]) ?? 'none';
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

function optional(path, field, value, type) {
  if (value !== undefined && !type(value)) fail(`${path} states ${field} ${JSON.stringify(value)}, which is not valid there`, 'fix the manifest, then rerun');
  return value;
}

// Which of a project's manifests publish, by compose_repo_plan.py's published_paths() rules.
function publishedManifests(projectRoot) {
  const at = (file) => (projectRoot === '.' ? file : `${projectRoot}/${file}`);
  const skipped = (kind) => projectRoot.split('/').some((part) => SKIPPED_PARTS[kind].has(part));
  const manifests = [];
  if (!skipped('cargo') && existsSync(join(root, at('Cargo.toml')))) {
    const data = readToml(at('Cargo.toml'));
    const crate = optional(at('Cargo.toml'), '[package]', data.package, isObject);
    const publish = crate && optional(at('Cargo.toml'), 'publish', crate.publish, (v) => typeof v === 'boolean' || (Array.isArray(v) && v.every((r) => typeof r === 'string')));
    if (crate && publish !== false) manifests.push({ kind: 'cargo', path: at('Cargo.toml') });
  }
  if (!skipped('npm') && existsSync(join(root, at('package.json')))) {
    const data = readJson(at('package.json'));
    if (!isObject(data)) fail(`${at('package.json')} is not a JSON object`, 'fix it, then rerun');
    if (optional(at('package.json'), 'private', data.private, (v) => typeof v === 'boolean') !== true) {
      manifests.push({ kind: 'npm', path: at('package.json') });
    }
  }
  if (!skipped('python') && existsSync(join(root, at('pyproject.toml')))) {
    const data = readToml(at('pyproject.toml'));
    const project = optional(at('pyproject.toml'), '[project]', data.project, isObject);
    const uv = optional(at('pyproject.toml'), '[tool.uv]', data.tool?.uv, isObject);
    const packaged = optional(at('pyproject.toml'), '[tool.uv] package', uv?.package, (v) => typeof v === 'boolean');
    if (project && packaged !== false) manifests.push({ kind: 'python', path: at('pyproject.toml') });
  }
  return manifests;
}

function publishedProjects() {
  mkdirSync(own('target'), { recursive: true });
  const graphFile = own('target/release-graph.json');
  // llmlint: ignore[scripts_runtime_independent] The composed Rust workspace this ships into is an Nx graph the composer writes (nx.json, the nx pin in package.json) and the workflow installs with `just bootstrap` first; the selection contract is that graph, so this asks the consumer's own Nx, never this repository's tooling.
  run('bunx', ['nx', 'graph', `--file=${graphFile}`], 'nx could not write the project graph', 'fix what it reports (just bootstrap installs the workspace)', { NX_DAEMON: 'false' });
  const nodes = readJson('target/release-graph.json')?.graph?.nodes;
  rmSync(graphFile, { force: true });
  // This guard and the root guard below have no journey: Nx writes this graph and derives
  // each root from where the project's file sits, so provoking either means doubling Nx,
  // the graph the journeys run for real. Each costs one branch; a rewrite outside the
  // checkout is what they rule out.
  if (!isObject(nodes)) fail('nx wrote a project graph without graph.nodes', 'rerun `bunx nx graph --file=graph.json` and read what it wrote');
  const published = new Map();
  for (const [name, node] of Object.entries(nodes)) {
    const declared = node?.data?.root;
    const inside = typeof declared === 'string' ? relative(root, resolve(root, declared)) : '..';
    // Through symlinks too: a manifest it rewrites must be the checkout's own.
    const real = inside.startsWith('..') || !existsSync(join(root, inside)) ? '..' : relative(realRoot, realpathSync(join(root, inside)));
    if ([inside, real].some((path) => path === '..' || path.startsWith(`..${sep}`) || isAbsolute(path))) {
      fail(`nx names project ${name} with root ${JSON.stringify(declared)}, not a directory inside the repository`, `rerun \`bunx nx show project ${name}\` and fix its root`);
    }
    const manifests = publishedManifests(inside === '' ? '.' : inside.split(sep).join('/'));
    if (manifests.length) published.set(name, manifests);
  }
  if (!published.size) {
    fail('no Nx project publishes a package (a Cargo crate, a non-private package.json or a pyproject.toml [project])', "give each published package's directory a project.json, or check `bunx nx show projects`");
  }
  return published;
}

function affectsPublished(published, base, head) {
  // llmlint: ignore[scripts_runtime_independent] The affected graph is the selection contract, asked of the consumer workspace's own Nx as publishedProjects() above says.
  const answer = run('bunx', ['nx', 'show', 'projects', '--affected', `--base=${base}`, `--head=${head}`, '--json'], `nx could not name the projects affected between ${base} and ${head}`, 'fix what it reports (just bootstrap installs the workspace)', { NX_DAEMON: 'false' });
  let names;
  try {
    names = JSON.parse(answer);
  } catch {
    names = null;
  }
  // No test provokes this: Nx emits it, and making it misanswer means doubling Nx, the
  // affected graph the journeys exist to run for real. The guard costs one branch.
  if (!Array.isArray(names) || !names.every((n) => typeof n === 'string')) {
    process.stderr.write(answer);
    fail(`nx's answer for the projects affected between ${base} and ${head} is not a JSON array of names (above)`, `run \`bunx nx show projects --affected --base=${base} --head=${head} --json\` and fix what it prints beside the array`);
  }
  return names.some((name) => published.has(name));
}

const untracked = () => new Set(git(['ls-files', '--others', '--exclude-standard', '-z'], 'git could not list untracked files', 'rerun inside the checkout').split('\0').filter(Boolean));

// release-plz's own level for the crates — the strongest move it made in the root or any
// published crate stating its own version — with everything it wrote put back.
function releasePlzLevel(binary, published) {
  const crates = [...published.values()].flat().filter((m) => m.kind === 'cargo' && m.path !== 'Cargo.toml');
  const before = new Map(['Cargo.toml', ...crates.map((m) => m.path)].map((path) => [path, manifestVersion('cargo', path).version]));
  const existing = untracked();
  const restore = () => {
    git(['checkout', '--', '.'], 'git could not restore what release-plz wrote', 'restore the checkout (git checkout -- .) and rerun');
    for (const path of untracked()) if (!existing.has(path)) rmSync(join(root, path), { force: true });
  };
  const done = spawnSync(binary, ['update'], { cwd: root, encoding: 'utf8' });
  if (done.error) fail(`RELEASE_PLZ ('${binary}') is not runnable (${done.error.message})`, 'install the release-plz .github/ci-tool-versions pins, or unset RELEASE_PLZ', 2);
  if (done.status !== 0) {
    process.stderr.write(`${done.stdout}${done.stderr}`);
    restore();
    fail('release-plz could not decide the next version (output above)', `fix what it reports (a v${before.get('Cargo.toml')} tag missing from this clone, say)`);
  }
  const moved = [...before].map(([path, was]) => [path, was, manifestVersion('cargo', path).version]);
  restore();
  let level = 'none';
  for (const [path, was, now] of moved) {
    if (!was || !now) continue;
    const [a, b] = [was, now].map((v) => VERSION_RE.exec(v).slice(1).map(Number));
    const index = a.findIndex((part, at) => part !== b[at]);
    if (index !== -1 && b[index] < a[index]) {
      fail(`release-plz moved ${path} back from ${was} to ${now}`, `check the v${before.get('Cargo.toml')} tag and release-plz's configuration, then rerun`);
    }
    level = stronger(level, levelBetween(was, now));
  }
  return level;
}

function setTomlVersion(path, table, version) {
  const lines = readFileSync(own(path), 'utf8').split('\n');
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
  if (set) writeFileSync(own(path), lines.join('\n'));
  return set;
}

function moveManifests(published, version) {
  if (!setTomlVersion('Cargo.toml', isObject(readToml('Cargo.toml').workspace?.package) ? 'workspace.package' : 'package', version)) {
    fail('the root Cargo.toml has no literal `version = "..."` line to move', 'state the lockstep version there');
  }
  for (const manifests of published.values()) {
    for (const { kind, path } of manifests) {
      if (path === 'Cargo.toml' || manifestVersion(kind, path).inherits) continue;
      if (kind === 'npm') {
        const text = readFileSync(own(path), 'utf8');
        const data = JSON.parse(text);
        data.version = version;
        const indent = /^\{\r?\n([ \t]+)/.exec(text)?.[1] ?? '  ';
        writeFileSync(own(path), `${JSON.stringify(data, null, indent)}\n`);
      } else if (!setTomlVersion(path, kind === 'cargo' ? 'package' : 'project', version)) {
        fail(`${path} states its version in no literal \`version = "..."\` line`, 'write it as one, then rerun');
      }
    }
  }
  if (existsSync(join(root, 'Cargo.lock'))) {
    run('cargo', ['update', '--workspace', '--offline', '--quiet'], 'cargo could not move Cargo.lock to the new version', 'run `cargo update --workspace` and fix what it reports');
  }
  // The repository's own hook for what no manifest says: lockfiles, cross-package pins.
  // What it creates is recorded for release-propose.sh, which commits it beside the tracked files.
  const created = [];
  if (existsSync(join(root, 'scripts', 'set-version.sh'))) {
    const existing = untracked();
    run('bash', ['scripts/set-version.sh', version], `scripts/set-version.sh could not move the rest of the tree to ${version}`, 'fix what it reports, restore the checkout (git checkout -- .) and rerun');
    for (const path of untracked()) if (!existing.has(path)) created.push(path);
  }
  for (const [path, kind] of [['Cargo.toml', 'cargo'], ...[...published.values()].flat().map((m) => [m.path, m.kind])]) {
    const stated = manifestVersion(kind, path);
    if (!stated.inherits && stated.version !== version) fail(`${path} still states ${stated.version} after the move to ${version}`, 'fix the manifest by hand, then rerun');
  }
  return created;
}

function writeChangelog(tag, version, commits) {
  const groups = {};
  for (const { type, scope, text, breaking } of commits) {
    const line = `- ${scope ? `*(${scope})* ` : ''}${breaking ? '[**breaking**] ' : ''}${text}`;
    (groups[GROUPS.get(type) ?? 'Other'] ??= []).push(line);
  }
  const today = new Date().toISOString().slice(0, 10);
  let section = `## [${version}] - ${today}\n`;
  for (const group of Object.keys(groups).sort()) section += `\n### ${group}\n\n${groups[group].join('\n')}\n`;
  if (!Object.keys(groups).length) section += `\nThe crates release-plz versioned since ${tag}.\n`;
  const path = own('CHANGELOG.md');
  const current = existsSync(path) ? readFileSync(path, 'utf8') : '# Changelog\n';
  const at = current.search(/^## /m);
  const updated = at === -1 ? `${current.replace(/\n*$/, '\n')}\n${section}` : `${current.slice(0, at)}${section}\n${current.slice(at)}`;
  writeFileSync(path, updated);
  return section;
}

function record(proposal, notes = '', created = []) {
  mkdirSync(own('target'), { recursive: true });
  writeFileSync(own('target/release-proposal'), `${proposal}\n`);
  writeFileSync(own('target/release-notes.md'), notes);
  // NUL-delimited, as git listed them: a filename may hold any byte but NUL, a newline included.
  writeFileSync(own('target/release-created'), created.map((path) => `${path}\0`).join(''));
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
const created = moveManifests(published, next);
const notes = writeChangelog(tag, next, selected);
record(next, notes, created);
console.log(`release-select: every published manifest moved from ${before} to ${next} (${level}; release-plz alone: ${plzLevel})`);
