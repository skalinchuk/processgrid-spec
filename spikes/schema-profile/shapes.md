# Type shapes

The shared set of type shapes that the emitter corpus is built from. Each shape is written once with each library — Pydantic v2 in [`pydantic_shapes.py`](pydantic_shapes.py), Zod in [`ts/src/zod-shapes.ts`](ts/src/zod-shapes.ts), TypeBox in [`ts/src/typebox-shapes.ts`](ts/src/typebox-shapes.ts) — the way an author of that library would write it, with the library's defaults unless the shape is about a setting. The emitted schemas are in [`corpus/`](corpus/README.md), one file per shape and library, named after the identifier in the first column.

The type column uses a neutral notation: `{a: T, b?: U}` is an object with a required `a` and an optional `b`; `T | null` is nullable; `[T, U]` is a tuple; `T[]` an array; `map<T>` an object with keys chosen by the author and values of type `T`; `"x"` a literal.

A shape that a library cannot express is recorded in `corpus/<library>/inexpressible.json` with the reason. A shape the library expresses but emits wrongly is still emitted: the corpus records what the library produces, and the [corpus report](corpus-report.md) says what is wrong with it.

| Shape | Type | Notes |
| --- | --- | --- |
| `string` | `string` | |
| `integer` | `integer` | Zod adds the bounds of a safe integer. |
| `number` | `number` | |
| `boolean` | `boolean` | |
| `null` | `null` | |
| `object-required-fields` | `{name: string, age: integer}` | Each library's default object: Pydantic ignores unknown keys, Zod strips them, TypeBox accepts them. |
| `optional-field` | `{name: string, nickname?: string}` | Pydantic cannot leave a field out without a default; the model uses `""`. |
| `nullable-field` | `{name: string, middleName: string \| null}` | Required but nullable. |
| `optional-nullable-field` | `{name: string, middleName?: string \| null}` | |
| `nested-object` | `{name: string, address: {street: string, city: string}}` | |
| `nullable-nested-object` | `{name: string, address: Address \| null}` | A nullable reference to a named object. |
| `extra-forbidden` | `{name: string}`, unknown keys rejected | Pydantic `extra="forbid"`, Zod `z.strictObject`, TypeBox `additionalProperties: false`. |
| `extra-allowed` | `{name: string, ...}`, unknown keys kept | Pydantic `extra="allow"`, Zod `z.looseObject`, TypeBox `additionalProperties: true`. |
| `unknown-value` | `{kind: string, payload: unknown}` | A member of any JSON type. |
| `string-enum` | `"red" \| "green" \| "blue"` | Pydantic `str` enum, Zod `z.enum`, TypeBox `Type.Enum`. |
| `integer-enum` | `1 \| 2 \| 3` | Pydantic `IntEnum`, Zod `z.enum` of an enum-like object, TypeBox `Type.Enum`. |
| `string-literal` | `"v1"` | |
| `literal-union-mixed` | `"auto" \| 0` | Literals of two JSON types. |
| `array-of-strings` | `string[]` | |
| `array-of-objects` | `{sku: string, quantity: integer}[]` | |
| `tuple` | `[string, integer]` | |
| `tuple-with-rest` | `[string, ...integer[]]` | A fixed head followed by a variadic tail. |
| `array-length` | `string[]`, 1 to 10 items | |
| `array-unique` | `string[]`, items unique | Pydantic `set[str]`. |
| `string-map` | `map<integer>` | |
| `map-of-objects` | `map<{sku: string, quantity: integer}>` | |
| `map-key-pattern` | `map<integer>`, keys match `^[a-z]+$` | |
| `discriminated-union` | `{kind: "cat", lives: integer} \| {kind: "dog", good: boolean}` | Pydantic `Field(discriminator=...)`, Zod `z.discriminatedUnion`, TypeBox `Type.Union` of objects with a literal tag. |
| `discriminated-union-field` | `{at: date-time, event: Created \| Deleted}` tagged by `type` | A tagged union as the type of a member. |
| `primitive-union` | `string \| integer` | |
| `untagged-object-union` | `{email: string} \| {phone: string}` | Two object types without a tag. |
| `recursive-tree` | `Node = {value: integer, children: Node[]}` | |
| `recursive-linked-list` | `List = {value: integer, next: List \| null}` | |
| `date` | full date, RFC 3339 | TypeBox has no date string type; `Type.String({format: "date"})`. |
| `time` | time of day | |
| `date-time` | date and time, RFC 3339 | Zod's default requires the offset `Z`. |
| `duration` | ISO 8601 duration | Pydantic `timedelta`. |
| `email` | e-mail address | Pydantic `EmailStr`. |
| `uri` | absolute URI | Pydantic `AnyUrl`, Zod `z.url()`. |
| `uuid` | UUID | |
| `bytes` | binary data as text | Pydantic `bytes`, Zod `z.base64()`, TypeBox a string with `contentEncoding`. |
| `decimal` | exact decimal number | Pydantic `Decimal`; Zod and TypeBox a string with a decimal pattern, since JavaScript numbers are binary. |
| `money` | `{amount: decimal with 2 places, currency: ^[A-Z]{3}$}` | |
| `numeric-bounds-inclusive` | integer, 0 ≤ x ≤ 100 | |
| `numeric-bounds-exclusive` | number, 0 < x < 1 | |
| `multiple-of` | `{step: integer multiple of 5, price: number multiple of 0.01}` | |
| `constrained-integer` | integer, 1 ≤ x ≤ 2147483647 | A positive 32-bit integer. |
| `string-length` | string of 1 to 64 characters | |
| `string-pattern` | string matching `^[a-z][a-z0-9-]*$` | |
| `string-pattern-unicode` | string matching `^\p{L}+$` | A Unicode property escape, which the portable regular-expression subset forbids. |
| `defaults` | `{retries?: integer = 3, mode?: "fast" \| "safe" = "fast", tags?: string[] = []}` | |
| `descriptions-titles` | `{name: string, price: number}` with titles and descriptions | |
| `deprecated-field` | `{name: string, legacyCode?: string}`, `legacyCode` deprecated | Pydantic adds `null` to the type, because the default is `None`. |
| `read-only-field` | `{id: string, name: string}`, `id` read-only | Pydantic has no read-only marker; the keyword is written explicitly. |
| `generic-page` | `Page<Item> = {items: Item[], total: integer, nextCursor: string \| null}` | A generic type instantiated once. |
| `generic-two-instances` | `{users: Page<User>, orders: Page<Order>}` | Two instances of one generic type: how definitions are named. |
| `inheritance` | `Derived = Base & {name: string}`, `Base = {id: string, created: date-time}` | Pydantic subclass, Zod `.extend`, TypeBox spread of the base's properties. |
| `intersection` | `{name: string} & {age: integer}` | Pydantic multiple inheritance, Zod `z.intersection`, TypeBox `Type.Intersect`. |
| `refinement` | even integer, checked by code | A custom check that JSON Schema cannot express. |

59 shapes.
