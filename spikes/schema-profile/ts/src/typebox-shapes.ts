/**
 * The shared type shapes written as TypeBox 1.x schemas, the way an author would write
 * them: `Type.Object` with its defaults unless the shape is about unknown keys.
 */
import Type, { type TSchema } from "typebox";
import type { Inexpressible } from "./inexpressible.ts";

const Address = Type.Object({ street: Type.String(), city: Type.String() });

const Item = Type.Object({ sku: Type.String(), quantity: Type.Integer() });

const Cat = Type.Object({ kind: Type.Literal("cat"), lives: Type.Integer() });
const Dog = Type.Object({ kind: Type.Literal("dog"), good: Type.Boolean() });

const Created = Type.Object({ type: Type.Literal("created"), id: Type.String() });
const Deleted = Type.Object({
  type: Type.Literal("deleted"),
  id: Type.String(),
  reason: Type.String(),
});

const TreeNode = Type.Cyclic(
  {
    TreeNode: Type.Object({ value: Type.Integer(), children: Type.Array(Type.Ref("TreeNode")) }),
  },
  "TreeNode",
);

const ListNode = Type.Cyclic(
  {
    ListNode: Type.Object({
      value: Type.Integer(),
      next: Type.Union([Type.Ref("ListNode"), Type.Null()]),
    }),
  },
  "ListNode",
);

function Page<T extends TSchema>(item: T) {
  return Type.Object({
    items: Type.Array(item),
    total: Type.Integer(),
    nextCursor: Type.Union([Type.String(), Type.Null()]),
  });
}

const User = Type.Object({ id: Type.String(), name: Type.String() });
const Order = Type.Object({ id: Type.String(), amount: Type.Number() });

const Base = Type.Object({ id: Type.String(), created: Type.String({ format: "date-time" }) });

const Named = Type.Object({ name: Type.String() });
const Aged = Type.Object({ age: Type.Integer() });

export const SHAPES: Record<string, TSchema | Inexpressible> = {
  string: Type.String(),
  integer: Type.Integer(),
  number: Type.Number(),
  boolean: Type.Boolean(),
  null: Type.Null(),
  "object-required-fields": Type.Object({ name: Type.String(), age: Type.Integer() }),
  "optional-field": Type.Object({ name: Type.String(), nickname: Type.Optional(Type.String()) }),
  "nullable-field": Type.Object({
    name: Type.String(),
    middleName: Type.Union([Type.String(), Type.Null()]),
  }),
  "optional-nullable-field": Type.Object({
    name: Type.String(),
    middleName: Type.Optional(Type.Union([Type.String(), Type.Null()])),
  }),
  "nested-object": Type.Object({ name: Type.String(), address: Address }),
  "nullable-nested-object": Type.Object({
    name: Type.String(),
    address: Type.Union([Address, Type.Null()]),
  }),
  "extra-forbidden": Type.Object({ name: Type.String() }, { additionalProperties: false }),
  "extra-allowed": Type.Object({ name: Type.String() }, { additionalProperties: true }),
  "unknown-value": Type.Object({ kind: Type.String(), payload: Type.Unknown() }),
  "string-enum": Type.Enum(["red", "green", "blue"]),
  "integer-enum": Type.Enum([1, 2, 3]),
  "string-literal": Type.Literal("v1"),
  "literal-union-mixed": Type.Union([Type.Literal("auto"), Type.Literal(0)]),
  "array-of-strings": Type.Array(Type.String()),
  "array-of-objects": Type.Array(Item),
  tuple: Type.Tuple([Type.String(), Type.Integer()]),
  "tuple-with-rest": Type.Tuple([Type.String(), Type.Rest(Type.Array(Type.Integer()))]),
  "array-length": Type.Array(Type.String(), { minItems: 1, maxItems: 10 }),
  "array-unique": Type.Array(Type.String(), { uniqueItems: true }),
  "string-map": Type.Record(Type.String(), Type.Integer()),
  "map-of-objects": Type.Record(Type.String(), Item),
  "map-key-pattern": Type.Record(Type.String({ pattern: "^[a-z]+$" }), Type.Integer()),
  "discriminated-union": Type.Union([Cat, Dog]),
  "discriminated-union-field": Type.Object({
    at: Type.String({ format: "date-time" }),
    event: Type.Union([Created, Deleted]),
  }),
  "primitive-union": Type.Union([Type.String(), Type.Integer()]),
  "untagged-object-union": Type.Union([
    Type.Object({ email: Type.String() }),
    Type.Object({ phone: Type.String() }),
  ]),
  "recursive-tree": TreeNode,
  "recursive-linked-list": ListNode,
  date: Type.String({ format: "date" }),
  time: Type.String({ format: "time" }),
  "date-time": Type.String({ format: "date-time" }),
  duration: Type.String({ format: "duration" }),
  email: Type.String({ format: "email" }),
  uri: Type.String({ format: "uri" }),
  uuid: Type.String({ format: "uuid" }),
  bytes: Type.String({ contentEncoding: "base64" }),
  decimal: Type.String({ pattern: "^-?(0|[1-9][0-9]*)(\\.[0-9]+)?$" }),
  money: Type.Object({
    amount: Type.String({ pattern: "^-?(0|[1-9][0-9]{0,9})(\\.[0-9]{1,2})?$" }),
    currency: Type.String({ pattern: "^[A-Z]{3}$" }),
  }),
  "numeric-bounds-inclusive": Type.Integer({ minimum: 0, maximum: 100 }),
  "numeric-bounds-exclusive": Type.Number({ exclusiveMinimum: 0, exclusiveMaximum: 1 }),
  "multiple-of": Type.Object({
    step: Type.Integer({ multipleOf: 5 }),
    price: Type.Number({ multipleOf: 0.01 }),
  }),
  "constrained-integer": Type.Integer({ minimum: 1, maximum: 2147483647 }),
  "string-length": Type.String({ minLength: 1, maxLength: 64 }),
  "string-pattern": Type.String({ pattern: "^[a-z][a-z0-9-]*$" }),
  "string-pattern-unicode": Type.String({ pattern: "^\\p{L}+$" }),
  defaults: Type.Object({
    retries: Type.Optional(Type.Integer({ default: 3 })),
    mode: Type.Optional(
      Type.Union([Type.Literal("fast"), Type.Literal("safe")], { default: "fast" }),
    ),
    tags: Type.Optional(Type.Array(Type.String(), { default: [] })),
  }),
  "descriptions-titles": Type.Object(
    {
      name: Type.String({ title: "Name", description: "The name shown to customers." }),
      price: Type.Number({ title: "Price", description: "The price in the shop's currency." }),
    },
    { title: "Product", description: "A product offered for sale." },
  ),
  "deprecated-field": Type.Object({
    name: Type.String(),
    legacyCode: Type.Optional(Type.String({ deprecated: true })),
  }),
  "read-only-field": Type.Object({
    id: Type.Readonly(Type.String({ readOnly: true })),
    name: Type.String(),
  }),
  "generic-page": Page(Item),
  "generic-two-instances": Type.Object({ users: Page(User), orders: Page(Order) }),
  inheritance: Type.Object({ ...Base.properties, name: Type.String() }),
  intersection: Type.Intersect([Named, Aged]),
  refinement: Type.Refine(Type.Integer(), (value) => value % 2 === 0),
};
