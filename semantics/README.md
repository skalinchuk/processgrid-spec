# Semantics

The execution semantics: what it means to run a process. A schema says which manifests are well-formed; the semantics say what an engine MUST do with them. This directory is normative and uses the BCP 14 key words.

There is no semantics text yet.

## What belongs here

- **Events** — the facts that an engine records about a run. A run is event-sourced: its state is derived from its events and from nothing else.
- **Commands** — the requests that can change a run, and the events that each command may produce.
- **The interpreter's contract** — how an engine turns a manifest and the events so far into the next commands and events, including ordering, determinism, failure, retry and recovery.
- Rules for verifying manifests that a schema alone cannot express, such as references between manifests.

## What does not belong here

- The shape of manifests. That belongs in [`schemas/`](../schemas/README.md).
- Test cases. Every rule here is exercised by cases in [`conformance/`](../conformance/README.md), but the cases live there.
- How a particular engine stores events, schedules work or exposes an API. The semantics describe behaviour that can be observed, not how an engine is built.
- Explanations, tutorials and rationale. They belong in [`docs/`](../docs/README.md).
