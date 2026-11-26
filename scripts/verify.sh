#!/usr/bin/env bash
# The one definition of green for this repository.
#
# Usage: scripts/verify.sh [check ...]
#
# Runs the named checks, or all of them. Each check ends as one line
#   PASS|FAIL  <name>  <summary>
# followed by a final verdict line with the revision that was verified.
# Exit status: 0 all checks passed, 1 a check failed, 2 unknown check name.
#
# The output of each check is kept in a log file: under .verify-logs/ when git
# ignores that directory, otherwise under ${TMPDIR:-/tmp}. VERIFY_LOG_DIR overrides both.

set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
readonly ROOT
readonly CHECKS=(lint types tests spec shell workflows)

SUMMARY=""

usage() {
  cat <<TEXT
Usage: scripts/verify.sh [check ...]

Checks (all of them when none is named):
  lint       ruff check and ruff format --check
  types      pyright and mypy
  tests      pytest
  spec       pgspec check: schemas, examples, conformance cases, formatting
  shell      shellcheck over scripts/*.sh
  workflows  actionlint over .github/workflows/
TEXT
}

# need TOOL: fail the current check when TOOL is not installed.
need() {
  if command -v "$1" >/dev/null 2>&1; then
    return 0
  fi
  echo "missing tool: $1"
  SUMMARY="$1 is not installed"
  return 1
}

# in_tools COMMAND...: run a command of the locked tools environment.
in_tools() {
  (cd "$ROOT/tools" && uv run --locked "$@")
}

# conclude OK-SUMMARY [FAILED-STEP ...]: set the summary and status of a check.
conclude() {
  local ok="$1"
  shift
  if (($# > 0)); then
    local joined
    joined="$(printf '%s, ' "$@")"
    SUMMARY="failed: ${joined%, }"
    return 1
  fi
  SUMMARY="$ok"
}

check_lint() {
  need uv || return 1
  local broken=()
  in_tools ruff check . || broken+=("ruff check")
  in_tools ruff format --check . || broken+=("ruff format --check")
  conclude "ruff check and ruff format --check are clean" "${broken[@]}"
}

check_types() {
  need uv || return 1
  local broken=()
  in_tools pyright || broken+=("pyright")
  in_tools mypy || broken+=("mypy")
  conclude "pyright and mypy report no errors" "${broken[@]}"
}

check_tests() {
  need uv || return 1
  local output status=0
  output="$(in_tools pytest 2>&1)" || status=$?
  printf '%s\n' "$output"
  local result coverage
  result="$(printf '%s\n' "$output" | tail -n 1)"
  coverage="$(printf '%s\n' "$output" | sed -n 's/.*Total coverage: \([0-9.]*%\).*/\1/p' | tail -n 1)"
  SUMMARY="${result}${coverage:+; coverage ${coverage}}"
  return "$status"
}

check_spec() {
  need uv || return 1
  local output status=0
  output="$(in_tools pgspec --root "$ROOT" check 2>&1)" || status=$?
  printf '%s\n' "$output"
  SUMMARY="$(printf '%s\n' "$output" | tail -n 1)"
  return "$status"
}

check_shell() {
  need shellcheck || return 1
  local scripts=()
  local script
  for script in "$ROOT"/scripts/*.sh; do
    [[ -f "$script" ]] && scripts+=("$script")
  done
  if ((${#scripts[@]} > 0)); then
    shellcheck "${scripts[@]}" || {
      SUMMARY="shellcheck reported problems"
      return 1
    }
  fi
  SUMMARY="${#scripts[@]} scripts"
}

check_workflows() {
  need actionlint || return 1
  local workflows=()
  local workflow
  for workflow in "$ROOT"/.github/workflows/*.yml "$ROOT"/.github/workflows/*.yaml; do
    [[ -f "$workflow" ]] && workflows+=("$workflow")
  done
  if ((${#workflows[@]} > 0)); then
    (cd "$ROOT" && actionlint "${workflows[@]}") || {
      SUMMARY="actionlint reported problems"
      return 1
    }
  fi
  SUMMARY="${#workflows[@]} workflows"
}

log_directory() {
  if [[ -n "${VERIFY_LOG_DIR:-}" ]]; then
    printf '%s\n' "$VERIFY_LOG_DIR"
  elif git -C "$ROOT" check-ignore -q .verify-logs 2>/dev/null; then
    printf '%s\n' "$ROOT/.verify-logs"
  else
    printf '%s\n' "${TMPDIR:-/tmp}/processgrid-spec-verify-logs"
  fi
}

revision() {
  local short
  short="$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null)" || short="unknown"
  if [[ -n "$(git -C "$ROOT" status --porcelain 2>/dev/null)" ]]; then
    short+="-dirty"
  fi
  printf '%s\n' "$short"
}

is_check() {
  local known
  for known in "${CHECKS[@]}"; do
    [[ "$known" == "$1" ]] && return 0
  done
  return 1
}

main() {
  local selected=("$@")
  if ((${#selected[@]} == 0)); then
    selected=("${CHECKS[@]}")
  fi
  local name
  for name in "${selected[@]}"; do
    case "$name" in
      -h | --help)
        usage
        return 0
        ;;
    esac
    if ! is_check "$name"; then
      echo "verify: unknown check '$name'" >&2
      usage >&2
      return 2
    fi
  done

  local logs
  logs="$(log_directory)"
  if ! mkdir -p "$logs"; then
    echo "verify: cannot create the log directory $logs" >&2
    return 1
  fi

  local passed=0 failed=0 log
  for name in "${selected[@]}"; do
    log="$logs/$name.log"
    SUMMARY=""
    if "check_$name" >"$log" 2>&1; then
      passed=$((passed + 1))
      printf 'PASS  %-9s  %s\n' "$name" "$SUMMARY"
    else
      failed=$((failed + 1))
      printf 'FAIL  %-9s  %s (log: %s)\n' "$name" "${SUMMARY:-failed}" "$log"
    fi
  done

  local verdict="PASS"
  ((failed > 0)) && verdict="FAIL"
  printf '==> %s  %s  %d passed, %d failed\n' "$verdict" "$(revision)" "$passed" "$failed"
  ((failed == 0))
}

main "$@"
