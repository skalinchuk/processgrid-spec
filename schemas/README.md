# Schemas

The manifest schemas: one schema for each manifest kind, written in JSON Schema 2020-12. A schema defines which documents are well-formed manifests of that kind. This directory is normative.

Each of the nine manifest kinds has its schema here, with the step kinds of a process in [`steps/`](steps/), the built-in trigger types in [`triggers/`](triggers/), the history of a run in [`semantics/`](semantics/) and the dataset record of an evaluation, with the observation of a case, the input of a metric and the score record of a run, in [`evals/`](evals/). The definitions they share — the envelope and metadata, names, versions, references, types, expressions, effects, durations, secret and file references — and the diagnostic format are in [`common/`](common/README.md), explained in [the chapter on shared definitions](../docs/manifests/common.md). Every schema is registered in `index.json`, which maps a schema name to its file.

## What belongs here

- One schema per manifest kind: `Skill`, `Agent`, `Process`, `Trigger`, `Connection`, `Environment`, `Package`, `EvalSuite` and `Policy`.
- Definitions shared by more than one kind, in [`common/`](common/README.md).

## What does not belong here

- Rules that a schema cannot express, such as references between manifests or what happens at run time. They belong in [`semantics/`](../semantics/README.md).
- The definition of which JSON Schema features may be used. It belongs in [`profiles/`](../profiles/README.md).
- Example manifests. They belong in [`examples/`](../examples/README.md).
- Schemas generated for one programming language, or code of any kind.

## Rules for schemas

- Every schema declares `$schema` as `https://json-schema.org/draft/2020-12/schema` and is a schema of the type profile; the checker proves it (`PGM008`).
- Schemas are closed by default: an object schema MUST reject properties that it does not declare, unless the schema states and justifies an exception.
- Every schema and every property MUST have a `description` that says what the value means.
- Every schema has at least one valid and one invalid example in `examples/`.
