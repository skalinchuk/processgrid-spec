# Spikes

Experiments that answer a design question before the specification commits to an answer. A spike holds prototype code, corpora and measurements, and a report of what was learnt.

**Nothing here is normative.** Engines MUST NOT depend on code or data in this directory, and the specification never refers to it as a rule. When a spike settles a question, the outcome is written into the normative parts of the repository (`profiles/`, `schemas/`, `semantics/`, `conformance/`) through the usual process, and the spike stays here as the evidence.

## What belongs here

- One directory per question, named after it (for example `schema-profile/`, `expressions/`), with a `README.md` that states the question, how to run the spike, and its results.
- Prototype code, held to the same quality bar as the rest of the repository: typed, linted, tested. Each spike has its own project files and a `verify.sh` that runs its checks; `scripts/verify.sh` runs every spike's `verify.sh`, and fails when a spike listed in [`required.txt`](required.txt) is missing.
- Corpora and fixtures the spike measures, with the exact versions of the libraries that produced them.
- Reports with the numbers, the method and what remains unknown.

## What does not belong here

- Anything an engine or a conformance case needs. That goes into the normative directories.
- Benchmarks of AI authoring. They belong in [`benchmarks/`](../benchmarks/README.md).
- Data or text taken from any other project.
