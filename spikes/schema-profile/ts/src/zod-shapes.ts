/**
 * The shared type shapes written as Zod 4 schemas, the way an author would write them:
 * `z.object` (which strips unknown keys) unless the shape is about unknown keys.
 */
import { z } from "zod";
import { inexpressible, type Inexpressible } from "./inexpressible.ts";

const Address = z.object({ street: z.string(), city: z.string() });

const Item = z.object({ sku: z.string(), quantity: z.number().int() });

const Cat = z.object({ kind: z.literal("cat"), lives: z.number().int() });
const Dog = z.object({ kind: z.literal("dog"), good: z.boolean() });

const Created = z.object({ type: z.literal("created"), id: z.string() });
const Deleted = z.object({ type: z.literal("deleted"), id: z.string(), reason: z.string() });

interface TreeNode {
  value: number;
  children: TreeNode[];
}
const TreeNode: z.ZodType<TreeNode> = z.object({
  value: z.number().int(),
  get children(): z.ZodArray<z.ZodType<TreeNode>> {
    return z.array(TreeNode);
  },
});

interface ListNode {
  value: number;
  next: ListNode | null;
}
const ListNode: z.ZodType<ListNode> = z.object({
  value: z.number().int(),
  get next(): z.ZodNullable<z.ZodType<ListNode>> {
    return z.nullable(ListNode);
  },
});

function Page<T extends z.ZodType>(item: T) {
  return z.object({
    items: z.array(item),
    total: z.number().int(),
    nextCursor: z.string().nullable(),
  });
}

const User = z.object({ id: z.string(), name: z.string() });
const Order = z.object({ id: z.string(), amount: z.number() });

const Base = z.object({ id: z.string(), created: z.iso.datetime() });

const Named = z.object({ name: z.string() });
const Aged = z.object({ age: z.number().int() });

/** An enum-like object: Node runs the sources with type stripping, which has no `enum`. */
const Priority = { Low: 1, Medium: 2, High: 3 } as const;

export const SHAPES: Record<string, z.ZodType | Inexpressible> = {
  string: z.string(),
  integer: z.number().int(),
  number: z.number(),
  boolean: z.boolean(),
  null: z.null(),
  "object-required-fields": z.object({ name: z.string(), age: z.number().int() }),
  "optional-field": z.object({ name: z.string(), nickname: z.string().optional() }),
  "nullable-field": z.object({ name: z.string(), middleName: z.string().nullable() }),
  "optional-nullable-field": z.object({ name: z.string(), middleName: z.string().nullish() }),
  "nested-object": z.object({ name: z.string(), address: Address }),
  "nullable-nested-object": z.object({ name: z.string(), address: Address.nullable() }),
  "extra-forbidden": z.strictObject({ name: z.string() }),
  "extra-allowed": z.looseObject({ name: z.string() }),
  "unknown-value": z.object({ kind: z.string(), payload: z.unknown() }),
  "string-enum": z.enum(["red", "green", "blue"]),
  "integer-enum": z.enum(Priority),
  "string-literal": z.literal("v1"),
  "literal-union-mixed": z.literal(["auto", 0]),
  "array-of-strings": z.array(z.string()),
  "array-of-objects": z.array(Item),
  tuple: z.tuple([z.string(), z.number().int()]),
  "tuple-with-rest": z.tuple([z.string()], z.number().int()),
  "array-length": z.array(z.string()).min(1).max(10),
  "array-unique": inexpressible(
    "Zod has no uniqueness constraint for arrays. z.set() validates a JavaScript Set, " +
      "which is not JSON data, and z.toJSONSchema rejects it.",
  ),
  "string-map": z.record(z.string(), z.number().int()),
  "map-of-objects": z.record(z.string(), Item),
  "map-key-pattern": z.record(z.string().regex(/^[a-z]+$/), z.number().int()),
  "discriminated-union": z.discriminatedUnion("kind", [Cat, Dog]),
  "discriminated-union-field": z.object({
    at: z.iso.datetime(),
    event: z.discriminatedUnion("type", [Created, Deleted]),
  }),
  "primitive-union": z.union([z.string(), z.number().int()]),
  "untagged-object-union": z.union([
    z.object({ email: z.string() }),
    z.object({ phone: z.string() }),
  ]),
  "recursive-tree": TreeNode,
  "recursive-linked-list": ListNode,
  date: z.iso.date(),
  time: z.iso.time(),
  "date-time": z.iso.datetime(),
  duration: z.iso.duration(),
  email: z.email(),
  uri: z.url(),
  uuid: z.uuid(),
  bytes: z.base64(),
  decimal: z.string().regex(/^-?(0|[1-9][0-9]*)(\.[0-9]+)?$/),
  money: z.object({
    amount: z.string().regex(/^-?(0|[1-9][0-9]{0,9})(\.[0-9]{1,2})?$/),
    currency: z.string().regex(/^[A-Z]{3}$/),
  }),
  "numeric-bounds-inclusive": z.number().int().min(0).max(100),
  "numeric-bounds-exclusive": z.number().gt(0).lt(1),
  "multiple-of": z.object({
    step: z.number().int().multipleOf(5),
    price: z.number().multipleOf(0.01),
  }),
  "constrained-integer": z.number().int().min(1).max(2147483647),
  "string-length": z.string().min(1).max(64),
  "string-pattern": z.string().regex(/^[a-z][a-z0-9-]*$/),
  "string-pattern-unicode": z.string().regex(/^\p{L}+$/u),
  defaults: z.object({
    retries: z.number().int().default(3),
    mode: z.enum(["fast", "safe"]).default("fast"),
    tags: z.array(z.string()).default([]),
  }),
  "descriptions-titles": z
    .object({
      name: z.string().meta({ title: "Name", description: "The name shown to customers." }),
      price: z.number().meta({ title: "Price", description: "The price in the shop's currency." }),
    })
    .meta({ title: "Product", description: "A product offered for sale." }),
  "deprecated-field": z.object({
    name: z.string(),
    legacyCode: z.string().optional().meta({ deprecated: true }),
  }),
  "read-only-field": z.object({ id: z.string().readonly(), name: z.string() }),
  "generic-page": Page(Item),
  "generic-two-instances": z.object({ users: Page(User), orders: Page(Order) }),
  inheritance: Base.extend({ name: z.string() }),
  intersection: z.intersection(Named, Aged),
  refinement: z
    .number()
    .int()
    .refine((value) => value % 2 === 0, "must be even"),
};
