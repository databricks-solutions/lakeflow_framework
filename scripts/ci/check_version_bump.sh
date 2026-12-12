#!/usr/bin/env bash
# Check that VERSION in the working tree follows the bump policy for the branch.
#
# Usage: scripts/ci/check_version_bump.sh <base-ref> <branch-name>
#   base-ref     ref holding the current released VERSION, for example origin/main
#   branch-name  name of the branch being merged, for example fix/qualify-target
#
# Policy (see docs/source/contributors/dev-git.rst):
#   feature/*  MINOR + 1, FIX reset to 0
#   fix/*      FIX + 1
#   other      VERSION unchanged
#
# Run it locally before opening a pull request, and again after rebasing.

set -euo pipefail

if [ "$#" -ne 2 ]; then
  echo "Usage: $0 <base-ref> <branch-name>" >&2
  exit 2
fi

base_ref="$1"
branch="$2"

parse() {
  # Prints "MAJOR MINOR FIX" for a vMAJOR.MINOR.FIX string, or fails.
  local value
  value="$(printf '%s' "$1" | tr -d '[:space:]')"
  if [[ ! "$value" =~ ^v([0-9]+)\.([0-9]+)\.([0-9]+)$ ]]; then
    echo "VERSION must be formatted vMAJOR.MINOR.FIX, found '$value'" >&2
    return 1
  fi
  echo "${BASH_REMATCH[1]} ${BASH_REMATCH[2]} ${BASH_REMATCH[3]}"
}

base_raw="$(git show "${base_ref}:VERSION")"
head_raw="$(cat VERSION)"

read -r major minor fix <<<"$(parse "$base_raw")"
parse "$head_raw" >/dev/null

branch_lower="$(printf '%s' "$branch" | tr '[:upper:]' '[:lower:]')"
case "$branch_lower" in
  feature/*)
    expected="v${major}.$((minor + 1)).0"
    kind="feature (MINOR + 1)"
    ;;
  fix/*)
    expected="v${major}.${minor}.$((fix + 1))"
    kind="fix (FIX + 1)"
    ;;
  *)
    expected="v${major}.${minor}.${fix}"
    kind="not release-bound (unchanged)"
    ;;
esac

found="$(printf '%s' "$head_raw" | tr -d '[:space:]')"
if [ "$found" != "$expected" ]; then
  echo "VERSION check failed for branch '$branch' (${kind})." >&2
  echo "  ${base_ref} has $(printf '%s' "$base_raw" | tr -d '[:space:]'), expected ${expected}, found ${found}." >&2
  echo "  Rebase on ${base_ref} and set VERSION to ${expected}." >&2
  exit 1
fi

echo "VERSION ${found} is correct for branch '$branch' (${kind})."
