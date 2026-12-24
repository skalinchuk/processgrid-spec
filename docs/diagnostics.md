# Diagnostics

How the specification reports mistakes, and how the parts that report them fit together. This chapter is explanatory and adds no requirement, except three sections, which are normative: [Diagnostics of a schema violation](#diagnostics-of-a-schema-violation), which fixes the diagnostics of a document that violates its schema, and [The diagnostic of an unmatched union](#the-diagnostic-of-an-unmatched-union) and [Quoting an expression](#quoting-an-expression), which define what one diagnostic carries. In these sections the key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. The format of a diagnostic, the meaning of its fields and the stability of codes are defined in [the conventions](conventions.md#diagnostics); the rules that diagnostics report are defined where the chapter on each area says.

## One format for every mistake

Every mistake that the specification can name, from a missing property to an expression that reads a step that may not have run, is reported in the same form: a [diagnostic](conventions.md#diagnostics) with a `code`, a `severity`, a `pointer` into the data of a document and, where it helps, a `source`, a `span`, `expected` and `actual` values and a suggested `fix`. The schema is [`diagnostic.schema.json`](../schemas/common/diagnostic.schema.json).

What is the same on every engine is the code, the severity and the location: `code`, `pointer`, `source` and, where it is given, `span`. A [validation case](../conformance/README.md#validation) compares exactly these. The wording of `message` and of `fix.description` is for people and may differ.

## Codes by area

A code is `PG`, a letter for the area and three digits. The areas, and where each defines its codes:

| Area | What it reports | Defined in | Reported by |
| --- | --- | --- | --- |
| `S` | A document that violates its schema; one code for each kind of violation. | [`schema-diagnostics.json`](../schemas/common/schema-diagnostics.json), with the locations in [Diagnostics of a schema violation](#diagnostics-of-a-schema-violation) | engines and the checker |
| `V` | A static rule beyond the schemas: references, types of edges, scopes, graphs, connections, secrets, effects, versions. | [Static validation](validation.md#the-catalogue) | engines |
| `X` | An expression: syntax, types, and errors of evaluation. | [The expression profile](../profiles/expression-cel.md#codes) | engines |
| `A` | A request to the control API that a host cannot carry out. | [The control API](../api/README.md#the-catalogue) | hosts of engines |
| `T`, `D`, `F`, `M`, `E`, `C`, `O` | Findings of the repository's checker about this repository: its environment, unreadable files, canonical form, schema files, examples, conformance cases, the control-API contract. | [`tools/README.md`](../tools/README.md#finding-codes) | the checker only |

The areas `R` (errors at run time) and `Z` (synthetic codes of examples and self-tests) are reserved ([Codes](conventions.md#codes)).

The codes of `S`, `V` and `X` are what an engine reports. A `V` or `X` diagnostic of severity `error` is found before anything runs, except the evaluation errors of the expression profile (`PGX301` to `PGX310`), which a run reports as the core error type [`expression-error`](../semantics/events.md#errors) with the code in its payload.

## The registry

[`schemas/common/diagnostic-codes.json`](../schemas/common/diagnostic-codes.json) lists every code of every area in one machine-readable file, with its title, its severity, whether an engine or only the checker reports it, and the chapter that defines it, and for a code of the control API the status of the response that reports it and, where the catalogue fixes it, the place it is reported at; its form is [`diagnostic-codes.schema.json`](../schemas/common/diagnostic-codes.schema.json). A program that explains a diagnostic to a person, or an agent that corrects a manifest, can look a code up there and follow the link to its rule.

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

## Diagnostics of a schema violation

A document that violates its schema — a manifest against the schema of its kind ([Reading and schema validity](validation.md#reading-and-schema-validity)), or any other document against the schema it is validated with — is reported with the codes of the area `S`. This section fixes which diagnostics a violation gives: the code of each and the value it points at. The diagnostics of a document under its schema MUST be exactly the pairs of `code` and `pointer` that the rules below give, each once and each of severity `error`, whatever the order of anything in the schema or the order in which a validator meets the failures. The sidecars of the [invalid examples](../examples/README.md) and the expectations of the validation cases that cite only codes of the area `S` are written by these rules.

### Failures

Validating a document against a schema under JSON Schema 2020-12 gives its **failures**. A failure is a keyword of a subschema that does not hold for a value, together with the value's **location**: the JSON pointer ([RFC 6901](https://www.rfc-editor.org/rfc/rfc6901)) of that value in the data of the document, the empty string for the root. The rules start from every failure of the document, not only the first that a validator finds. A subschema that is `false` fails for every value it is applied to; that failure has no keyword. A failure of a subschema applied by an applicator — `$ref`, `allOf`, `if` with `then` and `else`, `dependentSchemas`, `properties`, `patternProperties`, `additionalProperties` with a subschema, `prefixItems`, `items` with a subschema — is a failure of its own keyword at its own location, as if the subschema were written in place; the applicator itself is not a failure, except where the table below says so. What the subschemas of `if`, `not`, `contains`, `unevaluatedProperties` and `unevaluatedItems` do not hold for is not a failure of the document: the last four fail as keywords, and `if` never fails. `anyOf`, `oneOf` and `propertyNames` are not reported through their subschemas but by the rules of [Unions](#unions) and of the table.

### The code

[`schema-diagnostics.json`](../schemas/common/schema-diagnostics.json) maps a keyword to its code under `keywords` and names under `fallback` the code `PGS099`. A failure takes the code of its keyword, except where [the table of locations](#the-location) gives another. A keyword that `keywords` does not list, a subschema that is `false` where no row of that table names its keyword, and a `not` whose subschema is the empty schema `{}`, which is `false` written another way, take the fallback code.

### The location

| Failure | Code | Pointer |
| --- | --- | --- |
| `required` | `PGS001` | the object that lacks the property; two properties missing from one object are one diagnostic |
| `additionalProperties: false` | `PGS005` | each member of the object that neither `properties` nor `patternProperties` of the same schema object admits, one diagnostic for each member |
| `unevaluatedProperties`, whether `false` or a subschema that a member fails | `PGS005` | the object that has the member |
| `propertyNames`: any failure inside its subschema, at any depth, a union and `propertyNames: false` included | `PGS006` | the object that has the name |
| `minProperties`, `maxProperties`, `dependentRequired` | its code | the object |
| `items: false`, `unevaluatedItems` whether `false` or a subschema that an item fails, `contains`, `minContains`, `maxContains`, `minItems`, `maxItems`, `uniqueItems` | its code | the array |
| any other subschema that is `false`, such as `properties: {x: false}`, an item of `prefixItems` that is `false`, `then: false`, or `dependentSchemas: {x: false}` | `PGS099` | the value it forbids: the member `x`, the item, the value itself, and for `dependentSchemas` the object that has `x` |
| `oneOf` or `anyOf` | `PGS018`, `PGS019`, or the diagnostics of one branch | by [Unions](#unions) |
| every other keyword: `type`, `enum`, `const`, `minLength`, `maxLength`, `pattern`, `format`, `minimum`, `maximum`, `exclusiveMinimum`, `exclusiveMaximum`, `multipleOf`, `not` | its code | the value the keyword was applied to |

A value that fails several keywords has one diagnostic for each code: a string that is both too short and outside its pattern has `PGS013` and `PGS014` at the same pointer. Failures that give the same code at the same pointer are one diagnostic.

A schema with a `$ref` or `$dynamicRef` that cannot be resolved, or whose references lead on for ever without reaching a schema, does not decide the document: the document then has the one diagnostic `PGS021` at the root and no other. The schemas of this specification never do this; it concerns a schema that a document is validated with on request.

### Unions

A failing `oneOf` or `anyOf` is looked at branch by branch.

- The **own failures** of a branch are the failures inside the branch, reached through the applicators of [Failures](#failures); a `oneOf` or `anyOf` inside the branch is one own failure of its keyword, and the failures inside it are not the branch's own.
- A branch **includes** itself and, transitively, the target of each of its `$ref` and each member of each of its `allOf`. A branch **requires** a property that a `required` of a schema it includes lists. A branch **fixes** a property when a schema it includes has the property under `properties` and that property schema, or a schema the property schema includes in the same sense, has a `const` or an `enum`; the values it allows are those that every such `const` and `enum` allows. Nothing else is read: not `if`, `then`, `else`, `dependentSchemas`, `patternProperties`, a union inside the branch, a `$dynamicRef`, or a `$ref` that cannot be resolved.
- A **discriminator** of the union is a property that every branch of the union requires and fixes, where no value is allowed by two branches. Values are compared as JSON data: `1` and `1.0` are one value, `true` and `1` are two. Every branch counts, a branch for values that are not objects included, so a union with a branch for strings beside its object branches has no discriminator. A union reached through `$dynamicRef` has no discriminator.
- A branch is **ruled out** if its own failures include a `type` failure at the location of the union, that is of the value itself and not of a member or an item, or if the value is an object that has a discriminator of the union whose value the branch does not allow. Nothing else rules a branch out: a failing `const` or `enum` of a member that is not a discriminator does not.
- If exactly one branch is not ruled out, the diagnostics of the union are those of that branch's own failures, by every rule of this section, a union among them included: each failure is reported with its own code at its own location.
- Otherwise, when no branch or two or more branches are not ruled out, the union has one diagnostic: `PGS018` for `oneOf`, `PGS019` for `anyOf`, at the location of the value. An `anyOf` reported so at an object carries `expected` as [The diagnostic of an unmatched union](#the-diagnostic-of-an-unmatched-union) defines.
- A `oneOf` that fails because more than one branch holds has the one diagnostic `PGS018` at the location of the value.
- Inside the subschema of `propertyNames`, a union, like any other failure, is `PGS006` at the object.

The diagnostics of the document are those of all its failures together, each pair of code and pointer once.

### Worked examples

Each example gives a schema, an instance and its diagnostics.

A closed object: each member that `additionalProperties: false` does not admit is a diagnostic at the member, and a member that `patternProperties` admits is not one.

```json
{
  "schema": {
    "type": "object",
    "required": ["name"],
    "properties": {"name": {"type": "string"}},
    "patternProperties": {"^x-": {}},
    "additionalProperties": false
  },
  "instance": {"name": "centrifuge", "x-note": "kept", "risk": "high", "colour": "red"},
  "diagnostics": [
    {"code": "PGS005", "pointer": "/colour"},
    {"code": "PGS005", "pointer": "/risk"}
  ]
}
```

The same object closed with `unevaluatedProperties: false` instead has one diagnostic, at the object.

```json
{
  "schema": {
    "type": "object",
    "required": ["name"],
    "properties": {"name": {"type": "string"}},
    "unevaluatedProperties": false
  },
  "instance": {"name": "centrifuge", "risk": "high", "colour": "red"},
  "diagnostics": [
    {"code": "PGS005", "pointer": ""}
  ]
}
```

A key that `propertyNames` rejects has no location of its own: the diagnostic is at the object that has it, and two keys rejected, whichever keyword of `propertyNames` each fails, are one diagnostic. The values of the members are checked as usual.

```json
{
  "schema": {
    "type": "object",
    "properties": {
      "effects": {
        "type": "object",
        "propertyNames": {"pattern": "^[a-z-]+/[a-z.]+$", "maxLength": 24},
        "additionalProperties": {"type": "string"}
      }
    }
  },
  "instance": {
    "effects": {
      "lab/centrifuge.start": "Start a run.",
      "centrifuge": "Start a run.",
      "lab/centrifuge.start.at.speed": 3
    }
  },
  "diagnostics": [
    {"code": "PGS006", "pointer": "/effects"},
    {"code": "PGS002", "pointer": "/effects/lab~1centrifuge.start.at.speed"}
  ]
}
```

A value that fails two keywords has a diagnostic for each; two required properties missing from one object are one diagnostic.

```json
{
  "schema": {
    "type": "object",
    "required": ["code", "label", "unit"],
    "properties": {
      "code": {"type": "string", "minLength": 3, "pattern": "^[A-Z]+$"},
      "label": {"type": "string"},
      "unit": {"type": "string"}
    }
  },
  "instance": {"code": "a"},
  "diagnostics": [
    {"code": "PGS001", "pointer": ""},
    {"code": "PGS013", "pointer": "/code"},
    {"code": "PGS014", "pointer": "/code"}
  ]
}
```

A union without a discriminator: only a `type` failure of the value rules a branch out. For `timeout` the string branch is ruled out and the failure of the integer branch is reported; for `limit` both object branches remain, so the diagnostic is the union's, at the object, although the member `count` is wrong in one of them.

```json
{
  "schema": {
    "type": "object",
    "properties": {
      "timeout": {
        "anyOf": [
          {"type": "integer", "minimum": 1},
          {"type": "string", "pattern": "^[0-9]+s$"}
        ]
      },
      "limit": {
        "anyOf": [
          {
            "type": "object",
            "required": ["count"],
            "properties": {"count": {"type": "integer"}},
            "additionalProperties": false
          },
          {
            "type": "object",
            "required": ["share"],
            "properties": {"share": {"type": "number", "maximum": 1}},
            "additionalProperties": false
          }
        ]
      }
    }
  },
  "instance": {"timeout": 0, "limit": {"count": "ten"}},
  "diagnostics": [
    {"code": "PGS019", "pointer": "/limit"},
    {"code": "PGS016", "pointer": "/timeout"}
  ]
}
```

A discriminated union: `kind` is required and fixed by both branches, with no value in common, so `kind: a` rules the second branch out and the mistake inside the first is reported where it is.

```json
{
  "schema": {
    "oneOf": [
      {
        "type": "object",
        "required": ["kind"],
        "properties": {"kind": {"const": "a"}, "count": {"type": "integer"}}
      },
      {
        "type": "object",
        "required": ["kind"],
        "properties": {"kind": {"const": "b"}, "share": {"type": "number"}}
      }
    ]
  },
  "instance": {"kind": "a", "count": "ten"},
  "diagnostics": [
    {"code": "PGS002", "pointer": "/count"}
  ]
}
```

The same branches beside a branch for strings: the string branch requires nothing, so the union has no discriminator; only the string branch is ruled out, by `type`, and the diagnostic is the union's.

```json
{
  "schema": {
    "oneOf": [
      {"type": "string"},
      {
        "type": "object",
        "required": ["kind"],
        "properties": {"kind": {"const": "a"}, "count": {"type": "integer"}}
      },
      {
        "type": "object",
        "required": ["kind"],
        "properties": {"kind": {"const": "b"}, "share": {"type": "number"}}
      }
    ]
  },
  "instance": {"kind": "a", "count": "ten"},
  "diagnostics": [
    {"code": "PGS018", "pointer": ""}
  ]
}
```

## The diagnostic of an unmatched union

A discriminated union is told apart by one member, its **discriminator**: `type` of a trigger or of a schedule, `kind` of a step or of an implementation. When an object matches none of the branches because its discriminator is missing, has a value that no branch allows, or is written under another name, the diagnostic is `PGS019` at the object, by the rules of [Unions](#unions). A bare "does not match any of the alternatives" tells the author nothing they can act on, so the shape of its `expected` is fixed.

When an `anyOf` is reduced to `PGS019` at a value that is an object, and the branches of the `anyOf` that admit an object — those that a `type` failure of the value does not rule out — are two or more and have a discriminator, in the sense of [Unions](#unions) with only these branches counted:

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
