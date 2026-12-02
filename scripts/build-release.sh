#!/usr/bin/env bash
# Builds the release artefact of the specification from one commit.
#
# Usage: scripts/build-release.sh [--out DIRECTORY] [REVISION]
#
# Writes processgrid-spec-<version>.tar.gz and processgrid-spec-<version>.tar.gz.sha256 into
# DIRECTORY (default: dist/ at the root of the repository) and prints the line of the .sha256
# file, "<sha256>  <archive name>", on standard output.
#
# The archive holds one top-level directory, processgrid-spec-<version>/, with every file that
# git tracks at REVISION (default: HEAD) under the paths listed in scripts/release-contents.txt,
# and the manifest SHA256SUMS, which lists every other file of the archive with its SHA-256.
# The version is the first released heading, "## [X.Y.Z]", of CHANGELOG.md. The list and the
# changelog are read from REVISION, never from the work tree, and so are the files: changes
# that are not committed, and files that git does not track, never enter the archive.
#
# The archive is a function of the commit alone: the umask, the time zone, the user, the
# modification times, the options of gzip in the environment and the order of the file system
# do not enter it. Its bytes depend on the
# versions of git and gzip that build it, so a check of reproducibility uses the same ones.
#
# Exit status: 0 the archive was built and checked, 1 it could not be, 2 a usage error.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
readonly ROOT
readonly CONTENTS="scripts/release-contents.txt"
readonly MANIFEST="SHA256SUMS"
readonly PREFIX="processgrid-spec-"

usage() {
  cat <<TEXT
Usage: scripts/build-release.sh [--out DIRECTORY] [REVISION]

Builds processgrid-spec-<version>.tar.gz and its .sha256 file from REVISION (default: HEAD)
into DIRECTORY (default: dist/), and prints "<sha256>  <archive name>".
TEXT
}

fail() {
  echo "build-release: $*" >&2
  exit 1
}

# The command that prints "<sha256>  <file>" for each file it is given.
SHA256=()
find_sha256() {
  if command -v sha256sum >/dev/null 2>&1; then
    SHA256=(sha256sum)
  elif command -v shasum >/dev/null 2>&1; then
    SHA256=(shasum -a 256)
  else
    fail "neither sha256sum nor shasum is installed"
  fi
}

# in_git ARGUMENT...: git in the repository, without the settings that would change the bytes
# of the files it writes out: line endings are never converted, and the modes of the archive are
# 0644 and 0755 whatever the umask or the configuration of the machine.
in_git() {
  git -C "$ROOT" -c core.quotePath=false -c core.autocrlf=false -c core.eol=lf -c tar.umask=0022 "$@"
}

main() {
  local out="$ROOT/dist" revision="HEAD"
  local positional=()
  while (($# > 0)); do
    case "$1" in
      -h | --help)
        usage
        return 0
        ;;
      --out)
        (($# >= 2)) || {
          usage >&2
          return 2
        }
        out="$2"
        shift 2
        ;;
      -*)
        echo "build-release: unknown option '$1'" >&2
        usage >&2
        return 2
        ;;
      *)
        positional+=("$1")
        shift
        ;;
    esac
  done
  if ((${#positional[@]} > 1)); then
    usage >&2
    return 2
  fi
  ((${#positional[@]} == 0)) || revision="${positional[0]}"

  export LC_ALL=C TZ=UTC
  # gzip takes options from GZIP (and pigz, installed as gzip on some systems, from PIGZ too):
  # an option such as --rsyncable there would change the bytes of the archive.
  unset GZIP PIGZ
  umask 0022
  find_sha256

  local commit
  commit="$(in_git rev-parse --verify --quiet "${revision}^{commit}")" \
    || fail "'$revision' is not a commit"

  # The version: the first heading of a version in the changelog of the commit.
  local changelog version="" line
  local heading='^## \[([0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?)\]([^0-9A-Za-z].*)?$'
  changelog="$(in_git show "$commit:CHANGELOG.md")" || fail "CHANGELOG.md is missing at $commit"
  while IFS= read -r line; do
    if [[ "$line" =~ $heading ]]; then
      version="${BASH_REMATCH[1]}"
      break
    fi
  done <<<"$changelog"
  [[ -n "$version" ]] || fail "CHANGELOG.md at $commit has no heading '## [X.Y.Z]'"
  local name="$PREFIX$version"

  # The paths of the artefact, each of which must exist at the commit.
  local listing paths=()
  listing="$(in_git show "$commit:$CONTENTS")" || fail "$CONTENTS is missing at $commit"
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%%#*}"
    line="${line//[[:space:]]/}"
    [[ -n "$line" ]] || continue
    [[ "$line" =~ ^[A-Za-z0-9_][A-Za-z0-9._-]*(/[A-Za-z0-9_][A-Za-z0-9._-]*)*$ ]] \
      || fail "$CONTENTS: not a plain relative path: '$line'"
    in_git cat-file -e "$commit:$line" 2>/dev/null \
      || fail "$CONTENTS: '$line' does not exist at $commit"
    paths+=("$line")
  done <<<"$listing"
  ((${#paths[@]} > 0)) || fail "$CONTENTS lists no path"

  local work
  work="$(mktemp -d)"
  # shellcheck disable=SC2064 # the directory is fixed now, not when the trap runs
  trap "rm -rf '$work'" EXIT

  # The files the artefact must hold: every blob that git tracks under the listed paths, by
  # path in byte order, with its object id.
  local tree="$work/tree"
  in_git ls-tree -r --full-tree "$commit" -- "${paths[@]}" | sort -t "$(printf '\t')" -k 2 >"$tree"
  if grep -v -E '^100644 blob [0-9a-f]+'"$(printf '\t')" "$tree" >"$work/other"; then
    fail "the listed paths hold entries other than regular files: $(cut -f 2 "$work/other" | tr '\n' ' ')"
  fi
  cut -f 2 "$tree" >"$work/expected"
  cut -f 1 "$tree" | cut -d ' ' -f 3 >"$work/committed"
  [[ -s "$work/expected" ]] || fail "the listed paths hold no file at $commit"
  if grep -q -x -F "$MANIFEST" "$work/expected"; then
    fail "the listed paths hold a file named $MANIFEST at the top level"
  fi

  # Write the files out as git archives them and check them against the commit: the same paths,
  # and the same bytes, by their object ids. Nothing on this machine may have changed them.
  local stage="$work/stage/$name"
  mkdir "$work/stage"
  in_git archive --format=tar --prefix="$name/" "$commit" -- "${paths[@]}" \
    | tar -x -f - -C "$work/stage"
  (cd "$stage" && find . -type f | sed 's|^\./||' | sort) >"$work/staged"
  cmp -s "$work/expected" "$work/staged" \
    || fail "git archive did not write exactly the tracked files of the listed paths"
  sed "s|^|$stage/|" "$work/expected" | in_git hash-object --no-filters --stdin-paths >"$work/written"
  cmp -s "$work/committed" "$work/written" \
    || fail "git archive wrote files that differ from the commit (attributes or filters?)"

  # The manifest: the SHA-256 of every file, by path, in byte order.
  local manifest="$work/$MANIFEST"
  (cd "$stage" && tr '\n' '\0' <"$work/expected" | xargs -0 "${SHA256[@]}" --) >"$manifest"
  chmod 0644 "$manifest"

  # The archive, and a check that it holds the listed files and the manifest, and nothing else.
  mkdir -p "$out"
  local archive="$out/$name.tar.gz"
  in_git archive --format=tar --prefix="$name/" --add-file="$manifest" "$commit" -- "${paths[@]}" \
    | gzip -n -9 >"$archive.partial"
  mv "$archive.partial" "$archive"
  { sed "s|^|$name/|" "$work/expected" && echo "$name/$MANIFEST"; } | sort >"$work/wanted"
  tar -t -z -f "$archive" >"$work/entries"
  grep -v '/$' "$work/entries" | sort >"$work/held" || true
  if ! cmp -s "$work/wanted" "$work/held"; then
    diff "$work/wanted" "$work/held" >&2 || true
    rm -f "$archive"
    fail "the archive does not hold exactly the listed files and $MANIFEST"
  fi
  if grep -v -q "^$name/" "$work/entries"; then
    rm -f "$archive"
    fail "the archive has an entry outside $name/"
  fi

  # The digest, read from standard input: given a file name, sha256sum escapes its line when the
  # name holds a backslash or a new line, and the first field would not be the digest alone.
  local digest
  digest="$("${SHA256[@]}" <"$archive" | cut -d ' ' -f 1)"
  if ! [[ "$digest" =~ ^[0-9a-f]{64}$ ]]; then
    rm -f "$archive"
    fail "the SHA-256 of the archive is not 64 lower-case hexadecimal digits: '$digest'"
  fi
  printf '%s  %s\n' "$digest" "$name.tar.gz" >"$out/$name.tar.gz.sha256"
  echo "build-release: built $name.tar.gz from $commit with $(wc -l <"$work/expected" | tr -d ' ') files" >&2
  printf '%s  %s\n' "$digest" "$name.tar.gz"
}

main "$@"
