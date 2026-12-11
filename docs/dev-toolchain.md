# Dev toolchain

`just check` runs through Nx, so this repo's gate needs three runtimes, not one:
`uv` (Python), `node` (the runtime Nx and semantic-release run on) and `bun` (the
package manager and script runner). `just bootstrap` installs two further
binaries, because gate targets shell out to them directly:

- **`llmlint`** — the deterministic, model-free `llmlint validate` that the
  `llmlint-tier` project's `validate` target runs. No harness token needed.
  `scripts/setup-llmlint.sh` installs it into the gitignored `.tools/llmlint/`, at
  the `llmlint-cli=` line of `.github/ci-tool-versions`, which CI installs too. Every
  recipe and target runs it by that path, so another repository's llmlint on the
  host never judges this one (the contract in the create-repo skill's
  `references/llmlint.md`). To change the release, edit that line.
- **`shellcheck`** (from `shellcheck-py`, through `uv tool`) — the `lint` target of the two shell
  projects, `authoring-scripts` and `consumer-bootstrap`.

The gate also needs the **`gh`** CLI on `PATH`, without credentials: the additive
required-check journeys drive the real binary against a local server, and fail
with that instruction when it is absent. Hosted runners already have it.

## Pins

`.tool-versions` is the source of truth for `just`/`uv`/`node`/`bun`. Provision
them with asdf (or a compatible manager such as mise) via `asdf install`, then
run `just bootstrap`. The `python` pin records the targeted version — uv supplies
Python per `requires-python`. `just check-versions` (the `authoring-tools:validate`
target) fails the gate if any pin disagrees with what the CI workflows install.

## Cloud and web sessions

A Claude Code web/cloud session has no asdf, and its image ships uv/node/bun but
not `just`. The `SessionStart` hook therefore runs `scripts/session-setup.sh`,
which installs `just` via `uv tool install rust-just` (PyPI-only, so it needs
nothing but uv) before the first `just ...` call, then runs `setup-llmlint`.
`just session-setup` is the manual entry point; it is idempotent and no-ops in CI.
