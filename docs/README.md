# Documentation

Conventions, the chapters on manifests, and explanatory chapters. The explanatory chapters are informative: they explain the specification and how to work on it, and they never add a requirement. Where a chapter and a normative part of the repository disagree, the normative part is right and the disagreement is a defect in the documentation.

Two parts are normative. The conventions are rules for how the repository is written and changed, they use the BCP 14 key words, and they bind every contribution. The chapters under [`manifests/`](manifests/) define manifests: each states the rules of the schemas it explains, including the static rules that a schema cannot express, and binds manifests and engines. The chapter [Versions of manifests](versioning.md), on the identity, digests, lifecycle and channels of versions, is normative in the same way.

## Contents

- [Conventions](conventions.md) — normative language, versioning and breaking changes, the rules for writing schemas, naming in manifests, the diagnostic format and its codes, and how a change travels through the repository.

- [Shared definitions of manifests](manifests/common.md) — how a manifest is read; the envelope and metadata; names, versions, version ranges and references to manifests; types; expressions, templates and plain paths; effects; durations; amounts of money; secret references and file references.

- [Skill](manifests/skill.md) — the `Skill` kind: input and output types, effects, connections, the four implementations `code`, `composite`, `prompt` and `remote`, the form in which a model is named, and its static rules.

- [Agent](manifests/agent.md) — the `Agent` kind: model and instructions, input and output types, the allowlist of skills, and the policy of turns, budget, approvals by effect and guardrails, with its static rules.

- [Connection](manifests/connection.md) — the `Connection` kind: a connection type, a configuration and secrets given only by reference; how a package declares a connection type; the built-in type `model-provider`; and its static rules.

- [Process](manifests/process.md) — the `Process` kind: input, output and state types, typed failures, the graph of steps, the scopes of expressions, the step policy (`retry`, `timeout`, `onError`), the ten step kinds and the static rules of a process.

- [Trigger](manifests/trigger.md) — the `Trigger` kind: the target process and channel, the input computed over the scope `trigger`, the eight built-in types `api`, `webhook`, `schedule`, `event`, `condition`, `state`, `channel` and `manual`, how a package declares a trigger type, and the static rules of a trigger.

- [Environment](manifests/environment.md) — the `Environment` kind: connection bindings, the secret store, channel pointers, allowed and denied effects, payload capture, and the static rules of an environment.

- [Package](manifests/package.md) — the `Package` kind, the descriptor `processgrid.yaml`: the manifests of a package, dependencies and the selection of versions, exports and the resolution of references, extension points, the lockfile `processgrid.lock`, and the static rules of a package.

- [EvalSuite](manifests/eval-suite.md) — the `EvalSuite` kind: target, the dataset and its record format, deterministic and model-judged metrics and the metric contract, the judge connection, budgets of latency and cost, the baseline, the result of a suite, and its static rules.

- [Policy](manifests/policy.md) — the `Policy` kind: the seven gates and their thresholds, promotion into an environment, and the static rules of a policy.

- [Versions of manifests](versioning.md) — identity by version and digest, the digest rule with worked examples, immutability, compatibility, the lifecycle of a version and channels.

There are no explanatory chapters yet.

## What belongs here

- **Conventions** — how the repository is written: naming, the style of schemas and descriptions, diagnostic codes, versioning, the use of the BCP 14 key words.
- **Explanatory chapters** — the concepts behind the specification, the reasons for its design, and guided walks through its parts.
- A glossary.

## What does not belong here

- Requirements on manifests or engines outside the chapters on manifests and the diagnostic format that the conventions define. They belong in [`schemas/`](../schemas/README.md), [`profiles/`](../profiles/README.md) and [`semantics/`](../semantics/README.md).
- Proposals for change. They belong in [`rfcs/`](../rfcs/README.md).
- Documentation of a particular engine. Each engine documents itself.
