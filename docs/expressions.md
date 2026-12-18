# Expressions in manifests

How expressions are used in manifests: where they may appear in each kind, what each position can read, whole values, templates and plain paths, how a diagnostic points into an expression, and the limits. This chapter is explanatory and adds no requirement. The language itself — syntax, types, functions, evaluation and diagnostic codes — is defined by the [expression profile](../profiles/expression-cel.md), a restricted subset of CEL; which variables exist at a place is defined by [`scope`](validation.md#scope-introspection) in the chapter on static validation; and which members may hold an expression is defined by the schema of each kind.

The examples come from the laboratory of the other chapters.

## Contents

- [Three kinds of string](#three-kinds-of-string)
- [Where expressions appear](#where-expressions-appear)
- [What a position can read](#what-a-position-can-read)
- [Optional fields and absent values](#optional-fields-and-absent-values)
- [The type a position requires](#the-type-a-position-requires)
- [Diagnostics inside an expression](#diagnostics-inside-an-expression)
- [Limits](#limits)

## Three kinds of string

A string of a manifest is one of three things ([Embedding in manifests](../profiles/expression-cel.md#embedding-in-manifests)):

| String | Kind | Value |
| --- | --- | --- |
| `${ steps.weigh.output }` | a **whole value** | the value of the expression, of its own type: here an object |
| `${ steps.weigh.output.grams > 0.5 }` | a whole value | a boolean |
| `Sample ${ input.sampleId } weighs ${ steps.weigh.output.grams } g` | a **template** | a string: the text, with the value of each expression written in its place |
| `Write $${ x } literally` | a literal, with the escape `$${` | the string `Write ${ x } literally` |
| `ready for analysis` | a literal | itself |

A string that holds an expression is quoted in YAML when it contains `: ` or ` #`, or is written inside a YAML flow collection: `when: "${ input.urgent ? 'high' : 'normal' }"`, `output: "${ {'vialId': input.vialId} }"`, `label: "${ 'vial #' + input.vialId }"`. Without the quotes the `: ` of a conditional or a map literal ends the YAML scalar and the file cannot be read, and a ` #` starts a YAML comment that cuts the expression off, leaving a `${` without its `}` (`PGX007`) ([Quoting expressions](manifests/common.md#reading-a-manifest)).

A template interpolates strings, integers, numbers, booleans and values of a string enumeration only; an object or a list in a template is a static error (`PGX216`), and is converted explicitly where a conversion exists. A number is written as [`string(double)`](../profiles/expression-cel.md#conversions) writes it, in the form of ECMAScript and RFC 8785, so that a template gives the same text on every engine: `0.5`, `100`, `1e+21`.

A **plain path** is a whole value that only names a variable and selects fields and literal indexes: `${ input.sampleId }`, `${ steps.weigh.output }`, `${ input.aliquots[0] }`. Its type is the schema of the place it reads, unchanged, `format`, `pattern` and bounds included; that is the type that the [edge rule](validation.md#type-check-of-every-edge) compares with the schema that receives it. The type of any other expression is the [schema of the expression](../profiles/expression-cel.md#the-schema-of-an-expression): a list produced by `filter` keeps the schema of its items, one produced by `map` the `minItems` and `maxItems` of the list it goes through, `size()` is an integer with `minimum: 0`, and a computed result carries no bounds: `${ steps.weigh.output.grams * 2.0 }` is a `number`, whatever bounds `grams` has. A path that goes through a discriminated union into a field of its variants reads a place in each variant, not one place, and has the schema of its CEL type too ([Plain paths](../profiles/expression-cel.md#plain-paths)). A nullable result has a schema that admits `null`: `${ input.retained ? input.stage : null }`, with `stage` a string enumeration, has `null` both in its `type` and in its `enum` ([From CEL values and types back to JSON](../profiles/expression-cel.md#from-cel-values-and-types-back-to-json)).

## Where expressions appear

The positions below may hold expressions; every other string of a manifest is literal, `${` included. The schema of each kind is the definition.

| Kind | Position | Form |
| --- | --- | --- |
| `Process` | `initialState` | a value: JSON data whose strings may be expressions |
| | the `with` of a `skill`, `agent` or `subprocess` step | a value |
| | the `when` of a case of a `branch` step | a whole value |
| | the `items` of a `map` step | a whole value |
| | the `timestamp` and the `condition` of a `wait` step | a whole value |
| | the `title` and the `instructions` of a `human` step | a template, or a whole value of a type that a template can embed |
| | an assignee of a `human` step, and of an escalation | a whole value, or a literal `user:` or `group:` name |
| | the `answer` of an `onTimeout` | a value |
| | the values of `assign` of a `set` step | a value |
| | the `output` of an `end` step | a value |
| | the `message` and the `payload` of a failure, in an `end` or an `onError` | as for a `title`; a value |
| `Skill` | the `with` of an element of a composite skill | a whole value, or a value |
| | the `result` of a composite skill | a whole value |
| | the values of `variables` of a prompt implementation | a whole value, a template or a literal |
| `Trigger` | `input` | a value |
| | `filter` | a whole value |
| | the `condition`, and the `with` of the `source`, of a `condition` trigger | a whole value; a value |

`Agent`, `Connection`, `Environment`, `Package`, `EvalSuite` and `Policy` hold no expressions: the `configuration` of a connection, in particular, is literal data. A prompt template is not a manifest string either: its placeholders are `{{ name }}`, and `${` in it is text ([Prompt](manifests/skill.md#prompt)).

## What a position can read

The variables of an expression depend on where it is written. [`scope`](validation.md#scope-introspection) gives them exactly, with their types and a worked example; in summary:

| Variable | Where it exists | What it is |
| --- | --- | --- |
| `input` | in a process, a composite skill and a prompt implementation | the input of the run, or of the skill |
| `state` | in a process with a state type, except in `initialState` | the state of the run when the expression is evaluated |
| `steps.<id>.output` | in a process, for every step certain to have completed with an output on every path to the place; in a composite skill, for every element listed before | the output of that step |
| `steps.<id>.error` | in a process, where the run is certain to have arrived through the `onError` of the step *id*: the step `onError` routes to, and the steps that only it leads to; and in the failure of an `onError` | the typed failure of that step, with `type`, `message` and `payload` |
| the name in `as`, `item` by default | inside the body of a `map`, and of every map inside it | the current item |
| `trigger` | in a trigger, and nowhere else | the context of the event that fired |

Reading a step that is not certain to have completed is reported as [PGV025](validation.md#pgv025), and reading a failure that is not known at the place as [PGV026](validation.md#pgv026); reading a variable that does not exist at the place is `PGX201`. Step identifiers are lower camelCase, so `steps.<id>` always parses; `steps.weigh-sample` reads as a subtraction, and `PGX119` names the fix `steps.weighSample`.

```yaml
steps:
  weigh:
    kind: skill
    uses: weigh-sample@^1.2
    with:
      sampleId: ${ input.sampleId }
    next: classify
    onError: reweigh
  reweigh:
    kind: human
    title: "Weighing failed: ${ steps.weigh.error.type }. Weigh ${ input.sampleId } by hand."
    form: {type: object, properties: {grams: {type: number, minimum: 0}}, required: [grams], additionalProperties: false}
    assignees: [group:lab-technicians]
    next: classify
  classify:
    kind: branch
    cases:
      - when: ${ input.priority == 'urgent' }
        next: fastTrack
    default: queue
```

In `reweigh`, `steps.weigh.error` is known and `steps.weigh.output` is not. In `classify`, neither is: one path arrives with the output of `weigh`, the other with its failure.

## Optional fields and absent values

A field that the schema does not require may be absent, and reading an absent field is an error. The profile therefore requires a presence test with `has()` before an optional field is read (`PGX205`), and the test narrows the field through `&&`, `||` and `?:`:

```yaml
note: ${ has(input.remark) ? input.remark : 'none' }
urgent: ${ has(input.flags) && 'urgent' in input.flags }
```

One form needs no test: a plain path to an optional field written as the value of a member of an object. When the field is absent, the value is **absent** and the member is left out, so an optional input of a step stays absent when its source is:

```yaml
with:
  sampleId: ${ input.sampleId }
  remark: ${ input.remark }    # left out of the input when input.remark is absent
```

Where the value is not a member of an object — an item of a list, a whole `with` or `output` — the test is still required ([Plain paths](../profiles/expression-cel.md#plain-paths)).

## The type a position requires

A position either has a type of its own or receives a value of another manifest's type:

- a condition — the `when` of a case, a `wait` condition, a trigger's `filter` — is a `bool`; the `items` of a map a list; a wait `timestamp` a timestamp; an assignee a string; a `title`, `instructions` or a `message` that is a whole value a string, a number, a boolean or a value of a string enumeration. A whole value of another type is [PGV023](validation.md#pgv023);
- a value passed on — the `with` of a step, the `output` of an `end`, an assignment of a `set` step, `initialState` — has the [type of the value](validation.md#the-type-of-a-value), which is compared with the type that receives it by [assignability](../profiles/assignability.md) ([PGV021](validation.md#pgv021)).

## Diagnostics inside an expression

A diagnostic about an expression points at the manifest string that holds it with `pointer`, and at the part of the string with `span`: code points counted from zero at the start of the string, `${` and the text of a template included ([Positions inside expressions](diagnostics.md#positions-inside-expressions)). Its code is of the area `X`, or one of the static rules of [Expressions and scope](validation.md#expressions-and-scope). When the correction is certain, `fix.replacement` gives the whole corrected string.

## Limits

An expression has at most 4,096 code points and is nested at most 32 deep, counted in the nodes of its syntax tree: each operator, call, selection, index, literal and variable is one level, parentheses are none, and a chain of binary operators such as `a || b || c` nests one level per operator. These limits are fixed, not minimums: an expression beyond them is rejected on every engine (`PGX005`), so that every engine accepts the same manifests ([Limits](../profiles/expression-cel.md#limits)). An expression cannot loop, read a clock, perform input or output or reach anything but its variables; the list macros visit each element once, and a map's keys in ascending order of their code points.
