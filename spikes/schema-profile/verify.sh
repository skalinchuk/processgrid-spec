#!/usr/bin/env bash
# Runs the checks of the schema-profile spike.
#
# Usage: spikes/schema-profile/verify.sh
#
# Each check ends as one line  PASS|FAIL  <name>  <summary>, and the run ends with a
# verdict line  ==> PASS|FAIL. Exit status: 0 when every check passed, 1 otherwise.
# The output of a failed check is printed after its line.

set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly HERE
WORK="$(mktemp -d)"
readonly WORK
trap 'rm -rf "$WORK"' EXIT

passed=0
failed=0

# check NAME COMMAND...: run a command in the spike directory and record the outcome.
check() {
  local name="$1"
  shift
  local log="$WORK/$name.log"
  if (cd "$HERE" && "$@") >"$log" 2>&1; then
    passed=$((passed + 1))
    printf 'PASS  %-22s  %s\n' "$name" "$(tail -n 1 "$log")"
  else
    failed=$((failed + 1))
    printf 'FAIL  %-22s\n' "$name"
    sed 's/^/      /' "$log"
  fi
}

py() {
  uv run --locked --quiet "$@"
}

node_deps() {
  if [[ ! -d "$HERE/ts/node_modules" ]]; then
    (cd "$HERE/ts" && npm ci --no-audit --no-fund --silent)
  fi
}

ts_types() {
  node_deps && (cd ts && npx --no-install tsc -p . && echo "tsc: no errors")
}

# No explicit `any` in the TypeScript sources: tsc does not forbid it on its own.
ts_no_any() {
  if grep --line-number --extended-regexp '(:|as|<|,)[[:space:]]*any\b' ts/src/*.ts; then
    return 1
  fi
  echo "no explicit any in ts/src"
}

# reproduce NAME COMMAND...: run an emitter into a fresh directory, compare with the corpus.
reproduce() {
  local name="$1"
  shift
  local out="$WORK/corpus-$name"
  mkdir -p "$out"
  "$@" "$out" || return 1
  diff -r "$out" "corpus/$name" && echo "corpus/$name reproduced byte for byte"
}

emit_pydantic() {
  py python emit_pydantic.py "$1"
}

emit_zod() {
  node_deps && (cd ts && node src/emit.ts zod "$1")
}

emit_typebox() {
  node_deps && (cd ts && node src/emit.ts typebox "$1")
}

# report: regenerate the corpus report into a fresh file and compare it with the committed one.
report() {
  py python corpus_report.py "$WORK/corpus-report.md" &&
    diff "$WORK/corpus-report.md" corpus-report.md && echo "corpus-report.md is up to date"
}

# generated SCRIPT FILE: regenerate a report into a fresh file and compare it with FILE.
generated() {
  py python "$1" "$WORK/$2" && diff "$WORK/$2" "$2" && echo "$2 is up to date"
}

check ruff-check py ruff check .
check ruff-format py ruff format --check .
check pyright py pyright
check mypy py mypy
check pytest py pytest
check tsc ts_types
check ts-no-any ts_no_any
check corpus-pydantic reproduce pydantic emit_pydantic
check corpus-zod reproduce zod emit_zod
check corpus-typebox reproduce typebox emit_typebox
check corpus-report report
check cross-emitter generated cross_emitter.py cross-emitter.md
check pairs-report generated evidence.py pairs-report.md

verdict="PASS"
((failed > 0)) && verdict="FAIL"
printf '==> %s  schema-profile spike  %d passed, %d failed\n' "$verdict" "$passed" "$failed"
((failed == 0))
