# RFC 0006: An exhaustive catalogue of normalisation rewrites

- Status: accepted
- Authors: Sergii Kalinchuk (@skalinchuk)
- Created: 2026-12-12
- Decided: 2026-12-12
- Supersedes: —
- Superseded by: —

## Summary

The type profile of 0.1.0 let an engine rewrite a schema that it derives from a native type by any rewrite that keeps the instances the schema accepts. The [normalisation chapter](../profiles/normalisation.md) of 0.2.0 replaces that permission with a closed catalogue: an engine applies the numbered rules of the chapter and no other rewrite, and rejects what remains outside the profile. This RFC records that restriction, which is breaking for engines: a derived schema that an engine could make a profile schema by a rewrite outside the catalogue is now rejected.

## Motivation

[Conformance](../profiles/json-schema-profile.md#conformance) in the type profile of 0.1.0 said that an engine MAY rewrite a derived schema into a profile schema "provided the rewritten schema accepts exactly the instances the library that produced the schema accepts". Any exact rewrite was allowed, and none was required. Two engines could therefore derive the same schema from the same native type and disagree about whether it is a type at all: one that knows a rewrite accepts the type, one that does not rejects it, and both conform.

For example, the double negation `{not: {not: {type: string}}}` accepts exactly the strings. An engine of 0.1.0 MAY rewrite it to `{type: string}` and use that type; another engine MAY reject it, because `not` is outside the profile. A process whose skill has this input type is valid on the first engine and invalid on the second, and the specification cannot say which is wrong. The same holds for every exact rewrite that some engine finds and another does not: merging `allOf` members, expanding a pattern, removing a constraint that another keyword implies.

What a native type means, and so whether a process is valid, would then depend on the engine. That is what the type profile exists to prevent.

## Proposal

### Schemas and profiles

The [normalisation chapter](../profiles/normalisation.md) is part of the type profile and defines the whole of what an engine may do to a derived schema:

- **P-NORM-PROC-1** and **P-NORM-PROC-2**: an engine uses a derived schema as it is when it is a profile schema, or normalises it by the numbered rules P-NORM-1 to P-NORM-18, applied in the stated order until none changes the schema.
- **P-NORM-PROC-3**: an engine MUST NOT apply any other rewrite, even one that accepts exactly the same instances, and MUST NOT drop a keyword it does not know, a pattern it cannot read or a constraint it cannot express.
- **P-NORM-PROC-4**: when the result is not a profile schema, the engine MUST reject the native type, with the code of the [rejection](../profiles/normalisation.md#rejections) that applies.

The permission of the type profile's [Conformance](../profiles/json-schema-profile.md#conformance) section to rewrite by any exact rewrite becomes a permission to rewrite by the rules of the chapter only. A rewrite that is exact but not in the catalogue is added by a later RFC that adds a numbered rule, so that every engine applies it.

### Semantics

None. Events, commands and the interpreter are not changed.

### Conformance

[`profiles/normalisation-pairs.yaml`](../profiles/normalisation-pairs.yaml) holds a pair of an emitted schema and what normalisation makes of it for every rule and every rejection of the chapter. The pair `constructed-double-negation` gives `{not: {not: {type: string}}}`: no rule removes `not`, so the schema is rejected by [P-REJECT-9](../profiles/normalisation.md#p-reject-9) with `PGS019`, and `pgspec check` verifies that its emitted schema is not a profile schema. No case of the conformance suite changes.

### Examples

Accepted: a native type whose emitted schema is `{type: string}`, a profile schema, used as it is by P-NORM-1 (the pair `pydantic-string`).

Rejected: the double negation `{not: {not: {type: string}}}` is not rewritten to `{type: string}`, although that rewrite is exact; the engine rejects the native type with `PGS019`, the code of [P-REJECT-9](../profiles/normalisation.md#p-reject-9) (the pair `constructed-double-negation`).

## Compatibility

**Breaking for engines.** An engine of 0.1.0 that applied an exact rewrite outside the catalogue accepted a derived schema that an engine of 0.2.0 MUST reject: under [the conventions](../docs/conventions.md#versioning), what an engine must do changes, and the change increases the minor version while the major version is 0. Manifests are not affected, because a schema written in a manifest was never rewritten, and no conformance case changes its result.

**Migration.** An engine that relied on a rewrite outside the catalogue removes it. A native type whose schema only that rewrite made a profile schema is then rejected, with the code of the rejection that applies and the authoring fix the chapter gives, such as removing a `not` from the native type. Where the rewrite is general enough that every engine should apply it, its author proposes it as a numbered rule in a new RFC, with a test pair, rather than keeping it in one engine.

An engine that applied no rewrite, or only rewrites that the catalogue contains, is not affected.

## Alternatives

- **Keep the permission of 0.1.0 beside the catalogue.** The catalogue would then be a minimum, and an engine could still accept what another rejects. Two engines that derive the same schema would not accept or reject it alike, which is the property the chapter states as its purpose.
- **Make the catalogue a recommendation.** The same objection: a recommendation does not make two engines agree.
- **Require every exact rewrite.** Whether two schemas accept the same instances is not decidable for every schema that a library can emit, and a requirement that no engine can meet is no requirement.
- **Doing nothing.** The chapter would contradict the change log, which listed normalisation as an addition, and engines written for 0.1.0 would find out by failing.

## Security and privacy

None. The change makes engines reject more derived schemas, never fewer.

## Unresolved questions

None.

## Decision

—
