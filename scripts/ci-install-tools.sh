#!/usr/bin/env bash
# Installs the pinned command-line tools that scripts/verify.sh needs and that the CI
# image does not provide: actionlint. The download is verified against a pinned checksum.
#
# Usage: scripts/ci-install-tools.sh [destination-directory]   (default: ~/.local/bin)

set -euo pipefail

readonly ACTIONLINT_VERSION="1.7.12"

case "$(uname -s)-$(uname -m)" in
  Linux-x86_64)
    platform="linux_amd64"
    checksum="8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8"
    ;;
  Linux-aarch64 | Linux-arm64)
    platform="linux_arm64"
    checksum="325e971b6ba9bfa504672e29be93c24981eeb1c07576d730e9f7c8805afff0c6"
    ;;
  *)
    echo "ci-install-tools: no pinned actionlint build for $(uname -s)-$(uname -m)" >&2
    exit 1
    ;;
esac

destination="${1:-$HOME/.local/bin}"
archive="actionlint_${ACTIONLINT_VERSION}_${platform}.tar.gz"
url="https://github.com/rhysd/actionlint/releases/download/v${ACTIONLINT_VERSION}/${archive}"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

curl --fail --silent --show-error --location --output "$work/$archive" "$url"
echo "${checksum}  $work/$archive" | sha256sum --check --quiet -

mkdir -p "$destination"
tar -xzf "$work/$archive" -C "$destination" actionlint
"$destination/actionlint" --version

# Make the tool visible to the following steps of a GitHub Actions job.
if [[ -n "${GITHUB_PATH:-}" ]]; then
  echo "$destination" >>"$GITHUB_PATH"
fi
