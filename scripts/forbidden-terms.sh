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
# A match is reported as path:line, as a path, or as a commit hash.
#
# The terms themselves are never printed, in any capitalisation, on either stream:
#   - every line the script prints passes through one function, which replaces each
#     occurrence of a term with a marker, so a path that contains a term is shown redacted;
#   - a line that still contains a term after that is withheld altogether;
#   - the messages of git and grep are discarded, and command tracing is switched off.
# With no terms supplied nothing is checked and the script succeeds.
# Exit status: 0 nothing found or nothing to check, 1 a term was found,
#              2 not a repository, or the repository could not be searched.

# A caller that traces commands (bash -x, SHELLOPTS) would print the terms.
{ set +x; } 2>/dev/null

set -uo pipefail

terms="$(printf '%s\n' "${FORBIDDEN_TERMS:-}" | tr -d '\r' | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e '/^$/d')"
if [[ -z "$terms" ]]; then
  echo "forbidden-terms: no terms supplied, nothing checked"
  exit 0
fi

term_list=()
while IFS= read -r term; do
  term_list+=("$term")
done <<<"$terms"

# Every comparison and substitution below ignores case, like the search itself.
shopt -s nocasematch

# has_term TEXT: succeed when TEXT contains a term, by the shell's own comparison.
has_term() {
  local term
  for term in "${term_list[@]}"; do
    [[ "$1" == *"$term"* ]] && return 0
  done
  return 1
}

# matches: read standard input; 0 when it contains a term, 1 when not, 2 on an error.
# This is the comparison that decides a finding.
matches() {
  grep --quiet --ignore-case --fixed-strings --file=<(printf '%s\n' "$terms") 2>/dev/null
}

# The marker that stands for a term in the output: the first that contains no term itself.
# When each of them does, an occurrence is removed instead of replaced.
marker=""
for candidate in "[redacted]" "[...]" "***"; do
  if ! has_term "$candidate"; then
    marker="$candidate"
    break
  fi
done

# emit STREAM TEXT: print TEXT on the file descriptor STREAM with every term redacted.
emit() {
  local stream="$1" text="$2" term passes=0
  while has_term "$text" && ((passes < 16)); do
    for term in "${term_list[@]}"; do
      text="${text//"$term"/$marker}"
    done
    passes=$((passes + 1))
  done
  [[ -z "$text" ]] && return 0
  # The last word is grep's: a line it still finds a term in is not printed at all.
  printf '%s\n' "$text" | matches
  if (($? == 1)); then
    printf '%s\n' "$text" >&"$stream"
  fi
}

# fail_search WHAT: the repository could not be searched; never report that as clean.
fail_search() {
  emit 2 "forbidden-terms: cannot search $1"
  exit 2
}

root="$(git rev-parse --show-toplevel 2>/dev/null)" || {
  emit 2 "forbidden-terms: not inside a git repository"
  exit 2
}
cd "$root" 2>/dev/null || {
  emit 2 "forbidden-terms: cannot enter the repository"
  exit 2
}

revisions=("$@")
if ((${#revisions[@]} == 0)); then
  revisions=(HEAD)
fi

found=0

# Content of tracked files. Binary files are skipped.
while IFS= read -r -d '' path && IFS= read -r -d '' line && IFS= read -r _; do
  emit 1 "$path:$line"
  found=1
done < <(printf '%s\n' "$terms" | git grep --null --line-number -I --ignore-case --fixed-strings -f - 2>/dev/null)
wait "$!"
(($? > 1)) && fail_search "the content of the tracked files"

# Names of tracked files.
while IFS= read -r -d '' path; do
  printf '%s\n' "$path" | matches
  case "$?" in
    0)
      emit 1 "$path"
      found=1
      ;;
    1) ;;
    *) fail_search "the names of the tracked files" ;;
  esac
done < <(git ls-files -z 2>/dev/null)
wait "$!" || fail_search "the names of the tracked files"

# Commit messages. A repository without commits has none to check.
if git rev-parse --quiet --verify HEAD >/dev/null 2>&1; then
  commits="$(git rev-list "${revisions[@]}" -- 2>/dev/null)" || {
    emit 2 "forbidden-terms: cannot list the commits of: ${revisions[*]}"
    exit 2
  }
  while IFS= read -r commit; do
    [[ -z "$commit" ]] && continue
    git log -1 --format=%B "$commit" 2>/dev/null | matches
    case "$?" in
      0)
        emit 1 "$commit"
        found=1
        ;;
      1) ;;
      *) fail_search "the commit messages" ;;
    esac
  done <<<"$commits"
fi

if ((found)); then
  emit 2 "forbidden-terms: found; see the locations above"
  exit 1
fi
emit 1 "forbidden-terms: nothing found"
