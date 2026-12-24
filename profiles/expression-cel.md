# Expression profile: restricted CEL

This profile is the normative expression language of manifests: it binds manifests and engines. The key words MUST, MUST NOT, SHOULD, SHOULD NOT and MAY are used as described in [the conventions](../docs/conventions.md#normative-language). How expressions are used in each kind of manifest is explained in [Expressions in manifests](../docs/expressions.md).

This profile defines the language of the expressions that a manifest holds inside `${ … }`: in step inputs, branch conditions, outputs, trigger input mappings and wait conditions. It is a restricted subset of the Common Expression Language (CEL), chosen so that an expression:

1. is safe to evaluate without review: it cannot loop, perform input or output, read a clock or reach anything outside the values it is given;
2. can be checked before it runs: every expression is type-checked against the JSON Schemas of the values it reads, and every mistake that the checker can find is reported as a [diagnostic](../docs/conventions.md#diagnostics);
3. has a small surface, so that an author, human or model, has few ways to get it wrong, and the diagnostics of the mistakes that authors make most often name the correction.

The language identifier of this profile, for the `given.language` of an [expression case](../conformance/README.md#expression), is `cel`.

## Contents

- [Base definition](#base-definition)
- [Relationship to CEL](#relationship-to-cel)
- [Embedding in manifests](#embedding-in-manifests)
- [Syntax](#syntax)
- [Types](#types)
- [Scopes](#scopes)
- [Typing rules](#typing-rules)
- [Operators, functions and macros](#operators-functions-and-macros)
- [What is removed from CEL](#what-is-removed-from-cel)
- [Evaluation](#evaluation)
- [Numbers, decimals and money](#numbers-decimals-and-money)
- [Diagnostics](#diagnostics)
- [Mistakes carried over from other languages](#mistakes-carried-over-from-other-languages)
- [Limits](#limits)
- [Idioms](#idioms)

## Base definition

The base of this profile is the CEL language definition, `doc/langdef.md` of the cel-spec repository, at tag `v0.26.0`, commit `21ec6f4e52e8d694687ff9ed7408d3eccbb955d7`, read on 2026-11-26: <https://github.com/cel-expr/cel-spec/blob/21ec6f4e52e8d694687ff9ed7408d3eccbb955d7/doc/langdef.md>. Quotations of it in this profile are marked as such. "CEL" below means that definition; "standard CEL" means CEL with its standard definitions and macros and without extension libraries; "the extensions" means the functions of the standard extension libraries of CEL that this profile adopts, [`lowerAscii`, `upperAscii`, `slice`, `distinct`, `math.greatest` and `math.least`](#functions-of-the-extension-libraries), as the cel-go repository defines them in its packages `ext` (strings, lists and math), at tag `v0.26.0`.

Where this profile does not say otherwise, an expression means what it means in CEL.

## Relationship to CEL

The profile is a subset of CEL in this precise sense:

- Every expression that this profile accepts is a valid CEL expression, with the extensions.
- Evaluating an accepted expression under this profile yields the same value as evaluating it with a runtime that conforms to CEL and implements the extensions, with the values of the scopes mapped to CEL values as described in [Types](#types), or the same error.

There are exactly two deliberate deviations from CEL, both below: the checker allows comparing an `int` with a `double`, which the CEL checker rejects (the value is the one CEL's runtime defines; arithmetic still does not mix them, `PGX115`), and `matches` follows the meaning of the type profile's regular expressions, which differs from RE2's for `.` and `\s` ([Patterns](#patterns)).

The type checker of this profile is stricter than the CEL type checker, and in one respect more permissive:

- **Stricter.** It rejects expressions that CEL accepts: everything listed in [What is removed from CEL](#what-is-removed-from-cel); reads of fields that may be absent or null without a test ([narrowing](#narrowing)); comparisons with a string that the schema's `enum` does not allow; conditions that are not of type `bool`.
- **More precise.** A map literal whose keys are all string literals has an [object type](#types) with one field per key, where the CEL checker would assign `map(string, dyn)`. A value whose schema is a discriminated union has a [union type](#types).
- **More permissive.** The relational operators accept one operand of type `int` and the other of type `double` (`input.amount > 100` where `amount` is a `number`). The CEL checker requires both operands to have the same type, but the CEL runtime defines these comparisons ("numeric comparisons across type are supported at runtime", CEL, Comparison Operators), so the value is the same on every conforming runtime. Arithmetic does not mix `int` and `double`; CEL has no such overloads at run time either.

An engine MAY therefore evaluate an expression that this profile has accepted with an existing CEL runtime, provided that the runtime conforms to CEL for the operations the profile keeps. It MUST NOT use the CEL type checker in place of the checker of this profile.

## Embedding in manifests

A manifest holds expressions in string values. A string value is one of three things:

- **A whole value**: the string begins with `${`, ends with `}` and is exactly one embedded expression, with nothing before or after it. For example `"${ input.order }"` or `"${ steps.checkout.output.status == 'active' }"`. The value of the manifest field is the value of the expression, of whatever type the expression has: a whole value can be an object, a list, a number or a boolean, not only a string.
- **A template**: the string contains `${` but is not a whole value. For example `"Loan renewed for ${ input.memberId }"`. The value is a string: the text outside the embedded expressions, with the value of each embedded expression converted to a string and put in its place.
- **A literal**: the string contains no `${`. Its value is the string itself.

The grammar is in [Syntax](#embedding). The rules:

- The expression of an embedded `${ … }` ends at the first `}` that is outside a string literal and is not the closing brace of a `{` opened inside the expression. `"${ {'a': 1}.a }"` is one whole value. A `${` without its closing `}` is a syntax error (`PGX007`).
- `$${` stands for the literal text `${` and does not begin an expression. No other escape exists; a `$` that is not followed by `{` is ordinary text.
- Whitespace inside `${ … }` around the expression is insignificant. Whitespace outside it is text: `" ${ input.n }"` is a template, not a whole value.
- In a template, each embedded expression MUST have one of the types `string`, `int`, `double`, `bool` or a string [enumeration](#types). A value of type `int` or `bool` is converted as by `string(x)`, a `double` as described in [`string(double)`](#conversions), in the number form of ECMAScript and RFC 8785. An embedded expression of any other type is a type error (`PGX216`): objects and lists are never interpolated, and `null`, timestamps and durations are converted explicitly with `string(…)` where a conversion exists.
- A field whose schema requires a type other than string, such as a boolean condition `when`, MUST hold a whole value. Whether a manifest field may hold an expression at all is defined by the schema of its kind, not by this profile.

### Plain paths

A **plain path** is an expression that consists only of the name of a scope followed by field selections and indexes with literal keys: `input.text`, `steps.checkout.output`, `input.items[0].sku`, `state.rates['EUR']`. The grammar is `PlainPath` in [Embedding](#embedding).

A plain path is an ordinary expression and is checked and evaluated like any other. In addition:

- The type of a plain path is the JSON Schema of the location it addresses, taken unchanged from the schema of the scope, keywords such as `enum`, `format`, `minimum` and `description` included; this is the type that a verifier compares with the schema of the field that receives the value. The type of any other expression is given by [The schema of an expression](#the-schema-of-an-expression).
- **Through a union.** A plain path that selects a field of a value of a [union type](#types), such as `input.payment.method` where `payment` is a discriminated union, does not address one location: the field has a schema in each variant, and the schemas may differ in their constraints and annotations. The type of such a path is the JSON Schema of its profile type, as for any other expression. For the tag of the union this is the string enumeration of the tags, `{type: string, enum: [card, bank, voucher]}`; for a field of every variant with one and the same profile type, it is the schema of that type: `{type: string}` for a string field whose `maxLength` differs between the variants. A plain path that ends at the union itself, `input.payment`, addresses one location and keeps its schema.
- An engine MAY evaluate a plain path without a CEL implementation, by following the path through the data. It MUST report the same diagnostics as for any other expression.
- **Absent values.** A plain path that is a whole value and is the value of a member of an object in a manifest MAY read a field that may be absent without a presence test: the exception to [`PGX205`](#names-fields-and-indexes). When a field on the path is absent, the value is **absent**, and the member that holds the whole value is left out of the object, as if it had not been written. Everywhere else — a plain path that is the whole of a position, an item of a list, a part of a larger expression — reading a field that may be absent requires a presence test (`PGX205`). A nullable field is not absent when it is `null`: its value is `null`.

## Syntax

### Grammar

The grammar uses the notation of CEL: `|` separates alternatives, `[ ]` encloses an optional part, `{ }` a part repeated zero or more times and `( )` groups. The same grammar is in the spike's [`grammar.ebnf`](../spikes/expressions/cel/grammar.ebnf), which is informative.

```text
Expr           = ConditionalOr [ "?" ConditionalOr ":" Expr ] ;
ConditionalOr  = ConditionalAnd { "||" ConditionalAnd } ;
ConditionalAnd = Relation { "&&" Relation } ;
Relation       = Addition [ Relop Addition ] ;
Relop          = "<" | "<=" | ">=" | ">" | "==" | "!=" | "in" ;
Addition       = Multiplication { ( "+" | "-" ) Multiplication } ;
Multiplication = Unary { ( "*" | "/" | "%" ) Unary } ;
Unary          = Member
               | "!" { "!" } Member
               | "-" { "-" } Member
               ;
Member         = Primary { Selection } ;
Selection      = "." SELECTOR [ "(" [ ExprList ] ")" ]
               | "[" Expr "]"
               ;
Primary        = IDENT [ "(" [ ExprList ] ")" ]
               | "(" Expr ")"
               | "[" [ ExprList [ "," ] ] "]"
               | "{" [ MapInits [ "," ] ] "}"
               | LITERAL
               ;
ExprList       = Expr { "," Expr } ;
MapInits       = Expr ":" Expr { "," Expr ":" Expr } ;
```

The binary operators associate to the left, `?:` to the right. Precedence, from the tightest: selection, indexing and call; unary `!` and `-`; `*`, `/`, `%`; `+`, `-`; the relations; `&&`; `||`; `?:`. This is the precedence of CEL.

One difference from CEL is visible in the grammar: a `Relation` has at most one relational operator. `a < b < c` and `a == b == c` are syntax errors (`PGX116`). In CEL they parse, as `(a < b) < c`, and are almost never what was meant.

### Lexis

In the lexical rules `[a-z]` is a character range, `*` means zero or more, `+` one or more, `?` zero or one, and `~` any character except the one named.

```text
IDENT          ::= SELECTOR - RESERVED
SELECTOR       ::= [_a-zA-Z][_a-zA-Z0-9]* - KEYWORD
LITERAL        ::= INT_LIT | FLOAT_LIT | STRING_LIT | BOOL_LIT | NULL_LIT
INT_LIT        ::= DIGIT+
FLOAT_LIT      ::= DIGIT* "." DIGIT+ EXPONENT? | DIGIT+ EXPONENT
DIGIT          ::= [0-9]
EXPONENT       ::= [eE] [+-]? DIGIT+
STRING_LIT     ::= [rR]? ( '"' ~( '"' | CR | LF )* '"' | "'" ~( "'" | CR | LF )* "'" )
ESCAPE         ::= "\" ( "\" | "'" | '"' | "n" | "r" | "t" ) | "\u" HEXDIGIT{4}
HEXDIGIT       ::= [0-9a-fA-F]
BOOL_LIT       ::= "true" | "false"
NULL_LIT       ::= "null"
KEYWORD        ::= BOOL_LIT | NULL_LIT | "in"
RESERVED       ::= "as" | "break" | "const" | "continue" | "else" | "for" | "function"
                 | "if" | "import" | "let" | "loop" | "package" | "namespace"
                 | "return" | "var" | "void" | "while"
WHITESPACE     ::= [\t\n\r ]+
```

- A string without the `r` or `R` prefix interprets the escapes in `ESCAPE`; any other backslash sequence is a syntax error (`PGX008`). A raw string interprets none. A `\u` escape MUST NOT denote a surrogate code point.
- A negative number is written with the unary minus. An `INT_LIT` MUST be at most 9223372036854775807, except directly after a unary minus, where 9223372036854775808 is allowed; otherwise it is a syntax error (`PGX009`).
- `WHITESPACE` separates tokens and is otherwise ignored. There are no comments: a manifest is YAML and has its own.
- A reserved word or keyword used as an identifier is a syntax error (`PGX004`). The reserved words are those of CEL; they keep the identifiers of common host languages free.

### Embedding

```text
ManifestString = WholeValue | Template ;
WholeValue     = "${" Expr "}" ;
Template       = { TEXT | "$${" | Embedded } ;
Embedded       = "${" Expr "}" ;
PlainPath      = IDENT { "." SELECTOR | "[" ( INT_LIT | STRING_LIT ) "]" } ;
```

`TEXT` is any sequence of characters that contains `${` only as part of `$${`. The rules that decide which of the forms a string is, and where an embedded expression ends, are in [Embedding in manifests](#embedding-in-manifests).

## Types

### The types of the profile

| Type | Values | Written in diagnostics as |
| --- | --- | --- |
| `bool` | `true`, `false` | `bool` |
| `int` | signed 64-bit integers | `int` |
| `double` | IEEE 754 binary64 numbers, finite | `double` |
| `string` | sequences of Unicode code points | `string` |
| string enumeration | the strings in a fixed set; a subtype of `string` | `string` with the set in `expected` |
| `null_type` | `null` | `null` |
| `timestamp` | instants between 0001-01-01T00:00:00Z and 9999-12-31T23:59:59.999999999Z, with nanosecond precision | `timestamp` |
| `duration` | signed spans of time with nanosecond precision, at most about 10,000 years | `duration` |
| `list(T)` | lists of values of type `T` | `list(T)` |
| empty list | the empty list only: the type of the literal `[]`, a list without an element type | `list()` |
| `map(T)` | maps from string keys to values of type `T` | `map(string, T)` |
| object | maps with a fixed set of field names, each with its own type, some of them required; an **open** object may have further members that it does not declare | `object` with its field names, followed by `...` when it is open |
| union | objects of one of several object types that are told apart by the value of one string field, the **tag** | `union` with the tag field |
| `T?` | the values of `T` and `null` | `T?` |

`T?` is the **nullable** form of a type `T` that does not already include `null`. Object, union and nullable types are not types of CEL: at run time an object or a union value is a CEL `map(string, dyn)` and a value of `T?` is a value of `T` or `null`. The profile uses them during checking only.

### From JSON Schema to profile types

The types of the values an expression reads come from JSON Schemas. A schema is mapped to a type by the first rule that applies:

| JSON Schema | Type |
| --- | --- |
| `type: [X, "null"]` or `type: ["null", X]` | `T?`, where `T` is the type of the same schema with `type: X` and without `null` among the values of its `enum`; but when the schema has an `enum` or a `const` that does not list `null`, it admits no `null`, and its type is `T`; and when `null` is the only value it lists, `null_type` |
| `anyOf` or `oneOf` of which one branch is `type: "null"` with nothing else but annotations | `T?`, where `T` is the type of the other branch when there is one other, and the union of the other branches when they are two or more object schemas that form a union by the row below |
| `type: string` with `enum` or `const` | string enumeration of those strings |
| `type: string` | `string`, whatever its `format` |
| `type: integer` | `int` |
| `type: number` | `double` |
| `type: boolean` | `bool` |
| `type: "null"` | `null_type` |
| `type: array` with `items: S` and without `prefixItems` | `list(T)` with `T` the type of `S` |
| `type: array` without `items` and without `prefixItems`, with `maxItems: 0` | empty list |
| `type: object` with `properties`, with `additionalProperties: false` | closed object; a field is required when it is in `required` |
| `type: object` with `properties`, with `additionalProperties: true` or absent | open object, with the fields of a closed object; absent means `true` in JSON Schema, and the type profile requires the keyword to be stated |
| `type: object` with `additionalProperties: S` and without `properties` | `map(T)` with `T` the type of `S` |
| `anyOf` or `oneOf` whose branches are all object schemas that require one and the same property and fix it to distinct string `const` values | union, tagged by that property; the type profile writes a discriminated union with either keyword and recommends `anyOf` |
| `$ref` to a definition in the same document | the type of the definition |

Keywords that constrain values without changing their kind (`minimum`, `maxLength`, `pattern`, `format`, `description` and the like) do not change the type. An `enum` or `const` of a type other than `string` is ignored for typing.

A schema that matches no rule — no `type`, an array without `items` and without `prefixItems` whose `maxItems` is not 0, an array with `prefixItems`, a `type` list other than one type and `"null"`, an `anyOf` or `oneOf` that is neither a union of tagged objects nor such a union or one other schema beside a branch of `null`, a schema with both `anyOf` and `oneOf`, an object with both `properties` and an `additionalProperties` schema, a recursive `$ref` — has no type in this profile. An expression that reads a value of such a schema is rejected with `PGX217` at the place where it reads it. An array with `prefixItems` has no type because its positions may have different schemas, and `items` applies only to the positions after the prefix: no `list(T)` describes every element of it. For such an `input`, `input[0]` and `size(input)` are both `PGX217`. Schemas of manifests are written within the type profile, which is expected to keep them within these rules; if it does not, this table is extended, and this profile never falls back to an untyped value.

### From JSON values to CEL values

A value of a scope is converted to a CEL value according to its schema: `integer` to `int`, `number` to `double`, and so on. A JSON number for an `int` that has a fractional part, or that lies outside the range of `int`, and a value that does not match its schema at all, such as a string for a `number` or an object without a property that its schema requires, are evaluation errors (`PGX306`). A JSON number for a `double` that cannot be represented as a finite binary64 number is the same error. Objects and maps become CEL maps; an absent optional property is an absent key, never `null`. A member of an open object that its schema does not declare is kept as it is, so that the object is passed on whole; it cannot be read (see [Names, fields and indexes](#names-fields-and-indexes)).

### From CEL values and types back to JSON

The value of an expression is converted to JSON: `bool`, `int`, `double`, `string` and `null` to the JSON value; a list to an array; a map or object to an object; a `timestamp` to its RFC 3339 string in UTC with the suffix `Z` and with the fractional seconds that are not zero, as by `string(t)`; a `duration` to its string as by `string(d)`. A `double` that is not finite cannot be converted and is an evaluation error (`PGX307`).

The type of an expression is converted to a JSON Schema as follows; [The schema of an expression](#the-schema-of-an-expression) says where an expression has a more precise schema than this conversion gives: `bool` to `{type: boolean}`, `int` to `{type: integer}`, `double` to `{type: number}`, `string` to `{type: string}`, a string enumeration to `{type: string, enum: […]}`, `null_type` to `{type: "null"}`, `list(T)` to `{type: array, items: …}`, the empty list to `{type: array, maxItems: 0}`, `map(T)` to `{type: object, additionalProperties: …}`, an object to an object schema with its `properties` and `required` and with `additionalProperties` `false` when it is closed and `true` when it is open, a union to a `oneOf` of the object schemas of its variants, each with the schema of its tag written `{type: string, const: …}` with its one string, as the type profile requires of a [discriminated union](json-schema-profile.md#unions), `T?` as described below, `timestamp` to `{type: string, format: date-time}` and `duration` to `{type: string}`. An `int` is therefore acceptable where a `number` is required, and a `double` is not acceptable where an `integer` is required. The empty list has no element type to write in `items`; `maxItems: 0` is the one bound this conversion writes, because without it the schema would admit lists that are not empty, and with it the schema admits exactly the empty list. As a CEL type, the empty list has a common type with every list: with `list(T)` it is `list(T)` ([Operators and calls](#operators-and-calls)). As a schema at an edge it is [assignable](assignability.md#arrays) only to a target array schema that admits the empty array: `{type: array, items: {type: string}}` and the same with `minItems: 0` receive it, and `{type: array, items: {type: string}, minItems: 1}` does not, because the source's minimum length 0 is less than the target's ([PGV021](../docs/validation.md#pgv021)).

The schema of a type admits exactly the JSON values of the type. For a nullable type `T?` it therefore admits the values of `T` and `null`, and is written in one of three forms, by the kind of `T`:

- a string enumeration: `{type: [string, "null"], enum: [the strings…, null]}`. `null` is added to the `enum` as well as to the `type`, because JSON Schema applies every keyword to every value: with `null` in the `type` alone, the `enum` would still reject `null`;
- a union: the `oneOf` of its object schemas with one more branch, `{type: "null"}`. A union has no `type` to add `null` to;
- any other type: the schema of `T` with `"null"` added to its `type`. Its other keywords (`items`, `properties`, `format` and the like) apply only to values of the type they belong to, and do not reject `null`.

Each form is within the [type profile](json-schema-profile.md) and maps back to `T?` by the table of [From JSON Schema to profile types](#from-json-schema-to-profile-types). For example, `input.retained ? input.stage : null`, with `stage` of the schema `{type: string, const: received}`, has the nullable form of the string enumeration of `received`, whose schema is `{type: [string, "null"], enum: [received, null]}`: both the value `"received"` and the value `null` are valid against it.

### The schema of an expression

The **schema of an expression** is the JSON Schema that the checker gives the value of an expression: the type that an [expression case](../conformance/README.md#expression) compares with `expect.type`, and the source that the [edge rule](../docs/validation.md#type-check-of-every-edge) compares with the schema that receives a whole value. It keeps the constraints that the schemas of the scopes declare wherever the value is one that a schema declares, and gives no bounds to a value that the expression computes. It is decided by the first rule that applies:

1. **A value read by a path** — a [plain path](#plain-paths) from a scope, or from an iteration variable, that does not select a field through a union — has the schema of the field it reads, as the schema of the scope gives it: `minimum`, `maximum`, `minLength`, `maxLength`, `pattern`, `format`, `minItems`, `maxItems`, `enum`, `const` and every other keyword included. A path that selects a field through a union has the schema of its profile type ([Plain paths](#plain-paths)).
2. **A list produced by `filter` or `map`.** `e.filter(x, p)`, where `e` is a list, has the schema `{type: array, items: I}`, where `I` is the `items` of the schema of `e` by these rules, with its references resolved: the elements that remain are elements of `e`, so they keep their schema. The bounds of `e` itself (`minItems`, `maxItems`) are not kept, because `filter` can remove any number of elements. `e.filter(k, p)` where `e` is a map has the schema `{type: array, items: {type: string}}`.

   `e.map(x, f)`, where `e` is a list, has the schema of its profile type, `{type: array, items: …}`, with the `minItems` and the `maxItems` of the schema of `e` by these rules, where it has them: `map` gives exactly one element for each element of `e`. The items are computed by `f`, so they have the converted profile type of `f`, without bounds. `e.filter(x, p).map(x, f)` has neither bound of the list, because the result of `filter` has none. `uniqueItems` is not kept: `f` can give equal values for different elements. An array with `prefixItems` has no profile type, so that neither macro can be called on it ([`PGX217`](#from-json-schema-to-profile-types)), and the profile has no form of `map` with a predicate as a third argument (`PGX211`). `e.map(k, f)` where `e` is a map has the schema of its profile type without bounds, by rule 5.
3. **A count.** `size(e)` and `e.size()`, of a string, a list or a map, have the schema `{type: integer, minimum: 0}`: a count is never negative.
4. **A computed arithmetic result.** The value of `+`, `-`, `*`, `/`, `%` and of the unary `-` has the schema of its profile type and carries no bounds, whatever the bounds of its operands: `input.aliquots + 1` is `{type: integer}` when `aliquots` is `{type: integer, minimum: 1}`, and `size(input.tags) - 1` is `{type: integer}`. The one exception is the empty list: where the profile type of the result is the empty list, as for `[] + []`, its schema is `{type: array, maxItems: 0}`, whose `maxItems` is not a bound taken from an operand but [the conversion](#from-cel-values-and-types-back-to-json) of the type.
5. **Every other expression** has the schema of its profile type, converted as described above, without bounds: a conditional, a list or map literal, a selection from a map literal, `map` over a map, `slice`, `distinct`, `math.greatest`, `math.least` and every conversion and comparison. The exception of rule 4 applies here too: wherever the profile type is the empty list, at the top or inside a list or an object, the schema there is `{type: array, maxItems: 0}`, so `[]` is `{type: array, maxItems: 0}`, `[[]]` is `{type: array, items: {type: array, maxItems: 0}}`, and `c ? [] : []` is `{type: array, maxItems: 0}`.

A worked example. Let `input` have the schema

```yaml
type: object
properties:
  readings:
    type: array
    maxItems: 50
    items: {type: number, minimum: 0, maximum: 14}
  label: {type: string, maxLength: 20}
required: [readings, label]
additionalProperties: false
```

| Expression | Its schema | By |
| --- | --- | --- |
| `input.label` | `{type: string, maxLength: 20}` | rule 1 |
| `input.readings.filter(r, r > 7.0)` | `{type: array, items: {type: number, minimum: 0, maximum: 14}}`; `maxItems` is not kept | rule 2 |
| `input.readings.filter(r, r > 7.0).size()` | `{type: integer, minimum: 0}` | rule 3 |
| `input.label.size() + 1` | `{type: integer}` | rule 4 |
| `input.readings.map(r, r * 2.0)` | `{type: array, items: {type: number}, maxItems: 50}` | rule 2 |
| `input.readings.filter(r, r > 7.0).map(r, r * 2.0)` | `{type: array, items: {type: number}}` | rule 2 |

So `${ input.readings.filter(r, r > 7.0) }` can be passed where `{type: array, items: {type: number, minimum: 0, maximum: 14}}` is required, or where the items may lie between -100 and 100, but not where they must lie between 0 and 10: the declared bound of the readings is wider than that ([PGV021](../docs/validation.md#pgv021)).

## Scopes

An expression reads the values of four scopes. Each is a variable whose type is derived from JSON Schemas of the manifest:

| Scope | Value | Type |
| --- | --- | --- |
| `input` | The input of the run of the process, or of the skill. | The input schema of the process or skill. |
| `state` | The state of the run. | The state schema of the process. |
| `steps` | The results of the steps that are certain to have ended at the place of the expression. | An object with one required field per such step, named by the step's identifier, whose value is an object with the required field `output`, of the step's output schema, for a step that completed, or `error`, a typed failure with `type`, `message` and `payload`, for a step through whose `onError` the run arrived. |
| `trigger` | The context of the trigger that started the run. | The context schema of the kind of the trigger. |
| the name in `as` of a `map` step, `item` by default | Inside the body of the map, the current item. | The schema of the items of the list. |

Which of these variables exist at a given place in a manifest, and for `steps` which steps, is defined by the function [`scope`](../docs/validation.md#scope-introspection) of static validation, not by this profile. A variable that does not exist at a place is an unknown variable (`PGX201`). `math` is the namespace of two functions and never a variable: an iteration variable or the name in `as` MUST NOT be `math` (`PGX211`, [PGV028](../docs/validation.md#pgv028)).

Field selection with `.` requires the field name to be an identifier. Step identifiers and the identifiers of the elements of a composite skill are lower camelCase identifiers ([Steps and their identifiers](../docs/manifests/process.md#steps-and-their-identifiers)), so `steps.<id>` always parses. A property name that is not an identifier, such as `lot-number`, is read with an index, `input['lot-number']`. A hyphenated name written after `steps.`, such as `steps.check-stock`, reads as a subtraction; `PGX119` names the step meant.

Inside a comprehension macro the iteration variable is an additional variable; see [Macros](#macros).

## Typing rules

The checker assigns a type to every subexpression, from the types of the scopes alone and without looking at any value. An expression is well-typed when no rule reports an error. A subexpression that already has an error is given a type that no further rule reports, so that one mistake produces one diagnostic.

### Names, fields and indexes

- An identifier is a scope or an iteration variable in whose body it appears. Any other identifier is an error (`PGX201`), with the closest known name as a suggestion; `undefined` is reported as `PGX108` and the names of functions of other languages as `PGX113`.
- `e.f`, where `e` is an object: `f` MUST be a field of the object (`PGX202`, with the closest field name as a suggestion). This holds for an open object too: a member it does not declare has no known type and cannot be read, although it is kept in the value and passed on with the object. The type is the field's type. If the field is optional, the selection MUST be [narrowed](#narrowing) by a presence test (`PGX205`).
- `e.f`, where `e` is a union: if `f` is the tag or a field of every variant with one and the same type, the type is that type. If `f` is a field of some variants only, `e` MUST be narrowed to those variants by a test of the tag (`PGX209`).
- `e.f`, where `e` is a `map(T)`: the type is `T`; whether the key is present is decided at run time (`PGX304`).
- `e.f`, where `e` has any other type: `PGX202`, except that `length` on a string or a list is `PGX105`.
- `e[i]`, where `e` is a `list(T)`: `i` MUST be an `int`; the type is `T`. Where `e` is a `map(T)` or an object, `i` MUST be a `string`, and on an object it MUST be a string literal that names a field, with the same rules as `e.f`. Any other index is `PGX213`.
- Every operand that is a nullable `T?`, except an operand of `==`, `!=` and the presence test, MUST be narrowed to `T` by a null test (`PGX206`).

### Narrowing

A **path** is an identifier followed by zero or more field selections and indexes with literal keys, `input.order.coupon`. A path is a sequence of segments, each either a field, named by `.f` or by `['f']`, or an element of a list, at the position given by `[i]`: `input.order['coupon']` is the same path as `input.order.coupon`, and `input['order.coupon']`, one field whose name contains a dot, is a different path. A condition can establish facts about paths, which hold where the condition is known to be true or known to be false:

| Condition | When true | When false |
| --- | --- | --- |
| `has(p.f)` | `p.f` is present | — |
| `p != null` | `p` is not null | `p` is null |
| `p == null` | `p` is null | `p` is not null |
| `p.t == 'v'`, `t` the tag of a union `p` | `p` is the variant `v` | `p` is not the variant `v` |
| `p.t != 'v'` | `p` is not the variant `v` | `p` is the variant `v` |
| `p.t in ['v', 'w']`, every element of the list a string literal | `p` is one of the variants `v`, `w` | — |
| `!c` | the facts of `c` when false | the facts of `c` when true |
| `a && b` | the facts of `a` and of `b` when true | — |
| `a \|\| b` | — | the facts of `a` and of `b` when false |

The facts apply:

- in `a && b`, the facts of `a` when true hold in `b`;
- in `a || b`, the facts of `a` when false hold in `b`;
- in `c ? x : y`, the facts of `c` when true hold in `x` and those when false hold in `y`;
- in the predicate of a macro, nothing from outside is lost: facts established outside the macro about paths that do not start with the iteration variable still hold.

A fact about a path holds for every longer path that starts with it: `has(input.order.coupon)` lets `input.order.coupon.code` be read when `code` is required in `coupon`. Facts are only established left to right: `x.f > 0 && has(x.f)` is rejected, although CEL would evaluate it.

A union narrowed to one variant has the type of that variant; narrowed to several, it is a union of those.

### Operators and calls

- The operands of `!`, `&&`, `||` and the condition of `?:` MUST be of type `bool`. A string, list, map or optional value used as a condition is the mistake `PGX117`.
- The branches of `?:` and the elements of a list literal MUST have a common type, which is the type of the expression: two types have a common type when they are equal; `null_type` and `T` have `T?`, and `null_type` and `T?` have `T?`; a string enumeration and `string` have `string`; two string enumerations have the enumeration of all the strings of both; `list(A)` and `list(B)` have `list(C)` with `C` the common type of `A` and `B`; an empty list literal has a common type with every list: the empty list and `list(T)` have `list(T)`, and two empty lists have the empty list. Anything else is `PGX208`.
- A map literal whose keys are all string literals, distinct, has an object type with one required field per key. Any other map literal MUST have keys of type `string` and values with a common type `T`, and has the type `map(T)` (`PGX208`).
- An operator or function MUST be applied to operands for which an overload is listed in [Operators, functions and macros](#operators-functions-and-macros). Otherwise it is `PGX203`, or one of the more specific mistakes: a string added to a value that is not a string is `PGX112`, an `int` mixed with a `double` in arithmetic is `PGX115`, a method that does not exist is `PGX204`, or `PGX111` when it is the name of a method of JavaScript.
- `==` and `!=` MUST have operands with a common type, or one `int` and one `double`. A comparison with `null` of a value that cannot be `null` is `PGX215`; when the value is an optional field that is not nullable, it is `PGX114`. A comparison of a string enumeration with a string literal that the enumeration does not contain is `PGX207`, and so is a literal in a list on the right of `in`.

A string literal has the type `string`, never the enumeration of its one string. The common type of a string literal and a string enumeration is therefore `string`, also when the enumeration contains the literal: the type of a branch or an element follows from its type, not from the values it can take. For example, with `input.vip` a boolean, `input.status` of the schema `{type: string, enum: [open, closed]}` and `input.stage` of the schema `{type: string, enum: [closed, received]}`:

| Expression | Its type | Its schema |
| --- | --- | --- |
| `input.vip ? input.status : input.stage` | the enumeration of `open`, `closed` and `received` | `{type: string, enum: [open, closed, received]}` |
| `input.vip ? input.status : 'open'` | `string` | `{type: string}` |
| `[input.status, input.stage]` | `list` of the enumeration of `open`, `closed` and `received` | `{type: array, items: {type: string, enum: [open, closed, received]}}` |
| `[input.status, 'closed']` | `list(string)` | `{type: array, items: {type: string}}` |

So `${ input.vip ? input.status : 'open' }` cannot be passed where `{type: string, enum: [open, closed]}` is required, although each of its values is one of those strings: `string` is not assignable to the enumeration ([PGV021](../docs/validation.md#pgv021)). `${ input.vip ? input.status : input.stage }` can be passed where the enumeration of `open`, `closed` and `received`, or of more strings, is required.

## Operators, functions and macros

The tables list every overload the profile keeps. `A` stands for any type; `num` for `int` or `double`.

### Operators

| Operator | Signatures | Notes |
| --- | --- | --- |
| `!_` | `!bool -> bool` | |
| `-_` | `-int -> int`, `-double -> double`, `-duration -> duration` | Negating the smallest `int` is `PGX302`. |
| `_*_` | `int * int -> int`, `double * double -> double` | |
| `_/_` | `int / int -> int`, `double / double -> double` | Integer division truncates toward zero. Dividing an `int` by zero is `PGX301`; a `double` by zero gives an infinity, which [cannot leave](#from-cel-values-and-types-back-to-json) the expression. |
| `_%_` | `int % int -> int` | The result has the sign of the dividend, as in CEL: `-7 % 3 == -1`. Zero divisor is `PGX301`. |
| `_+_` | `int + int -> int`, `double + double -> double`, `string + string -> string`, `list(A) + list(A) -> list(A)`, `timestamp + duration -> timestamp`, `duration + timestamp -> timestamp`, `duration + duration -> duration` | |
| `_-_` | `int - int -> int`, `double - double -> double`, `timestamp - timestamp -> duration`, `timestamp - duration -> timestamp`, `duration - duration -> duration` | |
| `_==_`, `_!=_` | `A == A -> bool`, `num == num -> bool`, `A? == null -> bool` | Equality as in CEL: lists element by element, maps and objects key by key, numbers on one number line. |
| `_<_`, `_<=_`, `_>_`, `_>=_` | `num < num -> bool`, `string < string -> bool`, `timestamp < timestamp -> bool`, `duration < duration -> bool` | Strings are ordered by code point. |
| `_in_` | `A in list(A) -> bool`, `string in map(A) -> bool` | Membership in a list by equality; of a key in a map. |
| `_&&_`, `_\|\|_` | `bool && bool -> bool`, `bool \|\| bool -> bool` | See [Evaluation](#logical-operators-and-errors). |
| `_?_:_` | `bool ? A : A -> A` | |
| `_[_]` | `list(A)[int] -> A`, `map(A)[string] -> A`, object`[`literal`]` | |

`int` arithmetic that leaves the range of `int` is `PGX302`. Arithmetic on timestamps and durations that leaves their range is `PGX308`.

### Functions

Each function is listed with the call styles that are allowed; both styles of `size` and `matches` are CEL's.

| Function | Signatures | Meaning |
| --- | --- | --- |
| `size` | `size(string) -> int`, `string.size() -> int`, `size(list(A)) -> int`, `list(A).size() -> int`, `size(map(A)) -> int`, `map(A).size() -> int` | The number of code points of a string, of elements of a list, of entries of a map. |
| `contains` | `string.contains(string) -> bool` | Whether the argument is a substring. |
| `startsWith` | `string.startsWith(string) -> bool` | Whether the string begins with the argument. |
| `endsWith` | `string.endsWith(string) -> bool` | Whether the string ends with the argument. |
| `matches` | `string.matches(string) -> bool`, `matches(string, string) -> bool` | Whether the pattern matches a substring; anchor it with `^` and `$` to match the whole string. See [Patterns](#patterns). |
| `int` | `int(int) -> int`, `int(double) -> int`, `int(string) -> int` | A `double` is truncated toward zero; out of range is `PGX305`. A string MUST be an optional `-` and decimal digits, or it is `PGX305`. |
| `double` | `double(double) -> double`, `double(int) -> double`, `double(string) -> double` | A string MUST have the syntax of a JSON number, or it is `PGX305`. |
| `string` | `string(string) -> string`, `string(int) -> string`, `string(double) -> string`, `string(bool) -> string`, `string(timestamp) -> string`, `string(duration) -> string` | See [Conversions](#conversions). |
| `timestamp` | `timestamp(string) -> timestamp` | The string MUST be an RFC 3339 date-time with an upper-case `T` and either `Z` or a numeric offset; otherwise `PGX308`. A literal argument is checked statically. |
| `duration` | `duration(string) -> duration` | The string MUST be a sequence of decimal numbers, each with a unit `h`, `m`, `s`, `ms`, `us` or `ns`, with an optional leading `-`, as in CEL: `"1h30m"`, `"90s"`, `"-1.5h"`; otherwise `PGX308`. A literal argument is checked statically. |

#### Functions of the extension libraries

These six functions of the standard extension libraries of CEL are part of the profile, with the meaning the extensions give them. Each is listed with its signatures, the rule by which the checker types a call, its evaluation and its errors. No other function of an extension library is part of the profile ([What is removed from CEL](#what-is-removed-from-cel)).

| Function | Signatures | Type rule | Evaluation | Errors |
| --- | --- | --- | --- | --- |
| `lowerAscii` | `string.lowerAscii() -> string` | The receiver MUST be a `string` or a string enumeration (`PGX204`); the result is a `string`. | Each code point from `A` to `Z` is replaced by the one from `a` to `z`; every other code point is kept. | None. |
| `upperAscii` | `string.upperAscii() -> string` | As for `lowerAscii`. | Each code point from `a` to `z` is replaced by the one from `A` to `Z`; every other code point is kept. | None. |
| `slice` | `list(A).slice(int, int) -> list(A)` | The receiver MUST be a list and both arguments `int` (`PGX204`; an argument of type `double`, such as `1.0`, is not converted); the result has the type of the receiver. | The elements from the index of the first argument, included, to that of the second, excluded, in order: `[10, 20, 30].slice(0, 2)` is `[10, 20]`. | An index below 0 or greater than the size of the list is `PGX303`; a first argument greater than the second is `PGX310`. |
| `distinct` | `list(A).distinct() -> list(A)` | The receiver MUST be a list (`PGX204`); the result has its type. | The elements of the list without those equal, by the equality of `==`, to an element before them, in order: `[2, 1, 2].distinct()` is `[2, 1]`. | None. |
| `math.greatest` | `math.greatest(int, …) -> int`, `math.greatest(double, …) -> double`, `math.greatest(list(int)) -> int`, `math.greatest(list(double)) -> double` | One or more arguments that are all `int` or all `double`, or one list of them; mixing `int` and `double` is `PGX115`, any other argument `PGX204`. | The greatest of the arguments, or of the elements of the list. | A list without elements is `PGX310`. |
| `math.least` | as for `math.greatest` | As for `math.greatest`. | The least of the arguments, or of the elements of the list. | As for `math.greatest`. |

`math.greatest` and `math.least` are written with their namespace, as in CEL: `math.greatest(input.grossGrams, input.netGrams)`.

#### Conversions

- `string(int)` writes the decimal digits, with `-` for a negative number.
- `string(bool)` writes `true` or `false`.
- `string(double)` writes the shortest decimal that converts back to the same binary64 number, in the notation of the ECMAScript `Number::toString` operation, which RFC 8785 also uses: `0.1 + 0.2` is `0.30000000000000004`, `100.0` is `100`, `1e21` is `1e+21`. CEL leaves this notation to implementations; the profile fixes it so that templates produce the same text on every engine.
- `string(timestamp)` writes RFC 3339 in UTC with `Z` and with as many digits of fractional seconds as are needed (none, 3, 6 or 9).
- `string(duration)` writes the number of seconds with as many fractional digits as are needed and the suffix `s`: `"5400s"`, `"1.5s"`.

#### Patterns

The pattern of `matches` MUST be a string literal, so that it is checked before the expression runs (`PGX212`). Its syntax and meaning are those of the portable subset of regular expressions defined in the type profile, [Portable regular expressions](json-schema-profile.md#portable-regular-expressions), which is the one definition of the subset for types and expressions; it is not restated here. A pattern outside that subset is `PGX212`. The match is a search, unanchored as for `pattern` in the type profile: `'order-17'.matches('[0-9]+')` is `true`, and a pattern that describes the whole string is written between `^` and `$`.

The meaning of the subset differs from that of RE2, which CEL uses, in two places: `.` does not match U+000D, U+2028 or U+2029, which RE2's `.` matches, and `\s` matches U+000B, which RE2's `\s` does not. An engine that evaluates `matches` with an RE2 library, or with an existing CEL runtime, therefore translates the pattern, as the type profile requires of every engine whose library differs, for example by writing `.` and `\s` as explicit classes ([Translation](json-schema-profile.md#translation-informative)).

### Macros

| Macro | Signatures | Meaning |
| --- | --- | --- |
| `has` | `has(e.f) -> bool` | Whether the field or map key `f` is present in `e`. The argument MUST be a field selection (`PGX210`); `e` MUST be an object, a union or a map. |
| `all` | `list(A).all(x, bool) -> bool`, `map(A).all(k, bool) -> bool` | Whether the predicate holds for every element, or every key. |
| `exists` | `list(A).exists(x, bool) -> bool`, `map(A).exists(k, bool) -> bool` | Whether the predicate holds for at least one element, or key. |
| `filter` | `list(A).filter(x, bool) -> list(A)`, `map(A).filter(k, bool) -> list(string)` | The elements, or keys, for which the predicate holds, in order. |
| `map` | `list(A).map(x, B) -> list(B)`, `map(A).map(k, B) -> list(B)` | The transform applied to each element, or key, in order. |

The first argument of a comprehension macro is the **iteration variable**: an identifier that is bound to each element of a list or each key of a map (of type `string`) in the second argument. It MUST NOT be the name of a scope or of an iteration variable of an enclosing macro (`PGX211`). The predicate of `all`, `exists` and `filter` MUST be of type `bool` (`PGX117`). Every macro over a map visits its keys in ascending order of their Unicode code points, so that `all`, `exists`, `filter` and `map` over a map are deterministic, and so is the first error they report.

Comprehension macros are not available on objects; a field of an object is read by name. A comprehension macro whose receiver is not a list or a map — an object, a map literal whose keys are all string literals and which is therefore an object, a union, a string — is an unknown method of that receiver, `PGX204`, as for any other method that does not exist on it. A macro with the wrong number of arguments, or whose first argument is not an identifier, is `PGX211`.

## What is removed from CEL

Each feature of CEL that the profile does not keep, with the reason. An expression that uses one is rejected; the code is `PGX006` for syntax and `PGX203` or `PGX204` for a function or overload, unless a more specific code is given.

| Removed | Reason |
| --- | --- |
| The type `uint`, the literal suffix `u`, `uint()` | JSON has no unsigned integers, and every overload of `uint` doubles the surface of arithmetic for no use in a process. |
| The type `bytes`, literals `b'…'`, `bytes()`, `string(bytes)` | JSON has no byte strings; a manifest that needs them carries base64 text, and its handling is a job for a step, not for an expression. |
| Protocol buffer messages: message construction `Name{…}`, qualified type names and enumeration constants, names with a leading `.`, the wrapper types, `Any`, `Struct`, `Value` | The types of ProcessGrid are JSON Schemas, not protocol buffer descriptors. Name resolution against packages would be an unused source of ambiguity. |
| `dyn` and the function `dyn()` | A `dyn` value is not checked before it runs. Keeping it would allow exactly the unchecked expressions the profile exists to rule out. |
| `type()`, type values and type names as values (`int`, `list`, `type`) | Types are known statically. A test of the type of a value is either decided by the checker already or is a test of the tag of a union, which is written as a comparison of the tag. |
| The macro `exists_one` | Rarely meant; unlike `exists` and `all` it does not absorb errors, so its result is the hardest to predict. `list.filter(x, p).size() == 1` says the same and reads as what it does. |
| The three-argument `map(x, p, t)` | It duplicates `filter(x, p).map(x, t)`, and the order of its arguments is easy to get wrong. |
| `bool(string)` | No use in a process found; a string condition is better written as a comparison. |
| Ordering of `bool` values (`false < true`) | Meaningless in a business condition, and more probably a mistake than intended. |
| Map keys of types other than `string`; map literals with non-string keys | The keys of a JSON object are strings, so such a map can neither come from a scope nor leave the expression. |
| The time-zone functions and the accessors of timestamps: `getFullYear`, `getMonth`, `getDayOfMonth`, `getDate`, `getDayOfWeek`, `getDayOfYear`, `getHours`, `getMinutes`, `getSeconds`, `getMilliseconds` | They depend on a time-zone database whose version differs from engine to engine, so the same expression would give different values. Comparison and arithmetic of timestamps and durations are kept: they need no database. Accessors in UTC are a candidate addition. |
| Chained relations `a < b < c` | Legal syntax in CEL but never what was meant; rejected with a precise diagnostic instead of a confusing type error. |
| Triple-quoted strings, octal and `\x`/`\U` escapes, `\a \b \f \v \? \``, hexadecimal integer literals | Expressions are written inside YAML strings, where multi-line literals are not needed; every lexical form dropped is one fewer to implement identically in every engine. |
| Comments `//` | A manifest is YAML and has its own comments. |
| The functions of the extension libraries other than the [six adopted](#functions-of-the-extension-libraries): strings (`replace`, `split`, `join`, `trim`, `indexOf`, `substring`, `charAt`, `format`, `quote`), lists (`flatten`, `sort`, `range`, `reverse`), math (`abs`, `ceil`, `floor`, `round` and the rest), optional types (`e.?f`, `?.`, `optional.of`, `orValue`), bindings (`cel.bind`), sets, encoders, regular-expression extraction | The libraries implement different subsets of them, and each one adopted is one more to implement identically on every engine. String formatting with `format` brings a printf-like mini-language with its own errors. |

## Evaluation

Evaluation is a pure function of the expression and the values of the scopes. It reads no clock, no environment, no random source and nothing outside the scopes, and it always ends: the language has no loops and no recursion, and the macros visit each element of a finite list once. An engine MUST NOT add functions to the profile that break these properties.

An engine MUST type-check an expression before it evaluates it, and MUST NOT evaluate an expression that has an error. A well-typed expression can still fail at run time, for reasons that depend on the values. Those are **evaluation errors**, with the codes `PGX301` to `PGX310`. A type error is a property of the expression and the schemas; it is reported once, before the manifest is deployed. An evaluation error is a property of a run.

Checking guarantees that evaluation never fails because a field is missing from an object, because a value is unexpectedly null, because an operator has no overload, or because a union has the wrong variant. The evaluation errors that remain are: an integer division or remainder by zero, an integer or a timestamp out of range, an index outside a list, a key missing from a map, a conversion of a string that does not parse, an argument outside the domain of an extension function, a value of a scope that does not match its schema, a result that cannot be represented in JSON, and the [limits](#limits).

### Logical operators and errors

`&&` and `||` are evaluated as in CEL: if either operand alone decides the result (`false` for `&&`, `true` for `||`), the result is that, even if the other operand is an error. Otherwise an error of an operand is the error of the expression. `all` and `exists` combine their predicates in the same way. `?:` evaluates only the branch that is taken. `filter` and `map` fail when any predicate or transform fails. The first error in the order of evaluation, left to right, is the one reported.

## Numbers, decimals and money

A JSON Schema `integer` is an `int` and a `number` is a `double`; CEL has no decimal type, and this profile adds none. The consequence is that arithmetic on `double` values has binary rounding: `0.1 + 0.2 == 0.3` is `false`, and `0.1 + 0.2` is `0.30000000000000004`.

- Monetary amounts SHOULD be modelled as integers in the minor unit of the currency (cents), with `type: integer`. `int` arithmetic is exact, and overflow is an error rather than a wrong value.
- A value of `type: number` SHOULD NOT be used where exact decimal arithmetic matters. Comparing a computed `double` with a decimal constant for equality is unreliable.
- Arithmetic does not convert between `int` and `double`. `input.quantity * input.unitPrice` with an `integer` quantity and a `number` price is `PGX115`; it is written `double(input.quantity) * input.unitPrice`, or, better, with the price in minor units, so that both are `int`.

The profile has no decimal type and no functions on decimal strings: exact decimal arithmetic is not expressible ([Not expressible in this profile](#not-expressible-in-this-profile)). Money is an integer number of minor units with its currency beside it ([Amounts of money](../docs/manifests/common.md#amounts-of-money)).

## Diagnostics

Every error and warning of this profile is a diagnostic in [the format of the specification](../docs/conventions.md#diagnostics), with a code of the area `X`.

- **`pointer`** is the JSON pointer of the manifest string that holds the expression, such as `/spec/steps/2/when`. For an expression given on its own, as in an expression case, it is the empty string.
- **`span`.** A diagnostic of a mistake in a part of the expression MUST carry [`span`](../docs/conventions.md#fields), the start and the end of that part in Unicode code points from the start of the manifest string, `${` and the text of a template included: the token that is wrong, or the empty place where something is missing. For an expression given on its own, the positions count from the start of the expression.
- **`expected` and `actual`.** For the type errors, both are type names written as in [the table of types](#the-types-of-the-profile), or, for an unknown name, `expected` is the list of known names and `actual` the name found. For the other codes the table below says what they hold.
- **`fix`.** When a correction can be named, `fix.description` says it. When the correction is the one a careful author would most probably make, `fix.replacement` gives the corrected manifest string as a whole: its `pointer` is the `pointer` of the diagnostic and its `value` the full string with the correction applied.

An example, for the expression `steps.checkout.output.stauts == 'active'` in the field `/spec/steps/1/when` of a manifest:

```json
{
  "code": "PGX202",
  "severity": "error",
  "pointer": "/spec/steps/1/when",
  "span": {
    "start": 25,
    "end": 31
  },
  "message": "The field 'stauts' does not exist on steps.checkout.output; did you mean 'status'?",
  "expected": ["lateFee", "status"],
  "actual": "stauts",
  "fix": {
    "description": "Replace 'stauts' with 'status'.",
    "replacement": {
      "pointer": "/spec/steps/1/when",
      "value": "${ steps.checkout.output.status == 'active' }"
    }
  }
}
```

### Codes

Codes are allocated in hundreds: `PGX0nn` syntax, `PGX1nn` mistakes carried over from other languages, `PGX2nn` type errors, `PGX3nn` evaluation errors. All are reported with severity `error`.

| Code | Stage | Meaning | `expected` / `actual` |
| --- | --- | --- | --- |
| `PGX001` | syntax | An unexpected character or token. | the tokens allowed / the token found |
| `PGX002` | syntax | A string literal is not terminated. | — |
| `PGX003` | syntax | The expression ends where more is required. | the tokens allowed / — |
| `PGX004` | syntax | A reserved word or keyword is used as an identifier. | — / the word |
| `PGX005` | syntax | A [limit](#limits) of length or nesting is exceeded. | the limit / the size found |
| `PGX006` | syntax | A construct of CEL that the profile [removes](#what-is-removed-from-cel). | — / the construct |
| `PGX007` | syntax | A `${` in a manifest string has no closing `}`, or `${ }` is empty. | — |
| `PGX008` | syntax | An escape sequence that is not allowed. | — / the escape |
| `PGX009` | syntax | An integer literal outside the range of `int`. | — / the literal |
| `PGX101`–`PGX119` | syntax or type | [Mistakes carried over from other languages](#mistakes-carried-over-from-other-languages). | see there |
| `PGX201` | type | An unknown variable. | the known names / the name |
| `PGX202` | type | An unknown field. | the fields of the type / the name |
| `PGX203` | type | An operator applied to operands it has no overload for. | the operand types allowed / the operand types found |
| `PGX204` | type | An unknown function or method, or one called with arguments of the wrong number or types: a receiver of the wrong type included, such as a comprehension macro on an object or `lowerAscii` on an `int`, and an argument of the wrong type, such as `slice` with a `double`. | the signatures / the argument types |
| `PGX205` | type | An optional field read without a presence test. | — / the path |
| `PGX206` | type | A nullable value used without a null test. | the type / the nullable type |
| `PGX207` | type | A string literal compared with a string enumeration that does not contain it. | the strings of the enumeration / the literal |
| `PGX208` | type | Branches of `?:`, elements of a list literal or values of a map literal without a common type. | the first type / the other type |
| `PGX209` | type | A field of only some variants of a union read without a test of the tag. | the variants that have the field / the variants possible |
| `PGX210` | type | The argument of `has` is not a field selection, or selects from a value without fields. | — |
| `PGX211` | type | The iteration variable of a macro is not an identifier, or shadows a scope or an enclosing iteration variable; or a macro has the wrong number of arguments. | — / the name |
| `PGX212` | type | The pattern of `matches` is not a string literal or not in the portable subset. | — / the pattern |
| `PGX213` | type | An index of the wrong type, or on a value that cannot be indexed. | the index type allowed / the index type found |
| `PGX214` | type | The right operand of `in` is not a list or a map, or the left operand does not fit it. | — |
| `PGX215` | type | A value that cannot be null compared with `null`. | — / the type |
| `PGX216` | type | An embedded expression of a template whose type cannot be put into a string. | the types allowed / the type found |
| `PGX217` | type | A value is read whose schema has no type in this profile. | — / the JSON pointer of the schema |
| `PGX218` | type | A timestamp or duration literal argument that does not parse. | — / the literal |
| `PGX301` | evaluation | Integer division or remainder by zero. | — |
| `PGX302` | evaluation | Integer overflow. | — |
| `PGX303` | evaluation | An index outside the list. | the size of the list / the index |
| `PGX304` | evaluation | A key that is not in the map. | — / the key |
| `PGX305` | evaluation | A conversion of a string or a number that fails. | — / the value |
| `PGX306` | evaluation | A value of a scope that does not match its schema. | — |
| `PGX307` | evaluation | A result that cannot be represented in JSON, such as an infinity. | — |
| `PGX308` | evaluation | A timestamp or duration that does not parse or is out of range. | — / the value |
| `PGX309` | evaluation | A [cost limit](#limits) is exceeded. | the limit / — |
| `PGX310` | evaluation | An argument outside the domain of an extension function: a `slice` whose start is after its end, the greatest or least of an empty list. | — / the arguments |

## Mistakes carried over from other languages

Authors, and AI models in particular, write CEL with the habits of JavaScript and, less often, Python. Each habit below is recognised by the parser or the checker and reported with its own code, a message that says what the author probably meant, and a fix in CEL. The first column is what the author wrote; in every example the expression is the whole value of a field at `/when`, and only `code`, `message` and `fix` are shown.

| Code | Written | Diagnostic |
| --- | --- | --- |
| `PGX101` | `input.status === 'open'` | message: "'===' is not an operator of CEL; equality is written '=='." fix: "Replace '===' with '=='.", replacement `"${ input.status == 'open' }"` |
| `PGX102` | `input.status !== 'open'` | message: "'!==' is not an operator of CEL; inequality is written '!='." fix: "Replace '!==' with '!='.", replacement `"${ input.status != 'open' }"` |
| `PGX103` | `input.customer?.email` | message: "Optional chaining '?.' does not exist in CEL; test presence with has()." fix: "Write has(input.customer) ? input.customer.email : <default>." No replacement: the default is the author's choice. |
| `PGX104` | `input.note ?? 'none'` | message: "'??' does not exist in CEL; choose a default with has() and '?:'." fix: "Write has(input.note) ? input.note : 'none', or input.note != null ? input.note : 'none' for a nullable field." Replacement chosen by the type: `"${ has(input.note) ? input.note : 'none' }"` for an optional field. |
| `PGX105` | `input.items.length > 0` | message: "Lists and strings have no field 'length'; use size()." fix: "Replace '.length' with '.size()'.", replacement `"${ input.items.size() > 0 }"` |
| `PGX106` | `input.items.filter(i => i.qty > 1)` | message: "Arrow functions do not exist in CEL; a macro takes the variable as its first argument." fix: "Write input.items.filter(i, i.qty > 1).", replacement `"${ input.items.filter(i, i.qty > 1) }"` |
| `PGX107` | `` `Order ${input.id}` `` | message: "Backtick template literals do not exist in CEL." fix: "Write the text in the manifest string around ${ … }, as \"Order ${ input.id }\", or concatenate with '+'." No replacement. |
| `PGX108` | `input.coupon !== undefined` | message: "'undefined' does not exist in CEL; an absent field is tested with has()." fix: "Write has(input.coupon).", replacement `"${ has(input.coupon) }"`; for `== undefined` or `=== undefined`, `!has(input.coupon)`. A comparison with `undefined` is reported as `PGX108` whichever equality operator it uses, because the operator is not the real mistake. |
| `PGX109` | `input.status = 'open'` | message: "A single '=' is not a comparison; equality is written '=='." fix: "Replace '=' with '=='.", replacement `"${ input.status == 'open' }"` |
| `PGX110` | `input.vip and input.total > 100` | message: "'and' is not an operator of CEL; logical and is written '&&'." The same code covers `or` (`\|\|`), `not` (`!`), and the single `&` and `\|`. fix: "Replace 'and' with '&&'.", replacement `"${ input.vip && input.total > 100 }"` |
| `PGX111` | `input.tags.includes('urgent')` | message: "Lists have no method 'includes'; membership is written with 'in'." fix: "Write 'urgent' in input.tags.", replacement `"${ 'urgent' in input.tags }"`. The same code covers the other methods of JavaScript with a counterpart: `some` (`exists`), `every` (`all`), `find` (`filter(…)[0]`), `includes` on a string (`contains`), `toString` (`string(…)`), `indexOf`; and those without one, such as `toLowerCase`, for which the message says so. |
| `PGX112` | `'Total: ' + input.total` | message: "'+' joins two strings; the right operand is an int." fix: "Convert it with string(input.total).", replacement `"${ 'Total: ' + string(input.total) }"` |
| `PGX113` | `parseInt(input.code) > 3` | message: "'parseInt' is a function of JavaScript; CEL converts with int()." fix: "Write int(input.code).", replacement `"${ int(input.code) > 3 }"`. The same code covers `parseFloat` and `Number` (`double`), `String` (`string`), `len` (`size`), `str` (`string`), `Math.max`, `Math.min`, `Math.round`, `JSON.stringify`, `Object.keys` and `Array.isArray`, the last ones with a message that they have no counterpart. |
| `PGX114` | `input.coupon == null` | message: "The field 'coupon' is optional: when it is absent it is not null, and reading it is an error; test presence with has()." fix: "Write !has(input.coupon).", replacement `"${ !has(input.coupon) }"` (for `!= null`: `has(input.coupon)`) |
| `PGX115` | `input.price * 2` | message: "Arithmetic does not mix double and int: input.price is a double and 2 is an int." fix: "Write the literal as 2.0.", replacement `"${ input.price * 2.0 }"`. For a non-literal int operand the fix is `double(…)`, without a replacement when either side could be the intended one. |
| `PGX116` | `0 < input.score < 10` | message: "Comparisons do not chain; combine them with '&&'." fix: "Write 0 < input.score && input.score < 10.", replacement `"${ 0 < input.score && input.score < 10 }"` |
| `PGX117` | `input.items ? 'some' : 'none'` | message: "A condition must be a bool; input.items is a list(object), and there is no truthiness in CEL." fix: "Write size(input.items) > 0.", replacement `"${ size(input.items) > 0 ? 'some' : 'none' }"`. For a string the fix is `size(x) > 0`, for an optional field `has(x)`, for a nullable value `x != null`. |
| `PGX118` | `typeof input.code === 'string'` | message: "'typeof' does not exist in CEL; types are checked before the expression runs." fix: "Remove the test: the checker already knows that input.code is a string." No replacement. |
| `PGX119` | `steps.check-stock.output.available` | message: "'check-stock' is read as 'check' minus 'stock'; step identifiers are lower camelCase." fix: "Write steps.checkStock.output.available.", replacement accordingly. Reported when the subtraction's operands are an unknown field and an unknown variable whose names, joined by `-`, name a known field, or, after `steps.`, whose names joined in lower camelCase (`check-stock` as `checkStock`) name a step in the scope. For a known field of another object, the fix is an index: `input['lot-number']`. |

The parser recognises `===`, `!==`, `?.`, `??`, `=>`, the backtick, a single `=`, single `&` and `|`, chained relations, and the words `and`, `or`, `not` and `typeof` in operator position. The checker recognises the rest. Where the mistake is a wrong operator whose correction is certain (`PGX101`, `PGX102`, `PGX106`, `PGX109`, `PGX110`, `PGX116`), the parser reports it and continues as if the correction had been written, so that the checker can report the other mistakes of the same expression; `??` is handed to the checker, which chooses the fix by the type of its left operand. Every other syntax error ends parsing with one diagnostic.

## Limits

An engine MUST reject an expression longer than 4,096 code points, or nested more than 32 deep, with `PGX005`. These numbers are fixed, not minimums, so that every engine accepts the same expressions.

The **length** of an expression is the number of code points of its source. The source of an embedded expression is the text between `${` and its closing `}`, without the whitespace around the expression there, which is insignificant ([Embedding](#embedding)). The source of an expression given on its own, as in an expression case of the conformance suite, is the whole text given, whitespace before and after the expression included: `1` preceded by 4,096 spaces is 4,097 code points long and is rejected.

The **depth** of an expression is the depth of its syntax tree, counted in nodes:

- An identifier and a literal have the depth 1.
- Every other expression — an operator, `?:`, a call of a function or a macro, a selection, an index, a list literal and a map literal — is one node, and has the depth 1 plus the greatest depth of its direct parts: its operands; its condition and branches; its receiver and arguments, the iteration variable of a macro included; its elements; its keys and values. A list or map literal without elements has the depth 1.
- Parentheses are not nodes and do not count: `((1))` has the depth 1, and `(input.n)` the depth 2, one for `input` and one for the selection. A negative number such as `-1` is the unary minus applied to a literal, and has the depth 2.
- The binary operators associate to the left, so a chain of them nests: `1 + 1 + 1` is `(1 + 1) + 1`, of depth 3, and a chain of 31 additions of literals has the depth 32, the most allowed. A condition of 30 alternatives joined by `||`, each a comparison such as `input.status == 'open'` of depth 3, has the depth 32; one more alternative is rejected. Such a condition is better written with `in` and a list, `input.status in ['open', 'pending']`, whose depth does not grow with the list.

Each embedded expression of a template has its own depth; the text around them does not count. `PGX005` is a syntax error: an expression beyond a limit is not type-checked.

An engine MAY stop an evaluation that has visited more than 100,000 elements in comprehension macros, summed over the whole evaluation, with `PGX309`.

## Idioms

How the common needs of a process are written in this profile. Each line is a whole value unless it says otherwise.

| Need | Expression |
| --- | --- |
| Pass a field on unchanged | `input.text` |
| Pass the whole input on | `input` |
| Pass the output of an earlier step on | `steps.renew.output` |
| Compare a field of a step's output with a literal | `steps.checkout.output.status == 'active'` |
| Build a string from text and a field | template `"Loan renewed for ${ input.memberId }"`, or `'Loan renewed for ' + input.memberId` |
| Read the context of the trigger | `trigger.previousFireTime` |
| Compare a number with a threshold | `input.total >= 100` |
| Combine conditions | `input.vip && (input.total > 100 \|\| !input.firstOrder)` |
| One of a list of values | `input.status in ['open', 'pending']` |
| A list contains a value | `'urgent' in input.tags` |
| An optional field is present | `has(input.coupon)` |
| A field is null | `input.closedAt == null` |
| Empty, and a length | `size(input.items) == 0`, `input.comment.size() > 200` |
| Arithmetic | `input.quantity * input.unitPriceCents` |
| Every tenth | `input.sequence % 10 == 0` |
| A default for an absent field | `has(input.note) ? input.note : 'none'` |
| A nullable field with a default | `input.closedAt != null ? input.closedAt : 'open'` |
| Filter | `input.items.filter(i, i.quantity > 1)` |
| Projection | `input.items.map(i, i.sku)` |
| Any item | `input.items.exists(i, i.backordered)` |
| Every item | `input.items.all(i, i.quantity > 0)` |
| Count matching items | `input.items.filter(i, i.backordered).size()` |
| First item, item at an index | `input.items[0]`, `input.items[2]` (an evaluation error when the list is shorter: guard with `size(input.items) > 2 ? … : …`) |
| A field several levels deep | `input.order.customer.address.city` |
| A conditional value | `input.total > 1000 ? 'manual' : 'auto'` |
| A path that may be absent, with a default | `has(input.order.shipping) && has(input.order.shipping.trackingId) ? input.order.shipping.trackingId : 'untracked'` |
| A field of one variant of a union | `input.payment.method == 'card' ? input.payment.last4 : input.payment.iban` |
| Compare two fields | `input.paidCents >= input.dueCents` |
| A key in a map | `input.currency in state.rates` |
| A value from a map by a key that is a field | `state.rates[input.currency]` |
| A new object | `{'id': input.id, 'total': steps.price.output.totalCents}` |
| Timestamps | `timestamp(input.dueAt) < timestamp(trigger.firedAt)`, `timestamp(input.createdAt) + duration('48h')` |
| Text tests | `input.email.endsWith('@example.org')`, `input.sku.matches('^[A-Z]{3}-[0-9]+$')` |

A type mismatch is reported before the expression runs, never as a value: `input.total == '100'` (`PGX203`), `steps.checkout.output.stauts` (`PGX202`), `input.total.startsWith('1')` (`PGX204`).

### Not expressible in this profile

These common needs have no expression in this profile, by decision: none has a function in the standard definitions or the adopted [extensions](#functions-of-the-extension-libraries), and each would add a construct that engines must implement identically.

| Need | Why | What an author does instead |
| --- | --- | --- |
| Exact decimal arithmetic | Numbers are binary doubles and there is no decimal type ([Numbers, decimals and money](#numbers-decimals-and-money)). | Model amounts of money as integer minor units with the currency beside it, so that the arithmetic is `int` and exact. |
| Sum a field over a list | No sum and no fold macro. | Compute the sum in a step. |
| Merge two objects | A map literal cannot take the members of another map, and no function merges maps. | Write the object out field by field, with `has()` and defaults, or merge in a step. |
