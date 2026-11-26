# Governance

This document describes how decisions are made in the ProcessGrid specification project. The project is young and its governance is deliberately simple.

## The maintainer

The project has one maintainer, who has the final say on every decision: what is merged, which RFCs are accepted, when a version is released and how this document changes.

The maintainer is: [TODO(maintainer): maintainer-identity — name and public contact of the maintainer]

The maintainer is expected to decide in the open, to give reasons for a decision, and to apply the same rules to their own changes as to anyone else's — including the RFC process.

The maintainer may appoint further maintainers and may delegate the review of a part of the repository. Appointments are recorded in this document. While there is more than one maintainer, they decide by agreement, and the maintainer named above decides where they do not agree.

## How the specification changes

- A change to the specification goes through an RFC. The lifecycle of an RFC, who moves it from one state to the next, and which changes need one are defined in [rfcs/README.md](rfcs/README.md).
- A change that does not need an RFC is made by pull request, reviewed and merged by the maintainer.
- Behaviour is defined by the specification and the conformance suite, never by what an engine does. No engine has a privileged position: where an engine and the specification disagree, either the engine is wrong or the specification is changed through this process.
- A change to this document is made by pull request and decided by the maintainer.

How to prepare a contribution is described in [CONTRIBUTING.md](CONTRIBUTING.md).

## Licensing of contributions

- The project is licensed under the Apache License 2.0. Contributions are accepted under the same licence.
- There is no contributor licence agreement (CLA) and contributors keep the copyright in their contributions.
- Every commit must carry a Developer Certificate of Origin sign-off, as described in [CONTRIBUTING.md](CONTRIBUTING.md). The sign-off is the only thing the project asks of a contributor beyond the contribution itself.

## Conduct and security

Everyone who takes part follows the [Code of Conduct](CODE_OF_CONDUCT.md); the maintainer enforces it. Security problems are reported as described in [SECURITY.md](SECURITY.md).

## Before publication

The following placeholders must be filled by the maintainer before this repository is published. Each is marked in its file with the text `TODO(maintainer)` followed by the identifier given here, so that a search for `TODO(maintainer)` across the repository finds exactly these places and this list.

| Identifier | File | Line | What to fill in |
| --- | --- | --- | --- |
| `maintainer-identity` | `GOVERNANCE.md` | 9 | The name and a public contact of the maintainer. |
| `conduct-contact` | `CODE_OF_CONDUCT.md` | 39 | The contact method for reporting a breach of the Code of Conduct. It replaces the bracketed placeholder in the "Enforcement" section; nothing else in that file changes. |
| `security-contact` | `SECURITY.md` | 18 | The private channel for reporting a security problem. |

Line numbers are those at the time of writing; the identifier is authoritative. When all three are filled, remove this section.
