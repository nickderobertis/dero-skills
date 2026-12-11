# Shared-home llmlint layouts

Each file here is an llmlint install that `check_repo_baseline.py` must refuse.
They install into, or run from, the one `~/.local/bin` that every repository on a
host shares. `test_check_repo_baseline.py` plants each one in a conformant
repository and expects the ERROR whose fix is the migration recipe.

- `previous-template.sh`, `previous-template.justfile` and
  `previous-template.settings.json` are the skill's own templates from before the
  repository-local layout, byte for byte. That is a floor, an optional exact CI
  pin through `LLMLINT_CLI_VERSION`, recipes running a bare `llmlint`, and a bare
  `Bash(llmlint:*)` grant.
- `floor-only.sh` is dero-skills' own installer from before it migrated: a floor
  and nothing else.
- `oneharness-ceiling.sh` caps llmlint at the newest release that resolves with
  a pinned oneharness. It is condensed from a repository on the development host.

They are excluded from the judged lint (`llmlint.yml`): they exist to keep the
layout the rules forbid.
