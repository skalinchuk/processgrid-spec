# Profiles

A profile is a restricted, precisely defined subset of a larger language. ProcessGrid uses two, and both are normative.

| Profile | Files | Status |
| --- | --- | --- |
| The type profile | [`json-schema-profile.md`](json-schema-profile.md), with the meta-schema [`json-schema-profile.schema.json`](json-schema-profile.schema.json) and the assignability algorithm [`assignability.md`](assignability.md) | Normative |
| The expression language, a restricted subset of CEL | [`expression-cel.md`](expression-cel.md) | Draft, under evaluation; not yet binding on engines |

The meta-schema has valid and invalid examples in [`examples/valid/json-schema-profile/`](../examples/valid/json-schema-profile) and [`examples/invalid/json-schema-profile/`](../examples/invalid/json-schema-profile). It is not itself a profile schema: it describes schemas, which have no single property that tells their kinds apart, so it uses a union that is not discriminated, and the checker reports a violation of it as `PGS019` at the outermost schema object that is of no kind.

## What belongs here

- **The type profile** — the subset of JSON Schema 2020-12 that ProcessGrid uses to describe data. The subset is restricted so that type assignability is decidable: for any two types in the profile, a verifier can determine whether every value of one is acceptable where the other is expected. This is what allows a process to be checked before it is deployed. The profile lists the keywords that are allowed, the keywords that are forbidden and the assignability rules.
- **The expression-language profile** — the subset of the expression language that manifests may use: its syntax, its functions, its typing rules and how an expression is evaluated.
- Test data that belongs to a profile, such as pairs of types with the expected assignability result.

## What does not belong here

- The manifest schemas themselves. They belong in [`schemas/`](../schemas/README.md) and are written within the type profile.
- What happens when a process runs. That belongs in [`semantics/`](../semantics/README.md).
- An implementation of a type checker or an expression evaluator. Those are part of an engine.
