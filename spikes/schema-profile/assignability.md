# Assignability of profile schemas

How [`assignable.py`](assignable.py) decides whether a schema *S* (the source, the output of a step) is assignable to a schema *T* (the target, the input it feeds): whether every instance valid against *S* is valid against *T*. Both are profile schemas after [normalisation](normalise.py), each the root of its own document. Validity is the profile's: numbers are exact decimals, `pattern` has the meaning of the portable subset, and the recognised formats are asserted ([`instances.valid`](instances.py) implements it, and the property test uses it).

The algorithm is **sound**: it answers true only when the inclusion holds. It is **complete except for the conservative cases listed below**, in which it answers false although the inclusion holds. Every false verdict carries a JSON pointer into each schema and a reason; for a pattern it also carries a string that the source accepts and the target rejects.

## Algorithm

The check walks both schemas together. A pair of positions is compared at most once per question, so the walk is a structural recursion with memory.

1. **References.** A `$ref` on either side is followed to its definition, and a chain of references to its last definition, whatever its length. A reference that does not resolve, or a cycle of references that never names a schema (both outside the profile), stops the check with the verdict false and a reason that begins "not decided"; so does a limit on nesting. An interrupted check never answers true. When a reference was followed, the pair (source position, target position) is recorded as assumed before its parts are compared; meeting it again answers true. This computes the greatest fixed point, which is the meaning of recursive types (equi-recursive subtyping, as for recursive record types). It is sound because the profile requires every cycle of references to pass through `properties`, `items`, `prefixItems` or a map, so every assumed pair is checked in full before the walk returns, and any failure anywhere makes the whole answer false.
2. **The target accepts everything** (`{}`): true.
3. **The source is a union**: every branch must be assignable to the target.
4. **The source lists its values** (`const`, `enum`): every value that the source accepts must be valid against the target. This is exact.
5. **The source accepts everything** and the target does not: false.
6. **The source has a type**: each of its types (two for a nullable `type: [T, "null"]`) is checked on its own, as the part of the source with that JSON type:
   1. **Target union.** The profile's union rule means an instance selects its branch by its JSON type and, for an object, by its discriminator. When one branch has a type set that holds the type, it is the only candidate and the part is compared with it, objects included; when several object branches do, the source must require the discriminator and fix it by `const` or `enum`, and is split into one narrowed source per value, each compared with the branch that has that value.
   2. **Finite part.** `null`, `boolean`, a bounded integer lattice of at most 1000 values, and a string of `maxLength: 0` are enumerated and validated against the target.
   3. **Finite target.** A target that lists values accepts only a source that lists values or is enumerable (numbers with a small lattice included).
   4. **Types.** `integer` fits `integer` and `number`; `number` fits `integer` only when every number of the source is an integer (an integral `multipleOf`).
   5. **Facets** of the type, below.

### Facets

- **Strings.** If the target has a `format`, the source must have the same one. Patterns and lengths are compared together as regular languages (next section), so `{pattern: "^a+$", maxLength: 3}` is found to be included in `{pattern: "^a{1,3}$"}`.
- **Numbers.** Exact rational arithmetic. Numbers are read from JSON and YAML with every digit they are written with, and a point of the source is validated against the target as the exact decimal it is, never rounded to the precision of a decimal context or of a float. The source is an interval, open or closed at each end, intersected with a lattice of multiples of a step: its `multipleOf`, combined with 1 for an integer. A lattice of few points is enumerated. Otherwise, the bounds are compared using the actual extreme points of the lattice (so `{type: integer, exclusiveMinimum: 0}` is included in `{minimum: 1}`), and a target step *m* requires a source step that is a multiple of *m*: if the lattice has two points or more, that condition is necessary and sufficient. An empty source is included in everything.
- **Arrays.** The lengths the source allows (from `minItems`, `maxItems` and `items: false` after `prefixItems`) must lie within the target's; then every position the source can have is compared with the target's schema for that position, the prefix positions one by one and the rest once. `uniqueItems` on the target needs `uniqueItems` on the source, or arrays of at most one item.
- **Objects.** Four combinations of record (named members) and map (keys chosen by the author):
  - record into record: every member the target requires is required by the source; every member the source declares is compared with the target's, or is refused by a closed target; an open source needs an open target whose members accept any value;
  - record into map: every declared name must be a valid key of the map, and its schema must be assignable to the map's values; an open source needs a map that accepts any key and any value;
  - map into map: the key schemas are compared as strings, and the value schemas;
  - map into record: a target that requires a member, or is closed, refuses; for an open target, each declared member whose name is a possible key of the map is compared with the map's values.

### Patterns

The portable subset has no backreferences and no lookaround, so every pattern denotes a regular language and inclusion is decidable. [`automata.py`](automata.py):

- builds a Thompson automaton from the syntax tree of [`regex_subset.py`](regex_subset.py), with `^` and `$` as edges that are taken only at the start and at the end of the input, and wraps it with loops on any code point before and after, because `pattern` is unanchored;
- partitions the code points into the cells that no character class of either side splits, and uses one code point of each cell as a letter;
- searches the product of the two automata (built lazily by subset construction) and a length counter capped above every length bound, breadth first, for a state where the source accepts and the target does not. The first one found gives the shortest counterexample.

Repetitions are unrolled up to 200 copies, and the search is limited to 100 000 product states; beyond that the answer is false with the reason "too complex" (a conservative case).

## Complexity

Let *m* and *n* be the numbers of subschemas of the source and the target. The structural walk visits each pair of positions at most once per narrowing by a discriminator value, so it does O(*m* · *n* · *d*) comparisons, where *d* is the number of discriminator values involved (1 when there are no tagged unions). Each comparison costs time linear in the keywords of the two schemas, except:

- enumeration, up to 1000 values, each validated against the target in time linear in its size;
- branch selection in a target union, linear in its branches;
- pattern inclusion, which is PSPACE-complete in general: the subset construction can be exponential in the size of the patterns. The product is bounded by the budget, and the patterns emitters produce are small: the largest in the corpus, Zod's date pattern, is compared with a date pattern in under 5 ms.

On the pair corpus, all 253 verdicts take 0.03 s together.

## Conservative cases

In each case below the inclusion holds, the algorithm answers false, and a pair in [`pairs/`](pairs/README.md) marked `conservative: true` shows it. For each such pair the property test confirms that no sampled instance of the source is rejected by the target.

| Case | Example | Pair |
| --- | --- | --- |
| The source `{}` is not split by type, so a target that is a union of every JSON type does not accept it. | `{}` into `anyOf` of null, boolean, string, number, array and an open object | `primitives:anything-into-union-of-every-type` |
| A format on the source is not used to prove a length or a pattern of the target: formats are opaque predicates, included only in the same format. | `{format: uuid}` into `{minLength: 36, maxLength: 36}`; `{format: duration}` into `{pattern: "^P"}` | `formats:uuid-into-length`, `formats:duration-into-string-with-p` |
| A pattern on the target is compared with the source's pattern and lengths only, even when the source's format already excludes every counterexample. This makes one library's date assignable to another's only if both have the pattern. | `{format: date}` into `{format: date, pattern: "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"}` | `formats:date-into-date-with-pattern` |
| A pattern with a finite language is not enumerated against a target that lists values. | `{pattern: "^(a\|b)$"}` into `{enum: [a, b]}` | `strings:finite-pattern-into-enum` |
| Uniqueness is taken only from `uniqueItems`, not from tuple items that cannot be equal. | `prefixItems: [{const: a}, {const: b}]` into `uniqueItems: true` | `arrays:distinct-tuple-into-unique` |
| A map is never compared with a closed record, even when its keys form a finite set of the record's names. | `{propertyNames: {pattern: "^(a\|b)$"}, additionalProperties: …}` into a closed record of `a` and `b` | `maps:finite-key-map-into-closed-record` |
| Enumeration stops at 1000 values. | `{type: integer, minimum: 0, maximum: 1000}` into an `enum` that lists all 1001 integers | — |
| Patterns beyond the unrolling limit or the state budget. | `{pattern: "^a{500}$"}` into `{pattern: "^a+$"}` | `tests/test_assignable.py` |
| Emptiness is decided only for numbers, lengths and item counts. A source whose part cannot be inhabited for another reason (a pattern with an empty language, such as `a^`) is treated as inhabited. | `{type: array, items: {type: string, pattern: "a^"}}` into `{type: array, maxItems: 0}` | — |
| The numbers of a source split between an integer branch and a branch of other numbers are not decided unless every number of the source is an integer, even when the source can be enumerated. | `{type: number, multipleOf: 0.5, minimum: 0, maximum: 1}` into `anyOf: [{type: integer}, {type: number, enum: [0.5]}]` | `numbers:enumerable-number-split-across-integer-and-fraction-branches` |

## What is undecidable or deliberately left out

- **Pattern inclusion in full ECMA-262.** With backreferences the languages are not regular, and inclusion is undecidable; lookaround keeps them regular but makes the automata much larger. The profile's regular-expression subset excludes both, which is what makes the pattern rule above a decision procedure rather than a heuristic.
- **Formats as languages.** The recognised formats are not modelled as regular languages, although most are (date, time, uuid, ipv4): an engine would have to agree on one grammar per format first, and `email` and `uri` have several. A format is included only in itself.
- **References to other files.** The prototype resolves `#/$defs/…` within each document. A repository-relative reference would be resolved by loading the other file into the same walk; nothing else changes.
- **Annotations.** `default`, `readOnly`, `writeOnly` and `deprecated` play no part. In particular a member with a `default` that is not required in the source is not assumed to be present: whether an engine fills in defaults before the next step sees the value is a question for the semantics, not for the type check.
- **`oneOf` with overlapping branches.** Not in the profile, so not handled: with overlap, `oneOf` excludes the instances that match two branches, which is a negation.

## Results

- 253 pairs in [`pairs/`](pairs), 137 with verdict true and 116 with verdict false, of which 8 are conservative. The algorithm agrees with the expected verdict on all of them ([`tests/test_assignable.py`](tests/test_assignable.py)), and every assertion keyword of the profile occurs in a true and in a false pair.
- The property test ([`tests/test_property.py`](tests/test_property.py)) draws at least 200 instances from the source of each of the 145 pairs that are true or conservative, except for 17 whose sources have fewer instances, which are then all drawn; [`pairs-report.md`](pairs-report.md) gives the draws and the distinct values of each pair. None is rejected by the target.
- For all 108 false verdicts that are not conservative, a counterexample instance was found by sampling ([`pairs-report.md`](pairs-report.md) lists them, shrunk); for none of the 8 conservative pairs was one found.
- Across emitters ([`cross-emitter.md`](cross-emitter.md)): of the 314 ordered pairs of libraries over the shapes both of them can use, 258 are assignable. Most of the 56 that are not are real differences between the libraries: Zod bounds integers to the safe range, Zod's `date-time` requires the offset `Z`, Pydantic's `Decimal` also accepts numbers, Zod's `bytes` is a base64 pattern; the rest are the format-and-pattern conservative case above.
