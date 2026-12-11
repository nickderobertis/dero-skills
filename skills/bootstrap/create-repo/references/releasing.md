# Cross-cutting: Releases & versioning

Applies whenever the repo ships a **versioned artifact** — a binary, a published
package, a plugin, a container image. Skip it only for a repo that publishes
nothing (a private app deployed by other means, or a demo/consumer repo that
deploys a site instead of cutting versions). It layers on top of the product
shape, the language(s), and `ci.md`, and it is the other half of the squash-merge
governance in `ci.md`: that section makes the **PR title** the one commit that
lands; this section makes that commit *drive the release*.

The model to converge on: **Conventional Commits are the source of truth; a bot
computes the next version, writes the changelog and every manifest, and tags;
the tag triggers build and publish.** Nobody hand-edits a version number, and
versioning is decoupled from building.

**Releasing is fully automated — there is no manual deploy step (non-negotiable).**
Once the release decision is recorded, *every* downstream action runs itself: no
human hand-edits a version, hand-creates a tag, or hand-dispatches a publish
workflow. The only human action in any release is merging a PR. Two shapes
satisfy this and both are fine:

- **Push-to-main (`semantic-release`, `release-please` in non-PR mode):** the
  release fires the moment a normal PR squash-merges to the default branch — zero
  further steps. Prefer this when you want releases to be a non-event.
- **Release-PR gate (`release-plz`, `release-please`):** the bot opens a release
  PR accumulating unreleased commits; merging it cuts the release. By default the
  release workflow **arms auto-merge** on the release PR it opens, under the
  release token (see "Arm auto-merge on the release PR" below), so GitHub merges
  it once every required check passes and branch protection allows — and the
  version → changelog → tag → build → publish chain runs itself from there.
  Nobody merges it by hand: the only human action in the release is merging an
  ordinary PR. Choose this shape when the release should batch several merges or
  ship its own commit (the release PR is where the broader tier sweeps — see
  below).

If cutting a release ever requires running a command by hand, clicking
"Run workflow," or editing a version number in a file, the pipeline is **not
done** — that is the failure mode this section exists to prevent.

## Conventional Commits drive everything

- **Lint the release input.** Under squash-merge the PR title becomes the sole
  commit, so it is what the release tool parses — lint it in CI as a *required*
  check (`amannn/action-semantic-pull-request`, or `commitlint` over the PR
  title). A malformed title that lands is a release computed from garbage. This
  check belongs in the required set alongside the `just check` gate (see the
  governance section of `ci.md`).
- **Pin the bump policy in `AGENTS.md`.** Decide how commit types map to version
  bumps and write it down; the tool's config (`release-plz.toml`, `.releaserc`,
  `release-please-config.json`) only encodes the decision. The pre-1.0 default
  these repos share: `feat` → minor, `feat!` / `BREAKING CHANGE` → minor (a
  breaking change pre-1.0 is *not* yet a major), `fix` / `perf` / `refactor` /
  `build` → patch, and `chore` / `docs` / `ci` / `test` / `style` → no release.
  Post-1.0, a breaking change is a major. State which regime the repo is in.

## Pick the release driver for the ecosystem

- **Rust:** `release-plz` (opens a release PR from the merged commits; on merge
  it tags `vX.Y.Z` and optionally publishes to crates.io). Set
  `semver_check = false` only if you rely on review + Conventional Commits
  instead of an automated semver check.
- **JS / polyglot / general:** `semantic-release` or `release-please` (compute
  the next version on push to the default branch, write the manifests and
  changelog, commit `chore(release): X.Y.Z`, tag).
- **Binary-only tools** (no library consumers): set `publish = false` / don't
  push to a registry; ship via GitHub Releases plus `cargo install --git`, an
  `install.sh`, or an asdf plugin. crates.io / PyPI / npm publication is a
  separate, optional surface.

## Decouple versioning from building

- **The version bumper's only job** is: compute the version, write the changelog
  and *every* manifest + lockfile, commit `chore(release): X.Y.Z`, and push the
  tag `vX.Y.Z`. It must **not** build or publish artifacts itself.
- **The tag triggers the rest.** A push of `vX.Y.Z` fires a separate `release.yml`
  (compile and upload per-platform archives with checksums) and, when publishing,
  a `publish.yml` (push to crates.io / PyPI / npm in dependency order). Keep
  publish **idempotent** — skip a version that is already live so a re-run after a
  partial failure is safe.

## Where the release sits relative to the broader tier

`ci.md` defines the two staged gate tiers — the **affected tier** that
development and review run, and the single **broader tier** sweep — and the rule
that a given commit is gated once. The release pipeline sits **after** the
broader tier, never beside it, and the driver picked above is what decides where
that sweep runs:

- **Push-to-main driver** (`semantic-release`, `release-please` in non-PR mode):
  the merged commit *is* the released commit, so the broader tier runs at
  **merge-to-main**, and the version -> changelog -> tag -> build -> publish
  chain runs on a commit it already swept.
- **Release-PR gate** (`release-plz`, `release-please`): the release PR
  accumulates several merges and ships its own commit, which no merge job swept.
  The broader tier runs **on the release PR** — release-prep — and merge-to-main
  stays on the affected tier.

**A release re-gates nothing.** The tag-triggered `release.yml` / `publish.yml`
compile and publish: building an artifact from an already-swept commit is
building, not gating. Re-running lint, type-check, or test targets over a commit
the merge (or the release PR) already swept is exactly the duplicate `ci.md`
forbids — it buys no new information and pays for the sweep twice. If a release
feels like it needs its own sweep to be safe, the fix is the *placement* — the
sweep is at the wrong lifecycle point for this driver — not a second sweep
bolted on at tag time.

Record the driver and the placement it implies in the "Commits, releases, and
merging" section of `AGENTS.md` alongside the bump policy: that pairing is what
lets the next maintainer tell a legitimate sweep from a duplicate.

## The PAT gotcha — write this down

A tag or release created by the default `GITHUB_TOKEN` **does not trigger other
workflows** (GitHub suppresses recursive Actions triggers to prevent loops). So a
release bot authenticated with `GITHUB_TOKEN` will bump and tag, but `release.yml`
and `publish.yml` never fire — the release silently ships nothing. Authenticate
the release/version job with a **PAT or GitHub App token** (these repos use
`RELEASE_PLZ_TOKEN` / `RELEASE_PAT` / `RELEASE_PLEASE_TOKEN`), scoped to contents
and pull-requests. This trap is invisible until the first release that produces no
binaries.

## Arm auto-merge on the release PR

A release PR nobody merges is a release nobody ships: it sits green while
everything waiting on that version waits too. So the workflow that opens it arms
auto-merge on it in the next step, the way `nickderobertis/onevcs`'s
`release-plz.yml` does:

```yaml
- name: Auto-merge the release PR when the gate is green
  env:
    GITHUB_TOKEN: ${{ secrets.RELEASE_PLZ_TOKEN }}
  run: |
    pr=$(gh pr list --repo "$GITHUB_REPOSITORY" --state open --json number,headRefName \
           --jq 'map(select(.headRefName | startswith("release-plz-"))) | .[0].number // empty')
    if [ -n "$pr" ]; then
      gh pr merge "$pr" --repo "$GITHUB_REPOSITORY" --auto --squash --delete-branch \
        || echo "::warning::could not enable auto-merge on #$pr (already enabled, or already merging)"
    else
      echo "No open release PR to auto-merge."
    fi
```

- **Under the release PAT, never the default token.** A merge the default
  `GITHUB_TOKEN` performs triggers no workflow (the PAT gotcha above), so the
  push to the default branch that should tag and publish runs nothing.
- **`--auto`, never `--admin` and never a bare merge.** `--auto` queues the
  merge until every required check passes; `--admin` merges past branch
  protection, and a merge without `--auto` either lands before the checks finish
  or fails. Neither is an acceptable fallback when arming fails.
- **A failure only warns.** Auto-merge already armed, or the PR already merging,
  is not a broken release; the warning says so and the job stays green.
- **The opt-out is written down, not implied.** A repository that deliberately
  wants a person to merge its release PR records that in its own `AGENTS.md`
  with the opt-out phrase `the release PR is a human checkpoint` (this is the one
  statement of it; the baseline checker matches it case-insensitively), and its
  workflow then arms nothing. Without that phrase, the create-repo baseline
  checker fails a workflow that opens a release PR and never arms auto-merge on
  it.

## Lockstep across many manifests (polyglot / monorepo)

When one logical version spans several manifests — `Cargo.toml`, `pyproject.toml`,
`package.json`, per-platform carrier packages, and their lockfiles — never
hand-edit one of N. Make a single `scripts/set-version.sh` the source of truth and
have the release tool call it (`semantic-release`'s `exec` step, or `release-plz`).
One script writes every manifest, every lockfile, and any cross-package version
pins.

### Selecting a mixed workspace's lockstep release level

release-plz sees Cargo packages alone, so a Rust workspace that also publishes
Python or npm packages must not let release-plz decide alone: a fix or feature
confined to the SDK would wait, unpublished, for an unrelated crate change. The
composed Rust shape (`compose_repo_plan.py --ci-cd`) therefore writes
`scripts/release-select.mjs` and `scripts/release-propose.sh`, and its
`release-plz.yml` runs them in place of `release-plz release-pr`. The contract:

- **Every published project counts.** A published project is an Nx project
  whose root holds a Cargo package not marked `publish = false`, a
  `package.json` that is not `private`, or a
  `pyproject.toml` with a `[project]` uv does not mark `package = false` — the
  same rules that derive `.github/release-published-paths`, found again on each
  run so a package added later counts. Projects under `tests/` or `fixtures/`
  publish nothing.
- **Each commit decides a level from the bump policy above.** Every commit since
  the tag of the current lockstep version (`vX.Y.Z`, from the root `Cargo.toml`'s
  `[workspace.package]`) that the Nx affected graph says touches a published
  project decides: `feat` a minor; `fix`, `perf`, `refactor` and `build` a patch;
  a `!` or `BREAKING CHANGE` footer a major from 1.0 and a minor before it; any
  other type nothing. A commit touching only unpublished projects decides nothing.
  A merge commit decides nothing and adds no changelog line: the commits it brings
  in decide in its place, so a merge's own subject never raises the release.
- **release-plz's decision is one more input, never the answer.** The workflow
  runs `release-plz update`, reads the strongest level it wrote into the root
  `Cargo.toml` or any published crate stating its own version, and discards what
  it wrote. The release level is the **maximum** across every
  commit's level and release-plz's: a crate `fix` never masks an SDK `feat`, and
  a crate change release-plz rates higher than its commit type still raises it.
- **One decision moves everything.** The selector writes that one version into
  the root `Cargo.toml` (crates inheriting `version.workspace` follow), every
  published crate, `package.json` and `pyproject.toml`, refreshes `Cargo.lock`,
  runs the repository's own `scripts/set-version.sh <version>` when it has one
  (other lockfiles, cross-package pins; a file it creates is committed too), and writes one root `CHANGELOG.md`
  section from the commits that decided it.
- **One release PR, updated as the window grows.** `release-propose.sh` commits
  the tree as `chore(release): X.Y.Z` on `release-plz-lockstep`, force-pushes it,
  and opens the pull request or retitles the one already open; a window that no
  longer proposes a release closes it. The branch's `release-plz-` prefix is what
  the arming step below selects, and `release-plz release` still tags and cuts
  the GitHub Release once it merges.

## Secrets

Registry tokens and the release PAT live in repo/Org secrets, never in the tree. A
checked-in *declarative secret manifest* (names + sources, with the values
gitignored) is fine and keeps the required-secrets list auditable; the values are
not. Never print a token, and never let CI echo one on failure.

## Record the model

Capture the chosen driver, the bump policy, and the tag → release/publish split in
the "Commits, releases, and merging" section of `AGENTS.md` so it is auditable and
re-appliable, and make sure the PR-title-lint check is in the required-checks set
when you apply branch protection (`ci.md`).

## Verification

- [ ] **The broader tier's placement matches the release driver.** A
  push-to-main driver sweeps at merge-to-main (the merged commit is the released
  commit); a release-PR gate sweeps on the release PR. The sweep runs at exactly
  one lifecycle point and the placement is recorded in `AGENTS.md`.
- [ ] **The release re-gates nothing.** The tag-triggered release/publish
  workflows build and publish only — they re-run no lint, type-check, or test
  target over a commit the merge (or the release PR) already swept.
- [ ] **Fully automated, no manual deploy step.** The only human action in a
  release is merging a PR — nobody hand-edits a version, hand-creates a tag, or
  hand-dispatches a publish workflow.
- [ ] **PR-title lint is a required check.** Under squash-merge the PR title
  becomes the release-driving commit, so it is linted against Conventional
  Commits in CI and is in the required set alongside `just check`.
- [ ] **Bump policy pinned in `AGENTS.md`.** How commit types map to version
  bumps is written down, and the regime (pre-1.0 vs post-1.0) is stated.
- [ ] **Versioning decoupled from building.** The version bumper only computes
  the version, writes the changelog/manifests/lockfiles, commits, and pushes the
  tag; pushing the tag `vX.Y.Z` triggers the separate build and publish
  workflows.
- [ ] **Release job uses a PAT/App token.** The release/version job is
  authenticated with a PAT or GitHub App token (not the default `GITHUB_TOKEN`),
  so the tag it pushes actually fires the downstream `release`/`publish`
  workflows.
- [ ] **The release PR merges itself.** A workflow that opens a release PR arms
  auto-merge on it (`gh pr merge --auto --squash` on the open `release-plz-*` PR)
  under the release PAT — never the default token, `--admin`, or a merge without
  `--auto` — or `AGENTS.md` records the opt-out phrase defined above.
- [ ] **Publish is idempotent.** Re-running after a partial failure skips a
  version already live, and registry tokens live in secrets, never in the tree.
