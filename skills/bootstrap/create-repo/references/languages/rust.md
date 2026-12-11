# Language: Rust

Language-level conventions for any Rust repo. Combine with a product shape
(`shapes/cli.md`, `shapes/library.md`, ...) and `ci.md`. For a compiled binary
shipped to users, prefer the `intersections/rust-cli.md` reference, which makes
the points below concrete.

- **Toolchain.** Stable Rust. Use `rustfmt` and `clippy` as strict gates (deny
  warnings); consider `cargo nextest` for faster, clearer test runs. Pin the
  toolchain in `rust-toolchain.toml` (channel, `components` —
  `rustfmt`/`clippy`/`llvm-tools` — and the release `targets`) as the single
  source of truth, and have CI install from it rather than from a separate action
  pin.
- **Cargo build configuration.** A root `.cargo/config.toml` carries two keys
  every cargo invocation anywhere inside the clone reads:
  `build.target-dir = "target"` and `profile.dev.debug = 1`. `target-dir` is
  resolved relative to the directory holding `.cargo/`, so every crate in the
  clone — workspace members and any crate outside the workspace alike — builds
  into `<clone>/target` rather than a `target/` per crate, and a second clone or
  worktree of the repo, carrying its own copy of the file, builds into its own
  root: the target directory is per clone/worktree and is **never shared across
  worktrees or across repositories** (concurrent builds must not contend for
  one), so never point it outside the clone. `debug = 1` (an integer: cargo's
  "limited" level, line tables only) keeps `file:line` for backtraces and
  `cargo llvm-cov` while the full debuginfo cargo writes by default (`debug = 2`)
  stays off the disk; the `test` profile inherits it from `dev`, and `release`
  (and any other profile a repo declares) is untouched. Both keys live in the
  config file rather than `Cargo.toml` because a manifest `[profile]` reaches
  only the workspace that declares it while the config file reaches every crate
  under the clone — and `target-dir` can live nowhere else. Existing
  `[profile.dev]` keys in a manifest (`opt-level`, `package."*"`) stay where
  they are: config-file profile keys merge with manifest ones key by key. Where
  a `.cargo/config.toml` already exists, merge the keys into its `[build]` /
  `[profile.dev]` tables (a TOML table may appear once); where none exists,
  create it with exactly this text:

  ```toml
  # Build configuration every cargo invocation anywhere inside this clone reads.
  #
  # `target-dir` here is resolved relative to this file's parent directory, so every
  # crate in this clone — workspace members and any crate outside the workspace
  # alike — builds into `<clone>/target`, and a second clone or worktree of this
  # repository, carrying its own copy of this file, builds into its own root. Never
  # point this outside the clone: concurrent worktrees must not share one target
  # directory.
  [build]
  target-dir = "target"

  # Line tables only for dev and test builds (`test` inherits `dev`): backtraces and
  # coverage keep file:line, and the full debuginfo cargo writes by default
  # (`debug = 2`) stays off the disk. `release` is untouched.
  [profile.dev]
  debug = 1
  ```

  `check_repo_baseline.py` holds every repo containing a `Cargo.toml` to exactly
  these two values; the `CARGO_TARGET_DIR` variable or `--target-dir` still
  override the file for the one invocation that sets them.
- **MSRV (when you promise one).** Declare `rust-version` once in
  `[workspace.package]` and inherit it per crate, set
  `msrv` in `clippy.toml` so clippy flags too-new APIs, and add a `just msrv`
  recipe (`cargo +<msrv> check --locked --all-targets --all-features`). Run it in
  CI if the minimum is a real commitment, not just documentation.
- **Tests run in the gate, including e2e.** `cargo test` / `cargo nextest run`
  — and the integration/e2e tests under `tests/` — run in the default
  `just check` and in CI. Do **not** mark e2e tests `#[ignore]` to keep them out
  of the default run: `cargo test` skips ignored tests by default, so that
  quietly makes realistic coverage opt-in and defeats its purpose. `#[ignore]`
  is for the rare test that must be invoked explicitly (e.g. needs live
  credentials), not a way to speed up the gate. Split genuinely slow journeys
  into their own project, which `just check` still runs — see "Splitting the
  suite" below — never out of the gate entirely.
- **Coverage in the gate.** Measure coverage in the gate and fail below the
  threshold: `cargo llvm-cov` per project, with the enforcing
  `coverage-merge.mjs --fail-under-lines 96` on the merged LCOV once the suite
  spans projects, per "Splitting the suite" below. The Rust default floor is 96 on
  the LCOV basis (why: "Coverage survives the split" below); lower it only with a
  documented reason in `AGENTS.md`. Coverage is a default gate, not opt-in.
- **Supply chain as a dedicated gate job.** Commit a `deny.toml` (advisories, an
  explicit `licenses` allow-list, `bans`, `sources`) and run `cargo deny check`
  plus `cargo machete` (unused dependencies) as their own step / CI job — run
  once on Linux, not duplicated across the OS matrix. This is a default gate, not
  a "when you distribute" extra.
- **Boundary validation.** Validate external input at the edges; model invalid
  states out with the type system where practical.
- **Cross-platform.** Build and test on Linux, macOS, and Windows when the
  artifact ships to users; produce release binaries from CI.
- **Releases.** Tag-driven and decoupled from versioning (see `releasing.md`;
  `release-plz` is the common driver). Build per-platform archives in CI with
  `taiki-e/upload-rust-binary-action` (`bin`, an `archive` name like
  `<bin>-<tag>-<target>`, `checksum: sha256`, `include: README/LICENSE/CHANGELOG`)
  on **native runners** per target (`ubuntu-24.04-arm` for `aarch64` Linux,
  macOS runners for Darwin) rather than cross-compiling everything. For a
  binary-only tool, `publish = false` and ship via GitHub Releases +
  `cargo install --git` / `install.sh`; crates.io is a separate, optional surface.
- **Performance (optional, informational).** For hot paths, add a bench tier
  (Criterion + `hyperfine` + `critcmp`, optionally `samply`/cachegrind) that
  posts a PR comment and **never gates** — keep it out of `just check`. See the
  bench-tier note in `ci.md`.
- **Command mapping.** The root recipes delegate to the orchestrator, which runs
  the per-project targets named below.
  - `just bootstrap` -> fetch toolchain + `cargo fetch` at the workspace root
    (one resolve covering every crate)
  - `just check` -> `nx affected -t format lint test build` plus the repo-level
    `coverage` and supply-chain targets, with the per-project targets running
    `cargo fmt --check`, `cargo clippy -- -D warnings`, and the tests under
    coverage, and coverage enforced on the merged LCOV reports
    (`coverage-merge.mjs --fail-under-lines 96`)
  - `just upgrade` -> `cargo update`, then re-run `just check`

## Projects, the Cargo workspace, and the graph

Nx runs the targets; **Cargo resolves the dependencies**. Both layers describe
the same projects and meet at the crate directory.

- **One `Cargo.toml` per crate, one `Cargo.lock` for the repo.** The root
  `Cargo.toml` is a virtual manifest carrying `[workspace] members = [...]` and
  a `[workspace.dependencies]` table every member inherits from
  (`serde = { workspace = true }`); each crate has its own `Cargo.toml`. Cargo
  resolves the whole workspace into a single root `Cargo.lock` — never a lockfile
  per crate. `rust-toolchain.toml` is likewise workspace-wide, not per crate.
- **The project definition sits beside the manifest.** `project.json` lives in
  the same directory as that crate's `Cargo.toml`, so Nx and Cargo agree on where
  a project starts and ends. A cross-project edge is a real path dependency
  (`foo = { path = "../foo" }`, or `workspace = true` against a workspace member),
  which is what makes the Nx edge true rather than merely declared.
- **Inherit the shared metadata.** Put `version`, `edition`, `rust-version`
  (MSRV), and `license` in `[workspace.package]` and inherit them per crate
  (`rust-version.workspace = true`) so one logical version spans every manifest —
  which is what makes a single `set-version.sh` possible when you cut releases.
- **Test-only crates are workspace members too.** A `<bin>-e2e` crate is a
  `publish = false` member holding only `tests/`; it takes a dev-dependency on
  the crate it drives, so it resolves against the same lock.

### Splitting the suite

- **The runner is invoked per crate.** A project's `test` target runs
  `cargo nextest run -p <crate>` (or `cargo test -p <crate>`), so it builds and
  runs only that crate's tests. One workspace-wide `cargo test --workspace` is
  the thing the split replaces: it rebuilds and reruns everything for any change.
- **Fast tier with the code, the binary tier in its own crate.** Unit tests and
  the crate's own `tests/` integration tests are the library crate's `test`
  target. The suite that spawns the compiled binary (`assert_cmd`) moves into its
  own `<bin>-e2e` crate/project whose `test` target `dependsOn` the binary
  crate's `build`, so it runs against a real freshly-built artifact and an
  unrelated library change cannot reach it. Same for any suite that needs a
  container or a live service.
- **`#[ignore]` is still not a tiering mechanism.** The split is what makes the
  slow tier skippable; `#[ignore]` only makes it invisible. Keep `#[ignore]` for
  the live tier that genuinely needs real services or credentials — it stays
  compiled, and a dedicated workflow runs it.
- **Coverage survives the split by combining cached results, not by lowering.**
  A per-crate floor starts failing the moment the binary's e2e tier moves into a
  sibling crate, because the binary crate's own run no longer sees the lines that
  tier covers, so measure per crate and enforce once over the union. A coverage
  result is cached on a key that covers everything the run reads, and the floor
  is computed by merging every unit's cached LCOV:
  - **Each coverage unit is a cached target whose only output is its own LCOV
    report.** A crate's `test` target runs
    `scripts/coverage-unit.sh <unit> -- nextest --locked -p <crate>` on Linux; its
    `outputs` are exactly `{workspaceRoot}/target/coverage-units/<unit>.lcov`, no
    `.profdata` and no instrumented object. `<unit>` is the Nx project name, or
    `<project>-<tier>` where one project owns several units. Other platforms run
    the same tests uninstrumented and write no report.
  - **The key covers everything the run reads:** its sources and tests, its
    dependencies' sources (a dependency's own `tests/` reach no other crate's run,
    so they stay out and a change to them re-runs only that crate's unit),
    version-free manifests, `Cargo.lock`, the toolchain (`rust-toolchain.toml` and
    runtime `rustc -vV`), the tool pins with each tool's reported version
    (`cargo-llvm-cov`, nextest, `llvm-profdata`, `llvm-cov`, `llvm-readobj`), the two scripts and
    the unit's own recipe, every environment variable that selects what runs, and
    the platform. The package version stays out of the key, because LCOV identifies
    a line by file and line number and a report from an older version merges
    exactly with one from a newer; it stays in only where the unit's result depends
    on its value, such as a test comparing it to a release manifest, by adding the
    `--keep-version` runtime input.
  - **A project declares its tier, and with it whether it is a unit, by one Nx
    tag.** `tags` in its `project.json` holds at most one `tier:` entry — a key of
    its own, so it never collides with a boundary `type:` tag — and the composer
    reads it before rewriting anything:
    - `tier:unit`, `tier:integration` or `tier:e2e` — a gate tier whose run
      produces a report: its `test` target becomes the coverage unit above and
      the merge depends on it. No `tier:` tag is the same, since a target belongs
      to the affected tier unless promoted out (`ci.md`).
    - `tier:live` — the credential-gated live suite of "Splitting the suite"
      above, run by its own workflow; `tier:uncovered` — a suite that produces no
      report, such as one holding only `#[ignore]`d tests. The composer leaves
      either project's definition whole — no coverage unit and no shared test-cache
      rewrite — and keeps it out of the merge, which
      would otherwise refuse the report it never writes.
    - When every project is `tier:live` or `tier:uncovered` there is no unit, and
      the composer writes no `coverage` merge at all.
    - The composer refuses a project it cannot place — `tags` that is not a list
      of strings, a `targets`, `test` target or `test` command of the wrong JSON
      type, two `tier:` tags, an unknown one, no tag over a `test` command
      selecting ignored tests
      (`--ignored`, `--include-ignored`, `--run-ignored`), or `tier:live` /
      `tier:uncovered` over a `test` target still running `coverage-unit.sh` —
      naming it and the fix, and writes nothing.
  - **A unit that spawns another crate's binary reaches it through that crate's
    uncached `coverage-build` target**, a `dependsOn` from the unit, never through
    the crate's coverage run; its key also covers every source the binary is built
    from. So the journeys still find the binary, and still attribute its lines,
    when the other crate's coverage is a cache hit.
  - **The repository-level `coverage` target depends on every unit, and only on
    units, and merges their LCOV** with `scripts/coverage-merge.mjs --fail-under-lines 96 --dir
    target/coverage-units --unit <every unit>`. It reads only the files the units
    just produced or restored, and refuses a missing report, a file no unit owns,
    a malformed record or an absolute path, so a stale report cannot reach the
    total. It builds nothing, so it needs no instrumented objects.
  - **The default floor is 96 on the LCOV basis.** LCOV counts fewer lines than
    `cargo llvm-cov report`, so it reads higher on the same tests. A new repository
    has no measured gap, so the default takes the largest gap measured across the
    existing repositories, 0.88 points, over the old 95 default (95.88) and rounds
    up to a whole number. A repository with a measured gap may set today's floor
    plus that gap, rounded up to two decimals. 95 stays the default bar for other
    languages, whose coverage tools were not measured.

  Dropping the aggregate target, or lowering the bar because the split made a
  crate's own number look bad, is losing the gate rather than splitting it.

### Target names

Each Rust project declares the repo-uniform target names, each calling cargo
directly so `nx run-many -t lint` reaches it alongside a Python or TypeScript
project: `format` -> `cargo fmt -p <crate> --check`, `lint` ->
`cargo clippy -p <crate> --all-targets -- -D warnings`, `test` -> nextest as
above, and `build` -> `cargo build -p <crate>`. Rust has no separate `typecheck`
target — `cargo clippy`/`build` type-check as they go, so declare no empty
`typecheck` rather than a no-op one. `test-compile` is the `test` command compiling
without running, instrumented on Linux so the warm cache holds the build a coverage unit runs
(`scripts/coverage-unit.sh --cargo -- nextest run --no-run --locked -p <crate>`):
`just ci-warm` runs it with `build` and `coverage-build` on a push to main, so the cache a pull
request restores holds what its `test` target compiles. It has the same profile, features and
flags as `test`, a difference being a dependency every pull request compiles again, and it is
`cache: false`, which the composer enforces, because a replayed task compiles nothing. The
repo-level `coverage` target is the one aggregate and carries the same name in every language; the supply-chain check
(`cargo deny` + `cargo machete`) is workspace-wide by nature and stays a
repo-level target too.

## Verification

- [ ] **Toolchain.** Stable Rust with `rustfmt` and `clippy -D warnings` as
  strict gates; the toolchain is pinned in `rust-toolchain.toml` (channel,
  components, release targets) and CI installs from it.
- [ ] **Cargo build configuration.** The root `.cargo/config.toml` carries
  `build.target-dir = "target"` (a string) and `profile.dev.debug = 1` (an
  integer), so every crate in the clone builds into `<clone>/target` with
  line-table debuginfo for dev and test builds while `release` is untouched; the
  target directory is never pointed outside the clone nor shared across
  worktrees or repositories. `check_repo_baseline.py` fails a repo holding a
  `Cargo.toml` when the file is missing or either key carries another value.
- [ ] **MSRV (if promised).** `rust-version` in `[workspace.package]` and
  inherited per crate, `msrv` in `clippy.toml`, and a `just msrv` recipe — run in
  CI when the minimum is a real commitment.
- [ ] **Tests incl. e2e in the gate.** `cargo test` / `cargo nextest run` and the
  `tests/` integration/e2e run in `just check` and CI — via their projects'
  `test` targets; e2e is not `#[ignore]`-d out of the default run.
- [ ] **Coverage enforced.** Each crate's tests run under `cargo llvm-cov` in the
  gate and `coverage-merge.mjs --fail-under-lines 96` fails it below the bar, on
  the merged LCOV once the suite spans projects.
- [ ] **Supply-chain gate.** A committed `deny.toml` plus `cargo deny check` and
  `cargo machete` run as their own Linux-only step/job.
- [ ] **Release archives.** Per-platform archives are built in CI on native
  runners (see `releasing.md` / `intersections/rust-cli.md`).
- [ ] **Cargo workspace under the graph.** A root virtual `Cargo.toml` declares
  `[workspace] members` with shared `[workspace.dependencies]` /
  `[workspace.package]` metadata inherited per crate, each crate has its own
  `Cargo.toml` with a `project.json` beside it, cross-crate edges are real path /
  workspace dependencies, and the repo has exactly one `Cargo.lock` and one
  workspace-wide `rust-toolchain.toml`.
- [ ] **Suite split into projects.** `cargo nextest run -p <crate>` runs per
  project (not one `--workspace` sweep); unit and `tests/` integration are the
  library crate's `test` target, and the compiled-binary suite is its own
  `<bin>-e2e` crate whose `test` `dependsOn` the binary crate's `build`.
- [ ] **Coverage combined from cached units and still gating.** Each crate's `test`
  is a cached coverage unit whose only output is its own LCOV report, on a key
  that covers its sources, tests, dependencies' sources, version-free manifests,
  `Cargo.lock`, the toolchain and the coverage tool pins; a spawned binary comes
  from the other crate's uncached `coverage-build`; and a repo-level `coverage`
  target depending on every unit merges their LCOV at
  `--fail-under-lines 96`, failing the build below the bar.
- [ ] **Uniform target names.** Each Rust project declares `format` / `lint` /
  `test` / `build` calling cargo, so `nx affected` and `run-many` reach them by
  name in a polyglot repo.
