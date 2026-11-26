# Common definitions

Schema definitions that more than one manifest kind uses, such as the manifest envelope (`apiVersion`, `kind`, `metadata`, `spec`), names and versions. The schemas of the manifest kinds refer to these definitions with `$ref`.

## Contents

| File | Contents |
| --- | --- |
| [`diagnostic.schema.json`](diagnostic.schema.json) | The format of a diagnostic: code, severity, location, message, expected and actual value, suggested fix. It is explained in [the conventions](../../docs/conventions.md#diagnostics). |
| [`schema-diagnostics.json`](schema-diagnostics.json) | The codes of the diagnostics of a schema violation, one for each kind of violation. It is a table, not a schema. |

## What belongs here

- A definition that at least two manifest schemas use.
- A format that the specification as a whole shares, such as the diagnostic.

## What does not belong here

- A definition that only one kind uses. Keep it in that kind's schema until a second kind needs it.
- A complete manifest schema. Those live one level up, in [`schemas/`](../README.md).

The rules for schemas in the parent directory and in [the conventions](../../docs/conventions.md#writing-schemas) apply here unchanged.
