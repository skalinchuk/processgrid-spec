# RFC 0001: Static types keep their declared bounds

- Status: accepted
- Authors: Sergii Kalinchuk (@skalinchuk)
- Created: 2026-12-12
- Decided: 2026-12-12
- Supersedes: —
- Superseded by: —

## Summary

The JSON Schema that the checker gives the value of an expression keeps the constraints that the schemas of the scopes declare wherever the value is one they declare: a value read by a path has the schema of the field it reads, constraints included; a list produced by `filter` keeps the schema of its items; `size()` is an integer with `minimum: 0`. A computed arithmetic result, and every other computed value, carries no bounds. This changes what authors of manifests can pass across an edge without a diagnostic, and what an engine's checker reports. **Breaking.**

## Motivation

Only a whole value that is a plain path keeps its declared schema today. Every other expression gets the schema of its CEL type, which has no bounds. Two common expressions are therefore rejected although the value they produce always fits:

- `${ input.readings.filter(r, r > 7.0) }`, with the items of `readings` declared between 0 and 14, has the type `{type: array, items: {type: number}}`. Passed where items between 0 and 14 are required — the same declaration — it is reported as `PGV021`: the filtered elements are elements of `readings`, but the type forgot their bounds.
- `${ size(input.vialIds) }` has the type `{type: integer}`. Passed where `{type: integer, minimum: 0}` is required, it is reported as `PGV021`, though a count is never negative.

An author has no way around either except to weaken the target type, which loses the very constraint the author meant to state. An engine implementer, meanwhile, has no written rule for when a computed value may keep a bound, so engines that try to be helpful would disagree.

## Proposal

### Schemas and profiles

A new section of the expression profile, [The schema of an expression](../profiles/expression-cel.md#the-schema-of-an-expression), defines the schema of the value of an expression by the first of five rules that applies:

1. A value read by a path — a plain path from a scope or from an iteration variable that does not select a field through a union — has the schema of the field it reads, as the schema of the scope gives it, every keyword included. This extends the existing rule for whole-value plain paths to every place where the schema of a path is used, in particular to the receiver of `filter`.
2. `e.filter(x, p)` over a list has `{type: array, items: I}`, with `I` the `items` of the schema of `e` by these rules, references resolved. The bounds of the list itself (`minItems`, `maxItems`) are not kept. Over a map it has `{type: array, items: {type: string}}`.
3. `size(e)` and `e.size()` have `{type: integer, minimum: 0}`.
4. `+`, `-`, `*`, `/`, `%` and unary `-` have the schema of their profile type, without bounds.
5. Every other expression has the schema of its profile type, without bounds: conditionals, literals, `map`, `slice`, `distinct`, `math.greatest`, `math.least`, conversions and comparisons.

The sentence of [From CEL values and types back to JSON](../profiles/expression-cel.md#from-cel-values-and-types-back-to-json) that converted "an expression that is not a plain path" now converts every type and points to the new section, and the first bullet of [Plain paths](../profiles/expression-cel.md#plain-paths) refers to it. The row "any other whole value" of [The type of a value](../docs/validation.md#the-type-of-a-value) refers to the schema of the expression, and the section gains a worked example. [Expressions in manifests](../docs/expressions.md) is updated to match. The profile types themselves, and every typing rule and `PGX` code, are unchanged: the change is confined to the JSON Schema that a type is given.

The rules whose verdict changes:

- [`PGV021`](../docs/validation.md#pgv021): an edge whose source is a whole value that uses `filter` on a list with constrained items, or `size`, into a target that declares the same or a wider bound, is now assignable. No edge that was assignable becomes not assignable, because every schema given by the new rules admits a subset of the values the old one admitted.
- [Scope introspection](../docs/validation.md#the-variables): the item variable of a `map` step whose `items` is a `filter` expression now has the item schema of the filtered list, with its bounds, instead of the schema of the CEL type.
- The expected `type` of an expression case whose expression is a count, or a `filter` over a list whose items have constraints.

### Semantics

None. The values of expressions do not change; only their static types do.

### Conformance

New cases:

- Validation, each citing `PGV021` and the rule of the profile it exercises in its `description`: `validation-edge-bounds-path-same-bound`, `-path-wider-bound`, `-path-narrower-bound`, `-path-same-max-length`, `-path-narrower-max-length`, `-path-list-item-bound`, `-filter-same-item-bound`, `-filter-wider-item-bound`, `-filter-narrower-item-bound`, `-filter-unbounded-items`, `-filter-drops-list-bounds`, `-count-into-non-negative`, `-count-of-filter-into-non-negative`, `-count-into-wider`, `-count-into-positive`, `-count-into-upper-bound`, `-arithmetic-into-same-bound`, `-arithmetic-into-unbounded`, `-arithmetic-on-count`, `-map-result-into-item-bound` and `-conditional-into-bound` (21 cases). Of these, `-filter-same-item-bound`, `-filter-wider-item-bound`, `-count-into-non-negative`, `-count-of-filter-into-non-negative` and `-count-into-wider` expect validity where the previous rules gave `PGV021`.
- Expression: `expression-bounds-filter-keeps-item-schema`, `-filter-keeps-scalar-item-bounds`, `-filter-drops-list-bounds`, `-filter-chained`, `-filter-map-keys`, `-size-of-list`, `-size-of-string-method`, `-size-of-map`, `-count-of-filter`, `-arithmetic-drops-operand-bounds`, `-arithmetic-on-count`, `-arithmetic-double-drops-bounds`, `-unary-minus-drops-bounds`, `-path-keeps-declared-bounds`, `-map-result-drops-bounds` and `-conditional-drops-bounds` (16 cases).

Existing cases whose expected result changes, each from `type: {type: integer}` to `type: {type: integer, minimum: 0}`:

- `expression-intent-count-above-state-limit`
- `expression-intent-count-matching-items`
- `expression-literal-unicode-escape-size`

No existing validation or decide case changes its expected result.

### Examples

The worked examples in [The schema of an expression](../profiles/expression-cel.md#the-schema-of-an-expression) and [The type of a value](../docs/validation.md#the-type-of-a-value). A valid manifest: a process whose `end` gives `count: ${ size(input.vialIds) }` to an output type `{type: integer, minimum: 0}`. An invalid one: the same process with the output type `{type: integer, minimum: 1}`, reported as `PGV021` at the `output` (the cases `validation-edge-bounds-count-into-non-negative` and `-count-into-positive`). No schema changes, so `examples/` is unchanged.

## Compatibility

- **Manifests.** No manifest that is valid becomes invalid. Some that are invalid today become valid: those whose only error is a `PGV021` on a `filter` or `size` expression flowing into a target with the same or a wider bound.
- **Engines.** An engine conforming to 0.1.0 reports `PGV021` on those edges and fails the five changed-verdict validation cases above; its checker gives `{type: integer}` for a count and fails the three changed expression cases. It must compute the schema of an expression by the five rules.
- **Programs that consume diagnostics** no longer see `PGV021` for these edges.

The change is breaking under [the conventions](../docs/conventions.md#semantics) — an expression that was well-typed has another type — and under [Conformance suite](../docs/conventions.md#conformance-suite), because the expected results of existing cases change. It belongs in a release that increases the minor version.

## Alternatives

- **Do nothing.** Authors keep weakening their target types to pass `filter` and `size` results, and lose the constraints they meant.
- **Keep bounds through every operation (interval arithmetic).** `input.aliquots + 1` would be `{minimum: 2, maximum: 10}`. Exact, but every engine would have to implement the same interval rules for every operator, `double` rounding included, and a disagreement between two engines would be a disagreement about validity. Rejected; rule 4 keeps arithmetic simple and portable.
- **Keep the list bounds through `filter`** (`maxItems`, which a filter cannot exceed). Correct for `maxItems`, wrong for `minItems`; keeping only one of them adds a rule for little gain. Rejected for now; it can be added later without breaking anything, because it only narrows a source.
- **Keep bounds through conditionals and `map`** when every branch or every transform reads the same declared schema. Plausible, but needs a rule for the common schema of two schemas that the type profile does not have. Left out; rule 5 states it explicitly so that engines agree.

## Security and privacy

None. The change affects static types only; no value is computed differently and nothing new can be read.

## Unresolved questions

None.

## Decision

—
