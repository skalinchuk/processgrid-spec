// JSONata through the reference library `jsonata`, with a names-only check against JSON
// Schemas.
//
// The library has no type checker, so `checkNames` walks the syntax tree that the library's
// parser produces (`ast()`) and follows the paths whose context is known from the schemas.
// Nothing is evaluated.

import jsonata from 'jsonata'
import { cpLength, cpOffset, diagnostic, type Diagnostic, type Json } from './diagnostics.ts'
import type { Type } from './cel/types.ts'
import { element, NameChecker, rootType } from './names.ts'

export const LIBRARY = 'jsonata 2.3.0'

/** A node of the library's syntax tree, read loosely: the library does not type it. */
type AstNode = { readonly [key: string]: unknown }

function isNode(value: unknown): value is AstNode {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function children(node: AstNode, attribute: string): unknown[] {
  const value = node[attribute]
  return Array.isArray(value) ? value : []
}

/** Report the field names that the schemas do not have, without evaluating. */
export function checkNames(expression: string, schemas: Readonly<Record<string, Json>>): Diagnostic[] {
  let tree: unknown
  try {
    tree = jsonata(expression).ast()
  } catch (error) {
    const message = isNode(error) && typeof error.message === 'string' ? error.message : String(error)
    return [diagnostic('PGX001', `JSONata does not parse it: ${message}`, [0, cpLength(expression)])]
  }
  const root = rootType(schemas)
  const walker = new Walker(expression, root)
  walker.walk(tree, root)
  return walker.names.diagnostics
}

class Walker {
  readonly names: NameChecker

  private readonly text: string
  private readonly root: Type

  constructor(text: string, root: Type) {
    this.text = text
    this.root = root
    this.names = new NameChecker(text)
  }

  /** Walk a node evaluated in `context`; return the type of its value, if known. */
  walk(node: unknown, context: Type | null): Type | null {
    if (!isNode(node)) return null
    const kind = node.type
    if (kind === 'path') {
      let current = context
      for (const step of children(node, 'steps')) current = this.step(step, current)
      // A grouping `path{key: value}` is evaluated against each item of the path's result.
      const group = node.group
      if (isNode(group)) this.pairs(group.lhs, current)
      return current
    }
    if (kind === 'name') return this.step(node, context)
    if (kind === 'variable') {
      // `$` alone is the context and `$$` the root of the document, the scopes, wherever it
      // is written; any other variable is not followed.
      if (node.value === '') return context
      return node.value === '$' ? this.root : null
    }
    if (kind === 'lambda') {
      this.walk(node.body, null)
      return null
    }
    if (kind === 'sort') {
      for (const term of children(node, 'terms')) if (isNode(term)) this.walk(term.expression, context)
      return null
    }
    for (const attribute of ['rhs', 'expression', 'condition', 'then', 'else', 'procedure']) {
      this.walk(node[attribute], context)
    }
    // `lhs` is an operand, or, in an object constructor, the list of its key-value pairs.
    if (Array.isArray(node.lhs)) this.pairs(node.lhs, context)
    else this.walk(node.lhs, context)
    for (const attribute of ['expressions', 'arguments', 'steps', 'stages']) {
      for (const child of children(node, attribute)) this.walk(child, context)
    }
    for (const stage of children(node, 'predicate')) if (isNode(stage)) this.walk(stage.expr, context)
    return null
  }

  private pairs(pairs: unknown, context: Type | null): void {
    if (!Array.isArray(pairs)) return
    for (const pair of pairs) {
      for (const member of Array.isArray(pair) ? pair : [pair]) this.walk(member, context)
    }
  }

  private step(step: unknown, context: Type | null): Type | null {
    if (!isNode(step)) return null
    let found: Type | null
    if (step.type === 'name') {
      const value = String(step.value)
      const end = typeof step.position === 'number' ? cpOffset(this.text, step.position) : cpLength(value)
      found = this.names.field(context, value, end - cpLength(value), true)
    } else if (step.type === 'sort') {
      // Sorting keeps the items and their type.
      this.walk(step, context)
      found = context
    } else {
      // `$` keeps the context; a nested path gives its own type when it is known.
      found = this.walk(step, context)
    }
    for (const stage of [...children(step, 'stages'), ...children(step, 'predicate')]) {
      if (!isNode(stage)) continue
      const expr = stage.expr
      if (isNode(expr) && expr.type !== 'number') this.walk(expr, element(found) ?? unlist(found))
    }
    return found
  }
}

function unlist(found: Type | null): Type | null {
  while (found !== null && (found.k === 'nullable' || found.k === 'list')) {
    found = found.k === 'nullable' ? found.inner : found.elem
  }
  return found
}
