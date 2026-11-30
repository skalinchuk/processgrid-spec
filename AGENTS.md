# Rules for AI coding agents

These rules apply to any AI coding agent that works in this repository. They apply to human contributors too; they are written down here because an agent will not infer them. Read [README.md](README.md) first for what the repository is.

## Specification before code

This repository is the specification; engines implement it elsewhere. A change in behaviour starts here, as a change to a schema, to the semantics or to the conformance suite. Never describe behaviour by pointing at what an engine happens to do. If something is not written in the specification and exercised by the conformance suite, it is not portable and an engine cannot be required to do it.

A change in behaviour is complete only when the schema or semantics text, the conformance cases and the examples agree with each other in the same change.

## Normative language

Normative text uses the BCP 14 key words (MUST, MUST NOT, SHOULD, SHOULD NOT, MAY and the others defined in RFC 2119 and RFC 8174) in all capitals, and only where a requirement is meant. Do not use them in capitals for emphasis, and do not write a requirement in lower-case prose. State each requirement once, in one place, and link to it from elsewhere.

Prose is written in British spelling. Markdown paragraphs are not hard-wrapped. Relative links must resolve.

## Conformance cases are data only

A conformance case is data: inputs, and the outputs or diagnostics that are expected. It contains no executable code, no scripts and nothing specific to one programming language or one engine. If a behaviour cannot be expressed in the case format, propose an extension of the format; do not work around it with code.

## Schemas

The binding rules for writing schemas, naming, diagnostics and versioning are in [`docs/conventions.md`](docs/conventions.md). Read it before changing anything under `schemas/`, `conformance/` or `examples/`.

- Schemas are written in JSON Schema 2020-12 and stay within the type profile in [`profiles/`](profiles/README.md).
- Schemas are closed by default: every object schema rejects properties it does not declare. An open object is an explicit, justified exception.
- Every schema and every property has a `description`. A description says what the value means, not what its type is.
- Every schema has valid and invalid examples in [`examples/`](examples/README.md). Every invalid example has a sidecar that records the expected diagnostic code and JSON pointer.

## Running the checks

Run all checks from the repository root before you commit:

```sh
make verify
```

`scripts/verify.sh` does the same without `make`. Do not report work as finished while this command fails.

The commands that write files, each run from the repository root:

- `uv run --project tools pgspec fmt` rewrites JSON and YAML files into canonical form.
- `uv run --project tools pgspec pins` sets the pins of every decide case to what its manifests give: the digests, the package of each pin and the resolutions of `run.started`. Run it after adding a decide case or changing a manifest or a file of one; `make verify` fails while a pin does not match.
- `uv run --project tools pgspec generate` writes the generated cases, the result file and the coverage report. Run it last, after the others.

To validate a manifest or another document against the schemas, run `uv run --project tools pgspec validate FILE...` ([Validating documents](tools/README.md#validating-documents)): it prints a JSON report of the diagnostics and exits non-zero when any file has one. Do not import the modules of the tool for this; the command is the interface.

## Never weaken a check to pass

When a check fails, fix the content. Do not delete or loosen a check, a conformance case, an invalid example or an expected diagnostic to make a failure disappear, do not mark anything as skipped, and do not bypass commit hooks. If you believe a check is wrong, say so and propose the change to the check as a separate change with its own justification.

## Commits

- Use Conventional Commits: `type(scope): subject`. The scope is optional.
- Write the subject in the imperative mood, in 72 characters or fewer.
- Keep one logical change per commit.
- Do not add AI attribution or co-author trailers.
- The project requires a Developer Certificate of Origin sign-off on every commit. The sign-off is a statement made by a person; an agent does not add it on its own initiative.
