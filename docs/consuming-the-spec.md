# Consuming the specification

How an engine takes a release of the specification: what the release artefact holds, how an engine pins it, verifies it and unpacks it, where it finds the conformance suite, and what its result of a run of the suite has to satisfy. The last section is for the maintainer: how the artefact is built and how its digest is recorded.

This chapter is informative. The conditions for claiming conformance, and the format of a result, are defined in [Conformance](../conformance/README.md); this chapter points to them and adds nothing to them.

## Contents

- [The release artefact](#the-release-artefact)
- [What the artefact holds](#what-the-artefact-holds)
- [Pinning a release](#pinning-a-release)
- [Verifying and unpacking](#verifying-and-unpacking)
- [The conformance suite in the artefact](#the-conformance-suite-in-the-artefact)
- [What a conformance result satisfies](#what-a-conformance-result-satisfies)
- [Building the artefact](#building-the-artefact)
- [Recording the digest of a release](#recording-the-digest-of-a-release)

## The release artefact

Every release of the specification is published as one file, `processgrid-spec-<version>.tar.gz`: a gzip-compressed tar archive whose entries are all inside one top-level directory, `processgrid-spec-<version>/`. `<version>` is the [version of the specification](conventions.md#versioning), such as `0.2.0`.

Beside the archive, the release publishes `processgrid-spec-<version>.tar.gz.sha256`, one line in the form that `sha256sum --check` reads: the SHA-256 of the archive in lower-case hexadecimal, two spaces and the name of the archive. The same digest is recorded in the entry of the version in [`CHANGELOG.md`](../CHANGELOG.md), as described [below](#recording-the-digest-of-a-release).

Inside the top-level directory, the file `SHA256SUMS` lists every other file of the archive, one to a line, with its SHA-256, two spaces and its path relative to the top-level directory, in byte order of the paths. It is in the same form, so `sha256sum --check SHA256SUMS` verifies the unpacked files.

## What the artefact holds

The artefact holds what an engine author needs to implement the specification and to run its conformance suite, and nothing else. Its contents are listed, path by path, in [`scripts/release-contents.txt`](../scripts/release-contents.txt): the archive holds every file that git tracks under those paths at the commit of the release, and `SHA256SUMS`. The build fails when the archive would hold anything else or miss a listed path, and a test of the repository checks the same.

| Path | Why it is included |
| --- | --- |
| `LICENSE`, `NOTICE` | The terms under which the specification is distributed. |
| `README.md` | What the specification is and how it is laid out. |
| `CHANGELOG.md` | What each version changed, and which changes are breaking. |
| `schemas/` | The schemas of the manifest kinds, the shared definitions, the registry of diagnostic codes and the schemas of events and commands. |
| `profiles/` | The type profile, the assignability algorithm and the expression profile. |
| `semantics/` | The execution semantics: events, commands, the interpreter and the step kinds. |
| `docs/` | The conventions, the chapters on manifests, static validation, versions, diagnostics and expressions, and this chapter. |
| `api/` | The control API: the HTTP contract a host of an engine exposes, and its chapter. |
| `conformance/` | The case format, the result format, the cases of the suite, the self-tests of the format, the coverage report and the result files of the checkers of this repository, which are examples of the result format. |
| `examples/` | Valid and invalid examples of every schema, each invalid one with its expected diagnostic, and the worked packages. An engine can use them as tests beyond the suite. |
| `library/` | The standard library of metrics and judges, the package `std` with its own version. It is informative and not part of the normative specification; an engine may offer it to the authors of suites. |

Left out, because an engine needs none of it to implement the specification or to run the suite:

- `benchmarks/` — the authoring benchmarks, which measure AI models writing manifests, with their checkers, runner and recorded runs.
- `spikes/` — experiments that informed the profiles; non-normative evidence, not part of the specification.
- `rfcs/` — proposals for change. An accepted proposal is already in the specification it changed.
- `tools/`, `scripts/` and `Makefile` — the checker and the scripts that verify this repository. The specification requires no code of this repository to be executed.
- The files of the project rather than of the specification: the contribution and governance documents, the rules for coding agents, the configuration of CI, of editors and of git hooks.

Some chapters link to these parts. In the artefact such a link does not resolve; the part is in the repository, at the commit of the release.

## Pinning a release

The version to use is the latest release, **0.3.0**. Its archive is `processgrid-spec-0.3.0.tar.gz`. Its SHA-256 is `d4f7ddf5758071866992424901cecaa5c03771c45fe6a4030f799bee6c6308b0`, published beside it in `processgrid-spec-0.3.0.tar.gz.sha256` and in the notes of the release, and recorded in its [changelog entry](../CHANGELOG.md) by the commit after the release, because an archive cannot hold its own digest ([Recording the digest of a release](#recording-the-digest-of-a-release)). It is built from commit `aa77edfd7ada299a8c7c09ed21da45fab6c38fef`, at which the release is tagged. The previous release, **0.2.0**, has the archive `processgrid-spec-0.2.0.tar.gz` with the SHA-256 `594219249d27b6311f6f25c356ef6eb45582fa16f2c51511bc8e7e6e88e949aa`, as its changelog entry records, built from commit `d24804a4f900e0085f36a931f82e930b1f31de01`, at which that release is tagged ([The release of 0.2.0](#the-release-of-020)).

An engine pins a release by three values, kept together in its own repository:

| Value | Example | Meaning |
| --- | --- | --- |
| `version` | `0.2.0` | The version of the specification the engine implements and claims conformance to. |
| `url` | the address of `processgrid-spec-0.2.0.tar.gz` as the release publishes it | Where the archive is downloaded from. |
| `sha256` | `594219249d27b6311f6f25c356ef6eb45582fa16f2c51511bc8e7e6e88e949aa` | The digest of the archive, from the `.sha256` file or the changelog entry of the version. |

The digest is the pin. A release is never rebuilt: the bytes of the published archive are the release, and an engine verifies the archive it downloaded against the digest it pinned, not against an archive it built itself.

## Verifying and unpacking

The steps, in order. Each must succeed before the next is taken.

1. Download the archive from `url`.
2. Compute the SHA-256 of the archive file itself and compare it with `sha256`. On a mismatch, stop: the file is not the release.
3. Unpack the archive, stripping its single top-level directory, which is `processgrid-spec-<version>/` for the pinned `version`.
4. Verify every unpacked file against `SHA256SUMS`.
5. Check that `conformance/cases/` and `conformance/result.schema.json` are there.

In a POSIX shell with GNU coreutils and tar, the steps below stop at the first one that fails, with a non-zero exit status. They work in a new temporary directory, which is removed on exit, and move the unpacked release to `spec` only when every step has passed: after a failure there is no `spec`, and nothing that was not verified is left behind.

```sh
set -eu
version=0.2.0
url=...      # the pinned address of the archive
sha256=594219249d27b6311f6f25c356ef6eb45582fa16f2c51511bc8e7e6e88e949aa
test ! -e spec || { echo "spec already exists" >&2; exit 1; }
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
curl --fail --location --silent --show-error --output "$work/spec.tar.gz" "$url" || exit 1
(cd "$work" && echo "$sha256  spec.tar.gz" | sha256sum --check --strict) || exit 1
mkdir "$work/spec"
tar --extract --gzip --file "$work/spec.tar.gz" --directory "$work/spec" \
  --strip-components 1 "processgrid-spec-$version/" || exit 1
(cd "$work/spec" && sha256sum --check --strict --quiet SHA256SUMS) || exit 1
test -d "$work/spec/conformance/cases" || exit 1
test -f "$work/spec/conformance/result.schema.json" || exit 1
mv "$work/spec" spec
```

Naming the top-level directory in step 3 makes tar fail when the archive is of another version. On macOS, `shasum -a 256 -c` reads the same lines as `sha256sum --check`.

## The conformance suite in the artefact

The paths below are relative to the unpacked top-level directory.

- `conformance/README.md` — the case format, the comparison rules of each case type, how a run is reported and how conformance is claimed.
- `conformance/case.schema.json` — the schema of a case.
- `conformance/cases/` — the suite: every file under it is a case, in the subdirectories `validation/`, `expression/` and `decide/`. The suite is the content of this directory and nothing else.
- `conformance/result.schema.json` — the schema of the result file a run writes.
- `conformance/selftest/` — self-tests of the case format. They are not part of the suite and are not counted in a result.
- `conformance/COVERAGE.md` — which codes and rules the cases cover.

## What a conformance result satisfies

A run of the suite writes one result file, and an engine may claim conformance to the pinned version only under the conditions of [Claiming conformance](../conformance/README.md#claiming-conformance). In short:

- The file validates against `conformance/result.schema.json`, and its `specVersion` is the pinned version.
- It lists every active case: exactly one entry for every case under `conformance/cases/` of that version, as the release contains it, and no entry for anything else, whatever the scope of the claim.
- Every case in the [scope of the claim](../conformance/README.md#the-scope-of-a-claim) — every case as a host, every case but the `http` cases as an engine — was run unchanged and its entry has the outcome `pass`: 100 % of those cases. A `skip` of a case in the scope counts against conformance like a `fail` or an `error`, and no case is optional; a case outside the scope is listed with any outcome. A result whose `http` cases are all `skip` and every other case `pass` conforms as an engine and not as a host; one that lacks the entry of an `http` case conforms in neither.
- `totals` agree with the entries.

An engine that does not meet them reports [partial conformance](../conformance/README.md#partial-conformance), in the form given there.

## Building the artefact

The maintainer builds the artefact with [`scripts/build-release.sh`](../scripts/build-release.sh), from the root of a clone:

```sh
scripts/build-release.sh [--out DIRECTORY] [REVISION]
```

It builds from `REVISION`, by default `HEAD`, writes the archive and its `.sha256` file into `DIRECTORY`, by default `dist/`, and prints the line of the `.sha256` file. The build:

- takes the version from one place: the first heading of a version in `CHANGELOG.md`, `## [X.Y.Z]`, as the file is at the commit. `## [Unreleased]` is not a version and is passed over;
- takes the list of paths from `scripts/release-contents.txt`, and the files, from the commit with `git archive`: changes that are not committed and files that git does not track never enter the archive. It checks that the files git wrote out are the bytes of the commit, by their object ids;
- writes `SHA256SUMS`, then the archive, and checks that the archive holds exactly the listed files and `SHA256SUMS` under one top-level directory.

The archive is a function of the commit: every entry has the time of the commit, the owner `root` and the modes `0644` and `0755`, entries are in the order of the paths, and gzip writes no name and no time. The umask, the time zone, the user, the configuration of git, the options of gzip in the environment, the modification times and the order of the file system do not change it, and two builds of one commit, from separate clones, give the same bytes. A test of the repository builds twice to check it. The bytes do depend on the versions of git and gzip: a rebuild gives the published digest with the same versions, which is why the published archive, not a rebuild, is the release.

## Recording the digest of a release

The digest of the archive cannot be inside the archive, nor in the commit it is built from, because writing it there would change the archive. The maintainer records it in this order:

1. In a commit, gives the section of the version in `CHANGELOG.md` its date in place of "in preparation", with every change under "Unreleased" moved into it. This is the commit of the release.
2. Builds the artefact from that commit, and builds it again from a separate clone to confirm the digest.
3. Tags that commit and publishes the archive and its `.sha256` file with the release, with the digest in the notes of the release.
4. In the next commit, adds the digest to the section of the version in `CHANGELOG.md`, as a line `Release artefact: processgrid-spec-<version>.tar.gz, SHA-256 <digest>.`

The changelog inside an archive therefore never holds that archive's own digest; the changelog of every later commit, and of every later release, does.

### The release of 0.2.0

The release 0.2.0 is the one exception to step 1. Its artefact was built, twice and with the same digest, from commit `d24804a4f900e0085f36a931f82e930b1f31de01`, at which the section of 0.2.0 in `CHANGELOG.md` still says "in preparation", and engines already pin that build. Making the commit of step 1 now and building from it would change the bytes of the archive, whose changelog would differ, and would put into 0.2.0 the changes made after that commit. For 0.2.0, therefore:

1. The release is the archive as it was built: `processgrid-spec-0.2.0.tar.gz`, SHA-256 `594219249d27b6311f6f25c356ef6eb45582fa16f2c51511bc8e7e6e88e949aa`. The tag of 0.2.0 points at commit `d24804a4f900e0085f36a931f82e930b1f31de01`, and the changelog inside the archive says "in preparation".
2. The maintainer builds the archive from that commit again, checks that its SHA-256 is the one above, and publishes that archive and its `.sha256` file with the release. The record of the release carries the digest: in the notes of the release, in the `.sha256` file and in the section of 0.2.0 in `CHANGELOG.md`. After publishing, the maintainer downloads the published archive and checks its SHA-256 against the same digest.
3. The date of the release is recorded afterwards, in a later commit that gives the section of 0.2.0 in `CHANGELOG.md` its date in place of "in preparation". The tag is never moved to that commit or to any other.
4. Every change made after commit `d24804a4f900e0085f36a931f82e930b1f31de01`, the conformance cases added since included, is not in 0.2.0 and stays under "Unreleased" until a later release.

Every later release follows the four steps above.
