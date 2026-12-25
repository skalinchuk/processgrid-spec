# RFC 0005: Absent values and the type of an empty list in expression cases

- Status: accepted
- Authors: Sergii Kalinchuk (@skalinchuk)
- Created: 2026-12-12
- Decided: 2026-12-12
- Supersedes: —
- Superseded by: —

## Summary

An expression case of the conformance suite cannot state two results that the expression profile defines: a whole value whose plain path reads an absent field, which is absent rather than `null`, and the static type of the empty list literal, which has no element type. This RFC adds to the case format the form `member` of `given.form` and the outcome `absent` of `expect`, and fixes how a case writes the type of an empty list. It affects authors of conformance cases and the runners of engines, for which it is breaking. It also records a change of the same release to how a reported diagnostic without `source` is compared, which changes the verdict of a case that gives files beside its one manifest ([Compatibility](#a-reported-diagnostic-without-source)).

## Motivation

The [expression profile](../profiles/expression-cel.md#plain-paths) lets a plain path that is a whole value, and is the value of a member of an object in a manifest, read a field that may be absent without a presence test. When the field is absent, the value is **absent**: the member is left out of its object. Everywhere else the same read is the type error `PGX205`. An engine therefore has to know where the string stands, and has to produce a result that is not a JSON value. The case format can say neither:

- `given.form` offers `expression` and `manifest-string`, and neither says that the string is the value of a member. A case cannot tell an engine to apply the exception, so the exception has no case.
- `expect.outcome: value` requires `expect.value`, which is JSON data. `null` is a value, and the profile says expressly that absent is not `null`. A case that expects `null` for `${ input.note }` with `note` absent would make an engine that writes `note: null` into the object pass.

The empty list literal `[]` has, by [Operators and calls](../profiles/expression-cel.md#operators-and-calls), a common type with every list: it is a list type without an element type. The profile's conversion of types to JSON Schema gives `list(T)` as `{type: array, items: …}` and has nothing for a list without `T`. A case that expects the value of `[]` has to state a type, and any `items` it chooses is wrong: `{type: array, items: {type: string}}` is not equivalent to the type an engine assigns, and `{type: array, items: {}}` claims a list of anything. Today no case evaluates `[]` alone; the existing cases use it only beside a list of known type.

## Proposal

### Schemas and profiles

In [`conformance/case.schema.json`](../conformance/case.schema.json):

- `given.form` of an expression case accepts a third value, `member`: the string is written as the value of a member of an object in a manifest. It is read as with `manifest-string` — a whole value, a template or a literal — and the exception of the profile for absent values applies to it.
- `expect` of an expression case accepts a fourth shape, `absentExpect`: `outcome: absent` and `type`, and no other member. `value` is not allowed with it.

No change is made to the type profile. The [expression profile](../profiles/expression-cel.md#from-cel-values-and-types-back-to-json) gains the conversion of the empty list's type in both directions: the type of `[]`, the **empty list**, converts to `{type: array, maxItems: 0}`, and a schema `{type: array, maxItems: 0}` without `items` and without `prefixItems` converts back to it; any other array without `items` still has no type (`PGX217`). Rules 4 and 5 of [The schema of an expression](../profiles/expression-cel.md#the-schema-of-an-expression), which give a computed value no bounds, state the exception: where the profile type is the empty list, its schema is that conversion, whose `maxItems: 0` is not a bound taken from an operand. This settles the question that the first draft of this RFC left open; see [Unresolved questions](#unresolved-questions).

### Semantics

The rules of the case format in [`conformance/README.md`](../conformance/README.md#expression) gain:

- **`absent`**: the case passes when type checking succeeds, the type it assigns is equivalent to `expect.type`, and evaluation yields no value.
- A case that expects `absent` MUST have `form: member`. With `expression` and `manifest-string`, the string is the whole of a position, in which reading a field that may be absent requires a presence test. A string of the form `member` that is a template, a literal or a whole value other than a plain path has a value or an error, never `absent`. The schema cannot relate the two members; the tests of the checking tools check the rule for every case of the suite.
- **The type of an empty list.** A case writes the type of an expression whose only value is the empty list, and which has no element type, as `{type: array, maxItems: 0}`: the schema that admits exactly the empty list. As a CEL type the empty list has a common type with every list, `list(T)` with `list(T)`; at an edge its schema is assignable only to a target array schema that admits the empty array, by [the assignability of arrays](../profiles/assignability.md#arrays), and not to one with a positive `minItems` (`PGV021`). A runner compares it with the type its engine assigns by equivalence, as any other type. An expression whose type has an element type keeps it even when its value is empty: `input.items.slice(2, 2)` has the type of `input.items`.

The events, commands and the interpreter are not changed.

### Conformance

New expression cases, under `conformance/cases/expression/`:

- `expression-absent-optional-field-left-out`, `expression-absent-object-on-the-path` and `expression-absent-last-field-of-a-present-object` expect `absent`;
- `expression-absent-optional-field-present` and `expression-absent-null-is-not-absent` expect a value of a member, the second `null`;
- `expression-absent-not-for-a-larger-expression` and `expression-absent-not-in-a-template` expect `PGX205` for a member that is not a plain path, and `expression-absent-not-in-a-whole-position` for a plain path of the form `manifest-string`;
- `expression-empty-list-literal-type`, `expression-empty-list-concatenation-of-two`, `expression-empty-list-item-of-a-list` and `expression-empty-list-field-of-an-object` expect the type of the empty list.
- `expression-empty-list-from-a-schema` reads a variable of the schema `{type: array, maxItems: 0}`, which converts to the type of the empty list, and `expression-empty-list-array-without-items-has-no-type` expects `PGX217` for `{type: array}` without `items`, which converts to no type.

A self-test, `expression-selftest-expects-absent`, exercises the new shape. No existing case changes its expected result.

### Examples

A valid case: [`examples/valid/conformance-case/expression-example-absent.yaml`](../examples/valid/conformance-case/expression-example-absent.yaml). An invalid case, an absent value that is also given the value `null`, rejected with `PGS005` at `/expect/value`: [`examples/invalid/conformance-case/absent-outcome-with-value.yaml`](../examples/invalid/conformance-case/absent-outcome-with-value.yaml).

## Compatibility

Every existing case keeps its meaning and its expected result; manifests and engines are not affected. One rule of the comparison of a reported diagnostic changes the verdict of a case shape that 0.1.0 admitted; see [A reported diagnostic without `source`](#a-reported-diagnostic-without-source).

**Breaking for runners.** A runner validates cases with the [`case.schema.json`](../conformance/case.schema.json) of the release it runs ([The case format](../conformance/README.md#the-case-format)), and the schema of this release accepts `form: member` and `outcome: absent`. A runner written for 0.1.0 therefore reads the new cases without an error and decides them by the logic it has: it may treat `member` as one of the forms it knows and `absent` as some outcome it knows, and so pass an engine that writes `null` for an absent value, or fail one that leaves the member out. Nothing in the format makes it refuse a value it does not implement. An existing runner is then no longer correct, which [the conventions](../docs/conventions.md#conformance-suite) define as a breaking change of the conformance suite; the change is marked **Breaking**, and while the major version is 0 it increases the minor version. A runner that claims conformance to a release with these cases has to implement both values before it runs the suite of that release.

**`formatVersion` stays `1`.** Increasing it would make an old runner report every case of the suite as `error`, the hundreds it reads correctly included, for two values that appear in a dozen cases; and no member that a case of the previous format can hold changes its meaning. The case format says so: `formatVersion` increases when the meaning of what the previous format admitted changes, and a change that only adds members or values is a breaking change for runners instead ([`formatVersion`](../conformance/README.md#envelope)). The same choice was made for the member `expected` of an expected diagnostic ([RFC 0003](0003-discriminator-diagnostic.md)).

The type of an empty list, `{type: array, maxItems: 0}`, needs no new member: it is a type within the type profile, which an existing runner already compares by equivalence. In the expression profile, the conversion of the empty list's type had no entry before, so giving it one requires nothing that was required. Its reverse gives a type to a schema that had none: an expression that reads a value of the schema `{type: array, maxItems: 0}` without `items` was `PGX217` and is now well-typed. That is a change of the outcome of type checking, and so part of what is breaking in this change.

### A reported diagnostic without `source`

The same release settles how a reported diagnostic without a `source` is compared ([Validation](../conformance/README.md#validation)): it is taken to be about the only document of the case, counting manifests and files of [`given.files`](../conformance/README.md#context-beyond-the-manifests) together, and when the case gives more than one document it matches no expected diagnostic. In 0.1.0 it was taken to be about the only *manifest*, whatever files the case also gave.

**The verdict of an admissible case changes.** A case gives one manifest, `processes/report.yaml`, and one file, `skills/measure.yaml`, and expects an error on the manifest with `source: processes/report.yaml`. An engine reports the same code at the same pointer without `source`. Under 0.1.0 the runner takes the diagnostic to be about the only manifest, and the case passes; under 0.2.0 the case gives two documents, the diagnostic matches nothing, and the case fails — and, with `additionalDiagnostics: forbidden`, the diagnostic is also one that is not expected. A runner that applies the rule of 0.1.0 passes an engine that the suite of 0.2.0 fails, so the rule is **Breaking for runners**, and an engine that leaves out `source` in such a case has to add it.

The rule of 0.1.0 is not kept. Defaulting to the only manifest can credit a diagnostic about a file to the manifest: when the engine reports, without `source`, a problem it found in `skills/measure.yaml` at a pointer that the manifest happens to share, the runner of 0.1.0 matches it with the expected error on the manifest, and the case passes for the wrong document.

`formatVersion` stays `1` for this rule as well. What a case states, and what it means, is unchanged; only the scoring of an engine's output against it changes, as with the new values of `expect` of expression cases ([`formatVersion`](../conformance/README.md#envelope)).

## Alternatives

- **`expect.value` with a marker for absence**, such as a reserved string or `{"$absent": true}`. A marker is a value that some expression could produce, and it puts a convention inside data that is compared by equality.
- **Expecting the whole object around the member.** A case would give a map literal and expect the object without the member. But a map literal is not a member of an object in a manifest, and the exception does not apply to it: the case would test something the profile does not say.
- **An `items` of the empty list's choice**, such as `{}` or `false`. `{}` claims a list of any value, and `items: false` without `prefixItems` is outside the type profile.
- **Defining the empty list's schema in the case format only.** The first draft did so and left the profile without it. The profile's own rules then contradicted the cases: rules 4 and 5 give `[]` and `[] + []` the schema of their profile type without bounds, and the conversion of types had no entry for a list without an element type, nor for `{type: array}` without `items` in the other direction. A verifier and a case would have had no shared schema. Rejected in favour of the conversion in the profile.
- **Increasing `formatVersion` to 2.** An old runner would refuse every case instead of only the new ones; see [Compatibility](#compatibility).
- **Doing nothing.** The exception for absent values would stay without a case, and an engine that writes `null` for an absent value, or rejects the exception, would pass the suite.

## Security and privacy

None. The change concerns the format of test data.

## Unresolved questions

None. The one question of the first draft, whether the expression profile should state `{type: array, maxItems: 0}` as the conversion of the empty list's type so that a verifier and a case use the same schema, is resolved: it does, in both directions, and rules 4 and 5 of [The schema of an expression](../profiles/expression-cel.md#the-schema-of-an-expression) state the exception ([Schemas and profiles](#schemas-and-profiles)).

## Decision

—
