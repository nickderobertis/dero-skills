#!/usr/bin/env bash
# Idempotent setup for the llmlint LLM-judge tier (oneharness + llmlint), installed
# into THIS repository rather than a directory every repository on the host shares.
#
# Wired into the Claude Code SessionStart hook (through scripts/session-setup.sh) so
# web/cloud sessions can run `just lint-llm` / `just lint-llm-diff` with no manual
# steps; CI and `just setup-llmlint` run it directly. Every step tolerates failure
# and the script always exits 0, so a flaky install never breaks session startup.
#
# The layout is the contract in the create-repo skill's references/llmlint.md:
#   * the release is the `llmlint-cli=` line of .github/ci-tool-versions, the file
#     CI reads too, so a session and the pull-request check run the same llmlint;
#   * `uv tool install` puts it in .tools/llmlint/ (gitignored), with UV_TOOL_DIR and
#     UV_TOOL_BIN_DIR pointed there, and links the `oneharness` it resolves with
#     beside it — nothing goes to ~/.local/bin or uv's user tool directory, so no
#     other repository's install can change this one's llmlint, or this one theirs;
#   * it reinstalls only when that binary is missing or reports another release.
# Recipes run .tools/llmlint/bin/llmlint by path; inside a Claude Code session this
# also puts that one in-repository directory on PATH for ad-hoc `llmlint rules`.
#
# Harness selection: the committed `oneharness.toml` is in fallback mode (codex +
# gpt-6.1-sol primary, claude-code + opus-4.8 secondary), so no `ONEHARNESS_*`
# override is needed (one would only clobber the fallback list).
# llmlint: ignore-file[robust_shell, tool_output_is_signal, boundary_inputs_validated] deliberate for a session-startup installer (see header): `set -e` is omitted so a flaky install can't abort the hook — the script owns its exit codes and always exits 0; uv's install progress goes to stderr where a failed install is diagnosed; and the pin read from .github/ci-tool-versions is checked against a release-version pattern before it reaches the install.
set -uo pipefail

log() { printf 'setup-llmlint: %s\n' "$*" >&2; }

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(git -C "$script_dir" rev-parse --show-toplevel 2>/dev/null || (cd "$script_dir/.." && pwd))"
readonly ROOT
readonly PIN_FILE="$ROOT/.github/ci-tool-versions"
readonly TOOL_DIR="$ROOT/.tools/llmlint"
readonly BIN_DIR="$TOOL_DIR/bin"
readonly LLMLINT="$BIN_DIR/llmlint"

# The one pinned release, from the `llmlint-cli=` line CI reads as well.
read_pin() {
  [ -f "$PIN_FILE" ] || return 1
  tr -d '\r' < "$PIN_FILE" | sed -n 's/^llmlint-cli=\([0-9][A-Za-z0-9.+-]*\)$/\1/p' | head -n 1
}

# Install the pinned release into the repository's tool directory, unless the
# binary there already reports it.
ensure_toolchain() {
  local pin
  pin="$(read_pin)"
  if [ -z "$pin" ]; then
    log "no llmlint-cli=<version> line in .github/ci-tool-versions; add one (see references/llmlint.md)"
    return 0
  fi
  if [ "$("$LLMLINT" --version 2>/dev/null)" = "llmlint $pin" ]; then
    return 0
  fi
  if ! command -v uv >/dev/null 2>&1; then
    log "uv not found; cannot install llmlint (install uv: https://docs.astral.sh/uv/)"
    return 0
  fi
  log "installing llmlint-cli==$pin into .tools/llmlint"
  UV_TOOL_DIR="$TOOL_DIR/tools" UV_TOOL_BIN_DIR="$BIN_DIR" \
    uv tool install --force --reinstall --with-executables-from oneharness-cli \
    "llmlint-cli==$pin" >&2 \
    || log "llmlint-cli install failed (continuing)"
}

# Inside a Claude Code session, put the repository's own bin directory first on
# PATH for later Bash calls; it holds this repository's llmlint and nothing else.
# No-op outside a session.
persist_session_env() {
  [ -n "${CLAUDE_ENV_FILE:-}" ] || return 0
  # shellcheck disable=SC2016 # `$PATH` stays literal: the session expands it when it sources the file.
  printf 'export PATH=%q:"$PATH"\n' "$BIN_DIR" >> "$CLAUDE_ENV_FILE"
}

ensure_toolchain
persist_session_env
# `llmlint doctor` confirms the bundled `oneharness` beside it is the one it runs.
if [ -x "$LLMLINT" ]; then
  log "ready ($("$LLMLINT" --version 2>/dev/null || echo 'llmlint: unknown version'))"
  LLMLINT_ONEHARNESS_BIN="$BIN_DIR/oneharness" "$LLMLINT" doctor >&2 2>&1 \
    || log "llmlint doctor reported an issue (see above)"
else
  log "llmlint not installed at .tools/llmlint/bin/llmlint"
fi
exit 0
