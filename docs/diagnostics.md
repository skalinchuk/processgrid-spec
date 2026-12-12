# Diagnostics

How the specification reports mistakes, and how the parts that report them fit together. This chapter is explanatory and adds no requirement, except two sections that define what one diagnostic carries: [The diagnostic of an unmatched union](#the-diagnostic-of-an-unmatched-union) and [Quoting an expression](#quoting-an-expression). The format of a diagnostic, the meaning of its fields and the stability of codes are defined in [the conventions](conventions.md#diagnostics); the rules that diagnostics report are defined where the chapter on each area says.

## One format for every mistake

Every mistake that the specification can name, from a missing property to an expression that reads a step that may not have run, is reported in the same form: a [diagnostic](conventions.md#diagnostics) with a `code`, a `severity`, a `pointer` into the data of a document and, where it helps, a `source`, a `span`, `expected` and `actual` values and a suggested `fix`. The schema is [`diagnostic.schema.json`](../schemas/common/diagnostic.schema.json).

What is the same on every engine is the code, the severity and the location: `code`, `pointer`, `source` and, where it is given, `span`. A [validation case](../conformance/README.md#validation) compares exactly these. The wording of `message` and of `fix.description` is for people and may differ.

## Codes by area

A code is `PG`, a letter for the area and three digits. The areas, and where each defines its codes:

| Area | What it reports | Defined in | Reported by |
| --- | --- | --- | --- |
| `S` | A document that violates its schema; one code for each kind of violation. | [`schema-diagnostics.json`](../schemas/common/schema-diagnostics.json), with the locations in [`tools/README.md`](../tools/README.md#diagnostics-of-a-schema-violation) | engines and the checker |
| `V` | A static rule beyond the schemas: references, types of edges, scopes, graphs, connections, secrets, effects, versions. | [Static validation](validation.md#the-catalogue) | engines |
| `X` | An expression: syntax, types, and errors of evaluation. | [The expression profile](../profiles/expression-cel.md#codes) | engines |
| `T`, `D`, `F`, `M`, `E`, `C` | Findings of the repository's checker about this repository: its environment, unreadable files, canonical form, schema files, examples, conformance cases. | [`tools/README.md`](../tools/README.md#finding-codes) | the checker only |

The areas `R` (errors at run time) and `Z` (synthetic codes of examples and self-tests) are reserved ([Codes](conventions.md#codes)).

The codes of `S`, `V` and `X` are what an engine reports. A `V` or `X` diagnostic of severity `error` is found before anything runs, except the evaluation errors of the expression profile (`PGX301` to `PGX310`), which a run reports as the core error type [`expression-error`](../semantics/events.md#errors) with the code in its payload.

## The registry

[`schemas/common/diagnostic-codes.json`](../schemas/common/diagnostic-codes.json) lists every code of every area in one machine-readable file, with its title, its severity, whether an engine or only the checker reports it, and the chapter that defines it; its form is [`diagnostic-codes.schema.json`](../schemas/common/diagnostic-codes.schema.json). A program that explains a diagnostic to a person, or an agent that corrects a manifest, can look a code up there and follow the link to its rule.

The registry follows the chapters: where they disagree, the chapter that defines the code is right. A test of the repository keeps them together: every code in the registry is unique, is in the chapter it names, and every code mentioned in the documentation, the schemas, the examples and their sidecars, the conformance cases or the checker is in the registry.

## Messages and fixes

Each rule of [static validation](validation.md#the-catalogue) gives a template of its message and of its fix. A template is an English sentence in which a name in braces, such as `{name}` or `{candidates}`, stands for a value of the case at hand: the name that was not found, the names that were. An engine fills the template in, or writes its own sentence that says the same; either is a correct `message`.

A fix is offered in two strengths, as [Suggested fixes](conventions.md#suggested-fixes) defines:

- a **description** alone, when the correction needs a decision of the author, such as which of two types to change;
- a **replacement** besides, when one correction is the one a careful author would most probably make: the closest existing step identifier for a misspelt `next`, `model.invoke` added to the effects of a prompt skill. A program can apply it, and checks the document again afterwards.

The templates of the area `X` are the examples in [Mistakes carried over from other languages](../profiles/expression-cel.md#mistakes-carried-over-from-other-languages) and the table of [codes](../profiles/expression-cel.md#codes) of the expression profile; their replacements always give the whole corrected manifest string.

## Positions inside expressions

An expression lives in a string of a manifest, so `pointer` names that string: `/spec/steps/review/cases/0/when`. Where the mistake is one part of the string, `span` names it, as code points counted from zero at the start of the string, start included and end excluded ([`span`](conventions.md#fields)).

```json
{
  "code": "PGX202",
  "severity": "error",
  "pointer": "/spec/steps/review/cases/0/when",
  "span": {"start": 22, "end": 27},
  "message": "The field 'grmas' does not exist on steps.weigh.output; did you mean 'grams'?",
  "expected": ["grams", "sampleId"],
  "actual": "grmas",
  "fix": {
    "description": "Replace 'grmas' with 'grams'.",
    "replacement": {
      "pointer": "/spec/steps/review/cases/0/when",
      "value": "${ steps.weigh.output.grams > 0.5 }"
    }
  }
}
```

The positions count the string as data, `${` and the surrounding text of a template included, so a span is the same whether the manifest was written in YAML or in JSON. The same member serves the other strings with an inner structure: a version range in a reference, a field of a `cron` expression, a placeholder in an inline prompt template.

## The diagnostic of an unmatched union

A discriminated union is told apart by one member, its **discriminator**: `type` of a trigger or of a schedule, `kind` of a step or of an implementation. When an object matches none of the branches because its discriminator is missing, has a value that no branch allows, or is written under another name, the diagnostic is `PGS019` at the object, by the reduction rules in [`tools/README.md`](../tools/README.md#diagnostics-of-a-schema-violation). A bare "does not match any of the alternatives" tells the author nothing they can act on, so the shape of its `expected` is fixed.

When an `anyOf` is reduced to `PGS019` at a value that is an object, and the branches of the `anyOf` that admit an object — those that a `type` failure of the value does not rule out — are two or more and have a discriminator in the sense of the reduction rules:

- the diagnostic MUST carry `expected`, a string: the name of the discriminator, `: one of `, and the values that the branches allow it, separated by `, `. A value that is a string is written as it is; any other value as its JSON text. The values are in ascending order of their Unicode code points, so that the string does not depend on the order of the branches. If the branches have more than one discriminator, the first in that order is named. For a schedule: `"type: one of cron, interval, once"`.
- when the object has another member, not an object or an array, whose value is one of those values — the discriminator written under another name, such as `kind: cron` for `type: cron` — the `message` MUST say that this member is not the discriminator and name the discriminator, and the diagnostic MUST carry a `fix` that says to write the member under the name of the discriminator. When the object has no discriminator member, the fix carries a `replacement` of the object with that member renamed. When there are several such members, the first in code point order is named.

A [validation case](../conformance/README.md#the-expected-member-of-a-diagnostic) can state this `expected`, and a runner compares it. In every other situation the shape of `expected` of an `S` code is not fixed.

```json
{
  "code": "PGS019",
  "severity": "error",
  "pointer": "/spec/schedule",
  "message": "The discriminator 'type' is missing; it must be one of cron, interval, once; 'kind' is not the discriminator, 'type' is.",
  "expected": "type: one of cron, interval, once",
  "fix": {
    "description": "Write 'kind' as 'type': the union is told apart by 'type'.",
    "replacement": {
      "pointer": "/spec/schedule",
      "value": {"type": "cron", "cron": "30 2 * * 1-5"}
    }
  }
}
```

## Quoting an expression

The most common reason that a YAML manifest cannot be read at all is an expression written without quotes: the `: ` of a conditional or of a map literal ends the plain scalar, and an expression inside a flow collection breaks the collection ([Quoting expressions](manifests/common.md#reading-a-manifest)). The YAML error that results names a mapping or a flow collection, not the expression, so the fix of this diagnostic is defined here. An unquoted ` #` does not stop the file from being read: YAML takes the rest of the line as a comment, and the expression that is cut off is a `${` without its closing `}`, reported as [`PGX007`](../profiles/expression-cel.md#codes) at the string; no fix is defined for that case.

When a file of manifests cannot be parsed as YAML ([PGV001](validation.md#pgv001)) and the line on which the YAML parser reports the error holds `${`, the diagnostic MUST carry a `fix` whose `description` says to quote the string that holds the expression on that line, and names the line. It carries no `replacement`: the document has no data that a pointer could address. When the line holds no `${`, the fix MUST NOT say to quote an expression; the fix of `PGV001` then stays the one its rule gives.

```json
{
  "code": "PGV001",
  "severity": "error",
  "pointer": "",
  "source": "processes/prioritise-vial.yaml",
  "message": "The file is not one YAML document: mapping values are not allowed here (line 24, column 48).",
  "fix": {
    "description": "Quote the string that holds the expression on line 24: write \"${ input.urgent ? 'high' : 'normal' }\" between double quotes."
  }
}
```

## Where a diagnostic points

A diagnostic points at the most specific value the rule is about ([`pointer`](conventions.md#fields)); for a rule of static validation the catalogue says which value that is. A rule about two manifests — a duplicate identity, a policy that names an environment another policy names — is reported in each manifest it concerns, each diagnostic with its own `source`. A rule that needs an environment and is about a manifest running in it, such as an effect the environment does not permit, is reported in the environment, at the channel pointer through which the manifest runs there.
