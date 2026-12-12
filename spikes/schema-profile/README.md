# Spike: a JSON Schema profile with decidable assignability

## Question

Every input, output and state field of a process has a type in JSON Schema 2020-12, and a verifier must prove, before anything runs, that the output type of each step is assignable to the input type of the next. That is decidable only for a restricted subset of JSON Schema. Authors rarely write those schemas by hand: engines derive them from native types — Pydantic v2 in Python, Zod or TypeBox in TypeScript.

1. Which subset (the profile) keeps assignability decidable?
2. Do the schemas those libraries emit fit it, as emitted or after a mechanical normalisation step?
3. Can assignability be decided in practice, and where must the answer be conservative?
4. Which regular expressions behave the same in Python's `re` and in ECMA-262, so that `pattern` means one thing on every engine?

The outcome is drafted, normatively, in [`profiles/json-schema-profile.md`](../../profiles/json-schema-profile.md) with its meta-schema [`profiles/json-schema-profile.schema.json`](../../profiles/json-schema-profile.schema.json). This directory is the evidence.

## Contents

| Path | What |
| --- | --- |
| [`shapes.md`](shapes.md) | The 59 type shapes of the corpus. |
| [`pydantic_shapes.py`](pydantic_shapes.py), [`emit_pydantic.py`](emit_pydantic.py) | The shapes in Pydantic, and its emitter. |
| [`ts/`](ts) | The shapes in Zod and TypeBox, their emitter, and the ECMA-262 side of the regular-expression test. |
| [`corpus/`](corpus/README.md) | The emitted schemas, with the library versions. |
| [`regex_subset.py`](regex_subset.py) | Parser of the portable regular-expression subset and its translations to Python and ECMA-262. |
| [`profile_lint.py`](profile_lint.py) | Profile membership: the meta-schema plus the rules it cannot express. |
| [`normalise.py`](normalise.py) | Mechanical rewrites of emitted schemas into the profile. |
| [`corpus-report.md`](corpus-report.md) | Membership of the corpus, raw and normalised, per library and shape (generated). |
| [`automata.py`](automata.py) | Automata for pattern inclusion. |
| [`assignable.py`](assignable.py), [`assignability.md`](assignability.md) | The assignability check, and how it works. |
| [`pairs/`](pairs/README.md) | 253 schema pairs with expected verdicts. |
| [`instances.py`](instances.py), [`evidence.py`](evidence.py), [`pairs-report.md`](pairs-report.md) | Validation with the profile's meaning, instance generation, and sampled evidence (generated). |
| [`cross-emitter.md`](cross-emitter.md) | Assignability between the libraries' schemas of the same shape (generated). |
| [`tests/`](tests) | The tests, among them 41 hand-written out-of-profile schemas in [`tests/out-of-profile.yaml`](tests/out-of-profile.yaml). |

## How to run

Python 3.12 with [uv](https://docs.astral.sh/uv/), and Node.js 24 (which runs the TypeScript sources with type stripping).

```sh
cd spikes/schema-profile
./verify.sh                                  # every check; ends with ==> PASS or ==> FAIL
uv run python profile_lint.py SCHEMA.json    # is a schema in the profile?
uv run python normalise.py SCHEMA.json       # normalise an emitted schema
uv run python assignable.py SOURCE.json TARGET.json
```

`verify.sh` runs ruff, pyright and mypy (strict), pytest, `tsc` (strict, `noUncheckedIndexedAccess`) and a check that the TypeScript has no explicit `any`; then it re-runs the three emitters and the three report generators and fails unless their output is byte for byte what is committed.

## Results

**Emitted schemas against the profile** ([`corpus-report.md`](corpus-report.md)). Of 59 shapes:

| Library | In profile as emitted | After exact normalisation | Rejected | Inexpressible | With the approximate rule too |
| --- | --- | --- | --- | --- | --- |
| Pydantic 2.14.4 | 31 (52.5 %) | 55 (93.2 %) | 3 | 1 | 55 (93.2 %) |
| Zod 4.6.7 | 30 (50.8 %) | 55 (93.2 %) | 3 | 1 | 55 (93.2 %) |
| TypeBox 1.4.7 | 30 (50.8 %) | 53 (89.8 %) | 6 | 0 | 55 (93.2 %) |

The usable share roughly doubles with 17 exact rewrites, each of which keeps exactly the instances the emitted schema accepts. By far the most frequent is making an open object explicit (`additionalProperties: true`), needed by 25, 24 and 26 schemas: none of the libraries closes an object unless asked, because all three accept or strip unknown keys by default. The others: nullable unions into `type: [T, "null"]`, `oneOf` into `anyOf` for disjoint branches, Pydantic's OpenAPI `discriminator`, TypeBox's draft 7 tuples and `$id` references, Zod's `$ref: "#"`, allOf of open objects, unions of literals into `enum`, unrecognised formats (`binary`, `base64`). TypeBox's maps (`patternProperties: {"^.*$": …}`) are rejected: `.` does not match a line terminator, so the emitted schema leaves a key that contains one unconstrained, and no map of the profile accepts the same objects. The one approximate rule, off by default, would rewrite them into a map that constrains every key; the report counts the two schemas it would admit apart.

**Constructs that cannot be normalised**: a union of objects without a discriminator (all three libraries); patterns outside the portable subset (`\p{L}` from all three; lookahead in Zod's `duration`); `patternProperties` with a real key pattern and no `additionalProperties` (Pydantic, TypeBox), which leaves other keys unconstrained, and TypeBox's `^.*$`, which leaves keys with a line terminator unconstrained; and TypeBox's `Type.Rest` inside a tuple, which emits `type: "rest"`. Inexpressible: a tuple with a rest in Pydantic, a unique array in Zod. Separately, the report lists 13 places where the emitted schema does not say what the library validates — dropped refinements in all three, Pydantic's decimal places, offsets of times — which no profile check can see.

**Assignability** ([`assignability.md`](assignability.md), [`pairs-report.md`](pairs-report.md)): 253 pairs (137 true, 116 false, 8 of them conservative); the prototype agrees with every expected verdict, and every assertion keyword is in a true and a false pair. The property test draws at least 200 instances from the source of 128 of the 145 true or conservative pairs, and every instance of the other 17, whose sources have fewer (the report lists draws and distinct values per pair); it finds no counterexample; a counterexample was found by sampling for 108 of the 108 non-conservative false verdicts, and for none of the 8 conservative ones. The main conservative cases: formats are opaque (a format does not prove a pattern or a length), finite pattern languages are not enumerated, uniqueness is not derived from distinct tuple items, a map is never fitted into a closed record, and emptiness is decided only for numbers and lengths.

**Across libraries** ([`cross-emitter.md`](cross-emitter.md)): 258 of 314 ordered pairs of libraries over the same shape are assignable. The rest are mostly real differences (Zod bounds integers to the safe range; its date-time requires `Z`; Pydantic's `Decimal` accepts numbers), which an edge check across languages would report.

**Portable regular expressions.** The subset is literals, `.`, character classes with ASCII ranges, the escapes `\d \D \w \W \s \S` (ASCII meaning), `\t \n \v \f \r \xHH \uHHHH` and escaped syntax characters, groups `( )` and `(?: )`, alternation, the quantifiers `* + ? {m} {m,} {m,n}` and their lazy forms, and the anchors `^` and `$`. It leaves out Unicode property escapes, backreferences, lookaround, named groups, flags, word boundaries, dialect-specific escapes, `x{,n}`, lone `{ } ]`, empty classes and non-ASCII ranges. `pattern` is unanchored as in JSON Schema, and `^…$` is recommended. Natively the two engines still differ inside the subset, and the profile fixes one meaning: `$` is the end of the input (Python also matches before a final newline), `.` excludes `\n \r U+2028 U+2029` (Python excludes only `\n`), and `\d \w \s` are ASCII (Python's are Unicode; ECMA-262's `\s` is another Unicode set). A differential test against Node.js shows each native difference and that the two translations agree on every input tried.

## What remains unknown

- **The output side.** The corpus uses each library's input (validation) schema. For an edge, the producer's output schema is the source and the consumer's input schema the target; output schemas differ (defaults become required, Zod closes objects), and were not measured.
- **Portability of the verdict.** Two engines must give the same verdict on the same manifest, so the conservative cases are part of the contract: the profile must specify the algorithm, or at least its incompleteness, not leave it to each engine. The draft says so and leaves the rules for a later version.
- **Formats.** Whether to model the recognised formats as regular languages (which would remove most conservative cases between libraries) depends on agreeing on one grammar per format, and the libraries disagree (Zod's `date-time` requires `Z`, its email pattern is stricter than RFC 5321).
- **Integer bounds.** Zod's safe-integer bounds make Pydantic and TypeBox integers not assignable to Zod's. Whether the profile should define an integer as a safe integer, or engines should map native integers to a common range, is open.
- **The checker's own `pattern`.** When the spike was run, the repository's checker validated `pattern` with Python's `re` as written, which differs from the profile's meaning for `$`, `.`, `\d`, `\w` and `\s`. The checker has since taken the translation over, and checks the repository's schemas against the profile itself; see [`tools/README.md`](../../tools/README.md#the-type-profile).
- **Cross-file references** and the TypeScript side of the assignability check were not built; nothing in the algorithm depends on Python.
