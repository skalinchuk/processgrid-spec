# RFC 0008: The input of a metric and the length of a mapped list

- Status: accepted
- Authors: Sergii Kalinchuk (@skalinchuk)
- Created: 2026-12-18
- Decided: 2026-12-20
- Supersedes: —
- Superseded by: —

## Summary

Two rules of static validation rejected correct manifests. The input of the metrics of a suite now has the types of the target of the suite, so that a metric can declare the types it reads. A list produced by `map` in an expression keeps the `minItems` and the `maxItems` of the list it goes through. Manifests that were invalid become valid, and none becomes invalid. **Breaking** for engines.

## Motivation

**Metrics.** The [metric contract](../docs/manifests/eval-suite.md#the-metric-contract) said that the input type of a metric's skill MUST accept every value of [`metric-input.schema.json`](../schemas/evals/metric-input.schema.json), in which the input, the expected output and the observed output of a case may be any JSON value. Only a skill that declares nothing about them accepts that. A metric that gives `case.input` the type of its target, as an author would write it, was [`PGV021`](../docs/validation.md#pgv021). A judge that followed the contract could not read the case in an expression, because a value without a type is `PGX217`. So no judge could show a case to its model.

**Mapped lists.** A request has at least one sample, `minItems: 1`, and a skill requires at least one label. `${ input.samples.map(s, s.sampleId) }` always gives one label for each sample, but its schema had no `minItems`, so the edge was `PGV021`. The author could only weaken the type of the skill.

## Proposal

### Schemas and profiles

[The schema of an expression](../profiles/expression-cel.md#the-schema-of-an-expression), rule 2: `e.map(x, f)` over a list has the converted type of `f` as its `items`, without bounds, and the `minItems` and `maxItems` of the schema of `e`. After a `filter` there is neither, because `filter` keeps neither. `uniqueItems` is not kept, since `f` can give equal values for different elements. This refines rule 5 of [RFC 0001](0001-types-keep-declared-bounds.md), which gave the result of `map` no bounds at all.

[`metric-input.schema.json`](../schemas/evals/metric-input.schema.json) keeps its constraints; its description names the types of the target.

Static validation: the source of the edge into a metric's skill is the schema of the metric input with the input type of the target at `case.input` and its output type at `case.expected` and `observation.output`. An agent without `input` has the closed, empty object. The edge is not checked when the target does not resolve or a type of it cannot be used.

### Semantics

None. The values that metrics receive and that expressions give do not change.

### Conformance

- Metrics: seven cases `validation-edge-metric-input-*`.
- Mapped lists: `validation-edge-bounds-map-result-into-list-bounds`, `-of-unbounded-list`, `-of-filter` and `-into-unique-items`; `expression-bounds-map-keeps-list-bounds`, `-map-chained`, `-map-of-filter` and `-map-drops-unique-items`.
- One existing case changes its expected result: the type of `expression-bounds-map-result-drops-bounds` gains the `maxItems: 10` of the list that `map` goes through.

### Examples

Valid, with `samples` declared with `minItems: 1` and a target that requires `minItems: 1`:

```yaml
sampleIds: ${ input.samples.map(s, s.sampleId) }
```

Invalid for the same target, `PGV021`, because a filter can remove every sample:

```yaml
sampleIds: ${ input.samples.filter(s, s.grams > 0.0).map(s, s.sampleId) }
```

## Compatibility

Every schema that the new rules give a source admits a subset of the values that the old one admitted, so an edge that was assignable stays assignable. A metric whose skill has the input type `{}`, or leaves the three places open, stays valid.

**Breaking for engines.** An engine that follows the old rules reports `PGV021` where there is no error now, and gives an expression with `map` another schema.

## Alternatives

- **Leave the contract and give expressions an untyped value.** A judge could then read anything, and a misspelt field would fail in the run instead of before it. The expression profile excludes such values for that reason.
- **Check the input of metrics only in the run.** The types of the target are known, so the mistake can be reported before any model is called.
- **Let `map` keep the bounds of the items as well when `f` only reads a field.** It needs a rule for which transforms keep which keywords, and every engine would have to agree on it.
- **Keep `maxItems` through `filter`.** Correct, and left out by RFC 0001 for the same reason as before: it adds a rule for little gain. It can be added later.
- **Doing nothing.** Typed metrics and lists built for a non-empty target would stay invalid.

## Security and privacy

None. Types only become more precise; nothing new can be read in a run.

## Unresolved questions

None.

## Decision

—
