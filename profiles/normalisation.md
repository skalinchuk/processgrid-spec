# Normalisation of derived schemas

An engine derives many types from the native types of its language — a Pydantic model in Python, a Zod or TypeBox schema in TypeScript — instead of reading them from a manifest. The libraries emit JSON Schema, but not always a profile schema: an object without `additionalProperties`, a nullable field written as a union with `null`, a draft 7 tuple. The [type profile](json-schema-profile.md#conformance) lets an engine rewrite such a schema into a profile schema by rewrites that accept exactly the instances the emitted schema accepts. This chapter lists those rewrites — the only ones an engine may apply — the constructs that have none, and what an engine reports for them.

This chapter is normative and part of the type profile. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals.

## Contents

- [Scope](#scope)
- [The procedure](#the-procedure)
- [The rules](#the-rules)
- [Rejections](#rejections)
- [Where the shapes come from](#where-the-shapes-come-from)
- [Test pairs](#test-pairs)

## Scope

Normalisation applies to a schema that an engine **derives** from a native type and uses as the type of a manifest element: the input or output of a skill written in code, for instance. A schema written in a manifest is never normalised: it is a profile schema or it is rejected ([Conformance](json-schema-profile.md#conformance)).

The emitted schema is read as the dialect its library emits. Pydantic and Zod emit JSON Schema 2020-12; TypeBox emits draft 7 for tuples (`items` as a list) and identifies definitions by `$id`. A rule that depends on the dialect says so.

## The procedure

**P-NORM-PROC-1.** An engine that uses a derived schema MUST either use it as it is, when it is a profile schema, or normalise it by the rules of this chapter and use the result, when that is a profile schema. Each rule accepts exactly the instances its input accepts, so the result describes what the native type validates as far as the emitted schema does.

**P-NORM-PROC-2.** To normalise, an engine applies the rules [P-NORM-2](#p-norm-2) to [P-NORM-4](#p-norm-4) to the whole document, then every other rule to each subschema, the innermost first, in the order in which they are listed, and repeats the whole until no rule changes the schema. A rule applies only where its condition holds; a rule whose condition does not hold leaves the schema as it is.

**P-NORM-PROC-3.** An engine MUST NOT apply any other rewrite, even one that accepts exactly the instances its input accepts: the double negation `{not: {not: {type: string}}}` is not rewritten to `{type: string}`, and is rejected by [P-REJECT-9](#p-reject-9). In particular it MUST NOT apply a rewrite that changes which instances are accepted, however small the change, and MUST NOT drop a keyword it does not know, a pattern it cannot read or a constraint it cannot express. The type profile of 0.1.0 allowed any rewrite that kept the instances; the catalogue replaced that permission, which is breaking for an engine that relied on another rewrite ([RFC 0006](../rfcs/0006-normalisation-catalogue.md)).

**P-NORM-PROC-4.** When the result is not a profile schema, the engine MUST reject the native type, with the diagnostic that the profile check of the result gives ([Rejections](#rejections)): the code of the [schema diagnostics](../schemas/common/schema-diagnostics.json) for what the [meta-schema](json-schema-profile.schema.json) rejects, which is `PGS019` for a schema of no kind, and the code of the static rule ([PGV004](../docs/validation.md#pgv004)–[PGV011](../docs/validation.md#pgv011)) for what only code can check. The diagnostic names the native type and the location in the emitted schema.

Two engines that derive the same schema therefore accept or reject it alike, and accept it with schemas that admit the same instances.

## The rules

Each rule gives its condition and its result. "An object schema" is a schema whose `type` is or includes `object`.

<a id="p-norm-1"></a>**P-NORM-1. A profile schema is kept.** A derived schema that is already a profile schema MAY be used as it is. The rules below may still change it — `oneOf` into `anyOf`, an `enum` of one into `const` — and their result is a profile schema that accepts the same instances, so either may be used.

<a id="p-norm-2"></a>**P-NORM-2. A reference to the root.** When the document refers to its own root (`$ref: "#"`, emitted by Zod for a recursive type), the root's keywords other than `$schema`, `$id` and `$defs` move into a new definition, named by the root's `title` or `Root` and made unique, every `$ref: "#"` becomes a reference to it, and the root becomes `$ref` to it.

<a id="p-norm-3"></a>**P-NORM-3. A reference by `$id`.** When a definition declares `$id` and a reference names that identifier (TypeBox), the reference becomes `#/$defs/<name>` and the `$id` of the definition is removed.

<a id="p-norm-4"></a>**P-NORM-4. A definition name outside the profile.** A name of `$defs` that does not match `^[A-Za-z][A-Za-z0-9_.-]*$` is renamed: every other character becomes `_`, `D` is put in front when the name does not begin with a letter, and the name is made unique. Every reference to it follows.

<a id="p-norm-5"></a>**P-NORM-5. The OpenAPI discriminator.** The keyword `discriminator`, which Pydantic emits beside a tagged union, is removed. JSON Schema ignores it.

<a id="p-norm-6"></a>**P-NORM-6. A format the profile does not recognise.** A `format` that is not one of the [recognised formats](json-schema-profile.md#strings), such as `binary` or `base64`, is removed. JSON Schema 2020-12 treats `format` as an annotation unless a validator opts in, and the libraries use these values as hints, without validating them.

<a id="p-norm-7"></a>**P-NORM-7. A draft 7 tuple.** `items` that is a list becomes `prefixItems`, and `additionalItems`, when present, becomes `items`. Exact under the draft 7 reading that the emitter intends; under 2020-12 the input is not a valid schema.

<a id="p-norm-8"></a>**P-NORM-8. A pattern of keys that matches every key.** An object schema whose only key constraint is `patternProperties` with one pattern that matches every string — `""`, `.*`, `^`, `^.*`, `(.*)` or `^(.*)`, each of which matches the empty prefix of any key — and that has no `properties` and no `additionalProperties`, becomes a map: `additionalProperties` is the schema of that pattern, and `patternProperties` is removed. The pattern `^.*$` is not among them: see [P-REJECT-4](#p-reject-4).

<a id="p-norm-9"></a>**P-NORM-9. An empty schema for further members.** An object schema with `properties` or `required` whose `additionalProperties` is a schema of annotations only, such as `{}`, gets `additionalProperties: true`.

<a id="p-norm-10"></a>**P-NORM-10. An open object made explicit.** An object schema without `additionalProperties` and without `patternProperties` gets `additionalProperties: true`, which is what the missing keyword means. None of the three libraries closes an object unless it is asked to.

<a id="p-norm-11"></a>**P-NORM-11. An intersection of one.** `allOf` with one member, beside annotations only, is replaced by its member, with the annotations kept.

<a id="p-norm-12"></a>**P-NORM-12. An intersection of open objects.** `allOf`, beside annotations only, whose members are all — after following references — schemas whose `type` is exactly `object` (the string, or a list of that one value), with `additionalProperties: true` or without it, and with no keyword but `type`, `properties`, `required`, `additionalProperties` and annotations, becomes one object schema: the union of their `properties`, the union of their `required`, and `additionalProperties: true`. When two members declare the same property with schemas that differ as JSON data, the rule does not apply. A closed member would reject the members of the others, which a merge would not, so it blocks the rule. A member whose `type` also admits another type, such as the nullable object `type: [object, "null"]`, blocks it too: when every member admits `null`, so does the intersection, which the merged `type: object` would not, and the rule does not distinguish that from a member that excludes `null`. No other rule removes such an `allOf`, so the schema is rejected by [P-REJECT-6](#p-reject-6).

<a id="p-norm-13"></a>**P-NORM-13. A union nested in a union.** An `anyOf` branch that is itself a schema with `anyOf` and nothing else is replaced by its branches.

<a id="p-norm-14"></a>**P-NORM-14. A union of literals.** An `anyOf` or `oneOf`, beside annotations only, whose branches are all literals — schemas with `const`, `enum` and `type` and annotations only — becomes one `enum`: for `anyOf` every value some branch admits, for `oneOf` every value exactly one branch admits, where a branch admits the values of its `const` and `enum` together that have its `type`. When every branch has the same one `type`, the result has it. When no value remains, the rule does not apply.

<a id="p-norm-15"></a>**P-NORM-15. A nullable union.** An `anyOf` of exactly two branches, beside annotations only, one of which is `{type: "null"}` and the other a schema with one `type` other than `null`, becomes the other branch with `type: [T, "null"]`; its `const`, when it has one, becomes an `enum` of that value and `null`, and its `enum` gains `null`. The annotations of the union are kept.

<a id="p-norm-16"></a>**P-NORM-16. A union that cannot overlap.** `oneOf` with two or more branches, without `anyOf` beside it, whose branches satisfy the conditions of a profile [union](json-schema-profile.md#unions) — disjoint types and discriminated objects — becomes `anyOf`. No instance is valid against two such branches, so the two keywords accept the same instances.

<a id="p-norm-17"></a>**P-NORM-17. A literal inside its enumeration.** A schema with `const` and an `enum` that lists the value of `const` loses the `enum`. A `const` outside its `enum` admits no value and is left for the profile check ([P-REJECT-8](#p-reject-8)).

<a id="p-norm-18"></a>**P-NORM-18. An enumeration of one.** An `enum` with one value, without `const`, becomes `const`, as the profile [recommends](json-schema-profile.md#literals).

## Rejections

A construct below has no rewrite that keeps the instances. A derived schema that holds one, after normalisation, is not a profile schema, and the engine rejects it by P-NORM-PROC-4. Each rejection gives the code an engine reports and how an author changes the native type so that its schema is accepted.

| Rejection | Construct | Code | Authoring fix |
| --- | --- | --- | --- |
| <a id="p-reject-1"></a>`P-REJECT-1` | A `pattern` outside the [portable subset](json-schema-profile.md#portable-regular-expressions): a Unicode property escape (`\p{L}`), lookaround (Zod's `duration`), a named group. The equivalent expansions need Unicode tables or complementation, and no longer are mechanical. | `PGS019` | Write the pattern with the constructs of the subset — an explicit class such as `[A-Za-z]` for letters — or, for a duration, use the `duration` format instead of the library's pattern. |
| <a id="p-reject-2"></a>`P-REJECT-2` | A union of object types without a discriminator. The instances do not say which branch they belong to. | `PGV005` | Give every object variant a required tag fixed to a distinct literal: a `Literal` field with `Field(discriminator=…)` in Pydantic, `z.discriminatedUnion` in Zod, a `Type.Literal` property in TypeBox. |
| <a id="p-reject-3"></a>`P-REJECT-3` | `patternProperties` with a pattern that does not match every key, and no `additionalProperties`. Keys that do not match are unconstrained, while the profile's map constrains every key. | `PGS019` | Constrain the keys of the map with `propertyNames`, as Zod does for `z.record(z.string().regex(…), V)`, or leave the keys unconstrained in the native type and check them in the skill. |
| <a id="p-reject-4"></a>`P-REJECT-4` | `patternProperties` with the pattern `^.*$` or `^(.*)$` (TypeBox's `Type.Record`). `.` does not match a line terminator, so a key that contains one is unconstrained, and a map would constrain it: the rewrite would accept fewer objects ([the profile](json-schema-profile.md#objects)). | `PGS019` | Declare the map with `additionalProperties` and no key pattern, for example `Type.Unsafe` with `{type: "object", additionalProperties: V}`. |
| <a id="p-reject-5"></a>`P-REJECT-5` | A `type` value that JSON Schema does not define, such as `type: "rest"` from TypeBox's `Type.Rest` inside a tuple. It is not a schema of anything. | `PGS019` | Give the tuple a fixed length, or use an array of one item type. |
| <a id="p-reject-6"></a>`P-REJECT-6` | An intersection (`allOf`) that P-NORM-11 and P-NORM-12 do not remove: a closed member, a member whose `type` is not exactly `object` — one that is not an object, or a nullable object — members that declare one property differently. Its instances are the values that every member accepts, which no profile schema of the members' kinds states. | `PGS019` | Declare one object type with all the fields, instead of an intersection of closed types. |
| <a id="p-reject-7"></a>`P-REJECT-7` | Bounds that admit no value, such as a `minLength` greater than the `maxLength`. The type has no value, which is a mistake in the native type, not in the emitted schema. | `PGV010` | Correct the bounds of the native type. |
| <a id="p-reject-8"></a>`P-REJECT-8` | A `const` outside the `enum` beside it, or a literal value of a type the schema does not declare. | `PGV009` | Correct the literal of the native type, or its type. |
| <a id="p-reject-9"></a>`P-REJECT-9` | A keyword outside the profile that no rule removes: `not` (Zod's `z.never()`), `if`, `then` and `else`, `dependentRequired`, `dependentSchemas`, `minProperties` and `maxProperties`, `contains`, `unevaluatedProperties`. Each constrains instances in a way the profile cannot state. | `PGS019` | Remove the constraint from the native type, or move it into the skill, which checks it at run time. |

The code is the one the profile check gives the normalised schema: `PGS019` where the meta-schema finds a schema of no kind, and a code of the static rules where only code can see the problem. An engine reports it at the location in the emitted schema.

What the emitted schema does not say is out of reach of normalisation: a refinement that the library checks by code, Pydantic's decimal places, the offsets a time accepts. The schema accepts more than the native type; the profile check cannot see it, and the [spike's report](../spikes/schema-profile/corpus-report.md) lists the places where it was seen.

## Where the shapes come from

The rules and the rejections are those that the 59 type shapes of the schema-profile spike need, as emitted by Pydantic 2.14.4, Zod 4.6.7 and TypeBox 1.4.7 ([corpus](../spikes/schema-profile/corpus/README.md), [report](../spikes/schema-profile/corpus-report.md)). With them, 55, 55 and 53 of the 59 shapes are usable, against 31, 30 and 30 as emitted. P-NORM-4, P-NORM-8, P-NORM-11, P-NORM-13, P-NORM-17 and P-NORM-18 did not fire on the corpus; they rewrite forms that other versions and options of the libraries emit, and the pairs below give one constructed schema for each. P-REJECT-6 to P-REJECT-9 come from the profile's list of what it leaves out, with a constructed schema each.

## Test pairs

[`normalisation-pairs.yaml`](normalisation-pairs.yaml) holds pairs of an emitted schema and what normalisation makes of it: the profile schema, with the rules that produce it, or the rejection and its code. A pair from the corpus names its library and shape; a constructed pair says what it stands for.

| Member of a pair | Meaning |
| --- | --- |
| `id` | The identifier of the pair, unique in the file. |
| `library` | `pydantic`, `zod` or `typebox`. |
| `shape` | The shape of the corpus the schema was emitted for, or `constructed`. |
| `note` | For a constructed pair, the native type it stands for. |
| `emitted` | The schema as the library emits it. |
| `rules` | With `normalised`: the rules that apply, in the numbering of this chapter. |
| `normalised` | The profile schema that normalisation gives. |
| `rejection` | Instead of `rules` and `normalised`: the rejection that applies. |
| `code` | With `rejection`: the code an engine reports. |

The checker of this repository checks the file: every `normalised` schema is a profile schema, every `code` is in the [registry of codes](../schemas/common/diagnostic-codes.json), every rule and rejection of this chapter is cited by a pair and every cited one exists, and every `emitted` schema of a rejection is not a profile schema ([tools/README.md](../tools/README.md#normalisation-pairs)). That each `normalised` schema accepts exactly the instances of its `emitted` schema is the claim of the rules, which the spike's tests sample.
