# Documentation

Conventions and explanatory chapters. The explanatory chapters are informative: they explain the specification and how to work on it, and they never add a requirement. Where a chapter and a normative part of the repository disagree, the normative part is right and the disagreement is a defect in the documentation.

The conventions are the exception. They are rules for how the repository is written and changed, they use the BCP 14 key words, and they bind every contribution.

## Contents

- [Conventions](conventions.md) — normative language, versioning and breaking changes, the rules for writing schemas, naming in manifests, the diagnostic format and its codes, and how a change travels through the repository.

There are no explanatory chapters yet.

## What belongs here

- **Conventions** — how the repository is written: naming, the style of schemas and descriptions, diagnostic codes, versioning, the use of the BCP 14 key words.
- **Explanatory chapters** — the concepts behind the specification, the reasons for its design, and guided walks through its parts.
- A glossary.

## What does not belong here

- Requirements on manifests or engines, other than the diagnostic format that the conventions define. They belong in [`schemas/`](../schemas/README.md), [`profiles/`](../profiles/README.md) and [`semantics/`](../semantics/README.md).
- Proposals for change. They belong in [`rfcs/`](../rfcs/README.md).
- Documentation of a particular engine. Each engine documents itself.
