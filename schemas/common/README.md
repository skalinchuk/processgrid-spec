# Common definitions

Schema definitions that more than one manifest kind uses, such as the manifest envelope (`apiVersion`, `kind`, `metadata`, `spec`), names and versions. The schemas of the manifest kinds refer to these definitions with `$ref`. Every definition for manifests is explained in [the chapter on shared definitions](../../docs/manifests/common.md).

## Contents

| File | Contents |
| --- | --- |
| [`envelope.schema.json`](envelope.schema.json) | The envelope of a manifest — `apiVersion`, `kind`, `metadata`, `spec` — with `spec` open, and the definitions `apiVersion` and `kind` that the schema of each kind refers to. |
| [`metadata.schema.json`](metadata.schema.json), [`versioned-metadata.schema.json`](versioned-metadata.schema.json) | The `metadata` of a manifest, without and with a required `version`, and the definitions of a description and of labels. |
| [`name.schema.json`](name.schema.json) | The name of a manifest. |
| [`version.schema.json`](version.schema.json), [`version-range.schema.json`](version-range.schema.json) | A semantic version, and a range of them in the npm style. |
| [`manifest-reference.schema.json`](manifest-reference.schema.json) | A reference to a manifest, `name@range`. |
| [`type-reference.schema.json`](type-reference.schema.json) | A type: a schema of the type profile, inline or as a reference to a schema file of the package. |
| [`expression.schema.json`](expression.schema.json), [`template.schema.json`](template.schema.json), [`plain-path.schema.json`](plain-path.schema.json) | The shapes of strings that hold expressions. |
| [`effect.schema.json`](effect.schema.json), [`effect-declarations.schema.json`](effect-declarations.schema.json) | The name of an effect, and declarations of effects. |
| [`effects.json`](effects.json) | The core effects with their definitions. It is a table in the form of `effect-declarations.schema.json`, not a schema. |
| [`connection-type.schema.json`](connection-type.schema.json) | The name of a connection type, built-in or declared by a package. |
| [`connection-type-declarations.schema.json`](connection-type-declarations.schema.json) | Declarations of connection types: configuration schema and secrets of each. |
| [`connection-types.json`](connection-types.json) | The built-in connection types. It is a table in the form of `connection-type-declarations.schema.json`, not a schema. |
| [`model-provider-configuration.schema.json`](model-provider-configuration.schema.json) | The configuration of a connection of the built-in type `model-provider`. |
| [`model.schema.json`](model.schema.json) | The model a prompt skill or an agent calls: a connection and the parameters of the calls. |
| [`duration.schema.json`](duration.schema.json) | A length of time such as `1h30m`. |
| [`canary.schema.json`](canary.schema.json) | The canary of a channel: the version a share of its runs start with, and that share in per cent. |
| [`money.schema.json`](money.schema.json) | A non-negative amount of money in minor units of a currency. |
| [`exact-score.schema.json`](exact-score.schema.json) | A score from 0 to 1 written exactly as text: `0`, `1`, a terminating decimal or a fraction in lowest terms. |
| [`secret-reference.schema.json`](secret-reference.schema.json) | A reference to a secret by name. |
| [`file-reference.schema.json`](file-reference.schema.json) | A reference to a file of the package by relative path. |
| [`trigger-type-declarations.schema.json`](trigger-type-declarations.schema.json) | The trigger types a package declares, each with its configuration and the type of its `trigger` scope. |
| [`latency-budget.schema.json`](latency-budget.schema.json) | Limits on latency percentiles, used by evaluation suites and the performance gate. |
| [`run.schema.json`](run.schema.json) | The identifier of a run, and the definitions the history of a run shares. |
| [`diagnostic.schema.json`](diagnostic.schema.json) | The format of a diagnostic: code, severity, location, message, expected and actual value, suggested fix. It is explained in [the conventions](../../docs/conventions.md#diagnostics). |
| [`schema-diagnostics.json`](schema-diagnostics.json) | The codes of the diagnostics of a schema violation, one for each kind of violation. It is a table, not a schema. |

## What belongs here

- A definition that at least two manifest schemas use.
- A format that the specification as a whole shares, such as the diagnostic.

## What does not belong here

- A definition that only one kind uses. Keep it in that kind's schema until a second kind needs it.
- A complete manifest schema. Those live one level up, in [`schemas/`](../README.md).

The rules for schemas in the parent directory and in [the conventions](../../docs/conventions.md#writing-schemas) apply here unchanged.
