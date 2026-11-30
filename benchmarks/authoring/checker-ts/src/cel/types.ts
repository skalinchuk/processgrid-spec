// The types of the restricted CEL profile, and their mapping from JSON Schema.

import { compareCodePoints, pyRepr, type Json } from '../diagnostics.ts'

export interface Field {
  readonly type: Type
  readonly required: boolean
}

export type PrimName = 'bool' | 'int' | 'double' | 'string' | 'null' | 'timestamp' | 'duration' | 'never'

export interface PrimT {
  readonly k: 'prim'
  readonly name: PrimName
}
/** A string enumeration, a subtype of string. Its values are sorted and distinct. */
export interface EnumT {
  readonly k: 'enum'
  readonly values: readonly string[]
}
export interface ListT {
  readonly k: 'list'
  readonly elem: Type
}
export interface MapT {
  readonly k: 'map'
  readonly value: Type
}
/**
 * An object with a fixed set of fields. An open object may have further members that its
 * schema does not declare; they are kept in its value, but cannot be read.
 */
export interface ObjectT {
  readonly k: 'object'
  readonly fields: readonly (readonly [string, Field])[]
  readonly open: boolean
}
/** Objects told apart by the string value of the tag field. */
export interface UnionT {
  readonly k: 'union'
  readonly tag: string
  readonly variants: readonly (readonly [string, ObjectT])[]
}
export interface NullableT {
  readonly k: 'nullable'
  readonly inner: Type
}
/** A value whose schema has no type in the profile. Reading it is an error. */
export interface Untyped {
  readonly k: 'untyped'
  readonly pointer: string
}
/** The type of a subexpression that already has an error; it absorbs further errors. */
export interface ErrorT {
  readonly k: 'error'
}

export type Type = PrimT | EnumT | ListT | MapT | ObjectT | UnionT | NullableT | Untyped | ErrorT

const prim = (name: PrimName): PrimT => ({ k: 'prim', name })
export const BOOL = prim('bool')
export const INT = prim('int')
export const DOUBLE = prim('double')
export const STRING = prim('string')
export const NULL = prim('null')
export const TIMESTAMP = prim('timestamp')
export const DURATION = prim('duration')
/** The element type of an empty list literal. */
export const NEVER = prim('never')
export const ERROR: ErrorT = { k: 'error' }

export function enumOf(values: Iterable<string>): EnumT {
  return { k: 'enum', values: [...new Set(values)].sort(compareCodePoints) }
}

export function objectOf(fields: readonly (readonly [string, Field])[], open = false): ObjectT {
  return { k: 'object', fields, open }
}

export function getField(object: ObjectT, name: string): Field | undefined {
  for (const [key, field] of object.fields) if (key === name) return field
  return undefined
}

export function fieldNames(object: ObjectT): string[] {
  return object.fields.map(([key]) => key)
}

/** The variants that remain when only `tags` are possible. */
export function narrowed(union: UnionT, tags: ReadonlySet<string> | null): (readonly [string, ObjectT])[] {
  return union.variants.filter(([key]) => tags === null || tags.has(key))
}

export function isPrim(t: Type, name: PrimName): boolean {
  return t.k === 'prim' && t.name === name
}

/** Whether a value of `t` is a string. */
export function isString(t: Type): boolean {
  return isPrim(t, 'string') || t.k === 'enum'
}

/** Whether a value of `t` is an int or a double. */
export function isNumber(t: Type): boolean {
  return isPrim(t, 'int') || isPrim(t, 'double')
}

/** Structural equality of types. */
export function equal(a: Type, b: Type): boolean {
  switch (a.k) {
    case 'prim':
      return b.k === 'prim' && a.name === b.name
    case 'enum':
      return b.k === 'enum' && a.values.length === b.values.length && a.values.every((v, i) => v === b.values[i])
    case 'list':
      return b.k === 'list' && equal(a.elem, b.elem)
    case 'map':
      return b.k === 'map' && equal(a.value, b.value)
    case 'object':
      return (
        b.k === 'object' &&
        a.open === b.open &&
        a.fields.length === b.fields.length &&
        a.fields.every(([key, field], i) => {
          const other = b.fields[i]
          return other !== undefined && other[0] === key && other[1].required === field.required && equal(field.type, other[1].type)
        })
      )
    case 'union':
      return (
        b.k === 'union' &&
        a.tag === b.tag &&
        a.variants.length === b.variants.length &&
        a.variants.every(([key, v], i) => {
          const other = b.variants[i]
          return other !== undefined && other[0] === key && equal(v, other[1])
        })
      )
    case 'nullable':
      return b.k === 'nullable' && equal(a.inner, b.inner)
    case 'untyped':
      return b.k === 'untyped' && a.pointer === b.pointer
    case 'error':
      return b.k === 'error'
  }
}

/** The name of a type, as written in diagnostics. */
export function name(t: Type): string {
  switch (t.k) {
    case 'prim':
      return t.name
    case 'enum':
      return 'string'
    case 'list':
      return `list(${name(t.elem)})`
    case 'map':
      return `map(string, ${name(t.value)})`
    case 'object': {
      let inner = t.fields.map(([key, field]) => `${key}${field.required ? '' : '?'}: ${name(field.type)}`).join(', ')
      if (t.open) inner = inner ? `${inner}, ...` : '...'
      return `object(${inner})`
    }
    case 'union':
      return `union(${t.tag}: ${t.variants.map(([key]) => key).join('|')})`
    case 'nullable':
      return `${name(t.inner)}?`
    case 'untyped':
      return 'untyped'
    case 'error':
      return 'error'
  }
}

/** Like `name`, but an enumeration lists its strings. */
export function detailedName(t: Type): string {
  if (t.k === 'enum') return `enum(${t.values.map(pyRepr).join(', ')})`
  if (t.k === 'list') return `list(${detailedName(t.elem)})`
  if (t.k === 'nullable') return `${detailedName(t.inner)}?`
  return name(t)
}

export function strip(t: Type): Type {
  return t.k === 'nullable' ? t.inner : t
}

/** The common type of two types, or null when they have none. */
export function join(a: Type, b: Type): Type | null {
  if (a.k === 'error' || b.k === 'error') return ERROR
  if (equal(a, b)) return a
  if (equal(a, NEVER)) return b
  if (equal(b, NEVER)) return a
  if (equal(a, NULL)) return b.k === 'nullable' ? b : { k: 'nullable', inner: b }
  if (equal(b, NULL)) return a.k === 'nullable' ? a : { k: 'nullable', inner: a }
  if (a.k === 'nullable' || b.k === 'nullable') {
    const inner = join(strip(a), strip(b))
    return inner === null ? null : { k: 'nullable', inner }
  }
  if (a.k === 'enum' && b.k === 'enum') return enumOf([...a.values, ...b.values])
  if (isString(a) && isString(b)) return STRING
  if (a.k === 'list' && b.k === 'list') {
    const elem = join(a.elem, b.elem)
    return elem === null ? null : { k: 'list', elem }
  }
  if (a.k === 'map' && b.k === 'map') {
    const value = join(a.value, b.value)
    return value === null ? null : { k: 'map', value }
  }
  return null
}

// From JSON Schema to profile types, by the table of the profile.

type Schema = { [key: string]: Json }

function isSchema(value: Json | undefined): value is Schema {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

// Keywords that annotate a schema without constraining its values.
const ANNOTATIONS = new Set([
  'title',
  'description',
  '$comment',
  'examples',
  'default',
  'deprecated',
  'readOnly',
  'writeOnly'
])

function isNullBranch(schema: Json | undefined): boolean {
  return (
    isSchema(schema) &&
    schema.type === 'null' &&
    Object.keys(schema).every((key) => key === 'type' || ANNOTATIONS.has(key))
  )
}

function escapePointer(key: string): string {
  return key.replaceAll('~', '~0').replaceAll('/', '~1')
}

/** Maps the JSON Schemas of a document to profile types. */
export class SchemaConverter {
  private readonly resolving = new Set<string>()

  private readonly root: Json

  constructor(root: Json) {
    this.root = root
  }

  /** The profile type of `schema`, found at `pointer` in the root document. */
  convert(schema: Json | undefined, pointer = ''): Type {
    if (!isSchema(schema)) return { k: 'untyped', pointer }
    const ref = schema.$ref
    if (typeof ref === 'string') return this.ref(ref, pointer)
    const type = schema.type
    if (Array.isArray(type)) return this.nullableType(schema, type, pointer)
    if ('oneOf' in schema || 'anyOf' in schema) return this.union(schema, pointer)
    if (type === 'string') {
      let values: Json | undefined = schema.enum
      if ('const' in schema) values = [schema.const ?? null]
      if (Array.isArray(values) && values.every((v) => typeof v === 'string')) {
        return enumOf(values)
      }
      return STRING
    }
    if (type === 'integer') return INT
    if (type === 'number') return DOUBLE
    if (type === 'boolean') return BOOL
    if (type === 'null') return NULL
    if (type === 'array') return { k: 'list', elem: this.convert(schema.items, `${pointer}/items`) }
    if (type === 'object') return this.object(schema, pointer)
    return { k: 'untyped', pointer }
  }

  private nullableType(schema: Schema, type: Json[], pointer: string): Type {
    const others = type.filter((t) => t !== 'null')
    const other = others[0]
    if (type.length !== 2 || others.length !== 1 || typeof other !== 'string') {
      return { k: 'untyped', pointer }
    }
    let values: Json[] | null = null
    if ('const' in schema) values = [schema.const ?? null]
    else if (Array.isArray(schema.enum)) values = schema.enum
    const single: Schema = { ...schema, type: other }
    if (values !== null) {
      // An enum or const that does not list null admits no null.
      if (!values.includes(null)) return this.convert(single, pointer)
      const rest = values.filter((v) => v !== null)
      if (rest.length === 0) return NULL
      delete single.const
      single.enum = rest
    }
    const inner = this.convert(single, pointer)
    return inner.k === 'untyped' ? inner : { k: 'nullable', inner }
  }

  private ref(ref: string, pointer: string): Type {
    if (!ref.startsWith('#/') || this.resolving.has(ref)) return { k: 'untyped', pointer }
    let target: Json | undefined = this.root
    for (const raw of ref.slice(2).split('/')) {
      const part = raw.replaceAll('~1', '/').replaceAll('~0', '~')
      if (!isSchema(target) || !(part in target)) return { k: 'untyped', pointer }
      target = target[part]
    }
    this.resolving.add(ref)
    try {
      return this.convert(target, ref.slice(1))
    } finally {
      this.resolving.delete(ref)
    }
  }

  private object(schema: Schema, pointer: string): Type {
    let properties = schema.properties
    const additional = schema.additionalProperties
    if (isSchema(additional)) {
      if (isSchema(properties) ? Object.keys(properties).length > 0 : properties !== undefined && properties !== null) {
        return { k: 'untyped', pointer }
      }
      return { k: 'map', value: this.convert(additional, `${pointer}/additionalProperties`) }
    }
    if (properties === undefined || properties === null) properties = {}
    if (!isSchema(properties)) return { k: 'untyped', pointer }
    // A missing additionalProperties means true in JSON Schema; only false closes an object.
    if (additional !== undefined && typeof additional !== 'boolean') return { k: 'untyped', pointer }
    const required = new Set(
      Array.isArray(schema.required) ? schema.required.filter((r) => typeof r === 'string') : []
    )
    const fields = Object.entries(properties).map(
      ([key, value]) =>
        [
          key,
          { type: this.convert(value, `${pointer}/properties/${escapePointer(key)}`), required: required.has(key) }
        ] as const
    )
    return objectOf(fields, additional !== false)
  }

  /** A tagged union or a nullable type, written with `anyOf` or `oneOf`. */
  private union(schema: Schema, pointer: string): Type {
    if ('oneOf' in schema && 'anyOf' in schema) return { k: 'untyped', pointer }
    const keyword = 'oneOf' in schema ? 'oneOf' : 'anyOf'
    const branches = schema[keyword]
    if (!Array.isArray(branches) || branches.length === 0) return { k: 'untyped', pointer }
    const indexed = branches.map((branch, i) => [branch, `${pointer}/${keyword}/${String(i)}`] as const)
    const nulls = indexed.filter(([branch]) => isNullBranch(branch))
    if (nulls.length === 1 && indexed.length > 1) {
      const others = indexed.filter(([branch]) => !isNullBranch(branch))
      const only = others[0]
      const inner =
        others.length === 1 && only !== undefined
          ? this.convert(only[0], only[1])
          : this.tagged(others, pointer)
      if (inner.k === 'untyped') return inner.pointer === pointer ? inner : { k: 'untyped', pointer }
      return inner.k === 'nullable' ? inner : { k: 'nullable', inner }
    }
    return this.tagged(indexed, pointer)
  }

  private tagged(branches: readonly (readonly [Json, string])[], pointer: string): Type {
    const objects: ObjectT[] = []
    for (const [branch, at] of branches) {
      const converted = this.convert(branch, at)
      if (converted.k !== 'object') return { k: 'untyped', pointer }
      objects.push(converted)
    }
    const first = objects[0]
    if (first === undefined) return { k: 'untyped', pointer }
    for (const [key, field] of first.fields) {
      if (!(field.required && field.type.k === 'enum')) continue
      const tags: string[] = []
      let complete = true
      for (const obj of objects) {
        const candidate = getField(obj, key)
        if (
          candidate === undefined ||
          !candidate.required ||
          candidate.type.k !== 'enum' ||
          candidate.type.values.length !== 1
        ) {
          complete = false
          break
        }
        tags.push(candidate.type.values[0] ?? '')
      }
      if (complete && new Set(tags).size === tags.length) {
        return { k: 'union', tag: key, variants: objects.map((obj, i) => [tags[i] ?? '', obj] as const) }
      }
    }
    return { k: 'untyped', pointer }
  }
}

/** The profile type of a schema document. */
export function fromSchema(schema: Json | undefined): Type {
  return new SchemaConverter(isSchema(schema) ? schema : {}).convert(schema)
}
