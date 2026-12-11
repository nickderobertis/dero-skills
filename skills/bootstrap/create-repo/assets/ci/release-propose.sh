#!/usr/bin/env bash
# Opens, updates or closes the one lockstep release pull request, from what
# scripts/release-select.mjs decided in target/release-proposal.
#
# For `X.Y.Z` it commits the prepared tree as `chore(release): X.Y.Z` on the
# branch release-plz-lockstep, force-pushes it over any earlier proposal and
# opens the pull request, or retitles and redescribes the one already open, so a
# window that grows moves the same pull request. release-plz.yml arms auto-merge
# on it next (its branch starts `release-plz-`). For `none` an open proposal is
# stale, so it is closed.
#
# Usage: release-propose.sh
#   GH_TOKEN authenticates gh; the checkout's own credentials push the branch.
#
# One line on success. Exit codes: 0 done; 1 a step failed; 2 invalid invocation.
set -euo pipefail

fail() { # <problem> <next action> [status]
  echo "release-propose: $1; $2" >&2
  exit "${3:-1}"
}

[ "$#" -eq 0 ] || fail "it takes no arguments and received $#" "run it bare" 2
cd "$(dirname "$0")/.." || fail "cannot enter the repository root from $0" "run it from a complete checkout"
proposal="$(cat target/release-proposal 2>/dev/null)" ||
  fail "target/release-proposal is missing" "run bun scripts/release-select.mjs first" 2
branch=release-plz-lockstep

# A fork's pull request can carry the same branch name, and is never this script's to edit or close.
open="$(gh pr list --state open --head "$branch" --json number,isCrossRepository \
  --jq 'map(select(.isCrossRepository == false)) | .[0].number // empty')" ||
  fail "gh could not list the open pull requests of $branch (reason above)" "check GH_TOKEN and rerun"
# `[[ =~ ]]` anchors the whole value, where grep would pass a value with one good line.
[ -z "$open" ] || [[ "$open" =~ ^[1-9][0-9]*$ ]] ||
  fail "gh named '$open' as $branch's open pull request, not a number" "run \`gh pr list --head $branch\` and rerun once it answers"

if [ "$proposal" = none ]; then
  if [ -n "$open" ]; then
    gh pr close "$open" --delete-branch --comment "Superseded: nothing since the last release proposes one any more." >/dev/null ||
      fail "gh could not close the stale release pull request #$open (reason above)" "close it by hand"
    echo "release-propose: closed the stale release pull request #$open"
  else
    echo "release-propose: nothing to propose"
  fi
  exit 0
fi
[[ "$proposal" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] ||
  fail "target/release-proposal holds '$proposal', not X.Y.Z or none" "run bun scripts/release-select.mjs again" 2
version="$proposal"
notes=target/release-notes.md
{ IFS= read -r heading <"$notes"; } 2>/dev/null || heading=""
[[ "$heading" == "## [$version] - "* ]] ||
  fail "$notes has no changelog section for $version to describe the pull request with" "run bun scripts/release-select.mjs again, which writes it"

title="chore(release): $version"
git_as_bot() { git -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" "$@"; }
# Tracked files, the changelog, and what scripts/set-version.sh created (target/release-created,
# NUL-delimited so a created name holding a newline stays one path).
created=()
if [ -f target/release-created ]; then
  mapfile -d '' -t created <target/release-created ||
    fail "cannot read target/release-created" "run bun scripts/release-select.mjs again, which writes it"
fi
checkout="$(pwd -P)" || fail "cannot resolve the checkout's own path" "rerun from a complete checkout"
for path in "${created[@]}"; do
  # realpath resolves every symlinked parent, so the file it names is the checkout's own.
  real="$(realpath -e -- "$path" 2>/dev/null)" || real=""
  [[ -n "$path" && "$path" != /* && "$real" == "$checkout"/* && -f "$path" && ! -L "$path" ]] ||
    fail "target/release-created names '$path', not a file inside the repository" "run bun scripts/release-select.mjs again, which writes it"
done
# --literal-pathspecs: a created file's name is a path, never a pattern.
output="$({ git checkout --quiet -B "$branch" && git add --update &&
  git --literal-pathspecs add -- CHANGELOG.md "${created[@]}" &&
  git_as_bot commit --quiet -m "$title" &&
  git push --quiet --force origin "HEAD:refs/heads/$branch"; } 2>&1)" || {
  printf '%s\n' "$output" >&2
  fail "could not commit and push $branch" "fix what git reports above, then rerun"
}

if [ -n "$open" ]; then
  gh pr edit "$open" --title "$title" --body-file "$notes" >/dev/null ||
    fail "gh could not update the release pull request #$open (reason above)" "retitle it '$title' by hand"
  echo "release-propose: updated the release pull request #$open to $version"
  exit 0
fi
gh pr create --head "$branch" --title "$title" --body-file "$notes" >/dev/null ||
  fail "gh could not open the release pull request (reason above)" "open it from $branch by hand, titled '$title'"
echo "release-propose: opened the release pull request for $version"
