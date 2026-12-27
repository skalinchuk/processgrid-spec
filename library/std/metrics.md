# The deterministic metrics of `std`

The exact definitions of the eight deterministic metrics of the package `std`, version 0.1.0. They are informative: they are not part of the normative specification, and an engine conforms to the specification whether it ships them or not. An engine that offers the package computes each metric as defined here, through the adapter `std/metric` that the [descriptor](processgrid.yaml) declares; the skills in [`skills/`](skills/) name the definition by its address. The [library README](../README.md) says how the package is versioned and used.

## Contents

- [What every metric shares](#what-every-metric-shares)
- [`exact-match`](#exact-match)
- [`fuzzy-match`](#fuzzy-match)
- [`schema-validity`](#schema-validity)
- [`tool-correctness`](#tool-correctness)
- [`path-match`](#path-match)
- [`latency`](#latency)
- [`tokens`](#tokens)
- [`cost`](#cost)
- [Parameters in the metadata of a record](#parameters-in-the-metadata-of-a-record)

## What every metric shares

**Input.** A metric is called with the input of the [metric contract](../../docs/manifests/eval-suite.md#the-metric-contract), `{"case": r, "observation": o}` ([H-EVAL-3](../../semantics/host/evaluation.md#metrics)): `r` is the record of the dataset, with `input`, optionally `expected` and optionally `metadata`, and `o` is the observation of the run, with `output` or `error`, `path`, `toolCalls`, `latency`, `tokens` and `cost`. A metric reads nothing else. The input type of every skill is `{}`, which accepts the input of a metric for every target: the adapter reads the values, not an expression.

**The exact value.** Each definition gives an exact rational number *v* from 0 to 1, computed without binary floating-point numbers and without rounding: every number of a record and of an observation is exact, as every number of the data is ([Numbers](../../docs/manifests/common.md#reading-a-manifest)).

**Output.** The output of a metric is the object `{"score": s}` and nothing else, where *s* is *v* cut to six decimal places toward zero, ⌊*v* × 10⁶⌋ / 10⁶, written as a JSON number. A score is a number, and a number of the data is a decimal, so a value such as 2/3 has to be cut somewhere; cutting toward zero means that a score never reaches a threshold that its exact value does not reach. `1` stays `1`, and *v* = 1999/3000 gives `0.666333`.

**No failure.** A metric of `std` always completes. Where its definition needs something the record or the observation does not give — no `expected`, a run that failed, a parameter missing from the metadata or of the wrong form — the value is 0. A call of the skill can still fail for a reason outside the definition, such as an engine that is unavailable; that failure is then the answer, by [H-EVAL-4](../../semantics/host/evaluation.md#metrics).

**Equality.** Two JSON values are equal as the conformance suite [compares JSON values](../../conformance/README.md#comparing-json-values): numbers by their mathematical value, strings by their Unicode code points with no normalisation, objects whatever the order of their members.

**Edit distance.** The edit distance of two sequences is the Levenshtein distance: the least number of insertions, deletions and substitutions of one element that turn the first into the second, each counting 1. The **similarity** of two sequences *a* and *b* is 1 − distance(*a*, *b*) / max(|*a*|, |*b*|), and 1 when both are empty.

**Limits.** The metrics of a measure — `latency`, `tokens` and `cost` — compare a measured value *m* with a limit *L* that the record gives: *v* is 1 when *m* ≤ *L*, and *L* / *m* otherwise. A value at its limit scores 1, a value twice its limit scores 0.5, and the score falls towards 0 as the value grows. A limit of 0 gives 1 for a measured 0 and 0 for anything more.

## `exact-match`

Whether the run produced the output the record expects.

- **Reads** `case.expected` and `observation.output`.
- **Normalisation** none: the two values are compared as JSON data by the equality above. `7.2` and `7.20` are equal; a composed `é` and `e` followed by a combining accent are not.
- **Value** 1 when both are present and equal; 0 when they differ, when the record has no `expected`, and when the run failed.

## `fuzzy-match`

How close the output is to the expected output, as text.

- **Reads** `case.expected` and `observation.output`.
- **Normalisation** each value is turned into a text: a string is its own text; any other value is its [canonical JSON](../../docs/versioning.md#canonical-json). A value that holds a number that does not survive the round trip of canonical JSON, such as `7.2500000000000000001`, has no canonical JSON and so no text. The texts are sequences of Unicode code points: no Unicode normalisation, no case folding and no trimming. A character beyond the Basic Multilingual Plane, such as `🧪` (U+1F9EA), is one code point, not two UTF-16 code units.
- **Value** the similarity of the two texts as sequences of code points: 1 − distance / max(length). Two empty texts have the similarity 1; an empty text and a text that is not empty, 0. With no `expected`, a run that failed, or a value that has no text, the value is 0.

`kitten` and `sitting` have the distance 3 and the longer has 7 code points: *v* = 4/7, the score `0.571428`.

## `schema-validity`

Whether the output is valid against a JSON Schema the record gives.

- **Reads** `observation.output` and the parameter `outputSchema` of `case.metadata`: a JSON Schema 2020-12 that stands alone, as an object.
- **Normalisation** none. The schema is applied as JSON Schema 2020-12 standing alone, with the vocabularies of its default dialect and exact numbers: a reference resolves only to a place inside the schema, and nothing else — no other schema, no file and no network — is read.
- **Dialect** the schema is JSON Schema 2020-12 itself, not the [type profile](../../profiles/json-schema-profile.md) of the specification, which binds the schemas of manifests and not this one; an engine that validates the types of manifests by the profile does not apply the profile here.
  - `format` is an annotation for every value: no format is asserted, as in the default dialect of 2020-12, whose `format-annotation` vocabulary only records it. `{"type": "string", "format": "date-time"}` accepts `"not-a-date"`, and `format: "regex"` accepts `"("`; the formats the type profile asserts are asserted only in the schemas the profile binds. `contentEncoding`, `contentMediaType` and `contentSchema` are annotations as well.
  - `pattern` and the names of `patternProperties` are regular expressions of ECMA-262, as JSON Schema 2020-12 says, read with the flag `u` and no other: the string is matched as a sequence of Unicode code points, the match is unanchored — a string is valid when the pattern matches some part of it — and `\d`, `\w`, `\s`, `.`, `^` and `$` have their ECMA-262 meaning, so that `\s` matches U+00A0 and the other white space of ECMA-262. Any pattern that is valid ECMA-262 is allowed, including those outside the [portable subset](../../profiles/json-schema-profile.md#portable-regular-expressions) of the type profile, such as a lookahead: `{"type": "string", "pattern": "^(?=a)a"}` accepts `"a"`. A pattern that is not valid ECMA-262 so read makes the schema one that is not valid.
- **References** before the output is looked at, every `$ref` and `$dynamicRef` at a place the dialect reads as a schema — under `properties`, `items`, `$defs`, `anyOf` and the other keywords that hold schemas, but not inside a value such as `const`, `enum`, `default` or `examples` — is resolved against the schema alone, and must name a place inside it that holds a JSON Schema 2020-12. This holds for every reference, whether or not validating this output would follow it: a reference under a property the output omits, or in a branch of `anyOf` the output does not need, counts as much as one the output reaches. A reference that leads back to a place enclosing it, such as a recursive definition, resolves; the check looks each reference up once and does not follow it.
- **Value** 1 when every reference resolves and the output is valid against the schema; 0 when the output is not valid, when the run failed, when the record gives no `outputSchema`, and when `outputSchema` is not a valid JSON Schema 2020-12 object — a pattern that is not valid ECMA-262 included — or has a reference that does not resolve inside it.

## `tool-correctness`

Whether an agent called the tools the record expects, with the arguments it expects, and no others.

- **Reads** the parameter `expectedTools` of `case.metadata`, a list of expected calls, and `observation.toolCalls`. An item of `expectedTools` is either the name of a skill, which **matches** every call of that skill whatever its input, or an object with exactly the members `skill`, the name of a skill, and `input`, any JSON value, which matches only a call of that skill whose `input` is equal to it by the [equality](#what-every-metric-shares) above: numbers by their value, so `10` and `10.0` are equal, objects whatever the order of their members. A call matches an item whether it completed or failed; its version does not count.
- **Normalisation** *E* is the set of the items of `expectedTools`, two items that match the same calls — the same name, or the same `skill` with equal `input` — counted once. *M* is the set of the items of *E* that at least one call of `toolCalls` matches. *U* is the set of the names of the skills of the calls that match no item of *E*, each name counted once however often it was called.
- **Value** |*M*| / (|*E*| + |*U*|); 1 when *E* and *U* are both empty. When `expectedTools` is missing or is not a list whose every item has one of the two forms, the value is 0.

When every item is a name, *M* is the set of names that were called and *U* the set of the names called that were not expected, and the value is the Jaccard index |*E* ∩ *C*| / |*E* ∪ *C*| of the expected names *E* and the called names *C*: order and repetition do not count. An item with `input` checks the arguments as well: a record that expects `{"skill": "search-catalogue", "input": {"query": "nitrate"}}` and whose agent called `search-catalogue` with `{"query": "unrelated"}` has *M* empty and *U* = {`search-catalogue`}, and scores 0 where the name alone would score 1.

## `path-match`

How close the path a process took is to the path the record expects.

- **Reads** the parameter `expectedPath` of `case.metadata`, a list of step identifiers, and `observation.path`.
- **Normalisation** none: both are sequences of step identifiers, each compared as a string.
- **Value** the similarity of the two sequences, each identifier an element: 1 − distance / max(length), and 1 when both are empty. When `expectedPath` is missing or is not a list of strings, the value is 0.

## `latency`

Whether the run stayed within a latency limit.

- **Reads** `observation.latency`, an integer number of milliseconds, and the parameter `latencyLimit` of `case.metadata`, a non-negative integer number of milliseconds.
- **Value** by the rule for limits, with *m* the latency and *L* `latencyLimit`. With a limit of 1000, a latency of 1000 scores 1, 1001 scores `0.999000` (1000/1001 cut) and 4000 scores `0.25`. When `latencyLimit` is missing or is not a non-negative integer, the value is 0.

## `tokens`

Whether the run stayed within a limit of tokens.

- **Reads** `observation.tokens`, with the integers `input` and `output`, and the parameter `tokenLimit` of `case.metadata`, a non-negative integer.
- **Normalisation** *m* is `input` plus `output`.
- **Value** by the rule for limits, with *L* `tokenLimit`. When `tokenLimit` is missing or is not a non-negative integer, the value is 0.

## `cost`

Whether the run stayed within a limit of cost.

- **Reads** `observation.cost` and the parameter `costLimit` of `case.metadata`, an amount of [money](../../docs/manifests/eval-suite.md#money): an object with `amount`, a non-negative integer of the minor unit, and `currency`, a three-letter code.
- **Normalisation** none. Amounts are compared only in one currency and are never converted or divided.
- **Value** by the rule for limits on the amounts, with *m* the `amount` of the cost and *L* the `amount` of `costLimit`, when the two currencies are the same; 0 when they differ. When `costLimit` is missing or is not an amount of money, the value is 0.

## Parameters in the metadata of a record

The metric contract gives a metric the record and the observation and nothing else, and a suite gives a metric no parameters. A metric that needs a parameter — the schema, the expected tools, the expected path, a limit — therefore reads it from the `metadata` of the record, the member the record has for the metrics to read ([Dataset](../../docs/manifests/eval-suite.md#dataset)):

| Metric | Member of `metadata` | Value |
| --- | --- | --- |
| `schema-validity` | `outputSchema` | A JSON Schema 2020-12, standing alone. |
| `tool-correctness` | `expectedTools` | A list of expected calls: each the name of a skill, or `{skill, input}`. |
| `path-match` | `expectedPath` | A list of step identifiers. |
| `latency` | `latencyLimit` | A non-negative integer of milliseconds. |
| `tokens` | `tokenLimit` | A non-negative integer of tokens. |
| `cost` | `costLimit` | An amount of money, `{amount, currency}`. |

A suite that wants one limit for every record writes it in every record; a dataset can give a record a limit of its own.
