# RFC 0003: The diagnostic of an unmatched discriminated union

- Status: accepted
- Authors: Sergii Kalinchuk (@skalinchuk)
- Created: 2026-12-12
- Decided: 2026-12-12
- Supersedes: —
- Superseded by: —

## Summary

When an object matches no branch of a discriminated `anyOf`, the diagnostic `PGS019` names the discriminating member and its allowed values in `expected`, such as `"type: one of cron, interval, once"`, and, when the object holds a value of the discriminator under another name, says that this member is not the discriminator and offers to rename it. The case format gains an optional `expected` member of an expected diagnostic, compared by equality when it is stated; a runner that ignores it is not conforming. **Breaking**, for the reasons in [Compatibility](#compatibility).

## Motivation

A schedule written as

```yaml
schedule:
  kind: cron
  cron: 30 2 * * 1-5
```

is reported as `PGS019`, "Value does not match any of the alternatives", at `/spec/schedule`. The diagnostic does not say which member tells the alternatives apart, which values it may have, or that `kind` is not it. An author, and a model correcting its own manifest from the diagnostics alone, has to open the schema to find out; models in particular rewrite the branch members instead of the one member that is wrong. The specification also left the shape of `expected` of every `S` code open, so no program could rely on it, and the conformance suite could not check it, because the case format never compared `expected`.

## Proposal

### Schemas and profiles

- [The diagnostic of an unmatched union](../docs/diagnostics.md#the-diagnostic-of-an-unmatched-union), a new normative section of the chapter on diagnostics, fixes the shape of `expected` of `PGS019` when an `anyOf` is reduced to `PGS019` at an object and its branches that admit an object are two or more and discriminated: the string `<discriminator>: one of <values>`, the values written as they are when they are strings and as JSON text otherwise, in ascending code point order. When the object has another scalar member whose value is one of those values, the `message` MUST say that it is not the discriminator and the diagnostic MUST carry a `fix` that renames it, with a `replacement` of the object when the discriminator is missing.
- [`schema-diagnostics.json`](../schemas/common/schema-diagnostics.json) records the shape on the entry of `PGS019`; the reduction rules in [`tools/README.md`](../tools/README.md#diagnostics-of-a-schema-violation) refer to it; [the conventions](../docs/conventions.md#fields) say that `PGS019` is now the one `S` code with a fixed shape.
- No schema of a manifest changes. The `oneOf` code `PGS018`, and `PGS019` in every other situation (a value that is not an object, a union without a discriminator), keep an unfixed `expected`.

The case format ([`case.schema.json`](../conformance/case.schema.json), [`conformance/README.md`](../conformance/README.md#the-expected-member-of-a-diagnostic)): an expected diagnostic of a validation case MAY state `expected`. A reported diagnostic then matches only when it also has an `expected` equal to it as JSON data. A runner MUST compare it; one that ignores it is not conforming. A case MUST NOT state `expected` for a code whose shape is not fixed. `formatVersion` stays `1`: see [Alternatives](#alternatives).

### Semantics

None.

### Conformance

- Existing cases that now state `expected`: `validation-schema-process-step-unknown-kind`, `validation-schema-process-wait-until-unknown-type`, `validation-schema-skill-implementation-unknown-kind` and `validation-schema-trigger-unknown-type` — every existing `PGS019` case on a discriminated union. Their code and pointer do not change; an engine whose `PGS019` lacks the `expected` fails them. The two other `PGS019` cases, `validation-schema-process-map-concurrency-zero` (a union of an integer and a string) and `validation-schema-skill-input-object-without-closure` (the meta-schema of the type profile, which is not discriminated), are unchanged.
- New cases: `validation-schema-trigger-schedule-unknown-type` (a wrong value), `validation-schema-trigger-schedule-without-type` (the discriminator missing) and `validation-schema-trigger-schedule-type-under-another-name` (`kind: cron`), each expecting `PGS019` at `/spec/schedule` with `expected: "type: one of cron, interval, once"`.
- A self-test, [`validation-selftest-expects-expected-member`](../conformance/selftest/validation/validation-selftest-expects-expected-member.yaml), states an `expected`; a test of the repository's checker shows that a report with another `expected` fails it, and that it would pass if `expected` were ignored.
- The checker of this repository and the reference checker of the authoring benchmark compare a stated `expected`, and `pgspec validate` reports `expected` and `fix` where it gives them.

### Examples

[`examples/invalid/trigger/schedule-type-under-another-name.yaml`](../examples/invalid/trigger/schedule-type-under-another-name.yaml), with the sidecar `PGS019` at `/spec/schedule`; [`examples/valid/trigger/schedule.yaml`](../examples/valid/trigger/schedule.yaml) is the valid form. The sidecar format records the code and the pointer only.

## Compatibility

- **Manifests.** None changes validity; codes and locations do not change.
- **Engines.** An engine conforming to 0.1.0 reports `PGS019` without this `expected` and fails the four existing cases that now state it, and the three new ones. Changing the expected result of an existing case is breaking under [Conformance suite](../docs/conventions.md#conformance-suite).
- **Runners.** A runner of 0.1.0 does not know the member: if it validates cases against the schema of the format it now accepts them, and if it ignores the member it passes cases its engine fails. It must compare `expected`.
- **Programs that consume diagnostics** gain a shape they may rely on; nothing they relied on changes.

## Alternatives

- **`expected` as data**, `{"type": ["cron", "interval", "once"]}`, instead of a string. Easier for a program, but the string is what the person or model reads, and it is just as comparable. The string was preferred because it is the form in which the requirement was stated; a later RFC can add a structured `actual`.
- **Increase `formatVersion`** to 2, so that an old runner refuses every case instead of ignoring the member. Correct in principle, but it changes every case of the suite for one optional member that appears in seven of them. Rejected: the change is marked Breaking instead, as [Conventions](../docs/conventions.md#conformance-suite) defines for a change that makes an existing runner incorrect. A runner validates cases with the schema of the release it runs, which accepts the member, so validation does not protect an old runner; only comparing `expected` does.
- **Compare `actual` or `fix` too.** The wording of a fix is not stable, and `actual` has no fixed shape. Left out.
- **The same for `oneOf` (`PGS018`).** The schemas of the specification write their unions with `anyOf`; a `oneOf` union is a matter of the type profile's schemas only. Left out until needed.

## Security and privacy

None.

## Unresolved questions

None.

## Decision

—
