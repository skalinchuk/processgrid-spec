# Examples

Example documents for each schema: manifests, and documents of the other formats the specification defines. The examples show how the schemas are used and are checked against them: every valid example must pass its schema, and every invalid example must fail in exactly the way it records.

## Contents

| Name | Schema | Examples |
| --- | --- | --- |
| `diagnostic` | [`schemas/common/diagnostic.schema.json`](../schemas/common/diagnostic.schema.json) | [valid](valid/diagnostic), [invalid](invalid/diagnostic) |
| `envelope` | [`schemas/common/envelope.schema.json`](../schemas/common/envelope.schema.json) | [valid](valid/envelope), [invalid](invalid/envelope) |
| `metadata` | [`schemas/common/metadata.schema.json`](../schemas/common/metadata.schema.json) | [valid](valid/metadata), [invalid](invalid/metadata) |
| `versioned-metadata` | [`schemas/common/versioned-metadata.schema.json`](../schemas/common/versioned-metadata.schema.json) | [valid](valid/versioned-metadata), [invalid](invalid/versioned-metadata) |
| `name` | [`schemas/common/name.schema.json`](../schemas/common/name.schema.json) | [valid](valid/name), [invalid](invalid/name) |
| `version` | [`schemas/common/version.schema.json`](../schemas/common/version.schema.json) | [valid](valid/version), [invalid](invalid/version) |
| `version-range` | [`schemas/common/version-range.schema.json`](../schemas/common/version-range.schema.json) | [valid](valid/version-range), [invalid](invalid/version-range) |
| `manifest-reference` | [`schemas/common/manifest-reference.schema.json`](../schemas/common/manifest-reference.schema.json) | [valid](valid/manifest-reference), [invalid](invalid/manifest-reference) |
| `type-reference` | [`schemas/common/type-reference.schema.json`](../schemas/common/type-reference.schema.json) | [valid](valid/type-reference), [invalid](invalid/type-reference) |
| `expression` | [`schemas/common/expression.schema.json`](../schemas/common/expression.schema.json) | [valid](valid/expression), [invalid](invalid/expression) |
| `template` | [`schemas/common/template.schema.json`](../schemas/common/template.schema.json) | [valid](valid/template), [invalid](invalid/template) |
| `plain-path` | [`schemas/common/plain-path.schema.json`](../schemas/common/plain-path.schema.json) | [valid](valid/plain-path), [invalid](invalid/plain-path) |
| `effect` | [`schemas/common/effect.schema.json`](../schemas/common/effect.schema.json) | [valid](valid/effect), [invalid](invalid/effect) |
| `effect-declarations` | [`schemas/common/effect-declarations.schema.json`](../schemas/common/effect-declarations.schema.json) | [valid](valid/effect-declarations), [invalid](invalid/effect-declarations) |
| `duration` | [`schemas/common/duration.schema.json`](../schemas/common/duration.schema.json) | [valid](valid/duration), [invalid](invalid/duration) |
| `secret-reference` | [`schemas/common/secret-reference.schema.json`](../schemas/common/secret-reference.schema.json) | [valid](valid/secret-reference), [invalid](invalid/secret-reference) |
| `file-reference` | [`schemas/common/file-reference.schema.json`](../schemas/common/file-reference.schema.json) | [valid](valid/file-reference), [invalid](invalid/file-reference) |
| `json-schema-profile` | [`profiles/json-schema-profile.schema.json`](../profiles/json-schema-profile.schema.json) | [valid](valid/json-schema-profile), [invalid](invalid/json-schema-profile) |
| `process` | [`schemas/process.schema.json`](../schemas/process.schema.json) | [valid](valid/process), [invalid](invalid/process) |
| `step-skill` | [`schemas/steps/skill.schema.json`](../schemas/steps/skill.schema.json) | [valid](valid/step-skill), [invalid](invalid/step-skill) |
| `step-agent` | [`schemas/steps/agent.schema.json`](../schemas/steps/agent.schema.json) | [valid](valid/step-agent), [invalid](invalid/step-agent) |
| `step-branch` | [`schemas/steps/branch.schema.json`](../schemas/steps/branch.schema.json) | [valid](valid/step-branch), [invalid](invalid/step-branch) |
| `step-map` | [`schemas/steps/map.schema.json`](../schemas/steps/map.schema.json) | [valid](valid/step-map), [invalid](invalid/step-map) |
| `step-parallel` | [`schemas/steps/parallel.schema.json`](../schemas/steps/parallel.schema.json) | [valid](valid/step-parallel), [invalid](invalid/step-parallel) |
| `step-subprocess` | [`schemas/steps/subprocess.schema.json`](../schemas/steps/subprocess.schema.json) | [valid](valid/step-subprocess), [invalid](invalid/step-subprocess) |
| `step-wait` | [`schemas/steps/wait.schema.json`](../schemas/steps/wait.schema.json) | [valid](valid/step-wait), [invalid](invalid/step-wait) |
| `step-human` | [`schemas/steps/human.schema.json`](../schemas/steps/human.schema.json) | [valid](valid/step-human), [invalid](invalid/step-human) |
| `step-set` | [`schemas/steps/set.schema.json`](../schemas/steps/set.schema.json) | [valid](valid/step-set), [invalid](invalid/step-set) |
| `step-end` | [`schemas/steps/end.schema.json`](../schemas/steps/end.schema.json) | [valid](valid/step-end), [invalid](invalid/step-end) |
| `trigger` | [`schemas/trigger.schema.json`](../schemas/trigger.schema.json) | [valid](valid/trigger), [invalid](invalid/trigger) |
| `trigger-api` | [`schemas/triggers/api.schema.json`](../schemas/triggers/api.schema.json) | [valid](valid/trigger-api), [invalid](invalid/trigger-api) |
| `trigger-webhook` | [`schemas/triggers/webhook.schema.json`](../schemas/triggers/webhook.schema.json) | [valid](valid/trigger-webhook), [invalid](invalid/trigger-webhook) |
| `trigger-schedule` | [`schemas/triggers/schedule.schema.json`](../schemas/triggers/schedule.schema.json) | [valid](valid/trigger-schedule), [invalid](invalid/trigger-schedule) |
| `trigger-event` | [`schemas/triggers/event.schema.json`](../schemas/triggers/event.schema.json) | [valid](valid/trigger-event), [invalid](invalid/trigger-event) |
| `trigger-condition` | [`schemas/triggers/condition.schema.json`](../schemas/triggers/condition.schema.json) | [valid](valid/trigger-condition), [invalid](invalid/trigger-condition) |
| `trigger-state` | [`schemas/triggers/state.schema.json`](../schemas/triggers/state.schema.json) | [valid](valid/trigger-state), [invalid](invalid/trigger-state) |
| `trigger-channel` | [`schemas/triggers/channel.schema.json`](../schemas/triggers/channel.schema.json) | [valid](valid/trigger-channel), [invalid](invalid/trigger-channel) |
| `trigger-manual` | [`schemas/triggers/manual.schema.json`](../schemas/triggers/manual.schema.json) | [valid](valid/trigger-manual), [invalid](invalid/trigger-manual) |
| `trigger-type-declarations` | [`schemas/common/trigger-type-declarations.schema.json`](../schemas/common/trigger-type-declarations.schema.json) | [valid](valid/trigger-type-declarations), [invalid](invalid/trigger-type-declarations) |
| `skill` | [`schemas/skill.schema.json`](../schemas/skill.schema.json) | [valid](valid/skill), [invalid](invalid/skill) |
| `connection-type` | [`schemas/common/connection-type.schema.json`](../schemas/common/connection-type.schema.json) | [valid](valid/connection-type), [invalid](invalid/connection-type) |
| `model` | [`schemas/common/model.schema.json`](../schemas/common/model.schema.json) | [valid](valid/model), [invalid](invalid/model) |
| `agent` | [`schemas/agent.schema.json`](../schemas/agent.schema.json) | [valid](valid/agent), [invalid](invalid/agent) |
| `money` | [`schemas/common/money.schema.json`](../schemas/common/money.schema.json) | [valid](valid/money), [invalid](invalid/money) |
| `connection` | [`schemas/connection.schema.json`](../schemas/connection.schema.json) | [valid](valid/connection), [invalid](invalid/connection) |
| `connection-type-declarations` | [`schemas/common/connection-type-declarations.schema.json`](../schemas/common/connection-type-declarations.schema.json) | [valid](valid/connection-type-declarations), [invalid](invalid/connection-type-declarations) |
| `model-provider-configuration` | [`schemas/common/model-provider-configuration.schema.json`](../schemas/common/model-provider-configuration.schema.json) | [valid](valid/model-provider-configuration), [invalid](invalid/model-provider-configuration) |
| `event` | [`schemas/semantics/event.schema.json`](../schemas/semantics/event.schema.json) | [valid](valid/event), [invalid](invalid/event) |
| `command` | [`schemas/semantics/command.schema.json`](../schemas/semantics/command.schema.json) | [valid](valid/command), [invalid](invalid/command) |
| `host-event` | [`schemas/semantics/host-event.schema.json`](../schemas/semantics/host-event.schema.json) | [valid](valid/host-event), [invalid](invalid/host-event) |
| `run` | [`schemas/common/run.schema.json`](../schemas/common/run.schema.json) | [valid](valid/run), [invalid](invalid/run) |
| `environment` | [`schemas/environment.schema.json`](../schemas/environment.schema.json) | [valid](valid/environment), [invalid](invalid/environment) |
| `package` | [`schemas/package.schema.json`](../schemas/package.schema.json) | [valid](valid/package), [invalid](invalid/package) |
| `lockfile` | [`schemas/lockfile.schema.json`](../schemas/lockfile.schema.json) | [valid](valid/lockfile), [invalid](invalid/lockfile) |
| `eval-suite` | [`schemas/eval-suite.schema.json`](../schemas/eval-suite.schema.json) | [valid](valid/eval-suite), [invalid](invalid/eval-suite) |
| `eval-record` | [`schemas/evals/record.schema.json`](../schemas/evals/record.schema.json) | [valid](valid/eval-record), [invalid](invalid/eval-record) |
| `eval-observation` | [`schemas/evals/observation.schema.json`](../schemas/evals/observation.schema.json) | [valid](valid/eval-observation), [invalid](invalid/eval-observation) |
| `eval-metric-input` | [`schemas/evals/metric-input.schema.json`](../schemas/evals/metric-input.schema.json) | [valid](valid/eval-metric-input), [invalid](invalid/eval-metric-input) |
| `latency-budget` | [`schemas/common/latency-budget.schema.json`](../schemas/common/latency-budget.schema.json) | [valid](valid/latency-budget), [invalid](invalid/latency-budget) |
| `policy` | [`schemas/policy.schema.json`](../schemas/policy.schema.json) | [valid](valid/policy), [invalid](invalid/policy) |
| `conformance-case` | [`conformance/case.schema.json`](../conformance/case.schema.json) | [valid](valid/conformance-case), [invalid](invalid/conformance-case) |
| `conformance-result` | [`conformance/result.schema.json`](../conformance/result.schema.json) | [valid](valid/conformance-result), [invalid](invalid/conformance-result) |

The examples of conformance cases are examples of the case format, with synthetic content. They are not cases of the conformance suite, and no engine runs them.

The examples, of whole manifests and of their parts, and of events and commands, are taken from one laboratory that receives, weighs and analyses samples.

## Layout

```text
examples/
  valid/<schema-name>/      documents that the schema accepts
  invalid/<schema-name>/    documents that the schema rejects
  packages/<package>/       complete packages, each with its descriptor processgrid.yaml
```

`<schema-name>` is a name listed in `schemas/index.json`, by convention the schema file's name without `.schema.json`.

## What belongs here

- **Valid examples** in `valid/<schema-name>/`: complete documents that are accepted. They are small and each shows one feature or one typical use.
- **Invalid examples** in `invalid/<schema-name>/`: documents that are rejected, each wrong in exactly one way.
- **Packages** in `packages/<package>/`: complete packages, checked as a whole — every manifest against the schema of its kind, and every reference against the package ([the rules](../tools/README.md#packages)). [`sample-reception`](packages/sample-reception/README.md) is the worked example of the specification; [`lab-records`](packages/lab-records/README.md) is the package it depends on.
- **A sidecar for every invalid example.** The sidecar is a file next to the example, named after the example file with the suffix `.expected.json`. It lists every diagnostic the example must produce: the diagnostic `code` and the JSON `pointer` ([RFC 6901](https://www.rfc-editor.org/rfc/rfc6901)) to the place in the document where it is reported. The checker compares both, as a set: a missing or an extra diagnostic is a failure.

```text
examples/invalid/process/missing-name.yaml
examples/invalid/process/missing-name.yaml.expected.json
```

```json
[
  {
    "code": "PGS001",
    "pointer": "/metadata"
  }
]
```

`<schema-name>` is mapped to its schema file by `schemas/index.json`. Which code and which pointer a violation gives is specified in [Diagnostics of a schema violation](../docs/diagnostics.md#diagnostics-of-a-schema-violation); the other rules the checker applies to examples are in [`tools/README.md`](../tools/README.md).

## What does not belong here

- An invalid example without a sidecar, or one that is wrong in several ways at once.
- Cases that test what happens at run time. They belong in [`conformance/`](../conformance/README.md).
- Large, realistic processes used to measure models. They belong in [`benchmarks/`](../benchmarks/README.md).
- Real data: no real names, addresses, credentials or endpoints.
