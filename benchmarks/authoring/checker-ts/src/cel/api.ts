// The entry points of the CEL checker: check expressions and manifest strings.

import { compareCodePoints, diagnostic, shifted, type Diagnostic, type Json } from '../diagnostics.ts'
import { EmbeddingError, split, withPlaceholder } from '../embedding.ts'
import { check as checkNode } from './checker.ts'
import type { Node } from './nodes.ts'
import { ParseError, parse } from './parser.ts'
import * as t from './types.ts'

export type Schemas = Readonly<Record<string, Json>>

/** A checked expression: its tree, its type, and the diagnostics. */
export interface Checked {
  readonly node: Node | null
  readonly type: t.Type
  readonly diagnostics: readonly Diagnostic[]
}

/** The type of each scope, from its JSON Schema. */
export function scopeTypes(schemas: Schemas): Map<string, t.Type> {
  return new Map(Object.entries(schemas).map(([name, schema]) => [name, t.fromSchema(schema)]))
}

function byPosition(a: Diagnostic, b: Diagnostic): number {
  return a.start - b.start || compareCodePoints(a.code, b.code)
}

/** Parse and type-check an expression against the schemas of the scopes. */
export function check(text: string, schemas: Schemas): Checked {
  let parsed
  try {
    parsed = parse(text)
  } catch (error) {
    if (error instanceof ParseError) return { node: null, type: t.ERROR, diagnostics: [error.diagnostic] }
    throw error
  }
  const result = checkNode(text, parsed.node, scopeTypes(schemas))
  const undefinedTests = result.diagnostics.filter((d) => d.code === 'PGX108')
  // A recovered operator inside a comparison with `undefined` is part of that one mistake.
  const recovered = parsed.diagnostics.filter((d) => !undefinedTests.some((u) => u.start <= d.start && d.end <= u.end))
  const diagnostics = [...recovered, ...result.diagnostics].sort(byPosition)
  return { node: parsed.node, type: result.type, diagnostics }
}

/** A checked manifest string. */
export interface ManifestChecked {
  readonly whole: boolean
  readonly literal: boolean
  /** The checked expressions, in order. */
  readonly parts: readonly Checked[]
  readonly diagnostics: readonly Diagnostic[]
}

function templatable(found: t.Type): boolean {
  return ['string', 'int', 'double', 'bool'].some((n) => t.isPrim(found, n as t.PrimName)) || found.k === 'enum'
}

/** The diagnostic of an embedded expression of a template whose type cannot become text. */
export function templateTypeDiagnostic(found: t.Type, start: number, end: number): Diagnostic {
  return diagnostic('PGX216', `A ${t.name(found)} cannot be put into a string.`, [start, end], {
    expected: ['string', 'int', 'double', 'bool'],
    actual: t.name(found),
    fix: 'Convert the value explicitly, or select a field of it.'
  })
}

/** Whether an embedded expression of this type may be part of a template. */
export function isTemplatable(checked: Checked): boolean {
  return checked.node === null || checked.diagnostics.length > 0 || templatable(checked.type)
}

/** Check a manifest string: a whole value, a template or a literal. */
export function checkManifestString(value: string, schemas: Schemas): ManifestChecked {
  let parts
  try {
    parts = split(value)
  } catch (error) {
    if (error instanceof EmbeddingError) return { whole: false, literal: false, parts: [], diagnostics: [error.diagnostic] }
    throw error
  }
  const checkedParts: Checked[] = []
  const diagnostics: Diagnostic[] = []
  for (const part of parts.parts) {
    if (part.kind === 'text') continue
    const checked = check(part.expression, schemas)
    checkedParts.push(checked)
    const placeholder = withPlaceholder(value, part)
    diagnostics.push(...checked.diagnostics.map((d) => shifted(d, part.offset, placeholder)))
    if (!parts.whole && !isTemplatable(checked)) {
      diagnostics.push(
        templateTypeDiagnostic(checked.type, part.offset, part.offset + Array.from(part.expression).length)
      )
    }
  }
  return { whole: parts.whole, literal: checkedParts.length === 0, parts: checkedParts, diagnostics }
}
