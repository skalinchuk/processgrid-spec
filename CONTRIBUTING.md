# Contributing

Thank you for considering a contribution to the ProcessGrid specification. This document explains how to propose a change, what every commit must carry, and how to check your work before review.

By taking part you agree to follow the [Code of Conduct](CODE_OF_CONDUCT.md). How decisions are made is described in [GOVERNANCE.md](GOVERNANCE.md). Report security problems as described in [SECURITY.md](SECURITY.md), not in a public issue.

## How to propose a change

1. **Decide whether the change needs an RFC.** A change to what a manifest means or to what an engine must do needs one; a correction or a clarification does not. The exact rule is in [rfcs/README.md](rfcs/README.md). If you are unsure, open an issue and ask.
2. **For a small change, open a pull request.** Describe what changes and why. If it fixes an issue, link the issue.
3. **For a change that needs an RFC, write the RFC first.** Copy [rfcs/0000-template.md](rfcs/0000-template.md), fill it in and open a pull request that contains only the RFC. The changes to the specification follow in separate pull requests once the RFC is accepted.
4. **Keep the parts of the specification in agreement.** A change in behaviour starts in the specification: the schema or the semantics text, the conformance cases and the examples change together, in the same pull request. A new schema or property comes with a description, with valid and invalid examples, and with a sidecar for each invalid example.
5. **Run the checks** and make sure they pass before you ask for review.

The maintainer reviews pull requests and decides whether they are merged. Expect questions and requests for changes; that is the normal course of a review, not a rejection.

## When an engine fails a conformance case

An engine that fails a case of the suite may have found a defect in the engine, in the case or in the requirement the case exercises. The procedure is in [Defects found by an engine](docs/conventions.md#defects-found-by-an-engine). In short:

1. **Report it in an issue**, with the `id` of the case, the output the engine produced (the diagnostics, the value or the commands, in the form the result format gives them), and the requirement the engine reads, by its identifier or the link to its anchor, with the reason it reads it that way.
2. **The maintainer decides**, as [GOVERNANCE.md](GOVERNANCE.md) says, whether the case or the engine is wrong. A case that plainly contradicts the requirement it states is corrected by pull request, without an RFC. Any other change of an expected result needs an [RFC](rfcs/README.md).
3. **The correction is released** with the digest of its artefact, in a patch release, or in a minor release when it is breaking.
4. **Meanwhile the engine pins the release it passes**, and moves to the corrected release once it is published. An engine does not change, skip or replace a case of the release it pins.

A case is never weakened or deleted to settle such a report: it is corrected so that it asks what the requirement says, and a requirement that changes gets cases of its own.

## Writing

The conventions for schemas, naming, diagnostics and versioning are in [`docs/conventions.md`](docs/conventions.md).

- Normative text uses the BCP 14 key words (MUST, MUST NOT, SHOULD, SHOULD NOT, MAY and the others defined in [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119) and [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) in all capitals, and only where a requirement is meant.
- Prose uses British spelling.
- Markdown paragraphs are written on one line each, without hard wrapping.
- Relative links must resolve.
- Schemas are closed by default and every schema and property has a description. See [schemas/README.md](schemas/README.md).
- Conformance cases are data only. See [conformance/README.md](conformance/README.md).

## Running the checks

Run all checks from the repository root:

```sh
make verify
```

`scripts/verify.sh` does the same without `make`. The same checks run on every pull request, and a pull request is not merged while they fail.

If a check fails, fix the content. Do not weaken or remove a check, a conformance case or an expected diagnostic to make the failure go away. If you think a check is wrong, propose the change to the check separately and explain why.

## Commit style

Commits follow [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/):

```text
type(scope): subject
```

- `type` is one of `feat`, `fix`, `docs`, `test`, `refactor`, `build`, `ci` or `chore`.
- `scope` is optional and names the part of the repository that changes, for example `schemas`, `semantics`, `conformance` or `rfcs`.
- `subject` is in the imperative mood ("add", not "added" or "adds"), is not capitalised, has no full stop at the end, and the whole first line is 72 characters or fewer.
- A body is optional. Use it to explain why, not what.
- One logical change per commit.

```text
feat(schemas): add the retry policy to process steps
```

## Sign-off: the Developer Certificate of Origin

This project does not ask you to sign a contributor licence agreement. Instead, every commit must be signed off under the Developer Certificate of Origin (DCO), version 1.1. By signing off you certify that you have the right to submit the contribution under the project's licence, the Apache License 2.0.

Sign off by adding the `-s` flag when you commit:

```sh
git commit -s -m "docs: correct the description of the envelope"
```

Git then adds a line to the commit message, built from your `user.name` and `user.email`:

```text
Signed-off-by: Ada Example <ada@example.org>
```

Use a name and an email address by which you can be identified and reached. A pull request in which any commit lacks a sign-off is not merged. To add a missing sign-off to your last commit, run `git commit --amend -s --no-edit`; for several commits, run `git rebase --signoff <base>`.

The sign-off is a statement made by a person. If you use an AI coding agent, the sign-off is still yours: you certify the contribution, including the parts the agent wrote.

The full text of the certificate, as published at <https://developercertificate.org/>, is:

```text
Developer Certificate of Origin
Version 1.1

Copyright (C) 2004, 2006 The Linux Foundation and its contributors.

Everyone is permitted to copy and distribute verbatim copies of this
license document, but changing it is not allowed.


Developer's Certificate of Origin 1.1

By making a contribution to this project, I certify that:

(a) The contribution was created in whole or in part by me and I
    have the right to submit it under the open source license
    indicated in the file; or

(b) The contribution is based upon previous work that, to the best
    of my knowledge, is covered under an appropriate open source
    license and I have the right under that license to submit that
    work with modifications, whether created in whole or in part
    by me, under the same open source license (unless I am
    permitted to submit under a different license), as indicated
    in the file; or

(c) The contribution was provided directly to me by some other
    person who certified (a), (b) or (c) and I have not modified
    it.

(d) I understand and agree that this project and the contribution
    are public and that a record of the contribution (including all
    personal information I submit with it, including my sign-off) is
    maintained indefinitely and may be redistributed consistent with
    this project or the open source license(s) involved.
```
