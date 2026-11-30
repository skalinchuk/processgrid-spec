# Benchmarks

Authoring benchmarks: tasks that measure how reliably an AI model can write correct ProcessGrid manifests. Manifests are designed to be written by models as well as by people, and the benchmarks keep that property measurable as the specification changes.

## Benchmarks

- [Authoring benchmark](authoring/README.md) — how reliably a model writes valid manifests that do what was asked, measured for each candidate language of the expressions inside `${ … }`: the restricted CEL of the expression profile, JSONata and JMESPath. It holds the task set, with the format of a task and of its checks, the common preamble and one guide per language.

## What belongs here

- Benchmark tasks: a description of what is to be automated, and the criteria that decide whether the manifests a model produced are correct.
- The definition of the task format and of how a result is scored.
- Published results, with the model, the date and the version of the specification they were measured against.

## What does not belong here

- Conformance cases. A benchmark measures a model that writes manifests; a conformance case tests an engine that runs them. Conformance cases belong in [`conformance/`](../conformance/README.md).
- Performance benchmarks of engines.
- Credentials, API keys or anything specific to one model provider's account.

Benchmarks are informative. A benchmark result never defines or changes what a manifest means.
