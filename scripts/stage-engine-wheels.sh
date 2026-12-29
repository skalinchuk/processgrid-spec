#!/usr/bin/env bash
# Stages the engine wheels that the replay of the committed runs of the authoring benchmark
# needs and that no package index serves: each is downloaded from where it is kept and refused
# unless its SHA-256 is the one a committed run records
# (benchmarks/authoring/README.md, "Replaying a run checked with a local wheel").
#
# Usage: scripts/stage-engine-wheels.sh [destination-directory]   (default: a new directory)
# The directory is printed; in GitHub Actions it is also written to $GITHUB_ENV as
# AUTHORING_ENGINE_WHEELS, which the replay reads.

set -euo pipefail

# The run of 2026-12-24 was checked with processgrid 0.1.0a1 built before its publication.
readonly WHEELS=(
  "e3ec041d23bc17f0846c3e23b4960a9aca3f7dd707d762b8a8efd98bc717de82 https://github.com/skalinchuk/processgrid-py/releases/download/v0.1.0-alpha.1/processgrid-0.1.0a1-prepublication-e3ec041d.whl"
)

destination="${1:-$(mktemp -d)}"
mkdir -p "$destination"
for entry in "${WHEELS[@]}"; do
  sha256="${entry%% *}"
  url="${entry#* }"
  file="$destination/${url##*/}"
  curl --fail --silent --show-error --location --retry 3 --output "$file" "$url"
  if ! echo "$sha256  $file" | sha256sum --check --strict --status; then
    echo "stage-engine-wheels: ${url##*/} has the SHA-256 $(sha256sum "$file" | cut -d' ' -f1), not $sha256" >&2
    rm -f "$file"
    exit 1
  fi
  echo "stage-engine-wheels: ${url##*/} OK ($sha256)"
done
if [[ -n "${GITHUB_ENV:-}" ]]; then
  echo "AUTHORING_ENGINE_WHEELS=$destination" >>"$GITHUB_ENV"
fi
echo "$destination"
