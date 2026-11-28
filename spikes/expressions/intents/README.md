# Intents

An **intent** is one thing an author of a process wants an expression to do, written once with typed inputs and an expected outcome, and then in each of the three candidate languages — CEL (as restricted by [the profile](../../../profiles/expression-cel.md)), JSONata and JMESPath — or with a note that the language cannot do it. The tests of the spike run every expression through the prototype or adapter of its language and compare the outcome with the expectation. The set is the common corpus for a later benchmark of how well models write each language.

The domain — orders, tickets, library loans, payments, sensor readings — is invented for this set.

## Format

One intent per file, named after its `id`.

```yaml
id: compare-step-output-with-literal
behaviour: 4
description: Compare a string field of an earlier step's output with a string literal.
variables:
  steps:
    type: {...}            # a JSON Schema
    value: {...}           # a value of that schema
expect:
  outcome: value           # or type-error
  value: true              # with outcome value
  celType: bool            # optional: the type the CEL checker must assign
  code: PGX202             # with outcome type-error: the code CEL must report
cel:
  expression: "steps.checkout.output.status == 'active'"
jsonata:
  expression: "steps.checkout.output.status = 'active'"
jmespath:
  expression: "steps.checkout.output.status == 'active'"
```

| Field | Meaning |
| --- | --- |
| `id` | Kebab-case identifier, equal to the file name. |
| `behaviour` | The number of the behaviour in the list below that the intent exercises. |
| `description` | One line. |
| `variables` | The scopes the expression reads (`input`, `state`, `steps`, `trigger`), each with a JSON Schema `type` and a `value`. The tests validate every value against its schema. Each language sees the variables as members of one document, so a plain path such as `input.text` reads the same in all three. |
| `expect.outcome` | `value`: every expression evaluates to `expect.value`, and to the `value` of every further case. `type-error`: the mistake must be reported before the expression runs; CEL must report `expect.code`. |
| `cases` | Optional, for a value intent: further cases, each with `values`, the values of the variables it changes, and `value`, the expected value. An expression is a solution of the intent only if it gives the expected value in every case; a case that a plausible but wrong expression gets wrong belongs here. The tests validate the values of every case against the schemas. |
| `expect.celType` | The name of the type the CEL checker assigns, as written in its diagnostics, when it is given. |
| `<language>.expression` | The expression in that language, without `${ }`. |
| `cel.template` | Instead of `expression`: a manifest string with embedded `${ … }`, for the interpolation intents. |
| `<language>.expressible: false` with `note` | The language cannot express the intent; the note says what an author does instead. |
| `<language>.note` | A caveat about an expression that works, such as a trap the author must know. |
| `<language>.naive` | The expression an author would write first and the value it actually gives, recorded where that value is wrong (decimals, timestamps). The tests check the recorded value. |
| `<language>.staticCheck` | For a `type-error` intent in JSONata and JMESPath, which have no type checker: `detected` if the spike's names-only check reports it, `not-detected` otherwise. The tests check the claim either way. |

Numbers are compared by value (`1` equals `1.0`); a boolean never equals a number.

## Behaviours

The behaviours the set covers. The profile is required to express those marked **R**.

| # | Behaviour | | # | Behaviour | |
| --- | --- | --- | --- | --- | --- |
| 1 | Pass a field of the input on unchanged | R | 24 | First item, item at an index | R |
| 2 | Pass the whole input on | R | 25 | Slice: the first n items | |
| 3 | Pass the output of an earlier step on | R | 26 | A field several levels deep | R |
| 4 | Compare a string field of a step's output with a literal | R | 27 | Map lookup by a key that is a field | |
| 5 | Build a string from text and a field | R | 28 | Concatenate strings | |
| 6 | Read the trigger's context | R | 29 | Conditional value | R |
| 7 | Compare a number with a threshold | R | 30 | Remove duplicates from a list of strings | |
| 8 | Combine conditions with and, or, not | R | 31 | Sum a field over a list | |
| 9 | One of a literal list of values | R | 32 | Largest and smallest value over a list | |
| 10 | A list field contains a value | R | 33 | Build an object from several sources | |
| 11 | An optional field is present | R | 34 | Merge two objects | |
| 12 | A field is null | R | 35 | A path that may be absent, with a default | R |
| 13 | Empty, and length compared with a number | R | 36 | Compare timestamps | |
| 14 | Add, subtract, multiply | R | 37 | Add a duration to a timestamp | |
| 15 | Remainder of an integer division | R | 38 | Regular expression match | |
| 16 | Exact decimal arithmetic for money | | 39 | Starts with, ends with, contains | |
| 17 | A default when an optional field is absent | R | 40 | Lower case before comparing | |
| 18 | Numeric string to number and back | | 41 | Concatenate lists | |
| 19 | Filter a list | R | 42 | Branch on the tag of a union, read a variant's field | R |
| 20 | Project one field from every item | R | 43 | Compare two fields | R |
| 21 | Any item satisfies a condition | R | 44 | A key in a map | R |
| 22 | Every item satisfies a condition | R | 45 | A type mismatch reported before running | R |
| 23 | Count matching items | R | | | |

## Results

61 intents: 55 that expect a value, 6 that expect a static type error. From `verify.sh`:

| Language | Value intents expressed | Static errors reported before running | Intents it cannot satisfy |
| --- | --- | --- | --- |
| CEL (profile) | 49 of 55 | 6 of 6 | 6 |
| JSONata | 54 of 55 | 1 of 6 (names check) | 6 |
| JMESPath | 44 of 55 | 1 of 6 (names check) | 16 |

- **CEL** cannot express: exact decimal arithmetic (`decimal-sum-exact`), duplicate removal, case conversion, merging objects, slicing, and a sum. Case conversion, slicing and duplicate removal are in the standard extension libraries of CEL that the profile leaves out; a sum, merging and decimals are in none. The profile lists the six under [Not expressible in this profile](../../../profiles/expression-cel.md#not-expressible-in-this-profile), and [`tests/test_intents.py`](../tests/test_intents.py) checks that they are exactly the behaviours the intents mark inexpressible for CEL. The largest and smallest value are expressible but quadratic.
- **JSONata** expresses everything but exact decimal arithmetic: `$round(input.a + input.b, 2) = 0.3` is right only for amounts with at most two decimals. It reports one of the six type errors (the misspelt name), and only through the spike's names check.
- **JMESPath** cannot express arithmetic, remainders, timestamps, regular expressions, case conversion, duplicate removal, a map lookup by a computed key, or a filter that compares with a value outside the current element. The community dialect of JMESPath adds arithmetic and the root reference `$`; see [the survey](../survey.md).

Every expression that a language has evaluates to the expected value in that language, in every case of its intent.
