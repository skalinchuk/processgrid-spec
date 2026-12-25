# ProcessGrid Specification

ProcessGrid is a framework for AI-powered business process automation. A process is described as typed, versioned, text-based manifests; it is verified before it is deployed, executed durably as an event-sourced run, and observable while it runs.

This repository is the language-neutral specification of ProcessGrid. It defines what a manifest is, what executing one means, and how an implementation proves that it behaves correctly. It contains no engine code.

## What the specification is

The specification has four parts:

- **Manifest schemas** — the shape of every manifest kind, written in JSON Schema 2020-12.
- **Execution semantics** — the events, the commands and the contract of the interpreter that turns a manifest into a durable run.
- **A conformance suite** — data-only test cases that every engine must pass.
- **Authoring benchmarks** — measurements of how reliably AI models can write correct manifests.

Normative text in this repository uses the key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals.

## What an engine is

An engine is an implementation of this specification: a library that loads manifests, verifies them and executes them. Engines are written natively in several languages from this one specification — Python first, then TypeScript, with .NET and Java to follow.

An engine conforms when it passes the conformance suite. Anything that is not in the specification and the conformance suite is not portable: a manifest that relies on such behaviour may work on one engine and fail on another.

## Manifests

A manifest is a YAML document with a Kubernetes-style envelope:

```yaml
apiVersion: processgrid/v1alpha1
kind: Process
metadata:
  name: sample-intake
  version: 1.0.0
spec: {}
```

The example shows the envelope only. The content of `spec` is defined by the schema of each kind; a complete process is in [`examples/valid/process/`](examples/valid/process/).

| Kind | What it describes |
| --- | --- |
| `Skill` | A reusable, typed unit of work with declared inputs and outputs. |
| `Agent` | An AI model configured with instructions and the skills it may use. |
| `Process` | A business process: its steps, the data that flows between them and its outcomes. |
| `Trigger` | What starts a run of a process, such as a schedule or an incoming event. |
| `Connection` | A typed reference to an external system that a process talks to. |
| `Environment` | The configuration of a place where processes are deployed and run. |
| `Package` | A versioned bundle of manifests that is distributed as one unit. |
| `EvalSuite` | Evaluation cases that measure the quality of a skill, an agent or a process. |
| `Policy` | Rules that constrain what may be deployed or done at run time. |

These one-line descriptions are informative. The schema and the semantics of each kind are the normative definition once they are published.

## Layout

| Path | Contents |
| --- | --- |
| [`schemas/`](schemas/README.md) | Manifest schemas in JSON Schema 2020-12; shared definitions in [`schemas/common/`](schemas/common/README.md). |
| [`profiles/`](profiles/README.md) | The type profile and the expression-language profile. |
| [`semantics/`](semantics/README.md) | Execution semantics: events, commands and the interpreter's contract. |
| [`conformance/`](conformance/README.md) | Data-only conformance cases and the format they are written in. |
| [`api/`](api/README.md) | The control API: the HTTP contract a host of an engine exposes, as an OpenAPI 3.1.1 document. |
| [`benchmarks/`](benchmarks/README.md) | Authoring benchmarks for AI models. |
| [`examples/`](examples/README.md) | Valid and invalid example manifests for each schema, and a complete worked package in [`examples/packages/`](examples/packages/sample-reception/README.md). |
| [`library/`](library/README.md) | The standard library of metrics and judges for evaluation suites, a package with its own version. Informative. |
| [`rfcs/`](rfcs/README.md) | Proposals for changes to the specification. |
| [`docs/`](docs/README.md) | Conventions and explanatory chapters. |
| [`tools/`](tools/README.md), [`scripts/`](scripts/README.md) | The checking tool (`pgspec`) and the scripts that run it. |

## Reading order

[`docs/README.md`](docs/README.md) is the index of the specification: it links every chapter and every schema, and gives a reading order for an author of manifests and one for an implementer of an engine. A first reader can start with the [worked example](examples/packages/sample-reception/README.md), a complete package that uses every manifest kind, and then read the [shared definitions of manifests](docs/manifests/common.md) and the chapter of each kind the example uses.

## Validating

All checks run with one command from the repository root:

```sh
make verify
```

`scripts/verify.sh` does the same without `make`. The checks cover the schemas, the examples — every valid example must pass its schema and every invalid example must fail with the diagnostic it records — and formatting. A change is ready for review when this command passes.

## Using a release

Each release of the specification is published as one archive, `processgrid-spec-<version>.tar.gz`, with its SHA-256 beside it. [Consuming the specification](docs/consuming-the-spec.md) describes what it holds, how an engine pins, verifies and unpacks it, where the conformance suite is in it, and how the maintainer builds it.

## Status

Early draft. The specification is at version 0.x: nothing is stable yet, any part may change without notice between versions. The nine manifest kinds have schemas and chapters ([docs/README.md](docs/README.md)), and the execution semantics are written as numbered rules ([semantics/](semantics/README.md)); the static rules beyond schema validity are catalogued with their diagnostic codes ([docs/validation.md](docs/validation.md)); and the conformance suite has its first cases ([conformance/](conformance/README.md)). The manifest API version is `processgrid/v1alpha1`.

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) before you open a pull request; it explains how to propose a change, how to sign off your commits and how to run the checks. Changes to the specification itself go through the [RFC process](rfcs/README.md). The project is run as described in [GOVERNANCE.md](GOVERNANCE.md), everyone who takes part follows the [Code of Conduct](CODE_OF_CONDUCT.md), and security problems are reported as described in [SECURITY.md](SECURITY.md). AI coding agents working in this repository follow [AGENTS.md](AGENTS.md).

## Licence

Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
