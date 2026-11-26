# Common definitions

Schema definitions that more than one manifest kind uses, such as the manifest envelope (`apiVersion`, `kind`, `metadata`, `spec`), names and versions. The schemas of the manifest kinds refer to these definitions with `$ref`.

## What belongs here

- A definition that at least two manifest schemas use.

## What does not belong here

- A definition that only one kind uses. Keep it in that kind's schema until a second kind needs it.
- A complete manifest schema. Those live one level up, in [`schemas/`](../README.md).

The rules for schemas in the parent directory apply here unchanged.
