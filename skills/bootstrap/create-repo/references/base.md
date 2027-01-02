# Base: always-applied invariants

The shape- and language-agnostic core that applies to *every* repo this skill
stands up, regardless of what it produces. The composer always includes this
reference first; its guidance restates the SKILL.md principles only enough to
anchor the verification items below, which are the universal checks every
composed plan carries before any shape/language/cross-cutting items are added.

<!-- llmlint: ignore-file[contracts_have_one_source_or_a_drift_gate] restating the SKILL.md principles is this file's stated purpose above: it anchors the verification items. -->

- **Agent layer first.** `AGENTS.md` (terse, always-loaded context), `CLAUDE.md`
  symlinked to it, and a narrow `.claude/settings.json` allowlist — laid down
  before the rest so the build runs with fewer approval prompts.
- **Point at loaded context only to add something.** The harness auto-loads every
  `AGENTS.md`/`CLAUDE.md` colocated with, or in an ancestor of, the files in scope,
  and every markdown doc reachable from one of those by reference (directly, or
  nested through other docs) is thereby surfaced as available to load. A pointer to a
  file in that set earns its place by saying what the reader does not have: the point
  in this routine at which to run a shared procedure ("then check the files you
  touched as the `release` skill's `## Check your finished change` says"), the
  particular section this step needs, or the source of a statement made beside it. One
  that adds none of these — a nested `AGENTS.md`
  saying "see the root `AGENTS.md`", or a referenced doc pointing back at the parent
  that linked it — is dead weight that rots when the target moves. Introducing a
  genuinely new resource (not yet reachable here) is fine; so is a plain note about a
  file's role (e.g. that `CLAUDE.md` is a symlink of `AGENTS.md`).
- **One command surface.** A `just` recipe set (`bootstrap`, `check`, `test`,
  `lint`, `format`, `upgrade`) with real bodies; `just bootstrap` works from a
  clean clone and `just check` is the full gate.
- **An Nx project graph, in every repo.** The repo is laid out as projects and
  the command surface runs targets through Nx — including when it ships one
  deliverable, where the graph exists so the test tiers and the expensive suites
  split apart and a change only pays for what it can reach. A project is a unit
  of the target/test graph, not necessarily a publishable package.
- **Strict, deterministic gate.** Format, lint, type check, and tests fail on
  issues — no warnings-only mode — with coverage measured and enforced.
- **Realistic e2e is an invariant, not a preference.** The suite is the only QA
  loop, so it drives the real artifact across real boundaries; mocking the layer
  under test is a fail. Durable behavior — it runs again, or something relies on
  it after the change lands — gets a committed realistic test for each changed branch
  that decides something, or a unit test on the function that decides it. A failure that
  already stops the run loudly, and a state no real caller can produce, owe none. Nor does
  a branch in test support, a capture or developer script or a display detail whose
  breaking would only slow somebody down, look slightly different or show at once. One-off
  code that says so at its site, and durable code whose site names why a test would cost
  more than it protects and what proved it instead, owe none; a
  behavior-preserving edit, or one to the wording alone of a label, message or log
  line, owes none. `changed_behavior_has_e2e` is the
  authoritative criterion.
  Test as close as possible to what the user does — exercise the software through its real interface (the
  CLI as a command, an HTTP route as a request, the public API as a caller, the
  UI through user-facing actions), not through internal shortcuts a real user
  could never take. Arranging the state around the action under test may take one.
- **A contract is any agreement across a seam, and storage and internal code
  boundaries are contracts too.** The criterion: two or more parties must both
  hold to it and at least one can change independently of the other. Contracts
  are found in three kinds of place, of equal standing — a **call or transport
  surface** (an HTTP route, a method signature, a CLI command or flag schema, an
  event payload); a **persistence or storage schema and the data model behind
  it** (a table and its columns, a document or key shape, an on-disk or wire
  format, a cache or queue entry, an in-memory store shared across a boundary —
  the store outlives the code that writes it, and other readers depend on its
  shape); and an **interface between internal collections of code** (what a
  package, module, library, or service inside the repo owns, and what another may
  assume of it). Those examples show how far each kind reaches, not where it
  stops: meet an unlisted store, format, or boundary and judge it by the
  criterion. Four properties hold for all three alike — land the contract first
  and non-breaking; state it literally, so consumers restate it rather than
  deciding it again; never change it unilaterally once agreed; and keep one
  authoritative source, a generated copy, or a reconciling drift check for any
  fact restated across it, save the restatements
  `contracts_have_one_source_or_a_drift_gate` accepts.
- **Security is a baseline invariant, not a follow-up.** Secrets never enter the
  tree — they live in the platform's secret store and are referenced by name;
  every external input is validated at its trust boundary before use, save the
  inputs `boundary_inputs_validated` exempts; and every
  grant (the agent allowlist, a CI token, a service role) is least-privilege.
  Hold these at gate level, the same as the strict gate and real e2e.
- **Compose deliberately, and keep inventories out of `AGENTS.md`.** Build the repo
  up from the reference pieces. `llmlint.yml` names those references, `nx show
  projects` prints the projects and `just --list` the recipes, so `AGENTS.md` lists
  none of them. It holds what no tool shows: the constraints, and any optional tool or
  layout left out on purpose, with the reason. The non-negotiable invariants are never
  left out.
- **Record the user's design decisions at their scope.** A highly important
  constraint goes in the `AGENTS.md` at its scope; every other durable design
  decision goes in a `DESIGN.md` nested where the decision applies — only what a
  future reader needs, and only what came from the user, never the agent's own.
- **Land on current dependencies.** Run `just upgrade` as one of the last steps
  so the repo starts life on the latest deps, with the gate re-run and lockfiles
  committed.

## Verification

- [ ] **Agent layer.** `AGENTS.md` exists; `CLAUDE.md` is a symlink to it (not a
  copy); `.claude/settings.json` has a narrow allowlist.
- [ ] **Decisions, not inventories.** `AGENTS.md` states the constraints no tool
  shows, and the reason for any optional tool or layout left out on purpose. It lists
  no references, projects or recipes, and holds no `<...>`/`TODO` placeholders.
- [ ] **Security baseline.** No secret, credential, or key is committed (values
  live in a secret store, referenced by name); external inputs are validated at
  the trust boundary, save those `boundary_inputs_validated` exempts; and grants — the `.claude` allowlist, the CI token, service
  roles — are least-privilege, not blanket.
- [ ] **Command surface.** The `justfile` defines `bootstrap`, `check`, `test`,
  `lint`, `format`, `upgrade`, each with a real body (no placeholder recipe
  survives), and `just bootstrap` works from a clean clone.
- [ ] **Project graph.** The repo declares an Nx project graph (`nx.json` plus
  project definitions) and the command surface runs targets through it — present
  even for a single-deliverable repo, where the projects come from the test-tier
  and cost splits rather than from packaging.
- [ ] **Strict gate.** `just check` runs format check + lint + type check + unit
  tests + e2e and fails on any issue (no warnings-only mode); `check` actually
  invokes `test` — confirm the wiring, don't assume it.
- [ ] **Coverage enforced.** Coverage is measured and the gate fails below the
  threshold (95% line coverage by default, or a documented lower bar in
  `AGENTS.md`).
- [ ] **Proportional proof of changed journeys.** Under `changed_behavior_has_e2e`,
  verify each durable changed branch that decides something has its committed test, a
  unit test on the deciding function included, or a site comment naming the cost and the
  proof used instead; one-off code marked so at its site owes none. Required e2e drives the
  real artifact across real boundaries — never mocking the layer under test —
  covering happy path **and** failure/recovery inside `just check` (an expensive
  test retained outside the default run is a documented exception CI still runs).
- [ ] **Contracts held at every seam.** Every contract the repo has — a call or
  transport surface, a persistence or storage schema and its data model, and the
  interface between its internal packages, modules, or libraries alike, plus any
  other seam the criterion reaches — landed before its consumers and
  non-breaking, is stated literally rather than left for each consumer to decide,
  is not changed out from under its consumers, and has one authoritative source,
  a generated copy, or a gate check that fails on drift for every fact restated
  across it, save the restatements `contracts_have_one_source_or_a_drift_gate` accepts.
- [ ] **User design decisions recorded.** Every durable design decision the user
  stated lives at the scope it governs — the important ones in that scope's
  `AGENTS.md`, the rest in a `DESIGN.md` nested there, holding only
  future-reader-relevant content and nothing the agent decided alone. A placement
  rule, not a required artifact: no user-stated decisions means no `DESIGN.md`.
- [ ] **Upgraded to latest, then gated.** `just upgrade` was run as one of the
  last steps, the refreshed lockfiles are committed, and the gate it re-runs
  passed.
