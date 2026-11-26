# Conformance

The conformance suite: the test cases that every engine must pass, and the definition of the format they are written in. An engine conforms to a version of the specification when it passes every case of that version. This directory is normative.

There are no conformance cases yet.

## What belongs here

- The definition of the case format.
- The cases. A case is data only: the manifests and inputs it starts from, and the result that is expected — a verification diagnostic, a sequence of events or an outcome.

## What does not belong here

- Executable code of any kind: no scripts, no test harness, no fixtures written in a programming language. Each engine provides its own runner that reads the cases.
- Anything specific to one engine or one programming language.
- Cases for behaviour that the specification does not define. If a case needs a rule that is not written in [`schemas/`](../schemas/README.md), [`profiles/`](../profiles/README.md) or [`semantics/`](../semantics/README.md), the rule is added there first.
- Measurements of quality or speed. Benchmarks belong in [`benchmarks/`](../benchmarks/README.md).

## Rules for cases

- A case tests one behaviour and says which requirement it exercises.
- A case is deterministic: the same case gives the same result on every conforming engine.
- A case is never weakened or removed to make an engine pass. A case that is wrong is corrected through a change to the specification.
