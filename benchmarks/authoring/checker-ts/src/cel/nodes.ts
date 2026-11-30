// The syntax tree of the restricted CEL profile.
//
// Every node records its span, a pair of zero-based code-point offsets into the expression
// text. Macros are kept as calls; the checker gives them their meaning.

/** The value of a literal. Integers are kept exact, as bigint, apart from doubles. */
export type Scalar =
  | { readonly kind: 'null' }
  | { readonly kind: 'bool'; readonly value: boolean }
  | { readonly kind: 'int'; readonly value: bigint }
  | { readonly kind: 'double'; readonly value: number }
  | { readonly kind: 'string'; readonly value: string }

interface Spanned {
  readonly start: number
  readonly end: number
}

export interface Literal extends Spanned {
  readonly type: 'literal'
  readonly value: Scalar
}
export interface Ident extends Spanned {
  readonly type: 'ident'
  readonly name: string
}
export interface Select extends Spanned {
  readonly type: 'select'
  readonly operand: Node
  readonly field: string
  readonly fieldStart: number
}
export interface Index extends Spanned {
  readonly type: 'index'
  readonly operand: Node
  readonly index: Node
}
export interface Call extends Spanned {
  readonly type: 'call'
  readonly target: Node | null
  readonly name: string
  readonly args: readonly Node[]
  readonly nameStart: number
}
export interface ListLit extends Spanned {
  readonly type: 'list'
  readonly items: readonly Node[]
}
export interface MapLit extends Spanned {
  readonly type: 'map'
  readonly entries: readonly (readonly [Node, Node])[]
}
export interface Unary extends Spanned {
  readonly type: 'unary'
  readonly op: string
  readonly operand: Node
}
export interface Binary extends Spanned {
  readonly type: 'binary'
  readonly op: string
  readonly left: Node
  readonly right: Node
  readonly opStart: number
}
export interface Cond extends Spanned {
  readonly type: 'cond'
  readonly cond: Node
  readonly then: Node
  readonly otherwise: Node
}
/** The JavaScript operator `??`, kept so that the checker can name the right fix. */
export interface Coalesce extends Spanned {
  readonly type: 'coalesce'
  readonly left: Node
  readonly right: Node
  readonly opStart: number
}

export type Node =
  | Literal
  | Ident
  | Select
  | Index
  | Call
  | ListLit
  | MapLit
  | Unary
  | Binary
  | Cond
  | Coalesce

// A path is the name of a variable followed by segments: a field, selected by name with `.f`
// or `['f']`, or a list element, selected by position with `[0]`. Keeping the segments apart,
// rather than joining them into one string, keeps `a.b` (two fields) apart from `['a.b']`.
export type Segment = readonly ['field', string] | readonly ['index', bigint]
export interface Path {
  readonly root: string
  readonly segments: readonly Segment[]
}

/** The path a node reads, such as `input.order.items[0]`, or null if it is not one. */
export function pathOf(node: Node): Path | null {
  if (node.type === 'ident') return { root: node.name, segments: [] }
  if (node.type === 'select') {
    const base = pathOf(node.operand)
    return base === null
      ? null
      : { root: base.root, segments: [...base.segments, ['field', node.field]] }
  }
  if (node.type === 'index' && node.index.type === 'literal') {
    const base = pathOf(node.operand)
    const key = node.index.value
    if (base === null) return null
    if (key.kind === 'string') {
      return { root: base.root, segments: [...base.segments, ['field', key.value]] }
    }
    if (key.kind === 'int') {
      return { root: base.root, segments: [...base.segments, ['index', key.value]] }
    }
  }
  return null
}

/** A key that identifies a path, for sets of facts. */
export function pathKey(path: Path | null): string | null {
  if (path === null) return null
  return JSON.stringify([
    path.root,
    path.segments.map(([kind, key]) => [kind, typeof key === 'bigint' ? key.toString() : key])
  ])
}

const IDENTIFIER = /^[A-Za-z_][A-Za-z0-9_]*$/

/** The path as an expression would read it: `input.items[0]`, `input['a.b']`. */
export function pathText(path: Path): string {
  let out = path.root
  for (const [kind, key] of path.segments) {
    if (kind === 'index') out += `[${key.toString()}]`
    else if (IDENTIFIER.test(key)) out += `.${key}`
    else out += `['${key.replaceAll('\\', '\\\\').replaceAll("'", "\\'")}']`
  }
  return out
}

/** Whether a node is a plain path: a name followed by selections and literal indexes. */
export function isPlainPath(node: Node): boolean {
  if (node.type === 'ident') return true
  if (node.type === 'select') return isPlainPath(node.operand)
  if (node.type === 'index' && node.index.type === 'literal') {
    const kind = node.index.value.kind
    return (kind === 'int' || kind === 'string') && isPlainPath(node.operand)
  }
  return false
}
