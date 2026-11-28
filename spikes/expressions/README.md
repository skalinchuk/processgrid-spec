# Spike: the expression language of manifests

**Question.** Which language should manifests use for the expressions inside `${ … }` — in step inputs, branch conditions, outputs, trigger mappings and wait conditions — given that most of them will be written by AI models? The expressions must be safe to evaluate unreviewed, checkable against the JSON Schemas of their inputs before they run, and easy to get right the first time. The working choice is a restricted profile of CEL; the fallbacks are JSONata and JMESPath.

This spike prepares the decision and a later benchmark of authoring by models. It contains:

- the draft profile, [`profiles/expression-cel.md`](../../profiles/expression-cel.md), with its grammar also in [`cel/grammar.ebnf`](cel/grammar.ebnf);
- an in-house prototype of the profile in Python: [parser](cel/parser.py), [type checker](cel/checker.py) against JSON Schemas, [evaluator](cel/evaluator.py), and the [`${ … }` embedding](common/embedding.py);
- adapters for JSONata and JMESPath over existing Python libraries, each with a names-only check against the schemas ([`jsonata/adapter.py`](jsonata/adapter.py), [`jmespath/adapter.py`](jmespath/adapter.py));
- a [survey](survey.md) of the libraries for the three languages in Python and TypeScript, with a line each for .NET and Java, and a [probe](typescript-probe/probe.mjs) of the TypeScript libraries;
- a set of 61 [intents](intents/README.md), each written in all three languages, which the tests run.

Nothing here is normative; see [`spikes/`](../README.md).

## How to run

```sh
spikes/expressions/verify.sh
```

It needs uv, Node.js and npm, and network access the first time to install the pinned packages. It runs ruff, pyright and mypy in strict mode, the tests, the report of the numbers below (`python -m expressions.common.report`) and the TypeScript probe, and ends with `==> PASS` or `==> FAIL`. The Python packages of the spike are named after the libraries they wrap, so the spike is run with its parent directory on the import path and never its own (`PYTHONSAFEPATH=1`); `verify.sh` sets this up.

Versions: Python 3.12; `jsonata-python` 0.7.2, `jmespath` 1.1.0, and, for the cross-check only, `cel-python` 0.5.0 and `common-expression-language` 0.10.0, all locked in [`uv.lock`](uv.lock); the TypeScript packages at the exact versions of [`typescript-probe/package.json`](typescript-probe/package.json); the CEL definition at cel-spec `v0.26.0`. All read on 2026-11-26.

## Results

### Expressiveness

| Language | Value intents expressed | Static errors reported before running | Intents it cannot satisfy |
| --- | --- | --- | --- |
| CEL (profile) | 49 of 55 | 6 of 6 | 6 |
| JSONata | 54 of 55 | 1 of 6 | 6 |
| JMESPath | 44 of 55 | 1 of 6 | 16 |

Every expression that a language has evaluates to its expected value in every case of its intent; an expression that is right for some of the inputs the schemas allow and wrong for others does not count. Every behaviour the profile is required to express has an intent and a CEL expression that passes. What each language cannot do, and what an author does instead, is in [the intents' README](intents/README.md#results).

### Static checking: can a wrong field name be reported before execution?

| Language | Python | TypeScript |
| --- | --- | --- |
| CEL | **Yes**, with the in-house checker: full types against the JSON Schemas, including optional, nullable, enumerated and union types; no existing library checks fields. | **Partly**: `@marcbachmann/cel-js` checks field names and types of declared schemas, but its schemas cannot say that a field is optional or nullable, so a JSON Schema has to be converted with loss; `@bufbuild/cel` does not export its checker. An in-house checker as in Python is realistic. |
| JSONata | **Partly**: no checker in the library; a names-only walk of the library's tree reports misspelt names in paths, predicates and constructors, not behind variables and lambdas, and no type errors. | **Partly**, the same way: the reference library exposes the same tree with positions. |
| JMESPath | **Partly**: as JSONata, on `jmespath.compile(…).parsed`, which has no positions, so names are located by searching the text. | **Partly**, the same way. |

The evidence is in [`tests/test_adapters.py`](tests/test_adapters.py), [`tests/test_mistakes.py`](tests/test_mistakes.py), [`tests/test_cel_cases.py`](tests/test_cel_cases.py) and [`typescript-probe/probe.mjs`](typescript-probe/probe.mjs). Only CEL reports the other five kinds of static error of the intents — a number compared with a string, a function on the wrong type, a value outside an enumeration, a field of the wrong variant of a union, an optional field read without a test — because only CEL has types.

### Mistakes from other languages

The profile catalogues 19 mistakes that authors carry over from JavaScript and Python (`PGX101`–`PGX119`: `===`, `?.`, `??`, `.length`, arrow functions, `and`, truthiness, `parseInt`, mixing `int` and `double`, hyphenated names…). The prototype recognises every one and offers the corrected manifest string as a replacement where the correction is certain; 40 cases in [`tests/test_mistakes.py`](tests/test_mistakes.py) check the code, the replacement and that the diagnostic is valid against [`diagnostic.schema.json`](../../schemas/common/diagnostic.schema.json). The equivalent traps of the other languages, found while writing the intents, are not diagnosed by anything: JSONata returns a single match of a filter as an object, not a list, unless the filter is wrapped in `[ ]`; in JMESPath a bare `null` is a field name and `!input.firstOrder` parses as `(!input).firstOrder`, and numbers must be written in backticks.

### Decimals and money

| Language | `0.1 + 0.2 == 0.3` | What works |
| --- | --- | --- |
| CEL | `false`: numbers are binary doubles | Integer minor units (`int` arithmetic is exact and overflow is an error). No rounding function in the profile. |
| JSONata | `false`: numbers are binary doubles | Integer minor units. `$round(a + b, 2) = 0.3` is `true`, but it is also `true` for `0.104 + 0.2`: rounding is exact only for amounts with at most two decimals. |
| JMESPath | no arithmetic; `sum([0.1, 0.2])` is `0.30000000000000004` | `sum` of integer minor units. |

None of the three has a decimal type. The profile recommends integer minor units; a decimal type is an open question.

### The cost of an in-house CEL

The prototype has 3,484 non-blank, non-comment lines, docstrings included: parser 690, checker 1,250, evaluator 439, the portable regular-expression subset 345 (a copy of the parser of the schema-profile spike), types and the JSON Schema mapping 296, run-time values (timestamps, durations, number formatting) 116, syntax tree and paths 134, entry points 214; plus 207 lines of diagnostics and embedding that any language needs. It was first written, with its tests, in one working session, with the profile as its specification; the numbers include the corrections made since. The checker is the bulk and the part no library provides; the parser and evaluator are routine. A port to TypeScript, .NET or Java is the same three pieces against the same profile and the same test tables, and looks realistic, provided that the test tables become conformance cases that every port runs. The names-only checks for JSONata and JMESPath cost about 100 lines each plus 96 shared, and are worth correspondingly less.

### Cross-check with CEL libraries

The prototype's values were compared with two CEL libraries for Python on all 132 value expressions of the test table and on the 47 CEL value intents. `cel-python` disagrees on 8 expressions and `common-expression-language` on 11, and on one intent; [`tests/test_reference.py`](tests/test_reference.py) records each with its reason. Most of them concern the text of `string(double)`, `string(timestamp)` and `string(duration)`, which CEL leaves to implementations and the profile fixes; the others are deviations of the libraries from CEL (cross-type numeric equality, `size()` counting bytes, error absorption in `exists`). None is a deviation of the profile from CEL.

### What argues for changing the profile

- **Numeric comparisons across `int` and `double`** (`input.temperature > 30`) are accepted by the profile, as the CEL runtime defines them, although the CEL checker rejects them. One library (`cel-python`) rejects them at run time. If engines are to reuse CEL libraries, this deviation needs a decision.
- **The missing functions** — case conversion, slicing, duplicate removal, a sum and merging — are five of the six intents CEL cannot satisfy; the sixth is exact decimal arithmetic. Case conversion, slicing and duplicate removal are in CEL's standard extension libraries, which the libraries implement unevenly; a sum and merging are in none. The greatest and least of a list are expressible, but only quadratically, and are in the math extension. The benchmark should show whether authors miss them.
- **Presence tests** are strict: reading an optional field needs `has()` first, and `has(a.b) && has(a.b.c) ? a.b.c : d` is long for a deep optional path. The optional types of CEL (`a.?b.?c.orValue(d)`) would be shorter, but they are an extension.
- **Positions**: the diagnostic format has no member for an offset inside a string, so the prototype writes the offset into the message. A member for it is proposed in the profile's open questions.

## What remains unknown

- How well models actually write each language: this spike only prepares the benchmark, with the intents as its corpus and the catalogue of mistakes as a list of what to look for.
- Whether `@marcbachmann/cel-js`, or a converter plus additional rules, can carry the full checker in TypeScript, or whether a port of the in-house checker is needed there too.
- The behaviour of the .NET CEL library, whose static checking was not examined.
- Whether the portable subset of regular expressions, which the profile takes from the type profile, is interpreted identically by the regular-expression engines of the four target platforms. The prototype carries a copy of the parser and the Python translation of the [schema-profile spike](../schema-profile/README.md), and the tests of both spikes read one list of patterns, [`regex-subset-cases.yaml`](../regex-subset-cases.yaml); the ECMA-262 side is tested in the schema-profile spike only, and the .NET and Java engines not at all.
- The cost model of evaluation beyond the limit on visited elements.
- Whether a decimal type is needed, or integer minor units suffice for the processes the specification targets.
