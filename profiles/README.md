# Profiles

A profile is a restricted, precisely defined subset of a larger language. ProcessGrid uses two, and both are normative.

There are no profiles yet.

## What belongs here

- **The type profile** — the subset of JSON Schema 2020-12 that ProcessGrid uses to describe data. The subset is restricted so that type assignability is decidable: for any two types in the profile, a verifier can determine whether every value of one is acceptable where the other is expected. This is what allows a process to be checked before it is deployed. The profile lists the keywords that are allowed, the keywords that are forbidden and the assignability rules.
- **The expression-language profile** — the subset of the expression language that manifests may use: its syntax, its functions, its typing rules and how an expression is evaluated.
- Test data that belongs to a profile, such as pairs of types with the expected assignability result.

## What does not belong here

- The manifest schemas themselves. They belong in [`schemas/`](../schemas/README.md) and are written within the type profile.
- What happens when a process runs. That belongs in [`semantics/`](../semantics/README.md).
- An implementation of a type checker or an expression evaluator. Those are part of an engine.
