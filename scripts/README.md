# Scripts

The shell scripts that verify the repository, locally and in CI. They are the entry points only: what is checked is implemented by the tools they call, chiefly the checker in [`tools/`](../tools/README.md). This directory is not normative.

## Contents

| Script | Purpose |
| --- | --- |
| [`verify.sh`](verify.sh) | The local verification entry point and the one definition of green. The git hooks and the CI workflow call it and add nothing of their own. |
| [`ci-install-tools.sh`](ci-install-tools.sh) | Installs the pinned command-line tools that `verify.sh` needs and that the CI image does not provide. |
| [`forbidden-terms.sh`](forbidden-terms.sh) | Fails when the repository contains one of the terms the maintainers do not want in the repository. |
| [`build-release.sh`](build-release.sh) | Builds the release artefact of the specification from a commit, with the paths listed in [`release-contents.txt`](release-contents.txt). |
| [`stage-engine-wheels.sh`](stage-engine-wheels.sh) | Downloads the engine wheels that the replay of the committed runs of the authoring benchmark needs and no package index serves, each checked against the SHA-256 the run records. |

## `verify.sh`

```sh
scripts/verify.sh              # every check
scripts/verify.sh lint spec    # the named checks
scripts/verify.sh --help
```

Run it from any directory of the checkout; `make verify` does the same.

| Check | Runs | Needs |
| --- | --- | --- |
| `lint` | `ruff check` and `ruff format --check` over the Python sources of the tools | uv |
| `types` | `pyright` and `mypy` | uv |
| `tests` | `pytest` | uv, and shellcheck and actionlint for the tests of the scripts themselves |
| `spec` | `pgspec check`: schemas, examples, conformance cases and the form of JSON and YAML files | uv |
| `shell` | `shellcheck` over `scripts/*.sh` | shellcheck |
| `workflows` | `actionlint` over `.github/workflows/` | actionlint |
| `spikes` | the `verify.sh` of every spike in [`spikes/`](../spikes/README.md), one after another, each in its own directory | uv, Node.js and npm, and network access the first time a spike installs its pinned packages |
| `benchmarks` | the [reference checker of the authoring benchmark](../benchmarks/authoring/checker/README.md): `ruff check`, `ruff format --check`, `pyright`, `mypy`, `pytest` with its coverage floor, and `authoring-check conformance --check`, which runs the validation cases the checker implements and compares the result with `conformance/results/reference-checker.json`; the same checks of the benchmark's runner, the tests of the task set, the TypeScript checker, the committed eligibility results, and `authoring-run committed`, which checks the index of the committed runs, replays every run at the git tree it was measured at and re-scores the baseline, if one is named, at the current revision | uv, Node.js, and the whole git history for the replay |

Each check prints one line, `PASS|FAIL  <name>  <summary>`, and the run ends with a verdict line that names the revision, with `-dirty` when the work tree has changes. The exit status is `0` when every check passed, `1` when a check failed and `2` for an unknown check name. The full output of each check is kept in a log file whose path is printed on failure: under `.verify-logs/` when git ignores that directory, otherwise under `${TMPDIR:-/tmp}`; `VERIFY_LOG_DIR` overrides both.

A check fails when it cannot do its work, and never passes for want of something to look at:

- a tool that is not installed fails the check that needs it;
- `lint` and `types` fail when the tools have no Python sources;
- `tests` fails when no test passed;
- `spec` fails when the checker counted no schemas, no valid examples, no invalid examples, no cases, no events of decide histories, no events of eval histories, no formatted files or no file of the standard library under `library/`;
- `shell` fails when there is no script;
- `workflows` fails when `.github/workflows/ci.yml` is missing;
- `spikes` fails when there is no spike, and when a spike has no `verify.sh`;
- `benchmarks` fails when the checker project is missing, when no test passed and when the index of the committed runs lists no run.

The summary of `benchmarks` ends with the verdict of `authoring-run committed`: how many committed runs were replayed at their own trees, and which baseline, if any, was re-scored at the current revision.

The summary of `spikes` names each spike with `PASS` or `FAIL`, and the check passes only when the `verify.sh` of every spike exited with `0`. A spike that keeps logs of its own is given the directory `spikes-<name>` next to the log of the check, through `VERIFY_LOG_DIR`.

## `ci-install-tools.sh`

```sh
scripts/ci-install-tools.sh [destination-directory]    # default: ~/.local/bin
```

Downloads the pinned release of actionlint, verifies it against a pinned checksum and installs it. In a GitHub Actions job it also adds the destination to the path of the following steps. The script is written for CI, and it can be used on a Linux workstation as well. uv and shellcheck are not installed by it: the CI workflow sets up uv, and the CI image provides shellcheck.

## `stage-engine-wheels.sh`

```sh
scripts/stage-engine-wheels.sh [destination-directory]    # default: a new temporary directory
```

Downloads every engine wheel that a committed run of the authoring benchmark was checked with and that no package index serves, from the URL the script lists beside its SHA-256, and fails, removing the file, when the SHA-256 of a download is not the listed one. It prints the directory; in a GitHub Actions job it also gives it to the following steps as `AUTHORING_ENGINE_WHEELS`, where the replay of the committed runs looks for those wheels ([Replaying a run checked with a local wheel](../benchmarks/authoring/README.md#replaying-a-run-checked-with-a-local-wheel)). The CI workflow runs it before the check `benchmarks`.

## `forbidden-terms.sh`

```sh
FORBIDDEN_TERMS=$'first term\nsecond term' scripts/forbidden-terms.sh [revision-range ...]
```

The terms are supplied in the environment variable `FORBIDDEN_TERMS`, one to a line, and are matched as fixed strings without regard to case in the content and the names of the tracked files and in the messages of the commits of the given revision range, by default every commit reachable from `HEAD`. Neither the script nor any other file of the repository names a term. In CI the list comes from a repository secret, and the check is skipped where the secret is not available.

A match is reported as `path:line`, as a path or as a commit hash. The script never prints a term, in any capitalisation, on either stream: an occurrence of a term in a path is replaced with a marker such as `[redacted]`, and a line in which a term would still appear is withheld. The exit status is `0` when nothing was found or no terms were supplied, `1` when a term was found, and `2` when the script was not run in a repository or the repository could not be searched.

This check is separate from `verify.sh`, because it depends on a list that is not in the repository.

## `build-release.sh`

```sh
scripts/build-release.sh [--out DIRECTORY] [REVISION]    # default: dist/ and HEAD
```

Builds `processgrid-spec-<version>.tar.gz` from the commit `REVISION`: one top-level directory `processgrid-spec-<version>/` with every file git tracks at the commit under the paths of [`release-contents.txt`](release-contents.txt), and the manifest `SHA256SUMS` of those files. The version is the first heading `## [X.Y.Z]` of `CHANGELOG.md` at the commit. It writes the archive and `<archive>.sha256` into `DIRECTORY` and prints the line of the `.sha256` file. The archive depends on the commit alone, not on the umask, the time zone, the user, the configuration of git, modification times or the order of the file system; it fails when the archive would hold anything but the listed files and the manifest. The exit status is `0` when the archive was built, `1` when it could not be and `2` for a usage error. What the artefact holds and why, and how a release records its digest, are in [Consuming the specification](../docs/consuming-the-spec.md).

The script is not part of `verify.sh`: it builds a release and checks nothing about the repository. Its tests, in the `tests` check, build the artefact twice from separate clones under different settings and compare the bytes, and compare its contents with the list.

## What belongs here

- Entry points that a contributor, a maintainer, a git hook or the CI workflow calls, written as shell scripts that pass `shellcheck`.
- The list of the contents of the release artefact, [`release-contents.txt`](release-contents.txt), which `build-release.sh` reads.
- A test for the behaviour of every script, in [`tools/tests/test_scripts.py`](../tools/tests/test_scripts.py).

## What does not belong here

- The logic of a check. It belongs in the checker, in [`tools/`](../tools/README.md), where it is typed and tested.
- Steps written into the CI workflow instead of a script. Every `run:` of the workflow calls one script of this directory, so that CI and a local run cannot differ.
- Anything an engine or a runner of the conformance suite needs. The specification requires no code from this repository to be executed.
- A list of forbidden terms, or anything that hints at one.
