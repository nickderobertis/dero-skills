#!/usr/bin/env bash
# The shared-home installer shape that caps llmlint by the oneharness release a repository
# pins: it asks uv for the newest llmlint-cli at or above a floor that resolves with that
# oneharness, then installs it as a uv tool into the shared home directory. Condensed
# from a repository on the development host; check_repo_baseline.py must refuse it.
# llmlint: ignore-file[robust_shell, tool_output_is_signal, boundary_inputs_validated] a byte-stable fixture of the shared layout the baseline checker refuses, kept for its shape rather than run.
set -uo pipefail
readonly LLMLINT_MIN="0.4.13"
script_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
repo_root=$(dirname -- "$script_dir")
readonly ONEHARNESS_PIN_FILE="$repo_root/config/oneharness.version"
readonly BIN_DIR="${UV_TOOL_BIN_DIR:-$HOME/.local/bin}"

log() { printf 'setup-llmlint: %s\n' "$*" >&2; }

ensure_toolchain() {
  local pin
  pin=$(tr -d '[:space:]' < "$ONEHARNESS_PIN_FILE") || return 0
  log "installing the newest llmlint-cli >= $LLMLINT_MIN that runs under oneharness-cli $pin"
  uv tool install --upgrade "llmlint-cli>=$LLMLINT_MIN" --with "oneharness-cli==$pin" >&2 \
    || log "no llmlint-cli >= $LLMLINT_MIN resolved under oneharness-cli $pin"
}

export PATH="${BIN_DIR}:${PATH}"
ensure_toolchain
if command -v llmlint >/dev/null 2>&1; then
  llmlint doctor >&2 2>&1 || log "llmlint doctor reported an issue (see above)"
fi
exit 0
