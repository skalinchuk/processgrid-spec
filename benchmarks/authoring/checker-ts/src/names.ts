// Name checking against JSON Schemas, for languages that have no type checker of their own.
//
// The walkers of JSONata and JMESPath follow the paths whose context they can tell from the
// schemas, and report a field name that the schema of that context does not have. This is a
// names-only check: it knows the shape of the data, not the types of operators or functions.

import { closest, compareCodePoints, cpLength, diagnostic, splice, type Diagnostic, type Json } from './diagnostics.ts'
import * as t from './cel/types.ts'
import type { Type } from './cel/types.ts'

/** The type of the document the expression is evaluated against: one field per scope. */
export function rootType(schemas: Readonly<Record<string, Json>>): Type {
  return t.objectOf(Object.entries(schemas).map(([name, schema]) => [name, { type: t.fromSchema(schema), required: true }] as const))
}

/** The type of the elements of a list, or null when it is not known. */
export function element(found: Type | null): Type | null {
  if (found?.k === 'nullable') found = found.inner
  return found?.k === 'list' ? found.elem : null
}

/** Collects the unknown names found while a tree is walked. */
export class NameChecker {
  readonly diagnostics: Diagnostic[] = []

  private readonly text: string

  constructor(text: string) {
    this.text = text
  }

  /**
   * The type of field `name` of a value of type `context`, reporting an unknown name. With
   * `throughLists`, a list is looked through to its elements, as JSONata does when a path step
   * meets an array. `start` is a code-point offset.
   */
  field(context: Type | null, name: string, start: number, throughLists: boolean): Type | null {
    if (context === null) return null
    for (;;) {
      if (context.k === 'nullable') context = context.inner
      else if (throughLists && context.k === 'list') context = context.elem
      else break
    }
    const span = [start, start + cpLength(name)] as const
    if (context.k === 'object') {
      const found = t.getField(context, name)
      if (found === undefined) {
        this.unknown(name, t.fieldNames(context), span)
        return null
      }
      return found.type.k === 'untyped' ? null : found.type
    }
    if (context.k === 'union') {
      const names = [...new Set(context.variants.flatMap(([, v]) => t.fieldNames(v)))].sort(compareCodePoints)
      const types = context.variants.map(([, v]) => t.getField(v, name)).filter((f) => f !== undefined)
      const first = types[0]
      if (first === undefined) {
        this.unknown(name, names, span)
        return null
      }
      return first.type
    }
    if (context.k === 'map') return context.value
    if (context.k === 'list') {
      this.diagnostics.push(
        diagnostic(
          'PGX202',
          `'${name}' is selected from a list; the field of each element is selected with a projection.`,
          span,
          { actual: name }
        )
      )
      return null
    }
    if (context.k === 'prim' || context.k === 'enum') {
      this.diagnostics.push(
        diagnostic('PGX202', `A ${t.name(context)} has no fields; '${name}' cannot be selected.`, span, { actual: name })
      )
    }
    return null
  }

  private unknown(name: string, names: string[], span: readonly [number, number]): void {
    const suggestion = closest(name, names)
    this.diagnostics.push(
      diagnostic(
        'PGX202',
        `The field '${name}' does not exist` + (suggestion !== null ? `; did you mean '${suggestion}'?` : '.'),
        span,
        {
          expected: [...names].sort(compareCodePoints),
          actual: name,
          fix: suggestion !== null ? `Replace '${name}' with '${suggestion}'.` : null,
          replacement: suggestion !== null ? splice(this.text, span[0], span[1], suggestion) : null
        }
      )
    )
  }
}
