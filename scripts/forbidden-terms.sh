#!/usr/bin/env bash
# Fails when the repository contains one of the terms the maintainers do not want in the
# repository.
#
# Usage: FORBIDDEN_TERMS=$'first term\nsecond term' scripts/forbidden-terms.sh [revision-range ...]
#
# The terms are newline-separated fixed strings, matched without regard to case, in
#   - the content and the names of the tracked files, and
#   - the messages of the commits in the given revision range
#     (default: every commit reachable from HEAD).
# A match is reported as path:line, as a path, or as a commit hash. The terms themselves
# are never printed. With no terms supplied nothing is checked and the script succeeds.
# Exit status: 0 nothing found or nothing to check, 1 a term was found, 2 not a repository.

set -uo pipefail

terms="$(printf '%s\n' "${FORBIDDEN_TERMS:-}" | tr -d '\r' | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e '/^$/d')"
if [[ -z "$terms" ]]; then
  echo "forbidden-terms: no terms supplied, nothing checked"
  exit 0
fi

root="$(git rev-parse --show-toplevel 2>/dev/null)" || {
  echo "forbidden-terms: not inside a git repository" >&2
  exit 2
}
cd "$root" || exit 2

revisions=("$@")
if ((${#revisions[@]} == 0)); then
  revisions=(HEAD)
fi

found=0

# matches: succeed when standard input contains a term.
matches() {
  grep --quiet --ignore-case --fixed-strings --file=<(printf '%s\n' "$terms")
}

# Content of tracked files. Binary files are skipped.
while IFS= read -r -d '' path && IFS= read -r -d '' line && IFS= read -r _; do
  echo "$path:$line"
  found=1
done < <(printf '%s\n' "$terms" | git grep --null --line-number -I --ignore-case --fixed-strings -f - 2>/dev/null)

# Names of tracked files.
while IFS= read -r -d '' path; do
  if printf '%s\n' "$path" | matches; then
    echo "$path"
    found=1
  fi
done < <(git ls-files -z)

# Commit messages. A repository without commits has none to check.
if git rev-parse --quiet --verify HEAD >/dev/null; then
  commits="$(git rev-list "${revisions[@]}" --)" || {
    echo "forbidden-terms: cannot list the commits of: ${revisions[*]}" >&2
    exit 2
  }
  while IFS= read -r commit; do
    [[ -z "$commit" ]] && continue
    if git log -1 --format=%B "$commit" | matches; then
      echo "$commit"
      found=1
    fi
  done <<<"$commits"
fi

if ((found)); then
  echo "forbidden-terms: found; see the locations above" >&2
  exit 1
fi
echo "forbidden-terms: nothing found"
