// JMESPath through the library `jmespath` (the reference implementation of the original
// specification), with a names-only check against JSON Schemas.
//
// The library has no type checker, so `checkNames` walks the syntax tree that
// `jmespath.compile` produces and follows the paths whose context is known from the schemas.
// The tree carries no positions, so a name is located by searching for it in the text, from
// where the previous name was found. Nothing is evaluated.

import jmespath from 'jmespath'
import { cpLength, cpOffset, diagnostic, type Diagnostic, type Json } from './diagnostics.ts'
import type { Type } from './cel/types.ts'
import { element, NameChecker, rootType } from './names.ts'

export const LIBRARY = 'jmespath 0.16.0'

// Functions whose expression-reference argument is evaluated for each element of a list
// argument: the index of the list argument and of the reference.
const PER_ELEMENT: Record<string, readonly [number, number]> = {
  sort_by: [0, 1],
  max_by: [0, 1],
  min_by: [0, 1],
  map: [1, 0]
}

type AstNode = { readonly [key: string]: unknown }

function isNode(value: unknown): value is AstNode {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function childrenOf(node: AstNode): unknown[] {
  return Array.isArray(node.children) ? node.children : []
}

/** Report the field names that the schemas do not have, without evaluating. */
export function checkNames(expression: string, schemas: Readonly<Record<string, Json>>): Diagnostic[] {
  let tree: unknown
  try {
    tree = jmespath.compile(expression)
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error)
    return [diagnostic('PGX001', `JMESPath does not parse it: ${message}`, [0, cpLength(expression)])]
  }
  const walker = new Walker(expression)
  walker.walk(tree, rootType(schemas))
  return walker.names.diagnostics
}

class Walker {
  readonly names: NameChecker
  private cursor = 0

  private readonly text: string

  constructor(text: string) {
    this.text = text
    this.names = new NameChecker(text)
  }

  /** The code-point offset of the next occurrence of `name`. */
  private locate(name: string): number {
    let found = this.text.indexOf(name, this.cursor)
    if (found < 0) found = Math.max(this.text.indexOf(name), 0)
    this.cursor = found + name.length
    return cpOffset(this.text, found)
  }

  /** Walk a node evaluated in `context`; return the type of its value, if known. */
  walk(node: unknown, context: Type | null): Type | null {
    if (!isNode(node)) return null
    const children = childrenOf(node)
    const [first, second, third] = children
    switch (node.type) {
      case 'Field': {
        const name = String(node.name)
        return this.names.field(context, name, this.locate(name), false)
      }
      case 'Subexpression':
      case 'Pipe': {
        let current = context
        for (const child of children) current = this.walk(child, current)
        return current
      }
      case 'IndexExpression': {
        const left = this.walk(first, context)
        return isNode(second) && second.type === 'Slice' ? left : element(left)
      }
      case 'Current':
      case 'Identity':
      case 'Slice':
        return context
      case 'Projection': {
        const left = this.walk(first, context)
        const right = this.walk(second, element(left))
        return right === null ? null : { k: 'list', elem: right }
      }
      case 'FilterProjection': {
        const left = this.walk(first, context)
        const item = element(left)
        this.walk(third, item)
        const right = this.walk(second, item)
        return right === null ? null : { k: 'list', elem: right }
      }
      case 'Flatten': {
        const inner = this.walk(first, context)
        const nested = element(inner)
        return nested?.k === 'list' ? nested : inner
      }
      case 'ValueProjection':
        this.walk(first, context)
        this.walk(second, null)
        return null
      case 'KeyValuePair':
        this.walk(node.value, context)
        return null
      case 'Function': {
        const perElement = PER_ELEMENT[String(node.name)]
        if (perElement !== undefined && children.length === 2) {
          const [listIndex, refIndex] = perElement
          const items = this.walk(children[listIndex], context)
          const reference = children[refIndex]
          if (isNode(reference)) for (const child of childrenOf(reference)) this.walk(child, element(items))
          return null
        }
        break
      }
    }
    for (const child of children) this.walk(child, context)
    return null
  }
}
