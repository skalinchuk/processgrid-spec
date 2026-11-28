#!/usr/bin/env bash
# Checks of the expression spike: lint, types, tests, the report of its numbers, and the probe of
# the TypeScript-ecosystem libraries.
#
# Usage: spikes/expressions/verify.sh
#
# Each step prints one line, PASS|FAIL <step>, and the run ends with a verdict line. The exit
# status is 0 when every step passed and 1 otherwise. The output of each step is kept in a log
# file in a directory made for this run, under VERIFY_LOG_DIR or else ${TMPDIR:-/tmp}; the run
# prints its name. Nothing else in that directory is touched, and runs at the same time do not
# share their logs.

set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly HERE
LOG_BASE="${VERIFY_LOG_DIR:-${TMPDIR:-/tmp}}"
readonly LOG_BASE

# The spike's packages are named after the libraries they wrap (jsonata, jmespath), so the
# directory of the spike must never be on the import path: the parent is, and the current
# directory is not added.
export PYTHONSAFEPATH=1
export PYTHONPATH="${HERE}/.."

for tool in uv node npm; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "FAIL  $tool is not installed"
    echo "==> FAIL  expression spike"
    exit 1
  fi
done
mkdir -p "$LOG_BASE" || exit 1
LOGS="$(mktemp -d "$LOG_BASE/expression-spike-verify.XXXXXX")" || exit 1
readonly LOGS

failed=0
step() {
  local name="$1"
  shift
  if (cd "$HERE" && "$@") >"$LOGS/$name.log" 2>&1; then
    printf 'PASS  %s\n' "$name"
  else
    printf 'FAIL  %s (log: %s)\n' "$name" "$LOGS/$name.log"
    failed=$((failed + 1))
  fi
}

step sync uv sync --locked
step ruff-check uv run --locked ruff check .
step ruff-format uv run --locked ruff format --check .
step pyright uv run --locked pyright
step mypy uv run --locked mypy
step pytest uv run --locked pytest
step report uv run --locked python -m expressions.common.report
step npm-ci npm --prefix typescript-probe ci --ignore-scripts --no-audit --no-fund
step typescript-probe node typescript-probe/probe.mjs

if [[ -f "$LOGS/pytest.log" ]]; then
  printf '      tests: %s\n' "$(grep -E '[0-9]+ passed' "$LOGS/pytest.log" | tail -n 1)"
fi
for log in report typescript-probe; do
  if [[ -f "$LOGS/$log.log" ]]; then
    sed 's/^/      /' "$LOGS/$log.log"
  fi
done

printf '      logs: %s\n' "$LOGS"

if ((failed > 0)); then
  echo "==> FAIL  expression spike: $failed step(s) failed"
  exit 1
fi
echo "==> PASS  expression spike"
