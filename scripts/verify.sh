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
# A check that finds nothing to look at fails: no Python sources, no test that passed,
# no schemas, examples or cases, no scripts, no CI workflow, no spike. Each of these is
# content the repository requires, so its absence is a defect and never a reason to pass.
#
# The output of each check is kept in a log file: under .verify-logs/ when git
# ignores that directory, otherwise under ${TMPDIR:-/tmp}. VERIFY_LOG_DIR overrides both.

set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
readonly ROOT
readonly CHECKS=(lint types tests spec shell workflows spikes benchmarks)
readonly CHECKER="benchmarks/authoring/checker"
readonly CI_WORKFLOW=".github/workflows/ci.yml"

SUMMARY=""
LOG_DIR=""

usage() {
  cat <<TEXT
Usage: scripts/verify.sh [check ...]

Checks (all of them when none is named):
  lint       ruff check and ruff format --check
  types      pyright and mypy
  tests      pytest
  spec       pgspec check: schemas, examples, conformance cases, formatting;
             pgspec api: the control-API contract, which must have operations, and the
             http cases and the independent expectations for them against it;
             pgspec evals: the eval cases, which must exist, against their given
             and against the rules of evaluation;
             pgspec generate --check: the generated files are what the generator writes
  shell      shellcheck over scripts/*.sh
  workflows  actionlint over .github/workflows/, which must hold ci.yml
  spikes     the verify.sh of every spike under spikes/, each in its own directory
  benchmarks the authoring benchmark: ruff, pyright, mypy and pytest of the reference
             checker and the runner, and of the processgrid backend when the engine's
             wheel is on this machine (skipped with the reason when it is not; the
             summary says which), the task set's tests, the TypeScript checker, the
             committed eligibility results of every revision of the task set, the
             conformance result file, and every
             committed run listed in benchmarks/authoring/results/runs.json replayed
             at the git tree it was measured at; the summary says how many were
             replayed and whether a baseline was re-scored at this revision

A check that finds nothing to check fails.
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

# need_sources: fail the current check when the tools have no Python sources.
need_sources() {
  local found=""
  if [[ -d "$ROOT/tools/src" ]]; then
    found="$(find "$ROOT/tools/src" -type f -name '*.py' -print -quit)"
  fi
  if [[ -n "$found" ]]; then
    return 0
  fi
  echo "no Python sources found under tools/src"
  SUMMARY="no Python sources found under tools/src"
  return 1
}

check_lint() {
  need_sources || return 1
  need uv || return 1
  local broken=()
  in_tools ruff check . || broken+=("ruff check")
  in_tools ruff format --check . || broken+=("ruff format --check")
  conclude "ruff check and ruff format --check are clean" "${broken[@]}"
}

check_types() {
  need_sources || return 1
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
  # A run in which nothing passed proves nothing, whatever its exit status.
  local passed
  passed="$(printf '%s\n' "$result" | sed -n 's/^\(.*[^0-9]\)\{0,1\}\([0-9][0-9]*\) passed.*/\2/p')"
  if [[ -z "$passed" ]] || ((passed == 0)); then
    SUMMARY="no tests passed: ${SUMMARY}"
    return 1
  fi
  return "$status"
}

check_spec() {
  need uv || return 1
  local output status=0
  output="$(in_tools pgspec --root "$ROOT" check 2>&1)" || status=$?
  printf '%s\n' "$output"
  SUMMARY="$(printf '%s\n' "$output" | tail -n 1)"
  ((status == 0)) || return "$status"
  # The summary line counts what was checked. Each count must be there and above zero.
  local kind empty=()
  for kind in "schemas" "valid examples" "invalid examples" "cases" "events of decide histories" \
    "events of eval histories" "formatted files" "library files"; do
    if ! printf '%s\n' "$SUMMARY" | grep --quiet --extended-regexp "[;,] [1-9][0-9]* ${kind}(,|\$)"; then
      empty+=("0 ${kind}")
    fi
  done
  if ((${#empty[@]} > 0)); then
    local joined
    joined="$(printf '%s, ' "${empty[@]}")"
    SUMMARY="nothing to check: ${joined%, } (${SUMMARY})"
    return 1
  fi
  # The control-API contract: it is linted, and it must have operations to lint.
  local api
  status=0
  api="$(in_tools pgspec --root "$ROOT" api 2>&1)" || status=$?
  printf '%s\n' "$api"
  api="$(printf '%s\n' "$api" | tail -n 1)"
  if ((status != 0)); then
    SUMMARY="control-API contract: ${api}"
    return 1
  fi
  if ! printf '%s\n' "$api" | grep --quiet --extended-regexp "; [1-9][0-9]* operations,"; then
    SUMMARY="nothing to check: 0 operations (${api})"
    return 1
  fi
  SUMMARY+="; ${api#pgspec api: 0 findings; }"
  # The eval cases: what they give holds together, and they expect what the rules give.
  local evals
  status=0
  evals="$(in_tools pgspec --root "$ROOT" evals 2>&1)" || status=$?
  printf '%s\n' "$evals"
  evals="$(printf '%s\n' "$evals" | tail -n 1)"
  if ((status != 0)); then
    SUMMARY="eval cases: ${evals}"
    return 1
  fi
  if ! printf '%s\n' "$evals" | grep --quiet --extended-regexp "; [1-9][0-9]* eval cases,"; then
    SUMMARY="nothing to check: 0 eval cases (${evals})"
    return 1
  fi
  SUMMARY+="; ${evals#pgspec evals: 0 findings; }"
  # The generated files — the assignability cases, the result file of the schema-level
  # cases and the coverage report — are written again and compared with the committed ones.
  local generated
  status=0
  generated="$(in_tools pgspec --root "$ROOT" generate --check 2>&1)" || status=$?
  printf '%s\n' "$generated"
  if ((status != 0)); then
    SUMMARY="generated files are out of date: $(printf '%s\n' "$generated" | tail -n 1)"
    return 1
  fi
  SUMMARY+="; $(printf '%s\n' "$generated" | tail -n 1 | sed 's/^pgspec generate --check: //')"
}

check_shell() {
  local scripts=()
  local script
  for script in "$ROOT"/scripts/*.sh; do
    [[ -f "$script" ]] && scripts+=("$script")
  done
  if ((${#scripts[@]} == 0)); then
    echo "no scripts found under scripts/"
    SUMMARY="no scripts found under scripts/"
    return 1
  fi
  need shellcheck || return 1
  shellcheck "${scripts[@]}" || {
    SUMMARY="shellcheck reported problems"
    return 1
  }
  SUMMARY="${#scripts[@]} scripts"
}

check_workflows() {
  # The repository requires its CI workflow: without it nothing runs these checks.
  if [[ ! -f "$ROOT/$CI_WORKFLOW" ]]; then
    echo "$CI_WORKFLOW is missing"
    SUMMARY="$CI_WORKFLOW is missing"
    return 1
  fi
  local workflows=()
  local workflow
  for workflow in "$ROOT"/.github/workflows/*.yml "$ROOT"/.github/workflows/*.yaml; do
    [[ -f "$workflow" ]] && workflows+=("$workflow")
  done
  need actionlint || return 1
  (cd "$ROOT" && actionlint "${workflows[@]}") || {
    SUMMARY="actionlint reported problems"
    return 1
  }
  SUMMARY="${#workflows[@]} workflows"
}

check_spikes() {
  local spikes=()
  local directory
  for directory in "$ROOT"/spikes/*/; do
    [[ -d "$directory" ]] && spikes+=("${directory%/}")
  done
  if ((${#spikes[@]} == 0)); then
    echo "no spikes found under spikes/"
    SUMMARY="nothing to check: no spikes/*/verify.sh"
    return 1
  fi
  # Every spike listed in spikes/required.txt must be present: a whole spike directory that goes
  # missing would otherwise drop out of the check without a trace.
  local list="$ROOT/spikes/required.txt" required=() line missing=()
  if [[ ! -f "$list" ]]; then
    echo "spikes/required.txt is missing"
    SUMMARY="spikes/required.txt is missing"
    return 1
  fi
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%%#*}"
    line="${line//[[:space:]]/}"
    [[ -n "$line" ]] && required+=("$line")
  done <"$list"
  if ((${#required[@]} == 0)); then
    echo "spikes/required.txt lists no spikes"
    SUMMARY="nothing to check: spikes/required.txt lists no spikes"
    return 1
  fi
  for line in "${required[@]}"; do
    [[ -d "$ROOT/spikes/$line" ]] || missing+=("$line")
  done
  if ((${#missing[@]} > 0)); then
    echo "required spikes missing: ${missing[*]}"
    SUMMARY="missing: ${missing[*]}"
    return 1
  fi
  # The spikes are built with uv and Node.js: without them a spike cannot be verified.
  need uv || return 1
  need node || return 1
  need npm || return 1
  local results=() failed=0 name
  for directory in "${spikes[@]}"; do
    name="$(basename "$directory")"
    if [[ ! -f "$directory/verify.sh" ]]; then
      echo "spikes/$name has no verify.sh"
      results+=("$name FAIL (no verify.sh)")
      failed=$((failed + 1))
      continue
    fi
    echo "--> spikes/$name/verify.sh"
    # A spike that keeps logs is given a directory of its own next to the log of this check.
    if (cd "$directory" && VERIFY_LOG_DIR="$LOG_DIR/spikes-$name" ./verify.sh); then
      results+=("$name PASS")
    else
      results+=("$name FAIL")
      failed=$((failed + 1))
    fi
  done
  local joined
  joined="$(printf '%s, ' "${results[@]}")"
  SUMMARY="${joined%, }"
  ((failed == 0))
}

# in_checker COMMAND...: run a command of the locked environment of the benchmark checker.
in_checker() {
  (cd "$ROOT/$CHECKER" && uv run --locked "$@")
}

# check_eligibility: the committed expression jobs and both eligibility columns of every revision
# of the task set are what the checkers produce now from that revision. Revision 1 is kept as it
# was first written, from tasks/ and without a revision, in results/eligibility/; revision n, from
# 2 on, is in results/eligibility/revision-<n>/ and names its revision. Which revisions were
# checked, and how many files, is kept in ELIGIBILITY for the summary.
ELIGIBILITY=""
check_eligibility() {
  local committed="$ROOT/benchmarks/authoring/results/eligibility" fresh status=0 compared=0
  local checker_ts="$ROOT/benchmarks/authoring/checker-ts/bin/checker-ts.js"
  local revisions=(1) directory number name
  for directory in "$ROOT"/benchmarks/authoring/revisions/*/; do
    [[ -d "$directory" ]] && revisions+=("$(basename "$directory")")
  done
  fresh="$(mktemp -d)"
  for number in "${revisions[@]}"; do
    local into="$fresh" from="$committed" choice=(--tasks ../tasks)
    if [[ "$number" != 1 ]]; then
      into="$fresh/revision-$number"
      from="$committed/revision-$number"
      choice=(--revision "$number")
      mkdir -p "$into"
    fi
    # The TypeScript checker reads the task set of its own benchmark unless told otherwise.
    local ts_choice=()
    [[ "$number" != 1 ]] && ts_choice=(--revision "$number")
    in_checker authoring-check expressions "${choice[@]}" --out "$into/expression-jobs.json" \
      >/dev/null || status=1
    in_checker authoring-check eligibility "${choice[@]}" --jobs "$from/expression-jobs.json" \
      --out "$into/python.json" >/dev/null || status=1
    node "$checker_ts" eligibility "${ts_choice[@]}" --jobs "$from/expression-jobs.json" \
      --out "$into/typescript.json" >/dev/null || status=1
    for name in expression-jobs python typescript; do
      if [[ ! -f "$from/$name.json" ]] || ! cmp -s "$into/$name.json" "$from/$name.json"; then
        echo "${from#"$ROOT"/}/$name.json differs from what the checkers produce for revision $number"
        status=1
      else
        compared=$((compared + 1))
      fi
    done
  done
  rm -rf "$fresh"
  local joined
  joined="$(printf '%s, ' "${revisions[@]}")"
  ELIGIBILITY="eligibility of revisions ${joined%, }: ${compared} files as the checkers produce them"
  echo "$ELIGIBILITY"
  if ((compared == 0)); then
    status=1
  fi
  return "$status"
}

# check_recorded_runs: every committed run listed in benchmarks/authoring/results/runs.json is
# there with all its files, every directory there is listed, and every run gives, re-scored from
# its recordings without calling any model, exactly the numbers of its scores.json. Its last line,
# which says how many runs were replayed and whether a baseline was checked, is kept in
# RECORDED_RUNS for the summary.
RECORDED_RUNS=""
check_recorded_runs() {
  local output status=0
  output="$(cd "$ROOT/benchmarks/authoring/runner" \
    && uv run --quiet --locked authoring-run committed --results ../results --bench .. 2>&1)" \
    || status=1
  printf '%s\n' "$output"
  RECORDED_RUNS="$(printf '%s\n' "$output" | tail -n 1)"
  return "$status"
}

# check_backend: the processgrid backend of the checker. Its pin must always be readable; its own
# checks need the engine's wheel and uv, and are skipped with the reason on a machine without one
# of them (`authoring-check engine` exits 1). A broken pin, one that cannot be read or a wheel
# whose SHA-256 is not the one the lock pins (exit 2), fails with its cause. The outcome, checked
# or skipped and why, is kept in BACKEND for the summary.
BACKEND=""
check_backend() {
  local output status=0
  output="$(in_checker authoring-check engine 2>&1)" || status=$?
  printf '%s\n' "$output"
  if ((status == 1)); then
    BACKEND="processgrid backend skipped: $(printf '%s\n' "$output" | tail -n 1)"
    return 0
  fi
  if ((status != 0)); then
    BACKEND="processgrid backend failed: $(printf '%s\n' "$output" | tail -n 1)"
    return 1
  fi
  local tests result passed
  status=0
  tests="$(cd "$ROOT/benchmarks/authoring/backend-processgrid" && uv run --locked ruff check . \
    && uv run --locked ruff format --check . && uv run --locked pyright && uv run --locked mypy \
    && uv run --locked pytest 2>&1)" || status=1
  printf '%s\n' "$tests"
  result="$(printf '%s\n' "$tests" | tail -n 1)"
  passed="$(printf '%s\n' "$result" | sed -n 's/^\(.*[^0-9]\)\{0,1\}\([0-9][0-9]*\) passed.*/\2/p')"
  if ((status != 0)) || [[ -z "$passed" ]] || ((passed == 0)); then
    BACKEND="processgrid backend failed: ${result}"
    return 1
  fi
  BACKEND="processgrid backend: ${result}"
}

check_benchmarks() {
  if [[ ! -f "$ROOT/$CHECKER/pyproject.toml" ]]; then
    echo "$CHECKER/pyproject.toml is missing"
    SUMMARY="nothing to check: no $CHECKER"
    return 1
  fi
  need uv || return 1
  local broken=()
  in_checker ruff check . || broken+=("ruff check")
  in_checker ruff format --check . || broken+=("ruff format --check")
  in_checker pyright || broken+=("pyright")
  in_checker mypy || broken+=("mypy")
  local output status=0 result coverage passed
  output="$(in_checker pytest 2>&1)" || status=$?
  printf '%s\n' "$output"
  result="$(printf '%s\n' "$output" | tail -n 1)"
  coverage="$(printf '%s\n' "$output" | sed -n 's/.*Total coverage: \([0-9.]*%\).*/\1/p' | tail -n 1)"
  passed="$(printf '%s\n' "$result" | sed -n 's/^\(.*[^0-9]\)\{0,1\}\([0-9][0-9]*\) passed.*/\2/p')"
  if ((status != 0)) || [[ -z "$passed" ]] || ((passed == 0)); then
    broken+=("pytest")
  fi
  local runner="$ROOT/benchmarks/authoring/runner"
  (cd "$runner" && uv run --locked ruff check . && uv run --locked ruff format --check . \
    && uv run --locked pyright && uv run --locked mypy && uv run --locked pytest -q) \
    || broken+=("runner")
  check_backend || broken+=("backend (${BACKEND})")
  (cd "$ROOT" && uv run --locked --project tools pytest -q -p no:cacheprovider --no-cov \
    benchmarks/authoring/tests) || broken+=("task set")
  need node || return 1
  "$ROOT/benchmarks/authoring/checker-ts/verify.sh" || broken+=("checker-ts")
  check_eligibility || broken+=("eligibility")
  check_recorded_runs || broken+=("recorded runs (${RECORDED_RUNS})")
  local conformance
  conformance="$(in_checker authoring-check conformance --check 2>&1)" || broken+=("conformance")
  printf '%s\n' "$conformance"
  conclude "${result}${coverage:+; coverage ${coverage}}; ${BACKEND}; ${ELIGIBILITY}; $(printf '%s\n' "$conformance" | tail -n 1); ${RECORDED_RUNS}" \
    "${broken[@]}"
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

  LOG_DIR="$(log_directory)"
  if ! mkdir -p "$LOG_DIR"; then
    echo "verify: cannot create the log directory $LOG_DIR" >&2
    return 1
  fi

  local passed=0 failed=0 log
  for name in "${selected[@]}"; do
    log="$LOG_DIR/$name.log"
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
