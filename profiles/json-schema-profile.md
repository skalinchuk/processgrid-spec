# JSON Schema profile

This profile is normative: it binds every schema written in a manifest and every engine. Its assignability relation is defined in [`assignability.md`](assignability.md), which is part of the profile.

The ProcessGrid profile of JSON Schema is the subset of [JSON Schema 2020-12](https://json-schema.org/draft/2020-12) in which every type of ProcessGrid is written: the inputs, outputs and state of a process, the parameters of a skill, the data a connection carries. The subset is restricted so that a verifier can decide, for any two schemas in it, whether every value that one accepts is accepted by the other. That decision is what lets a process be checked before it runs: the output type of each step must be assignable to the input type of the step it feeds.

The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals.

## Conformance

A **profile schema** is a JSON Schema that is valid under the meta-schema [`json-schema-profile.schema.json`](json-schema-profile.schema.json) and satisfies every rule of this document. The meta-schema expresses as much of the profile as a JSON Schema can; [The rules the meta-schema cannot express](#the-rules-the-meta-schema-cannot-express) lists the rest. Where the meta-schema and this text disagree, this text decides.

- Every schema in a manifest, and every schema an engine derives from a native type and uses as the type of a manifest element, MUST be a profile schema.
- An engine MUST reject a schema that is not a profile schema, with a diagnostic at the offending location. It MUST NOT ignore a keyword it does not know, and MUST NOT accept a schema by treating an out-of-profile keyword as an annotation.
- An engine MAY rewrite a schema that it derives from a native type into a profile schema before it checks it, by the rules of [Normalisation of derived schemas](normalisation.md) and by no other rewrite, even one that accepts exactly the same instances ([RFC 0006](../rfcs/0006-normalisation-catalogue.md)). Each of those rules keeps the instances that the library that produced the schema accepts; the chapter also lists the constructs an engine rejects. A schema written in a manifest is never rewritten: it is a profile schema or it is rejected.

## Schemas and their kinds

A schema is a JSON object. The boolean schemas `true` and `false` MUST NOT be used as schemas, with one exception: `items: false` after `prefixItems` (see [Arrays](#arrays)). The schema `{}` accepts every JSON value.

Every schema is of exactly one of these kinds, and MUST contain the keywords of its kind and [annotations](#annotations), and no other keyword:

| Kind | Identified by | Keywords |
| --- | --- | --- |
| anything | no keyword but annotations | — |
| reference | `$ref` | `$ref` |
| literal | `const` or `enum`, without `type` | `const` or `enum` |
| union | `anyOf` or `oneOf` | one of `anyOf`, `oneOf` |
| null | `type: "null"` | `type`, `const`, `enum` |
| boolean | `type: "boolean"` | `type`, `const`, `enum` |
| string | `type: "string"` | `type`, `minLength`, `maxLength`, `pattern`, `format`, `contentEncoding`, `contentMediaType`, `const`, `enum` |
| number | `type: "number"` or `"integer"` | `type`, `minimum`, `maximum`, `exclusiveMinimum`, `exclusiveMaximum`, `multipleOf`, `const`, `enum` |
| array | `type: "array"` | `type`, `items`, `prefixItems`, `minItems`, `maxItems`, `uniqueItems` |
| record | `type: "object"` with `additionalProperties` `true` or `false` | `type`, `properties`, `required`, `additionalProperties` |
| map | `type: "object"` with `additionalProperties` a schema | `type`, `additionalProperties`, `propertyNames` |

The root of a document MAY in addition contain `$schema`, `$id` and `$defs`, and only the root MAY contain them.

- `$schema`, when present, MUST be `https://json-schema.org/draft/2020-12/schema`.
- `$id`, when present, MUST be a non-empty string. A subschema MUST NOT declare `$id`: the profile has no embedded resources.
- `$defs` maps names to schemas. A name MUST match `^[A-Za-z][A-Za-z0-9_.-]*$`.

An assertion keyword MUST NOT appear without `type`, except `const` and `enum` in a literal: `{"maxLength": 3}` accepts every value that is not a string, which is never what is meant.

### Annotations

`title`, `description`, `default`, `examples`, `deprecated`, `readOnly`, `writeOnly` and `$comment` MAY appear in every schema, with the types JSON Schema gives them. They have no effect on validation or on assignability. `contentEncoding` and `contentMediaType` MAY appear in a string schema and are annotations as well.

### Types

`type` is one of the JSON Schema type names `null`, `boolean`, `string`, `number`, `integer`, `array` and `object`, or an array of exactly two names of which one is `null`: `["string", "null"]` is the nullable form of a string schema. Any other array MUST NOT be used; a union of other types is written with `anyOf`.

A number is an integer when its fractional part is zero, however it is written: `1.0` is an integer.

**Integers are mathematical.** `type: integer` has no implicit bound: it admits every integer, however large, and so does `type: number` every number. An engine MUST represent, validate and compare integers and numbers of any size exactly, and MUST NOT bound them to the range of a machine integer or round them to a binary floating-point number. A bound that is meant, such as the safe integers of a language, is written with `minimum` and `maximum`.

### Literals

The values of `const` and `enum` MUST be scalars: strings, numbers, booleans or `null`. `enum` MUST be a non-empty array of distinct values; numbers are distinct when they differ mathematically, so `1` and `1.0` are the same value. When the schema declares `type`, every value MUST be of a declared type. When a schema has both `const` and `enum`, the value of `const` MUST be one of the values of `enum`: otherwise the schema admits no value. Values are compared as JSON data: `true` is not `1`, and `1` is `1.0`.

A single value SHOULD be written as `const`, not as an `enum` of one.

### Numbers

`minimum`, `maximum`, `exclusiveMinimum` and `exclusiveMaximum` are numbers; `multipleOf` is a number greater than zero. They MUST be interpreted as the exact decimal values they are written with. An engine MUST decide `multipleOf` and the bounds exactly, and MUST NOT decide them in binary floating point: `0.3` is a multiple of `0.1`.

The bounds of a schema MUST admit at least one value; so MUST `minLength` with `maxLength` and `minItems` with `maxItems`. Only the interval of the bounds is checked: the lower bound is not above the upper one, and they are not equal when either is exclusive. Neither the type `integer` nor `multipleOf` takes part, so `{type: integer, minimum: 1, exclusiveMaximum: 2, multipleOf: 3}`, which admits no number, is a profile schema; [assignability](assignability.md#numbers) decides such a schema by the numbers it admits.

### Strings

`minLength` and `maxLength` count Unicode code points. `pattern` is a regular expression of the [portable subset](#portable-regular-expressions). `format` MUST be one of the recognised formats, and an engine MUST assert it: a string that does not have the format is invalid.

| `format` | Meaning |
| --- | --- |
| `date` | `full-date` of [RFC 3339](https://www.rfc-editor.org/rfc/rfc3339#section-5.6) |
| `time` | `full-time` of RFC 3339, with its offset |
| `date-time` | `date-time` of RFC 3339, with its offset |
| `duration` | `duration` of RFC 3339, Appendix A |
| `email` | `Mailbox` of [RFC 5321](https://www.rfc-editor.org/rfc/rfc5321#section-4.1.2) |
| `uri` | `URI` of [RFC 3986](https://www.rfc-editor.org/rfc/rfc3986#section-3): absolute, with a scheme |
| `uuid` | `UUID` of [RFC 9562](https://www.rfc-editor.org/rfc/rfc9562#section-4) |
| `ipv4` | `dotted-quad` of [RFC 2673](https://www.rfc-editor.org/rfc/rfc2673#section-3.2) |
| `ipv6` | IPv6 address of [RFC 4291](https://www.rfc-editor.org/rfc/rfc4291#section-2.2) |
| `hostname` | host name of [RFC 1123](https://www.rfc-editor.org/rfc/rfc1123#section-2.1) |

A format is an opaque predicate for [assignability](assignability.md#strings): a string schema with a format is assignable only to one with the same format, and a format is never taken to prove a length or a pattern.

### Arrays

`items` is a schema. `prefixItems` is a non-empty array of schemas, one for each leading item; `items` beside it gives the schema of every further item, or is `false` when there are none. `items: false` MUST NOT appear without `prefixItems`. A tuple of two items is `{"type": "array", "prefixItems": [A, B], "items": false, "minItems": 2}`.

`uniqueItems: true` requires the items to be distinct as JSON data; numbers are compared mathematically.

### Objects

An object schema MUST state `additionalProperties`. The profile is closed by default in the sense that nothing is left to the default of JSON Schema, in which a missing `additionalProperties` means that any further member is allowed.

- A **record** has named members. `additionalProperties: false` closes it: a member not in `properties` makes the value invalid. `additionalProperties: true` opens it: further members of any value are allowed. Every name in `required` MUST be declared in `properties`. Manifest schemas SHOULD be closed; the rules for them are in [`docs/conventions.md`](../docs/conventions.md#closed-objects).
- A **map** has keys chosen by the author. `additionalProperties` is the schema of every value, and the map MUST NOT have `properties` or `required`. `propertyNames`, when present, constrains the keys, and MAY contain only `type: "string"`, `minLength`, `maxLength`, `pattern` and annotations. A map without `propertyNames` accepts every key.

**A key pattern `^.*$` is not every key.** `.` does not match a line terminator, so `pattern: "^.*$"` rejects a key that contains U+000A, U+000D, U+2028 or U+2029. A schema emitted with `patternProperties: {"^.*$": S}` and no `additionalProperties` therefore leaves those keys unconstrained, and has no exact rewrite into the profile: neither a map whose `propertyNames` has that pattern, which rejects those keys, nor a map without `propertyNames`, which constrains them by *S*, accepts the same objects. Such a schema is outside the profile; an engine that derives it from a native type MUST NOT rewrite it as though the pattern meant every key.

`patternProperties`, `minProperties`, `maxProperties`, `dependentRequired`, `dependentSchemas` and `unevaluatedProperties` are not in the profile.

### Unions

A union is a schema with `anyOf` or `oneOf` and nothing else but annotations. It MUST list two or more schemas, its **branches**. A schema MUST NOT have both keywords.

Let the **type set** of a schema be the JSON types its instances can have, where `number` stands for the numbers that are not integers and `integer` for the integers: `type: number` has the type set {`number`, `integer`}, `const: 1` has {`integer`}, a reference has the type set of its target, a union the union of its branches' sets, and `{}` every type.

A union MUST satisfy both conditions:

1. **Disjoint types.** For every two branches, their type sets without `object` are disjoint. `anyOf: [{type: number}, {type: integer}]` is not allowed: the integers are in both.
2. **Discriminated objects.** When two or more branches admit objects, every branch that admits objects MUST admit only objects, and those branches MUST be discriminated: there is a property name *p* such that every one of them, after following references, lists *p* in `required` and declares `properties.`*p* as a schema (or a reference to a schema) with `const`, and the `const` values of the branches are pairwise distinct.

Under these conditions no instance is valid against two branches, so `anyOf` and `oneOf` accept the same instances; `anyOf` is RECOMMENDED. An instance selects its branch by its JSON type and, for an object, by the value of the discriminator.

`allOf`, `not` and `if`/`then`/`else` are not in the profile.

### References

`$ref` MUST stand alone beside annotations and MUST be one of:

- `#/$defs/<name>`, a definition of the same document;
- a relative path to a schema file of the repository, `<path>.schema.json`, optionally followed by `#/$defs/<name>`.

The reference MUST resolve. `#`, `$anchor`, `$dynamicRef` and `$dynamicAnchor` MUST NOT be used.

Recursion is allowed only through references to definitions, and only when it is **guarded**: every cycle of references MUST pass through `properties`, `items`, `prefixItems` or the `additionalProperties` of a map. A definition that is a union with a reference to itself as a branch is not guarded and is not allowed. The root of a schema file is part of the cycles as a definition is: two files whose roots refer to each other, directly or through definitions, form a cycle that is not guarded.

## Portable regular expressions

JSON Schema says that `pattern` is an ECMA-262 regular expression, and engines in other languages use their own dialect. A pattern of the profile MUST be in the subset below, which every engine can implement with the same result for every input. An engine MUST decide a pattern with the meaning given here, translating it into the dialect of its regular-expression library where the native meaning differs. This section is the one definition of the subset: the [expression profile](expression-cel.md#patterns) uses it for the pattern of `matches`.

### Matching and anchoring

A pattern is matched against the string as a sequence of Unicode code points. It is **unanchored**, as in JSON Schema: a string is valid when the pattern matches some part of it, so `pattern: "[0-9]"` accepts `"a1b"`. A pattern that is meant to describe the whole string SHOULD be written between `^` and `$`.

### Grammar

```abnf
pattern      = alternative *( "|" alternative )
alternative  = *term
term         = "^" / "$" / atom [ quantifier ]
atom         = literal / "." / escape / class / group
group        = "(" [ "?:" ] pattern ")"
quantifier   = ( "*" / "+" / "?" / "{" count [ "," [ count ] ] "}" ) [ "?" ]
count        = 1*DIGIT
literal      = <any code point except ^ $ \ . * + ? ( ) [ ] { } | and the surrogates U+D800 to U+DFFF>
escape       = "\" ( "d" / "D" / "w" / "W" / "s" / "S" / control / hex / unicode / syntax )
class        = "[" [ "^" ] 1*class-item "]"
class-item   = class-atom [ "-" class-atom ]
class-atom   = <any code point except \ ] [ and the surrogates> / "\" ( "d" / "w" / "s" / control / hex / unicode / syntax / "-" )
control      = "t" / "n" / "v" / "f" / "r"
hex          = "x" 2HEXDIG
unicode      = "u" 4HEXDIG                ; not a surrogate, U+D800 to U+DFFF
syntax       = "^" / "$" / "\" / "." / "*" / "+" / "?" / "(" / ")" / "[" / "]" / "{" / "}" / "|" / "/"
```

with these further constraints:

- In `{m,n}`, *m* MUST NOT exceed *n*. A quantifier MUST NOT follow `^`, `$` or another quantifier (the optional `?` that makes a quantifier lazy is part of it).
- In a class, a range `a-b` MUST have single characters at both ends, both ASCII, with *a* not after *b*. An unescaped `-` that does not form a range MUST be the first or the last item of the class. A class MUST NOT contain `&&`, `~~` or `||`, which are reserved for set operations.

### Meaning

| Construct | Meaning |
| --- | --- |
| literal, `\xHH`, `\uHHHH`, `\t \n \v \f \r` | that code point |
| `\` and a syntax character | that character |
| `.` | any code point except the line terminators U+000A, U+000D, U+2028 and U+2029 |
| `\d`, `\D` | `[0-9]` and its complement |
| `\w`, `\W` | `[A-Za-z0-9_]` and its complement |
| `\s`, `\S` | `[\t\n\v\f\r ]` and its complement |
| `[…]`, `[^…]` | one code point in the class, or not in it |
| `^` | the start of the input |
| `$` | the end of the input, and nowhere else |
| `( )`, `(?: )` | grouping; whether a group captures has no effect on whether the pattern matches |
| `*`, `+`, `?`, `{m}`, `{m,}`, `{m,n}`, and their lazy forms | repetition; lazy and greedy forms accept the same strings |

`\D`, `\W` and `\S` MUST NOT appear inside a class.

### What is left out, and why

| Construct | Why it is not portable |
| --- | --- |
| Unicode property escapes `\p{…}`, `\P{…}` | Python's `re` does not understand them. |
| Backreferences `\1`, `\k<…>` | Not regular: they would make pattern inclusion undecidable, and engines differ on groups that did not take part. |
| Lookahead and lookbehind `(?=`, `(?!`, `(?<=`, `(?<!` | Dialects differ in what they allow inside lookbehind; they also make inclusion much harder to decide. |
| Named groups `(?<…>`, `(?P<…>` | Two incompatible syntaxes. |
| Flags, inline `(?i)` or otherwise | ECMA-262 has no inline flags; case-insensitive matching differs between Unicode versions and libraries. |
| `$` before a final newline | In Python `$` also matches before a newline at the end of the string; in ECMA-262 it does not. The profile defines `$` as the end of the input. |
| Unicode meaning of `\d`, `\w`, `\s` | In Python they match Unicode digits, letters and spaces; in ECMA-262 `\d` and `\w` are ASCII and `\s` is a different Unicode set. The profile fixes the ASCII meaning. |
| `.` and line terminators | Python's `.` excludes only U+000A; ECMA-262 excludes four code points. |
| Word boundaries `\b`, `\B` | Defined by `\w`, whose meaning differs; not needed for the types of data. |
| `\A`, `\Z`, `\z`, `\G`, `\N{…}`, `\U…`, `\cX`, `\0`, octal escapes | Specific to one dialect, or with different meanings. |
| `x{,n}`, a lone `{` or `}`, a lone `]` | A quantifier in Python and literal text in ECMA-262, or an error in the `u` mode of ECMA-262. |
| `[]`, `[^]`, `]` first in a class | An empty class in ECMA-262; a literal `]` in Python. |
| Ranges with non-ASCII ends | Kept out of the first version of the subset; a literal non-ASCII character is allowed. |
| Identity escapes of other characters, such as `\-` outside a class or `\'` | An error in the `u` mode of ECMA-262. |

### Translation (informative)

A Python engine can implement the meaning by translating the pattern before it calls `re.search`: `$` becomes `\Z`; `.` becomes `[^\n\r  ]`; `\d`, `\w`, `\s` and their complements become the explicit classes of the table. An ECMA-262 engine uses the `u` flag, so that a pattern is matched by code points, and replaces `\s` and `\S` with the explicit classes. Both translations are mechanical because the subset has no construct whose meaning depends on context.

## Keywords outside the profile

| Keyword | Why it is left out |
| --- | --- |
| `not` | Negation makes inclusion between schemas expensive to decide and hard to explain in a diagnostic. |
| `if`, `then`, `else` | A general conditional; a choice between shapes is a discriminated union. |
| `allOf` | An intersection; the profile has none, so that every schema has one kind. |
| `patternProperties` | Splits the keys of an object by pattern; a map constrains its keys with `propertyNames`. |
| `additionalItems`, `items` as an array | The draft 7 form of tuples; the profile uses `prefixItems`. |
| `contains`, `minContains`, `maxContains` | Existential conditions on arrays. |
| `dependentRequired`, `dependentSchemas`, `dependencies` | Conditions on the presence of members. |
| `unevaluatedProperties`, `unevaluatedItems` | Depend on the annotations of other subschemas. |
| `minProperties`, `maxProperties` | Not needed by the types of data, and they interact with closed records. |
| `$anchor`, `$dynamicRef`, `$dynamicAnchor`, `$recursiveRef`, `$recursiveAnchor`, `$vocabulary`, `definitions` | References are by pointer into `$defs` only. |
| `contentSchema` | Describes the decoded content of a string. |
| any keyword JSON Schema does not define, such as `discriminator` | An engine MUST NOT guess what it means. |

## The rules the meta-schema cannot express

The meta-schema closes every kind of schema, fixes where each keyword may stand and what type its value has, recognises the formats and checks that a pattern is made of the tokens of the subset. These rules are beyond a JSON Schema and an engine MUST check them by code:

| Rule | Why the meta-schema cannot check it |
| --- | --- |
| A pattern parses under the [grammar](#grammar): groups balance, quantifiers follow an atom, ranges are ordered and ASCII. | Balanced parentheses are not a regular language; the meta-schema checks only the tokens. |
| A union satisfies [disjoint types and discriminated objects](#unions). | It compares the branches with each other and follows references. |
| A reference resolves. | A JSON Schema cannot look up the target of a string. |
| Recursion is [guarded](#references). | It needs the graph of references. |
| Every name in `required` is declared in `properties`. | It compares two keywords' values. |
| `const` and `enum` values have the declared type, `null` only with a nullable type, integers only with `integer`. | It compares two keywords' values. |
| `const` beside `enum` is one of its values. | It compares two keywords' values. |
| `items: false` appears only beside `prefixItems`. | It depends on the value of `items`. |
| The bounds of a schema admit a value. | It compares two keywords' values. |

## Assignability

A schema *S* is **assignable** to a schema *T* when the algorithm of [`assignability.md`](assignability.md) answers so: every instance valid against *S* is then valid against *T*. This is the relation a verifier decides for every edge of a process: the output type of a step is the source, the input type it feeds is the target. The algorithm, the conservative cases in which it answers "not assignable" although the inclusion holds, and the rule that an engine answers exactly as it does, are in that document.
