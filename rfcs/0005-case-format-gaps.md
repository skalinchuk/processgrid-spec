# RFC 0005: Absent values and the type of an empty list in expression cases

- Status: proposed
- Authors: The maintainer of the specification
- Created: 2026-12-12
- Decided: —
- Supersedes: —
- Superseded by: —

## Summary

An expression case of the conformance suite cannot state two results that the expression profile defines: a whole value whose plain path reads an absent field, which is absent rather than `null`, and the static type of the empty list literal, which has no element type. This RFC adds to the case format the form `member` of `given.form` and the outcome `absent` of `expect`, and fixes how a case writes the type of an empty list. It affects authors of conformance cases and the runners of engines.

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

No change is made to the type profile or to the expression profile.

### Semantics

The rules of the case format in [`conformance/README.md`](../conformance/README.md#expression) gain:

- **`absent`**: the case passes when type checking succeeds, the type it assigns is equivalent to `expect.type`, and evaluation yields no value.
- A case that expects `absent` MUST have `form: member`. With `expression` and `manifest-string`, the string is the whole of a position, in which reading a field that may be absent requires a presence test. A string of the form `member` that is a template, a literal or a whole value other than a plain path has a value or an error, never `absent`. The schema cannot relate the two members; the tests of the checking tools check the rule for every case of the suite.
- **The type of an empty list.** A case writes the type of an expression whose only value is the empty list, and which has no element type, as `{type: array, maxItems: 0}`: the schema that admits exactly the empty list, and which is assignable to every list type. A runner compares it with the type its engine assigns by equivalence, as any other type. An expression whose type has an element type keeps it even when its value is empty: `input.items.slice(2, 2)` has the type of `input.items`.

The events, commands and the interpreter are not changed.

### Conformance

New expression cases, under `conformance/cases/expression/`:

- `expression-absent-optional-field-left-out`, `expression-absent-object-on-the-path` and `expression-absent-last-field-of-a-present-object` expect `absent`;
- `expression-absent-optional-field-present` and `expression-absent-null-is-not-absent` expect a value of a member, the second `null`;
- `expression-absent-not-for-a-larger-expression` and `expression-absent-not-in-a-template` expect `PGX205` for a member that is not a plain path, and `expression-absent-not-in-a-whole-position` for a plain path of the form `manifest-string`;
- `expression-empty-list-literal-type`, `expression-empty-list-concatenation-of-two`, `expression-empty-list-item-of-a-list` and `expression-empty-list-field-of-an-object` expect the type of the empty list.

A self-test, `expression-selftest-expects-absent`, exercises the new shape. No existing case changes its expected result.

### Examples

A valid case: [`examples/valid/conformance-case/expression-example-absent.yaml`](../examples/valid/conformance-case/expression-example-absent.yaml). An invalid case, an absent value that is also given the value `null`, rejected with `PGS005` at `/expect/value`: [`examples/invalid/conformance-case/absent-outcome-with-value.yaml`](../examples/invalid/conformance-case/absent-outcome-with-value.yaml).

## Compatibility

Every existing case keeps its meaning and its result; the change adds a form and an outcome. `formatVersion` stays `1`: a runner that does not know the new values does not read a case wrongly, because the schema it validates cases with rejects them, and it reports such a case with the outcome `error` as it would any case it cannot read. A runner that claims conformance to a release with these cases has to support both, since the suite of that release contains them. Manifests are not affected.

The change is not breaking for manifests or engines. For runners it is an addition they must implement to pass the new cases; no existing case or existing runner becomes incorrect, so by [the conventions](../docs/conventions.md#conformance-suite) it is not breaking, and while the major version is 0 it needs no more than a patch release.

## Alternatives

- **`expect.value` with a marker for absence**, such as a reserved string or `{"$absent": true}`. A marker is a value that some expression could produce, and it puts a convention inside data that is compared by equality.
- **Expecting the whole object around the member.** A case would give a map literal and expect the object without the member. But a map literal is not a member of an object in a manifest, and the exception does not apply to it: the case would test something the profile does not say.
- **An `items` of the empty list's choice**, such as `{}` or `false`. `{}` claims a list of any value, and `items: false` without `prefixItems` is outside the type profile.
- **Defining the empty list's schema in the expression profile.** That is where a conversion of types belongs, and it may move there later; the case format needs a written form now, and the form chosen is the one the profile would most naturally adopt.
- **Doing nothing.** The exception for absent values would stay without a case, and an engine that writes `null` for an absent value, or rejects the exception, would pass the suite.

## Security and privacy

None. The change concerns the format of test data.

## Unresolved questions

- Whether the expression profile should state `{type: array, maxItems: 0}` as the conversion of the empty list's type, so that a verifier and a case use the same schema.

## Decision

—
