# Assignability

This document defines when one schema of the [type profile](json-schema-profile.md) is assignable to another: the relation that static validation decides for every edge of a process, of a skill, of an agent and of a trigger ([Type-check of every edge](../docs/validation.md#type-check-of-every-edge)), and that [compatibility](../docs/versioning.md#compatibility) decides between two versions. It is part of the type profile and normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals.

## Contents

- [The relation](#the-relation)
- [Conformance](#conformance)
- [Inputs and validity](#inputs-and-validity)
- [The verdict](#the-verdict)
- [The algorithm](#the-algorithm)
- [Facets](#facets)
- [Patterns](#patterns)
- [Conservative cases](#conservative-cases)
- [Limits](#limits)
- [Complexity](#complexity)
- [Test pairs](#test-pairs)

## The relation

A schema *S*, the **source**, is **assignable** to a schema *T*, the **target**, when the algorithm of this document answers "assignable" for the pair. The source is what is produced — the output type of a step, the type of a value written in a manifest — and the target is what receives it.

The algorithm is **sound**: when it answers "assignable", every instance that is valid against *S* is valid against *T*. It is **complete except for the conservative cases**: in the cases that [Conservative cases](#conservative-cases) lists, and only in them and in the [limits](#limits), it answers "not assignable" although every instance of *S* is valid against *T*. Those cases are part of the definition, not a freedom of the implementation: assignability is what the algorithm answers, not the inclusion of the sets of instances.

## Conformance

- An engine MUST answer, for every pair of profile schemas, exactly what the algorithm answers.
- An engine that answers "assignable" where the algorithm answers "not assignable" does not conform, even when its answer is sound — when the inclusion holds in one of the conservative cases. Otherwise two engines would accept different manifests.
- An engine that answers "not assignable" where the algorithm answers "assignable" does not conform either.
- An engine MAY decide the relation by any means that gives the same answers: the steps below fix the answer, not the order of the work.
- An engine that cannot complete a decision within its resources MUST NOT give either answer; it reports [PGV022](../docs/validation.md#pgv022). That is a limit of the engine, and the engine does not conform for that pair.

The reason, the pointers and the counterexample of a "not assignable" answer help an author; their content is not fixed, beyond what [The verdict](#the-verdict) requires.

## Inputs and validity

The two schemas are profile schemas, each the root of its own document, with its own `$defs`. A reference to a schema file is resolved by loading that file into the same comparison; a reference `#/$defs/<name>` inside a file refers to the `$defs` of that file.

**Validity** is validity by the type profile: numbers are the exact decimals they are written with ([Numbers](json-schema-profile.md#numbers)), `pattern` has the meaning of the [portable subset](json-schema-profile.md#portable-regular-expressions), and every recognised `format` is asserted ([Strings](json-schema-profile.md#strings)). Values are compared as JSON data: `true` is not `1`, `1` is `1.0`, and `"1"` is neither.

Annotations take no part: `default`, `readOnly`, `writeOnly`, `deprecated`, `title`, `description`, `examples` and `$comment` change no answer. A property that has a `default` and is not required in the source is not assumed to be present.

## The verdict

The answer is either **assignable**, or **not assignable** with:

- a JSON pointer into the source and one into the target, at the positions where inclusion fails;
- a reason, one sentence for a human reader;
- for a failure of numbers, of a pattern or of a finite set of values, a counterexample: a value that the source accepts and the target rejects, when the step that fails has one.

A "not assignable" answer whose reason begins "not decided" is a [conservative case](#conservative-cases) of numbers split between two branches of a union or of resolution, or a [limit](#limits): the algorithm did not complete its comparison, and the answer is "not assignable" all the same. An interrupted comparison never answers "assignable".

## The algorithm

The comparison walks both schemas together. A **position** is a schema in its document, named by its JSON pointer; a **narrowed position** is a position together with the discriminator values the comparison has fixed in it (step 6.2). `check(S, T)` compares a source position with a target position:

1. **References.** If *T*, and then *S*, is a reference, it is followed to its definition, and a chain of references of any length to its last definition. A reference that does not resolve, or a chain that reaches a reference it has followed already without naming a schema, ends the comparison with "not assignable", reason "not decided". If a reference was followed on either side, the pair of the two positions reached is **assumed**: if the pair was assumed before in this comparison, the answer for it is "assignable"; otherwise it is recorded as assumed and the comparison goes on. This computes the greatest fixed point, which is the meaning of recursive types. It is sound because every cycle of references [passes through](json-schema-profile.md#references) `properties`, `items`, `prefixItems` or the values of a map, so every assumed pair is compared in full before the walk returns, and a failure anywhere makes the whole answer "not assignable".
2. **The target accepts everything.** A target that is of the kind anything (`{}`, annotations only) gives "assignable".
3. **The source is a union.** Every branch of the source is checked against the target; the answer is "assignable" when every branch is.
4. **The source lists its values.** A source with `const` or `enum` accepts the values listed (with both, the value of `const` when `enum` has it, and no value otherwise). The answer is "assignable" when every listed value that is valid against the source is valid against the target. This step is exact.
5. **The source accepts everything,** and the target does not: "not assignable".
6. **The source has a type.** For each JSON type of the source — one, or two for a nullable `type: [X, "null"]` — `typed(S, t, T)` compares the part of the source with the type *t*; the answer is "assignable" when each part is. `integer` and `number` are distinct types here: a source of `type: number` is checked as `number`, and its integers are covered by it.

`typed(S, t, T)`:

1. **References** of the target are followed as in step 1, and the pair of positions with *t* is assumed as there.
2. **Target union.** If *T* is a target of kind anything, "assignable". If *T* is a union, the profile's [union rule](json-schema-profile.md#unions) means an instance selects its branch by its JSON type and, for an object, by its discriminator. The **candidates** are the branches whose type set holds *t* — for `number`, `integer` or `number`. With no candidate, "not assignable". When there is one candidate, the answer is `typed(S, t, candidate)`, whatever *t* is: an object goes into the one object branch of a union such as `anyOf: [record, {type: "null"}]` without a discriminator. When *t* is `number` and there are two candidates, one for integers and one for other numbers, the answer is `typed(S, integer, the integer branch)` when every number the source admits is an integer (its type is `integer`, or its `multipleOf` is an integer), and otherwise "not assignable", reason "not decided" (a conservative case). When *t* is `object` and there are two or more candidates, their **discriminator** is the first property name, in the order of code points, that every candidate requires and fixes by `const` to pairwise distinct values; without one, "not assignable". The source MUST require that property and its schema for it, after references, MUST list its values by `const` or `enum`; otherwise "not assignable". For each listed value *v*, the candidate whose `const` is *v* MUST exist, or the answer is "not assignable", and the source narrowed to `const: v` for that property is compared with that candidate by `typed(·, object, ·)`; the answer is "assignable" when every one is.
3. **Finite part of the source.** When the part of the source with the type *t* is one of these finite sets, every value in it that is valid against the source is validated against *T*, as in step 4 of `check`, and the answer is "assignable" when all are valid: `null` — the value `null`; `boolean` — `false` and `true`; `integer`, or `number` when every number the source admits is an integer, with both a lower and an upper bound — the multiples of the [step](#numbers) between the bounds, when there are at most 1000 of them; `string` with `maxLength: 0` — the empty string. A value of the set that the source rejects, such as the empty string under `format: date`, is not an instance of the source and is not checked, so identical schemas are always assignable to each other.
4. **Finite target.** When *T* lists its values (`const` or `enum`): for *t* `integer` or `number`, the answer is that of the [numbers](#numbers) facet, which enumerates a source of at most 1000 points and otherwise answers "not assignable"; for any other *t*, "not assignable".
5. **Types.** When *T* declares *t*, or *t* is `integer` and *T* declares `number`, the answer is that of the [facet](#facets) of *t*. When *t* is `number` and *T* declares `integer`, the answer is that of the numbers facet as `integer` when every number the source admits is an integer, and "not assignable" otherwise. Any other *t*: "not assignable".

So a closed record that requires the string property `x` is assignable to `anyOf` of that record and `{type: "null"}`: the record is the one candidate for `object`, and the record is compared with it by step 5. A record whose `x` is an integer is not assignable to the same union: compared with the one candidate, its `x` is not assignable to a string.

## Facets

### Null and boolean

"Assignable": their schemas have no facet beyond the type.

### Numbers

Numbers are compared in exact rational arithmetic. Every keyword is the exact decimal it is written with; no value is rounded to a binary floating-point number or to the precision of a decimal context, whatever its number of digits.

- **Bounds.** The lower bound of a schema is `minimum`, closed, or `exclusiveMinimum`, open; when it has both, the greater, and when they are equal, the open one. The upper bound likewise, with the lesser.
- **Step.** The step of a schema is its `multipleOf`; for `integer`, the least common multiple of its `multipleOf` and 1, or 1 without one. The least common multiple of two rationals *a*/*b* and *c*/*d* in lowest terms is lcm(*a*, *c*) / gcd(*b*, *d*).
- **Lattice.** With a step *q*, the source is the multiples of *q* within its bounds: its first point is the least multiple of *q* above its lower bound (or equal to it, when it is closed), its last point the greatest below its upper bound likewise. When both exist and the first is greater than the last, the source has no number, and the answer is "assignable". When both exist and there are at most 1000 points, each is validated against *T*: "assignable" when every one is valid. Otherwise the bounds of the source are taken as closed at its first and last points, where they exist.
- **Interval.** Without a step, a source with both bounds that admit no number — the lower greater than the upper, or equal with one of them open — gives "assignable"; with both bounds equal and closed, the one point is validated against *T*.
- **Finite target.** A target that lists its values gives "not assignable" here: the source has more than 1000 points or is not a lattice.
- **Bounds against bounds.** When *T* has a lower bound, the source MUST have one that is greater, or equal where the target's is closed or the source's is open; otherwise "not assignable". The same for the upper bound.
- **Steps.** When *T* has a step *m* — its `multipleOf`, combined with 1 for `type: integer` or `type: [integer, "null"]` — the source MUST have a step *q* such that *q*/*m* is an integer and the anchor of the source divided by *m* is an integer, where the anchor is its first point, or its last point without a first, or 0 without either; otherwise "not assignable". When the source has two points or more, this condition is necessary and sufficient.

So `{type: integer, exclusiveMinimum: 0}` is assignable to `{type: number, minimum: 1}`, because its first point is 1; `{multipleOf: 0.1}` is assignable to `{multipleOf: 0.05}`, and not the reverse; `{type: number, maximum: 1}` is not assignable to `{exclusiveMaximum: 1}`.

### Strings

- **Format.** When *T* has a `format`, *S* MUST have the same `format`; otherwise "not assignable". A format is an opaque predicate: it is never used to prove a length or a pattern of the target, and no length or pattern of the source proves a format.
- **Lengths alone.** When neither has a `pattern`, the lengths the source admits — from its `minLength`, 0 by default, to its `maxLength`, unbounded by default — MUST lie within those of the target.
- **Languages.** Otherwise the set of strings that the source's `pattern` and lengths admit MUST be included in the set that the target's `pattern` and lengths admit, as [Patterns](#patterns) decides. A pattern that is left out admits every string.

### Arrays

- **Lengths.** The source admits from `minItems`, 0 by default, to its maximum: `maxItems`, or, with `items: false`, the lesser of `maxItems` and the number of `prefixItems`, or unbounded. When the source's maximum is less than its minimum, the source has no array: "assignable". The source's minimum MUST NOT be less than the target's, and when the target has a maximum the source MUST have one that is not greater; otherwise "not assignable".
- **Items.** The schema of the item at index *i* is the *i*-th of `prefixItems`, and beyond them `items`, or anything when `items` is left out. For every index from 0 to the greater of the two numbers of `prefixItems`, both included, and below the source's maximum: when the source's item is `false` the comparison of items ends; when the target's item is `false` the index is skipped, since the lengths already exclude it; otherwise `check(source item, target item)`. The last index stands for every index beyond the prefixes.
- **Uniqueness.** When *T* has `uniqueItems: true`, *S* MUST have it too, unless the source's maximum is at most 1; otherwise "not assignable".

### Objects

An object schema of the profile is a **record**, with `properties` and `additionalProperties` `true` (open) or `false` (closed), or a **map**, with `additionalProperties` a schema of its values and optionally `propertyNames` for its keys.

- **Record into record.** Every property the target requires MUST be required by the source. Every property the source declares is compared with the target's property of the same name by `check`; a property the target does not declare MUST NOT be declared by the source when the target is closed. An open source requires an open target in which every property the source does not declare is of the kind anything.
- **Record into map.** Every property name of the source MUST be valid against the target's key schema — `type: string` with the keywords of its `propertyNames` — and its schema MUST be assignable to the target's value schema. An open source requires a target whose value schema is of the kind anything and whose key schema has no `minLength`, `maxLength` or `pattern`.
- **Map into map.** The key schemas, each `type: string` with the keywords of its `propertyNames`, are compared as [strings](#strings), and then the value schemas by `check`.
- **Map into record.** A target that requires a property, or that is closed, gives "not assignable". For an open target, every property it declares whose name is valid against the source's key schema is compared: the source's value schema with the target's property by `check`.

## Patterns

The portable subset has no backreferences and no lookaround, so a pattern denotes a regular language over code points, and inclusion of two string schemas is decidable. The language of a string schema, as far as `pattern`, `minLength` and `maxLength` go, is the set of strings in which the pattern matches some part — the pattern is unanchored, `^` matches only at the start of the input and `$` only at its end — and whose length in code points is within the bounds. Inclusion MUST be decided exactly, as the inclusion of these languages: no sampling and no approximation. When it does not hold, the counterexample is a string that the source admits and the target rejects; a shortest one is RECOMMENDED.

How an engine decides it is not fixed. The prototype builds an automaton for each side from the syntax tree of the pattern, wrapped in loops over every code point before and after; partitions the code points into the cells that no class of either side splits; and searches the product of the two automata, built lazily by subset construction, with a counter of the length capped above every length bound, breadth first, for a state that the source accepts and the target does not.

## Conservative cases

In each case below the inclusion holds, or may hold, and the algorithm answers "not assignable". The list is part of the definition.

| Case | Example |
| --- | --- |
| The source `{}` is not split by type, so a target that is a union of every JSON type does not accept it. | `{}` into `anyOf` of null, boolean, string, number, array and an open record |
| A format of the source is not used to prove a length or a pattern of the target: formats are opaque predicates, included only in the same format. | `{format: uuid}` into `{minLength: 36, maxLength: 36}`; `{format: duration}` into `{pattern: "^P"}` |
| A pattern of the target is compared with the source's pattern and lengths only, even when the source's format already excludes every counterexample. | `{format: date}` into `{format: date, pattern: "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"}` |
| A pattern with a finite language is not enumerated against a target that lists its values. | `{pattern: "^(a\|b)$"}` into `{enum: [a, b]}` |
| Uniqueness is taken only from `uniqueItems`, not from items of a tuple that cannot be equal. | `prefixItems: [{const: a}, {const: b}]` into `uniqueItems: true` |
| A map is never compared with a closed record, even when its keys form a finite set of the record's names. | `{propertyNames: {pattern: "^(a\|b)$"}, additionalProperties: …}` into a closed record of `a` and `b` |
| Enumeration stops at 1000 values. | `{type: integer, minimum: 0, maximum: 1000}` into an `enum` that lists all 1001 integers |
| Emptiness is decided only for numbers, lengths and numbers of items. A source part that cannot be inhabited for another reason, such as a pattern with an empty language (`a^`), is treated as inhabited. | `{type: array, items: {type: string, pattern: "a^"}}` into `{type: array, maxItems: 0}` |
| The numbers of a source that a target union splits between an integer branch and a branch of other numbers are not decided unless every number the source admits is an integer (its type is `integer`, or its `multipleOf` is an integer), even when the source can be enumerated and each of its values is valid against the target. | `{type: number, multipleOf: 0.5, minimum: 0, maximum: 1}` into `anyOf: [{type: integer}, {type: number, enum: [0.5]}]` |
| A reference that does not resolve, or a chain of references that never names a schema, is not decided. Such schemas are outside the profile and are rejected by it in any case. | `{$ref: "#/$defs/missing"}` |
| A repetition in a pattern whose count, the lower or the upper one of `{m,n}`, is greater than 200 is not decided. | `{pattern: "^a{500}$"}` into `{pattern: "^a+$"}` |
| A comparison nested more than 256 levels deep — `check` within `check` — is not decided. | a source and a target nested 300 records deep |

The last four answer with the reason "not decided".

## Limits

The limits of the algorithm are fixed numbers, not minimums, so that every engine gives the same answers: at most 1000 values are enumerated; a repetition count above 200 is not decided; a comparison deeper than 256 levels is not decided. An engine MUST decide every pair within these limits, and MUST answer "not assignable" beyond them.

## Complexity

This section is informative. Let *m* and *n* be the numbers of subschemas of the source and the target. The structural walk visits each pair of positions at most once for each narrowing by a discriminator value, so it does O(*m* · *n* · *d*) comparisons, *d* being the number of discriminator values involved (1 without tagged unions). Each comparison is linear in the keywords of the two schemas, except enumeration, up to 1000 values each validated against the target; branch selection, linear in the branches of the target; and pattern inclusion, which is PSPACE-complete in general: the subset construction can be exponential in the size of the patterns. The patterns that the emitters of common libraries produce are small, and the prototype decides 253 pairs, patterns included, in a few hundredths of a second.

## Test pairs

The prototype of this algorithm and 253 pairs of schemas with their expected answers, 8 of them conservative, are kept as evidence in [`spikes/schema-profile/`](../spikes/schema-profile/assignability.md). Those pairs become conformance cases of the suite, which bind engines; until then the pairs themselves bind nothing, and where a pair and this document disagree, this document is right.
