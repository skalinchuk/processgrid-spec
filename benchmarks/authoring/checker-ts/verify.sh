#!/usr/bin/env bash
# Checks of the TypeScript checker of the authoring benchmark: install, types, lint, and the
# tests with coverage.
#
# Usage: benchmarks/authoring/checker-ts/verify.sh
#
# It needs Node.js 24 or later and npm, and network access the first time to install the
# pinned packages. Each step prints one line, PASS|FAIL <step>, and the run ends with a verdict
# line. The exit status is 0 when every step passed and 1 otherwise. The output of each step is
# kept in a log file in a directory made for this run, under VERIFY_LOG_DIR or else
# ${TMPDIR:-/tmp}; the run prints its name.

set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly HERE
LOG_BASE="${VERIFY_LOG_DIR:-${TMPDIR:-/tmp}}"
readonly LOG_BASE

for tool in node npm; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "FAIL  $tool is not installed"
    echo "==> FAIL  authoring checker-ts"
    exit 1
  fi
done
if ! node -e 'process.exit(Number(process.versions.node.split(".")[0]) >= 24 ? 0 : 1)'; then
  echo "FAIL  Node.js 24 or later is needed, found $(node --version)"
  echo "==> FAIL  authoring checker-ts"
  exit 1
fi
mkdir -p "$LOG_BASE" || exit 1
LOGS="$(mktemp -d "$LOG_BASE/authoring-checker-ts-verify.XXXXXX")" || exit 1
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

step npm-ci npm ci --ignore-scripts --no-audit --no-fund
step typecheck npm run --silent typecheck
step lint npm run --silent lint
step test npm run --silent test

if [[ -f "$LOGS/test.log" ]]; then
  printf '      tests: %s passed, %s failed\n' \
    "$(sed -n 's/^ℹ pass //p' "$LOGS/test.log" | tail -n 1)" \
    "$(sed -n 's/^ℹ fail //p' "$LOGS/test.log" | tail -n 1)"
  printf '      coverage (lines, branches, functions): %s\n' \
    "$(sed -n 's/^ℹ all files *| *\([0-9.]*\) *| *\([0-9.]*\) *| *\([0-9.]*\).*/\1 %, \2 %, \3 %/p' "$LOGS/test.log" | tail -n 1)"
fi
printf '      logs: %s\n' "$LOGS"

if ((failed > 0)); then
  echo "==> FAIL  authoring checker-ts: $failed step(s) failed"
  exit 1
fi
echo "==> PASS  authoring checker-ts"
