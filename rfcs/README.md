# RFCs

An RFC ("request for comments") is a written proposal for a change to the specification. It states the problem, the proposed change and its consequences, so that the change can be discussed and decided before anyone edits a schema.

An RFC is not normative. Once an RFC is accepted, the specification is changed accordingly, and from then on the specification — the schemas, profiles, semantics and conformance suite — is the only authority. An RFC records why; the specification says what.

## What belongs here

- RFCs, one file each, named `NNNN-short-title.md`.
- The template, [0000-template.md](0000-template.md).

## Index

| RFC | Title | Status |
| --- | --- | --- |
| [0001](0001-types-keep-declared-bounds.md) | Static types keep their declared bounds | accepted |
| [0002](0002-quote-expressions.md) | Quote expressions that contain a colon and a space | accepted |
| [0003](0003-discriminator-diagnostic.md) | The diagnostic of an unmatched discriminated union | accepted |
| [0004](0004-webhook-filter.md) | `filter` on webhook triggers | accepted |
| [0005](0005-case-format-gaps.md) | Absent values and the type of an empty list in expression cases | accepted |
| [0006](0006-normalisation-catalogue.md) | An exhaustive catalogue of normalisation rewrites | accepted |
| [0007](0007-scope-ends-empty-maps-and-texts.md) | The end of a branch or an item, the empty map and the type of a text | accepted |
| [0008](0008-metric-input-and-mapped-lists.md) | The input of a metric and the length of a mapped list | accepted |
| [0009](0009-control-api.md) | The control API | accepted |
| [0010](0010-host-rules.md) | The run-time rules of a host | accepted |
| [0011](0011-evaluation.md) | Evaluation rules and the eval case type | accepted |
| [0012](0012-canary-and-shadow.md) | Percentage canaries and shadow runs | accepted |
| [0013](0013-drift-breach.md) | The drift-breach event | accepted |

The `Status` line of each RFC is authoritative; this index follows it.

## What does not belong here

- The specification itself. An accepted RFC is carried out by changes to the other directories.
- Bug reports, questions and ideas that are not yet a proposal. Use the issue tracker.
- Explanatory documentation. It belongs in [`docs/`](../docs/README.md).

## When an RFC is required

An RFC is required for a change that alters what a manifest means or what an engine must do:

- adding, removing or renaming a manifest kind, or a property of one;
- changing which manifests a schema accepts, other than correcting a defect;
- changing the type profile or the expression-language profile;
- changing the execution semantics: events, commands or the interpreter's contract;
- changing the format of conformance cases, or changing the expected result of an existing case;
- introducing a new API version of the manifests, or removing one;
- changing this process or the [governance](../GOVERNANCE.md) of the project.

An RFC is not required for:

- correcting spelling, grammar, formatting or broken links;
- clarifying text without changing what it requires;
- correcting a defect where a schema, a case or an example plainly contradicts the stated requirement;
- adding examples, or adding conformance cases for behaviour that is already specified;
- changes to documentation, the checking tools or the repository's automation.

When it is unclear whether a change needs an RFC, the maintainer decides. A pull request that turns out to need one is not rejected for that reason: it waits until the RFC is decided.

## States

Every RFC records its state in the `Status` line at its top. An RFC is in exactly one state.

| State | Meaning |
| --- | --- |
| `draft` | The author is still writing. Comments are welcome, but no decision is asked for. |
| `proposed` | The author considers the RFC complete and asks for a decision. |
| `accepted` | The maintainer has approved the change. The specification may now be changed as the RFC describes. |
| `rejected` | The maintainer has decided against the change. The RFC is kept as a record, with the reasons. |
| `withdrawn` | The proposal was given up before a decision was made. |
| `superseded` | The RFC was accepted earlier and a later accepted RFC has replaced it. |

`accepted` does not mean that the change is already part of the specification; it means that it may be made. `rejected`, `withdrawn` and `superseded` are final.

## Who moves an RFC between states

| From | To | Who | How |
| --- | --- | --- | --- |
| — | `draft` | The author | Opens a pull request that adds the RFC file. |
| `draft` | `proposed` | The author | Sets the status to `proposed` in the pull request and asks for a decision. |
| `proposed` | `draft` | The author, or the maintainer | The author returns to writing, or the maintainer sends the RFC back because it is not yet ready to be decided, saying what is missing. |
| `proposed` | `accepted` | The maintainer | Sets the status, records the decision and merges the pull request. |
| `proposed` | `rejected` | The maintainer | Sets the status, records the reasons in the RFC and merges the pull request, so that the proposal and the reasons are kept. |
| `draft` or `proposed` | `withdrawn` | The author; the maintainer if the author no longer responds | The author closes the pull request. The maintainer may instead merge the RFC with the status `withdrawn` when the discussion is worth keeping. |
| `accepted` | `superseded` | The maintainer | In the same pull request that accepts the replacing RFC, sets the status of the earlier one and fills in its `Superseded by` line. |

Only the maintainer moves an RFC to `accepted`, `rejected` or `superseded`. Anyone may comment on an RFC in any state. The maintainer's own RFCs go through the same states; the maintainer leaves a proposed RFC of their own open for comment before deciding it.

## After acceptance

- An accepted RFC is carried out by ordinary pull requests that change the schemas, profiles, semantics, conformance cases and examples together. Each of them names the RFC.
- An accepted RFC is not edited afterwards, except to change its status and its `Superseded by` line and to correct errors that do not change its meaning. To change what was decided, write a new RFC that supersedes it.
- If carrying out an RFC shows that it cannot work as written, the specification is not made to differ from it quietly: a new RFC corrects it.

## Numbering

- An RFC has a four-digit number, and its file is named `NNNN-short-title.md`, with the title in lower case and words separated by hyphens.
- `0000` is reserved for the template.
- The author takes the next number that is free, counting both the RFCs already in this directory and those in open pull requests, when opening the pull request.
- If two open pull requests have taken the same number, the one opened later is renumbered.
- A number is never reused, including the numbers of rejected, withdrawn and superseded RFCs.
