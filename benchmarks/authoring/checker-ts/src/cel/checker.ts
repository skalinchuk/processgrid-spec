// Static type checker of the restricted CEL profile.
//
// The checker assigns a type to every subexpression from the types of the scopes alone. It
// reports every mistake it finds as a diagnostic, and gives a subexpression that already has
// an error the type ERROR, which absorbs further errors, so that one mistake gives one
// diagnostic.

import {
  closest,
  codePoints,
  compareCodePoints,
  diagnostic,
  pyRepr,
  type Diagnostic,
  type Json
} from '../diagnostics.ts'
import {
  pathKey,
  pathOf,
  pathText,
  type Binary,
  type Call,
  type Coalesce,
  type Cond,
  type Ident,
  type ListLit,
  type MapLit,
  type Node,
  type Select,
  type Unary
} from './nodes.ts'
import { patternProblem } from './regex-subset.ts'
import * as t from './types.ts'
import type { Type } from './types.ts'
import { parseDuration, parseTimestamp } from './values.ts'

const MACROS = new Set(['all', 'exists', 'filter', 'map'])
const CONVERSIONS = new Set(['int', 'double', 'string', 'timestamp', 'duration'])
const GLOBALS = new Set(['has', 'size', 'matches', ...CONVERSIONS])
// The methods of the extension libraries that the profile adopts.
const EXTENSION_METHODS = new Set(['lowerAscii', 'upperAscii', 'slice', 'distinct'])
const METHODS = new Set(['size', 'contains', 'startsWith', 'endsWith', 'matches', ...MACROS, ...EXTENSION_METHODS])
// The functions of the namespace `math`, which is never a variable.
const MATH_FUNCTIONS = new Set(['greatest', 'least'])

// Functions of other languages and the CEL function that replaces them, if any.
const FOREIGN_FUNCTIONS: Record<string, string | null> = {
  parseInt: 'int',
  parseFloat: 'double',
  Number: 'double',
  String: 'string',
  Boolean: null,
  len: 'size',
  str: 'string',
  float: 'double',
  isNaN: null
}
const FOREIGN_NAMESPACES = new Set(['Math', 'JSON', 'Object', 'Array', 'Number', 'String', 'Date'])

// Methods of JavaScript and the CEL counterpart, described for the message.
const FOREIGN_METHODS: Record<string, string> = {
  includes: "membership is written with 'in' for a list and with contains() for a string",
  some: 'CEL writes it as exists(x, predicate)',
  every: 'CEL writes it as all(x, predicate)',
  find: 'CEL writes it as filter(x, predicate)[0]',
  toString: 'CEL converts with string(x)',
  indexOf: "the profile has no counterpart; test membership with 'in' or contains()",
  toLowerCase: 'CEL writes it as lowerAscii()',
  toUpperCase: 'CEL writes it as upperAscii()',
  trim: 'the profile has no counterpart',
  split: 'the profile has no counterpart',
  join: "the profile has no counterpart; build the string with '+'",
  concat: "CEL joins lists and strings with '+'",
  substring: 'the profile has no counterpart',
  replace: 'the profile has no counterpart',
  reduce: 'the profile has no counterpart',
  forEach: 'the profile has no counterpart; use map(x, transform)',
  push: "values cannot be changed; build a new list with '+'",
  keys: 'iterate over the keys of a map with a macro, such as m.map(k, k)',
  values: 'iterate over the keys of a map with a macro, such as m.map(k, m[k])'
}

const METHOD_SIGNATURES: Record<string, string[]> = {
  size: ['string.size() -> int', 'list(A).size() -> int', 'map(A).size() -> int'],
  contains: ['string.contains(string) -> bool'],
  startsWith: ['string.startsWith(string) -> bool'],
  endsWith: ['string.endsWith(string) -> bool'],
  matches: ['string.matches(string) -> bool'],
  lowerAscii: ['string.lowerAscii() -> string'],
  upperAscii: ['string.upperAscii() -> string'],
  slice: ['list(A).slice(int, int) -> list(A)'],
  distinct: ['list(A).distinct() -> list(A)']
}
const FUNCTION_SIGNATURES: Record<string, string[]> = {
  size: ['size(string) -> int', 'size(list(A)) -> int', 'size(map(A)) -> int'],
  matches: ['matches(string, string) -> bool'],
  int: ['int(int) -> int', 'int(double) -> int', 'int(string) -> int'],
  double: ['double(double) -> double', 'double(int) -> double', 'double(string) -> double'],
  string: [
    'string(string) -> string',
    'string(int) -> string',
    'string(double) -> string',
    'string(bool) -> string',
    'string(timestamp) -> string',
    'string(duration) -> string'
  ],
  timestamp: ['timestamp(string) -> timestamp'],
  duration: ['duration(string) -> duration']
}
const MATH_SIGNATURES = (fn: string): string[] => [
  `math.${fn}(int, ...) -> int`,
  `math.${fn}(double, ...) -> double`,
  `math.${fn}(list(int)) -> int`,
  `math.${fn}(list(double)) -> double`
]
const ARITHMETIC_SIGNATURES: Record<string, string[]> = {
  '+': ['int + int', 'double + double', 'string + string', 'list(A) + list(A)', 'timestamp + duration', 'duration + duration'],
  '-': ['int - int', 'double - double', 'timestamp - timestamp', 'timestamp - duration', 'duration - duration'],
  '*': ['int * int', 'double * double'],
  '/': ['int / int', 'double / double'],
  '%': ['int % int']
}

/** What a condition establishes about paths where it is known to be true or false. */
class Facts {
  readonly present: ReadonlySet<string>
  readonly nonnull: ReadonlySet<string>
  readonly variants: ReadonlyMap<string, ReadonlySet<string>>

  constructor(
    present: ReadonlySet<string> = new Set(),
    nonnull: ReadonlySet<string> = new Set(),
    variants: ReadonlyMap<string, ReadonlySet<string>> = new Map()
  ) {
    this.present = present
    this.nonnull = nonnull
    this.variants = variants
  }

  /** Both sets of facts at once. */
  union(other: Facts): Facts {
    const variants = new Map(this.variants)
    for (const [path, tags] of other.variants) {
      const known = variants.get(path)
      variants.set(path, known === undefined ? tags : new Set([...known].filter((tag) => tags.has(tag))))
    }
    return new Facts(new Set([...this.present, ...other.present]), new Set([...this.nonnull, ...other.nonnull]), variants)
  }

  /** The tags a union at `path` may still have, or null when nothing is known. */
  variantsOf(path: string | null): ReadonlySet<string> | null {
    return path === null ? null : (this.variants.get(path) ?? null)
  }
}

const NO_FACTS = new Facts()

type Scopes = ReadonlyMap<string, Type>
type Span = readonly [number, number]

interface ReportOptions {
  expected?: Json
  actual?: Json
  fix?: string | null
  replacement?: string | null
}

/** The type of an expression and the diagnostics of checking it. */
export interface CheckResult {
  readonly type: Type
  readonly diagnostics: Diagnostic[]
}

/** Type-check a parsed expression in an environment of variables. */
export function check(text: string, node: Node, variables: ReadonlyMap<string, Type>): CheckResult {
  const checker = new Checker(text, variables)
  const type = checker.check(node, NO_FACTS, new Map())
  return { type, diagnostics: checker.diagnostics }
}

/** The name of a type with its indefinite article: 'an int', 'a string'. */
function an(found: Type): string {
  const text = t.name(found)
  return ('aeiou'.includes(text[0] ?? '') ? 'an ' : 'a ') + text
}

function isStringLiteral(node: Node): node is Node & { type: 'literal'; value: { kind: 'string'; value: string } } {
  return node.type === 'literal' && node.value.kind === 'string'
}

function isNullLiteral(node: Node): boolean {
  return node.type === 'literal' && node.value.kind === 'null'
}

function conversionHint(a: Type, b: Type): string | null {
  if ((t.isString(a) && t.isString(b)) || !(t.isString(a) || t.isString(b))) return null
  const number = t.isNumber(a) ? a : t.isNumber(b) ? b : null
  if (number === null) return null
  return `Convert one side: ${t.name(number)}(…) turns a string into a number, string(…) a number into a string.`
}

class Checker {
  readonly diagnostics: Diagnostic[] = []
  private readonly types = new Map<Node, Type>()
  private readonly cps: string[]
  private readonly variables: ReadonlyMap<string, Type>

  constructor(text: string, variables: ReadonlyMap<string, Type>) {
    this.cps = codePoints(text)
    this.variables = variables
  }

  // Helpers.

  private src(node: Node): string {
    return this.cps.slice(node.start, node.end).join('').trim()
  }

  private splice(start: number, end: number, replacement: string): string {
    return this.cps.slice(0, start).join('') + replacement + this.cps.slice(end).join('')
  }

  private report(code: string, message: string, where: Node | Span, options: ReportOptions = {}): Type {
    const span: Span = Array.isArray(where) ? (where as Span) : [(where as Node).start, (where as Node).end]
    this.diagnostics.push(diagnostic(code, message, span, options))
    return t.ERROR
  }

  /** Withdraw a PGX205 just reported for `node`; the caller reports a better code. */
  private takeOptionalRead(node: Node): boolean {
    for (let i = this.diagnostics.length - 1; i >= 0; i--) {
      const found = this.diagnostics[i]
      if (found?.code === 'PGX205' && found.start === node.start && found.end === node.end) {
        this.diagnostics.splice(i, 1)
        return true
      }
    }
    return false
  }

  private env(scopes: Scopes): Map<string, Type> {
    return new Map([...this.variables, ...scopes])
  }

  // The checker proper.

  check(node: Node, facts: Facts, scopes: Scopes): Type {
    let result = this.checkNode(node, facts, scopes)
    const key = pathKey(pathOf(node))
    if (result.k === 'nullable' && key !== null && facts.nonnull.has(key)) result = result.inner
    this.types.set(node, result)
    return result
  }

  private checkNode(node: Node, facts: Facts, scopes: Scopes): Type {
    switch (node.type) {
      case 'literal':
        switch (node.value.kind) {
          case 'null':
            return t.NULL
          case 'bool':
            return t.BOOL
          case 'int':
            return t.INT
          case 'double':
            return t.DOUBLE
          case 'string':
            return t.STRING
        }
        break
      case 'ident':
        return this.ident(node, scopes)
      case 'select':
        return this.select(node, facts, scopes)
      case 'index':
        return this.index(node, facts, scopes)
      case 'call':
        return this.call(node, facts, scopes)
      case 'list':
        return this.listLiteral(node, facts, scopes)
      case 'map':
        return this.mapLiteral(node, facts, scopes)
      case 'unary':
        return this.unary(node, facts, scopes)
      case 'binary':
        return this.binary(node, facts, scopes)
      case 'cond':
        return this.conditional(node, facts, scopes)
      case 'coalesce':
        return this.coalesce(node, facts, scopes)
    }
  }

  private ident(node: Ident, scopes: Scopes): Type {
    const env = this.env(scopes)
    const found = env.get(node.name)
    if (found !== undefined) return found.k === 'untyped' ? this.untyped(node, found) : found
    if (node.name === 'undefined') {
      return this.report('PGX108', "'undefined' does not exist in CEL; an absent field is tested with has().", node, {
        fix: 'Test presence with has(object.field).'
      })
    }
    if (FOREIGN_NAMESPACES.has(node.name)) {
      return this.report('PGX113', `'${node.name}' is an object of JavaScript and does not exist in CEL.`, node, {
        actual: node.name,
        fix: 'Use the functions of the profile: size(), int(), double(), string().'
      })
    }
    const known = [...env.keys()].sort(compareCodePoints)
    const suggestion = closest(node.name, known)
    return this.report(
      'PGX201',
      `The variable '${node.name}' is not known` + (suggestion !== null ? `; did you mean '${suggestion}'?` : '.'),
      node,
      {
        expected: known,
        actual: node.name,
        fix: suggestion !== null ? `Replace '${node.name}' with '${suggestion}'.` : null,
        replacement: suggestion !== null ? this.splice(node.start, node.end, suggestion) : null
      }
    )
  }

  private untyped(node: Node, found: t.Untyped): Type {
    return this.report('PGX217', `${this.src(node)} has a schema that has no type in the profile.`, node, {
      actual: found.pointer,
      fix: 'Give the schema a type within the type profile.'
    })
  }

  /** The type without null, reporting PGX206 if the value was not tested. */
  private unnull(operandType: Type, operand: Node, facts: Facts, why: string): Type {
    if (operandType.k !== 'nullable') return operandType
    const key = pathKey(pathOf(operand))
    if (key === null || !facts.nonnull.has(key)) {
      const src = this.src(operand)
      this.report('PGX206', `${src} may be null and must be tested before it is ${why}.`, operand, {
        expected: t.name(operandType.inner),
        actual: t.name(operandType),
        fix: `Test it first: ${src} != null ? ... : <default>.`
      })
      return t.ERROR
    }
    return operandType.inner
  }

  private select(node: Select, facts: Facts, scopes: Scopes): Type {
    let base = this.check(node.operand, facts, scopes)
    base = this.unnull(base, node.operand, facts, 'read from')
    return this.field(base, node.field, node, [node.fieldStart, node.end], facts)
  }

  private optionalRead(name: string, owner: string, node: Node): void {
    const path = pathOf(node)
    this.report(
      'PGX205',
      `The field '${name}' of ${owner} is optional and may be absent; test it with has() before reading it.`,
      node,
      {
        actual: path === null ? null : pathText(path),
        fix: `Write has(${this.src(node)}) ? ${this.src(node)} : <default>.`
      }
    )
  }

  /** The type of field `name` of a value of type `base`, as read by `node`. */
  private field(base: Type, name: string, node: Node, nameSpan: Span, facts: Facts, reading = true): Type {
    const operand = node.type === 'select' || node.type === 'index' ? node.operand : node
    const owner = this.src(operand)
    if (base.k === 'error') return t.ERROR
    if (base.k === 'untyped') return this.untyped(operand, base)
    const key = pathKey(pathOf(node))
    if (base.k === 'object') {
      const found = t.getField(base, name)
      if (found === undefined) return this.unknownField(name, t.fieldNames(base), owner, nameSpan)
      if (reading && !found.required && (key === null || !facts.present.has(key))) this.optionalRead(name, owner, node)
      if (found.type.k === 'untyped') return this.untyped(node, found.type)
      return found.type
    }
    if (base.k === 'union') {
      const tags = facts.variantsOf(pathKey(pathOf(operand)))
      const variants = t.narrowed(base, tags)
      if (name === base.tag) return t.enumOf(variants.map(([tag]) => tag))
      const having = variants.filter(([, v]) => t.getField(v, name) !== undefined)
      const elsewhere = base.variants.filter(([, v]) => t.getField(v, name) !== undefined).map(([tag]) => tag)
      if (having.length === 0 && elsewhere.length === 0) {
        const every = [...new Set(base.variants.flatMap(([, v]) => t.fieldNames(v)))].sort(compareCodePoints)
        return this.unknownField(name, every, owner, nameSpan)
      }
      if (having.length < variants.length) {
        const which = having.length > 0 ? having.map(([tag]) => tag) : elsewhere
        const first = which[0] ?? ''
        return this.report(
          'PGX209',
          `The field '${name}' exists only when ${owner}.${base.tag} is ` +
            which.map(pyRepr).join(' or ') +
            '; test the tag first.',
          node,
          {
            expected: which,
            actual: variants.map(([tag]) => tag),
            fix: `Write ${owner}.${base.tag} == '${first}' ? ${this.src(node)} : <default>.`
          }
        )
      }
      // The first variant gives the type; each further one must join with it. A failed join
      // ends the loop, so that a later variant cannot hide it.
      const fields = having.map(([, v]) => t.getField(v, name) as t.Field)
      let joined: Type | null = fields[0]?.type ?? null
      for (const found of fields.slice(1)) {
        if (joined === null) break
        joined = t.join(joined, found.type)
      }
      if (joined === null) {
        return this.report('PGX208', `The field '${name}' has different types in the variants of ${owner}.`, node)
      }
      const required = fields.every((found) => found.required)
      if (reading && !required && (key === null || !facts.present.has(key))) this.optionalRead(name, owner, node)
      return joined
    }
    if (base.k === 'map') return base.value
    if (name === 'length' && (t.isString(base) || base.k === 'list')) {
      const dot = nameSpan[0] - 1
      return this.report('PGX105', `${an(base)} has no field 'length'; its size is size().`, nameSpan, {
        fix: "Replace '.length' with '.size()'.",
        replacement: this.splice(dot, nameSpan[1], '.size()')
      })
    }
    return this.report('PGX202', `A value of type ${t.name(base)} has no fields; '${name}' cannot be selected.`, nameSpan, {
      expected: [],
      actual: name
    })
  }

  private unknownField(name: string, names: string[], owner: string, span: Span): Type {
    const suggestion = closest(name, names)
    return this.report(
      'PGX202',
      `The field '${name}' does not exist on ${owner}` + (suggestion !== null ? `; did you mean '${suggestion}'?` : '.'),
      span,
      {
        expected: [...names].sort(compareCodePoints),
        actual: name,
        fix: suggestion !== null ? `Replace '${name}' with '${suggestion}'.` : null,
        replacement: suggestion !== null ? this.splice(span[0], span[1], suggestion) : null
      }
    )
  }

  private index(node: Node & { type: 'index' }, facts: Facts, scopes: Scopes): Type {
    let base = this.check(node.operand, facts, scopes)
    base = this.unnull(base, node.operand, facts, 'indexed')
    const key = this.check(node.index, facts, scopes)
    if (base.k === 'error' || key.k === 'error') return t.ERROR
    if (base.k === 'list') {
      if (!t.isPrim(key, 'int')) {
        return this.report('PGX213', `A list is indexed with an int, not ${an(key)}.`, node.index, {
          expected: 'int',
          actual: t.name(key)
        })
      }
      return base.elem
    }
    if (base.k === 'map') {
      if (!t.isString(key)) {
        return this.report('PGX213', `A map is indexed with a string, not ${an(key)}.`, node.index, {
          expected: 'string',
          actual: t.name(key)
        })
      }
      return base.value
    }
    if (base.k === 'object' || base.k === 'union' || base.k === 'untyped') {
      if (isStringLiteral(node.index)) {
        return this.field(base, node.index.value.value, node, [node.index.start, node.index.end], facts)
      }
      return this.report('PGX213', 'A field of an object is selected by its name, written as a string literal.', node.index, {
        expected: 'string literal',
        actual: t.name(key)
      })
    }
    return this.report('PGX213', `A value of type ${t.name(base)} cannot be indexed.`, node, {
      expected: 'list or map',
      actual: t.name(base)
    })
  }

  // Calls.

  private call(node: Call, facts: Facts, scopes: Scopes): Type {
    const target = node.target
    if (target === null) return this.globalCall(node, facts, scopes)
    if (target.type === 'ident' && !this.env(scopes).has(target.name)) {
      if (FOREIGN_NAMESPACES.has(target.name)) {
        return this.report(
          'PGX113',
          `'${target.name}.${node.name}' is a function of JavaScript and has no counterpart in the profile.`,
          node,
          { actual: `${target.name}.${node.name}`, fix: 'Rewrite it with the operators and macros of the profile.' }
        )
      }
      if (target.name === 'math') return this.mathCall(node, facts, scopes)
    }
    if (MACROS.has(node.name) && node.args.length === 2) return this.macro(node, facts, scopes)
    const span: Span = [node.nameStart, node.end]
    if (node.name === 'exists_one') {
      return this.report('PGX204', 'The macro exists_one is not part of the profile.', span, {
        actual: 'exists_one',
        fix: 'Write list.filter(x, predicate).size() == 1.'
      })
    }
    if (node.name === 'map' && node.args.length === 3) {
      return this.report('PGX211', 'The three-argument map(x, p, t) is not part of the profile.', span, {
        fix: 'Write list.filter(x, p).map(x, t).'
      })
    }
    if (MACROS.has(node.name)) {
      return this.report('PGX211', `The macro ${node.name} takes two arguments: a variable and an expression.`, span, {
        expected: 2,
        actual: node.args.length
      })
    }
    let receiver = this.check(target, facts, scopes)
    receiver = this.unnull(receiver, target, facts, 'used')
    if (node.name in FOREIGN_METHODS && receiver.k !== 'error') return this.foreignMethod(node, target, receiver)
    const args = node.args.map((arg) => this.check(arg, facts, scopes))
    if (receiver.k === 'error' || args.some((a) => a.k === 'error')) return t.ERROR
    const name = node.name
    const [first, second] = args
    if (name === 'size' && args.length === 0) {
      if (t.isString(receiver) || receiver.k === 'list' || receiver.k === 'map') return t.INT
    } else if (['contains', 'startsWith', 'endsWith'].includes(name) && first !== undefined && args.length === 1) {
      if (t.isString(receiver) && t.isString(first)) return t.BOOL
      const arg = node.args[0]
      if (name === 'contains' && receiver.k === 'list' && arg !== undefined) {
        const replacement = `${this.src(arg)} in ${this.src(target)}`
        return this.report('PGX111', "Lists have no method 'contains'; membership is written with 'in'.", span, {
          fix: `Write ${replacement}.`,
          replacement: this.splice(node.start, node.end, replacement)
        })
      }
    } else if (name === 'matches' && first !== undefined && args.length === 1) {
      if (t.isString(receiver) && t.isString(first)) {
        this.pattern(node.args[0] as Node)
        return t.BOOL
      }
    } else if ((name === 'lowerAscii' || name === 'upperAscii') && args.length === 0) {
      if (t.isString(receiver)) return t.STRING
    } else if (name === 'distinct' && args.length === 0) {
      if (receiver.k === 'list') return receiver
    } else if (name === 'slice' && first !== undefined && second !== undefined && args.length === 2) {
      if (receiver.k === 'list' && t.isPrim(first, 'int') && t.isPrim(second, 'int')) return receiver
    } else if (name === 'length') {
      return this.report('PGX105', `${an(receiver)} has no method 'length'; its size is size().`, span, {
        fix: "Replace '.length()' with '.size()'.",
        replacement: this.splice(node.nameStart, node.end, 'size()')
      })
    }
    if (!METHODS.has(name)) {
      const suggestion = closest(name, METHODS)
      return this.report(
        'PGX204',
        `There is no method '${name}'` + (suggestion !== null ? `; did you mean '${suggestion}'?` : '.'),
        span,
        { actual: name, fix: suggestion !== null ? `Replace '${name}' with '${suggestion}'.` : null }
      )
    }
    return this.report(
      'PGX204',
      `The method '${name}' does not apply to ${an(receiver)} with arguments (${args.map(t.name).join(', ')}).`,
      span,
      { expected: METHOD_SIGNATURES[name] ?? [], actual: [t.name(receiver), ...args.map(t.name)] }
    )
  }

  /** `math.greatest` and `math.least` of the math extension, the only members of `math`. */
  private mathCall(node: Call, facts: Facts, scopes: Scopes): Type {
    const span: Span = [node.start, node.end]
    const fn = node.name
    if (!MATH_FUNCTIONS.has(fn)) {
      const suggestion = closest(fn, MATH_FUNCTIONS)
      return this.report(
        'PGX204',
        `There is no function 'math.${fn}'` + (suggestion !== null ? `; did you mean 'math.${suggestion}'?` : '.'),
        [node.nameStart, node.end],
        { actual: `math.${fn}`, fix: suggestion !== null ? `Replace '${fn}' with '${suggestion}'.` : null }
      )
    }
    const args = node.args.map((arg, i) => this.unnull(this.check(arg, facts, scopes), node.args[i] as Node, facts, 'compared'))
    if (args.some((a) => a.k === 'error')) return t.ERROR
    const only = args[0]
    const numbers = args.length === 1 && only?.k === 'list' ? [only.elem] : args
    if (numbers.length > 0 && numbers.every(t.isNumber)) {
      const ints = numbers.every((a) => t.isPrim(a, 'int'))
      const doubles = numbers.every((a) => t.isPrim(a, 'double'))
      if (ints) return t.INT
      if (doubles) return t.DOUBLE
      return this.report('PGX115', `math.${fn} does not mix double and int.`, span, {
        expected: ['double', 'double'],
        actual: args.map(t.name),
        fix: 'Write every argument as an int, or every argument as a double, converting with double(…).'
      })
    }
    return this.report('PGX204', `The function 'math.${fn}' does not apply to arguments (${args.map(t.name).join(', ')}).`, span, {
      expected: MATH_SIGNATURES(fn),
      actual: args.map(t.name)
    })
  }

  private foreignMethod(node: Call, target: Node, receiver: Type): Type {
    const name = node.name
    const span: Span = [node.nameStart, node.end]
    const recv = this.src(target)
    let replacement: string | null = null
    let fix: string | null = null
    const args = node.args.map((a) => this.src(a))
    if (name === 'includes' && args.length === 1) {
      if (receiver.k === 'list') {
        fix = `Write ${String(args[0])} in ${recv}.`
        replacement = this.splice(node.start, node.end, `${String(args[0])} in ${recv}`)
      } else if (t.isString(receiver)) {
        fix = `Write ${recv}.contains(${String(args[0])}).`
        replacement = this.splice(node.nameStart, node.nameStart + 8, 'contains')
      }
    } else if ((name === 'some' || name === 'every') && args.length === 2) {
      const replacementName = name === 'some' ? 'exists' : 'all'
      fix = `Replace '${name}' with '${replacementName}'.`
      replacement = this.splice(node.nameStart, node.nameStart + name.length, replacementName)
    } else if (name === 'find' && args.length === 2) {
      fix = `Write ${recv}.filter(${String(args[0])}, ${String(args[1])})[0].`
      replacement =
        this.cps.slice(0, node.nameStart).join('') +
        'filter' +
        this.cps.slice(node.nameStart + 4, node.end).join('') +
        '[0]' +
        this.cps.slice(node.end).join('')
    } else if (name === 'toString' && args.length === 0) {
      fix = `Write string(${recv}).`
      replacement = this.splice(node.start, node.end, `string(${recv})`)
    } else if ((name === 'toLowerCase' || name === 'toUpperCase') && args.length === 0 && t.isString(receiver)) {
      const ascii = name === 'toLowerCase' ? 'lowerAscii' : 'upperAscii'
      fix = `Replace '${name}' with '${ascii}'.`
      replacement = this.splice(node.nameStart, node.nameStart + name.length, ascii)
    }
    return this.report('PGX111', `A ${t.name(receiver)} has no method '${name}' in CEL; ${FOREIGN_METHODS[name] ?? ''}.`, span, {
      actual: name,
      fix: fix ?? 'Rewrite it with the functions and macros of the profile.',
      replacement
    })
  }

  private globalCall(node: Call, facts: Facts, scopes: Scopes): Type {
    const name = node.name
    const span: Span = [node.start, node.end]
    if (name === 'has') return this.has(node, facts, scopes)
    if (name in FOREIGN_FUNCTIONS && !GLOBALS.has(name)) {
      const replacementName = FOREIGN_FUNCTIONS[name] ?? null
      if (replacementName === null) {
        return this.report('PGX113', `'${name}' is a function of another language and has no counterpart in CEL.`, span, {
          actual: name,
          fix: 'Rewrite it with the operators of the profile.'
        })
      }
      return this.report('PGX113', `'${name}' is a function of another language; CEL writes it as ${replacementName}().`, span, {
        actual: name,
        fix: `Write ${replacementName}(...).`,
        replacement: this.splice(node.start, node.start + name.length, replacementName)
      })
    }
    const args = node.args.map((arg, i) => this.unnull(this.check(arg, facts, scopes), node.args[i] as Node, facts, 'converted'))
    if (args.some((a) => a.k === 'error')) return t.ERROR
    const [first, second] = args
    if (name === 'size' && first !== undefined && args.length === 1) {
      if (t.isString(first) || first.k === 'list' || first.k === 'map') return t.INT
    } else if (name === 'matches' && first !== undefined && second !== undefined && args.length === 2) {
      if (t.isString(first) && t.isString(second)) {
        this.pattern(node.args[1] as Node)
        return t.BOOL
      }
    } else if (CONVERSIONS.has(name) && first !== undefined && args.length === 1) {
      const result = this.conversion(name, first, node.args[0] as Node)
      if (result !== null) return result
    } else if (!GLOBALS.has(name)) {
      const suggestion = closest(name, GLOBALS)
      return this.report(
        'PGX204',
        `There is no function '${name}'` + (suggestion !== null ? `; did you mean '${suggestion}'?` : '.'),
        [node.nameStart, node.nameStart + codePoints(name).length],
        { actual: name, fix: suggestion !== null ? `Replace '${name}' with '${suggestion}'.` : null }
      )
    }
    return this.report('PGX204', `The function '${name}' does not apply to arguments (${args.map(t.name).join(', ')}).`, span, {
      expected: FUNCTION_SIGNATURES[name] ?? [],
      actual: args.map(t.name)
    })
  }

  private conversion(name: string, arg: Type, node: Node): Type | null {
    const stringLike = t.isString(arg)
    const number = t.isNumber(arg)
    if (name === 'int' && (number || stringLike)) return t.INT
    if (name === 'double' && (number || stringLike)) return t.DOUBLE
    if (
      name === 'string' &&
      (stringLike || number || t.isPrim(arg, 'bool') || t.isPrim(arg, 'timestamp') || t.isPrim(arg, 'duration'))
    ) {
      return t.STRING
    }
    if ((name === 'timestamp' || name === 'duration') && stringLike) {
      if (isStringLiteral(node)) {
        const value = node.value.value
        const parsed = name === 'timestamp' ? parseTimestamp(value) : parseDuration(value)
        if (parsed === null) {
          this.report('PGX218', `${pyRepr(value)} is not a valid ${name}.`, node, {
            actual: value,
            fix:
              name === 'timestamp'
                ? "Write an RFC 3339 date-time, such as '2026-01-31T09:00:00Z'."
                : "Write a duration such as '90s', '1h30m' or '48h'."
          })
          return t.ERROR
        }
      }
      return name === 'timestamp' ? t.TIMESTAMP : t.DURATION
    }
    return null
  }

  private pattern(node: Node): void {
    if (!isStringLiteral(node)) {
      this.report('PGX212', 'The pattern of matches() must be a string literal.', node, { fix: 'Write the pattern as a literal.' })
      return
    }
    const problem = patternProblem(node.value.value)
    if (problem !== null) {
      this.report('PGX212', `The pattern is not in the portable subset: ${problem}.`, node, { actual: node.value.value })
    }
  }

  private has(node: Call, facts: Facts, scopes: Scopes): Type {
    const arg = node.args[0]
    if (node.args.length !== 1 || arg?.type !== 'select') {
      return this.report('PGX210', 'The argument of has() must be a field selection, such as has(input.note).', node)
    }
    let base = this.check(arg.operand, facts, scopes)
    base = this.unnull(base, arg.operand, facts, 'tested')
    if (base.k === 'error') return t.BOOL
    if (base.k === 'object' || base.k === 'union' || base.k === 'map' || base.k === 'untyped') {
      this.field(base, arg.field, arg, [arg.fieldStart, arg.end], facts, false)
      return t.BOOL
    }
    return this.report('PGX210', `has() tests a field of an object or a key of a map, not of ${an(base)}.`, node, {
      actual: t.name(base)
    })
  }

  private macro(node: Call, facts: Facts, scopes: Scopes): Type {
    const [variable, body] = node.args as [Node, Node]
    const target = node.target as Node
    let receiver = this.check(target, facts, scopes)
    receiver = this.unnull(receiver, target, facts, 'iterated')
    if (variable.type !== 'ident') {
      this.report('PGX211', `The first argument of ${node.name} must be the name of the iteration variable.`, variable)
      return t.ERROR
    }
    if (this.env(scopes).has(variable.name) || variable.name === 'math') {
      this.report('PGX211', `The iteration variable '${variable.name}' hides a variable of the same name.`, variable, {
        actual: variable.name,
        fix: 'Choose another name for the iteration variable.'
      })
      return t.ERROR
    }
    if (receiver.k === 'error') return t.ERROR
    let element: Type
    if (receiver.k === 'list') element = receiver.elem
    else if (receiver.k === 'map') element = t.STRING
    else {
      return this.report('PGX204', `The macro ${node.name} iterates over a list or a map, not a ${t.name(receiver)}.`, [node.nameStart, node.end], {
        expected: ['list', 'map'],
        actual: t.name(receiver)
      })
    }
    const inner = new Map(scopes)
    if (t.equal(element, t.NEVER)) {
      // An empty list literal: the body is never evaluated, so its type does not matter.
      inner.set(variable.name, t.ERROR)
      this.check(body, facts, inner)
      return node.name === 'map' || node.name === 'filter' ? { k: 'list', elem: t.NEVER } : t.BOOL
    }
    inner.set(variable.name, element)
    const found = this.check(body, facts, inner)
    if (found.k === 'error') return t.ERROR
    if (node.name === 'map') return { k: 'list', elem: found }
    this.condition(body, found)
    if (node.name === 'filter') return { k: 'list', elem: element }
    return t.BOOL
  }

  // Operators.

  /** Report PGX117 if a condition is not a bool, with the test that was probably meant. */
  private condition(node: Node, found: Type): void {
    if (t.isPrim(found, 'bool') || found.k === 'error') return
    const optional = this.takeOptionalRead(node)
    const src = this.src(node)
    let meant = ''
    if (optional) meant = `has(${src})`
    else if (found.k === 'nullable') meant = `${src} != null`
    else if (t.isString(found) || found.k === 'list' || found.k === 'map') meant = `size(${src}) > 0`
    else if (t.isNumber(found)) meant = `${src} != 0`
    this.report('PGX117', `A condition must be a bool; ${src} is ${an(found)}, and CEL has no truthiness.`, node, {
      expected: 'bool',
      actual: t.name(found),
      fix: meant ? `Write ${meant}.` : 'Write a comparison that yields a bool.',
      replacement: meant ? this.splice(node.start, node.end, meant) : null
    })
  }

  private unary(node: Unary, facts: Facts, scopes: Scopes): Type {
    let operand = this.check(node.operand, facts, scopes)
    if (node.op === '!') {
      this.condition(node.operand, operand)
      return t.BOOL
    }
    operand = this.unnull(operand, node.operand, facts, 'negated')
    if (operand.k === 'error') return t.ERROR
    if (t.isNumber(operand) || t.isPrim(operand, 'duration')) return operand
    return this.report('PGX203', `'-' does not apply to ${an(operand)}.`, node, {
      expected: ['int', 'double', 'duration'],
      actual: t.name(operand)
    })
  }

  private binary(node: Binary, facts: Facts, scopes: Scopes): Type {
    const op = node.op
    if (op === '&&' || op === '||') {
      const left = this.check(node.left, facts, scopes)
      this.condition(node.left, left)
      const known = this.factsOf(node.left, op === '&&')
      const right = this.check(node.right, facts.union(known), scopes)
      this.condition(node.right, right)
      return t.BOOL
    }
    if (op === '==' || op === '!=') return this.equality(node, facts, scopes)
    if (op === 'in') return this.membership(node, facts, scopes)
    if (['<', '<=', '>', '>='].includes(op)) return this.ordering(node, facts, scopes)
    if (op === '-') {
      const hyphen = this.hyphenated(node, facts, scopes)
      if (hyphen !== null) return hyphen
    }
    return this.arithmetic(node, facts, scopes)
  }

  private equality(node: Binary, facts: Facts, scopes: Scopes): Type {
    const pairs: [Node, Node][] = [
      [node.left, node.right],
      [node.right, node.left]
    ]
    for (const [self, other] of pairs) {
      if (self.type === 'ident' && self.name === 'undefined' && !scopes.has(self.name)) {
        this.check(other, facts, scopes)
        this.takeOptionalRead(other)
        const test = node.op === '!=' ? `has(${this.src(other)})` : `!has(${this.src(other)})`
        return this.report('PGX108', "'undefined' does not exist in CEL; an absent field is tested with has().", node, {
          fix: `Write ${test}.`,
          replacement: other.type === 'select' ? this.splice(node.start, node.end, test) : null
        })
      }
    }
    for (const [self, other] of pairs) {
      if (isNullLiteral(self)) {
        const found = this.check(other, facts, scopes)
        if (this.takeOptionalRead(other)) {
          const test = node.op === '!=' ? `has(${this.src(other)})` : `!has(${this.src(other)})`
          return this.report(
            'PGX114',
            `The field ${this.src(other)} is optional: when it is absent it is not null, and reading it is an error; test presence with has().`,
            node,
            { fix: `Write ${test}.`, replacement: this.splice(node.start, node.end, test) }
          )
        }
        if (found.k === 'nullable' || found.k === 'error' || t.isPrim(found, 'null')) return t.BOOL
        return this.report('PGX215', `${this.src(other)} is ${an(found)} and can never be null.`, node, {
          actual: t.name(found),
          fix: 'Remove the comparison with null.'
        })
      }
    }
    const left = this.check(node.left, facts, scopes)
    const right = this.check(node.right, facts, scopes)
    if (left.k === 'error' || right.k === 'error') return t.BOOL
    const bareLeft = t.strip(left)
    const bareRight = t.strip(right)
    if (t.isNumber(bareLeft) && t.isNumber(bareRight)) return t.BOOL
    if (t.join(bareLeft, bareRight) === null) {
      return this.report(
        'PGX203',
        `'${node.op}' compares values of one type; ${this.src(node.left)} is a ${t.name(left)} and ${this.src(node.right)} is ${an(right)}.`,
        node,
        { expected: t.name(left), actual: t.name(right), fix: conversionHint(left, right) }
      )
    }
    this.enumLiteral(bareLeft, node.right)
    this.enumLiteral(bareRight, node.left)
    return t.BOOL
  }

  private enumLiteral(enumType: Type, node: Node): void {
    if (enumType.k !== 'enum' || !isStringLiteral(node)) return
    const value = node.value.value
    if (enumType.values.includes(value)) return
    const suggestion = closest(value, enumType.values)
    const first = this.cps[node.start] ?? ''
    const quote = first === "'" || first === '"' ? first : "'"
    this.report(
      'PGX207',
      `${pyRepr(value)} is not one of the values the schema allows` +
        (suggestion !== null ? `; did you mean ${pyRepr(suggestion)}?` : '.'),
      node,
      {
        expected: [...enumType.values],
        actual: value,
        fix: suggestion !== null ? `Replace ${pyRepr(value)} with ${pyRepr(suggestion)}.` : null,
        replacement: suggestion !== null ? this.splice(node.start, node.end, `${quote}${suggestion}${quote}`) : null
      }
    )
  }

  private membership(node: Binary, facts: Facts, scopes: Scopes): Type {
    const left = this.check(node.left, facts, scopes)
    let right = this.check(node.right, facts, scopes)
    right = this.unnull(right, node.right, facts, 'searched')
    if (left.k === 'error' || right.k === 'error') return t.BOOL
    if (right.k === 'list') {
      const element = right.elem
      if ((t.isNumber(left) && t.isNumber(element)) || t.join(left, element) !== null) {
        if (node.right.type === 'list') for (const item of node.right.items) this.enumLiteral(t.strip(left), item)
        return t.BOOL
      }
    } else if (right.k === 'map') {
      if (t.isString(left)) return t.BOOL
    } else if (right.k === 'object' || right.k === 'union') {
      const key = node.left
      let replacement: string | null = null
      if (isStringLiteral(key)) {
        replacement = this.splice(node.start, node.end, `has(${this.src(node.right)}.${key.value.value})`)
      }
      return this.report('PGX214', `${this.src(node.right)} is an object; whether it has a field is tested with has().`, node, {
        fix: 'Write has(object.field).',
        replacement
      })
    } else if (t.isString(right) && t.isString(left)) {
      const test = `${this.src(node.right)}.contains(${this.src(node.left)})`
      return this.report('PGX214', "'in' does not search a string; a substring is tested with contains().", node, {
        fix: `Write ${test}.`,
        replacement: this.splice(node.start, node.end, test)
      })
    }
    return this.report('PGX214', `'in' tests ${an(left)} against ${an(right)}, which does not fit.`, node, {
      expected: "list or map of the left operand's type",
      actual: t.name(right)
    })
  }

  private ordering(node: Binary, facts: Facts, scopes: Scopes): Type {
    let left = this.check(node.left, facts, scopes)
    let right = this.check(node.right, facts, scopes)
    left = this.unnull(left, node.left, facts, 'compared')
    right = this.unnull(right, node.right, facts, 'compared')
    if (left.k === 'error' || right.k === 'error') return t.BOOL
    if (t.isNumber(left) && t.isNumber(right)) return t.BOOL
    if (t.isString(left) && t.isString(right)) return t.BOOL
    if (t.equal(left, right) && (t.isPrim(left, 'timestamp') || t.isPrim(left, 'duration'))) return t.BOOL
    return this.report('PGX203', `'${node.op}' cannot compare ${an(left)} with ${an(right)}.`, node, {
      expected: t.name(left),
      actual: t.name(right),
      fix: conversionHint(left, right)
    })
  }

  /** Recognise `steps.check-stock.output` read as `steps.check - stock.output`. */
  private hyphenated(node: Binary, facts: Facts, scopes: Scopes): Type | null {
    const left = node.left
    if (left.type !== 'select') return null
    let root: Node = node.right
    for (;;) {
      if (root.type === 'select' || root.type === 'index') root = root.operand
      else if (root.type === 'call' && root.target !== null) root = root.target
      else break
    }
    if (root.type !== 'ident' || this.env(scopes).has(root.name)) return null
    const saved = this.diagnostics.length
    const base = this.check(left.operand, facts, scopes)
    this.diagnostics.splice(saved)
    const joined = `${left.field}-${root.name}`
    if (base.k !== 'object' || t.getField(base, left.field) !== undefined) return null
    if (t.getField(base, joined) === undefined) return null
    const replacement = this.cps.slice(0, left.fieldStart - 1).join('') + `['${joined}']` + this.cps.slice(root.end).join('')
    return this.report(
      'PGX119',
      `'${joined}' is read as '${left.field}' minus '${root.name}'; a name with a hyphen is selected with an index.`,
      [left.fieldStart, root.end],
      { fix: `Write ${this.src(left.operand)}['${joined}'].`, replacement }
    )
  }

  private arithmetic(node: Binary, facts: Facts, scopes: Scopes): Type {
    const op = node.op
    let left = this.check(node.left, facts, scopes)
    let right = this.check(node.right, facts, scopes)
    left = this.unnull(left, node.left, facts, 'used in arithmetic')
    right = this.unnull(right, node.right, facts, 'used in arithmetic')
    if (left.k === 'error' || right.k === 'error') return t.ERROR
    const is = (a: Type, b: Type): boolean => t.equal(left, a) && t.equal(right, b)
    if (['+', '-', '*', '/'].includes(op) && t.equal(left, right) && t.isNumber(left)) return left
    if (op === '%' && is(t.INT, t.INT)) return t.INT
    if (op === '+') {
      if (t.isString(left) && t.isString(right)) return t.STRING
      if (left.k === 'list' && right.k === 'list') {
        const joined = t.join(left, right)
        if (joined !== null) return joined
      }
      if (is(t.TIMESTAMP, t.DURATION) || is(t.DURATION, t.TIMESTAMP)) return t.TIMESTAMP
      if (is(t.DURATION, t.DURATION)) return t.DURATION
      const scalar = (x: Type): boolean => t.isNumber(x) || t.isPrim(x, 'bool')
      if (t.isString(left) && scalar(right)) return this.concatenation(node, node.right, right)
      if (t.isString(right) && scalar(left)) return this.concatenation(node, node.left, left)
    }
    if (op === '-') {
      if (is(t.TIMESTAMP, t.TIMESTAMP)) return t.DURATION
      if (is(t.TIMESTAMP, t.DURATION) || is(t.DURATION, t.DURATION)) return left
    }
    if (t.isNumber(left) && t.isNumber(right)) {
      if (op === '%') {
        return this.report('PGX203', "'%' is defined on int operands only.", node, {
          expected: ['int', 'int'],
          actual: [t.name(left), t.name(right)]
        })
      }
      const intSide = t.isPrim(left, 'int') ? node.left : node.right
      const message = `Arithmetic does not mix double and int: ${this.src(intSide)} is an int.`
      if (intSide.type === 'literal' && intSide.value.kind === 'int') {
        const replacement = `${intSide.value.value.toString()}.0`
        return this.report('PGX115', message, node, {
          expected: ['double', 'double'],
          actual: [t.name(left), t.name(right)],
          fix: `Write the literal as ${replacement}.`,
          replacement: this.splice(intSide.start, intSide.end, replacement)
        })
      }
      return this.report('PGX115', message, node, {
        expected: ['double', 'double'],
        actual: [t.name(left), t.name(right)],
        fix: `Convert it with double(${this.src(intSide)}), or keep both sides int.`
      })
    }
    return this.report('PGX203', `'${op}' does not apply to ${an(left)} and ${an(right)}.`, node, {
      expected: ARITHMETIC_SIGNATURES[op] ?? [],
      actual: [t.name(left), t.name(right)]
    })
  }

  private concatenation(node: Binary, other: Node, otherType: Type): Type {
    const converted = `string(${this.src(other)})`
    return this.report('PGX112', `'+' joins two strings; ${this.src(other)} is ${an(otherType)}.`, node, {
      expected: ['string', 'string'],
      actual: t.name(otherType),
      fix: `Convert it with ${converted}.`,
      replacement: this.splice(other.start, other.end, converted)
    })
  }

  private conditional(node: Cond, facts: Facts, scopes: Scopes): Type {
    const cond = this.check(node.cond, facts, scopes)
    this.condition(node.cond, cond)
    const then = this.check(node.then, facts.union(this.factsOf(node.cond, true)), scopes)
    const otherwise = this.check(node.otherwise, facts.union(this.factsOf(node.cond, false)), scopes)
    const joined = t.join(then, otherwise)
    if (joined === null) {
      return this.report('PGX208', `The branches of '?:' have different types: ${t.name(then)} and ${t.name(otherwise)}.`, node, {
        expected: t.name(then),
        actual: t.name(otherwise),
        fix: conversionHint(then, otherwise)
      })
    }
    return joined
  }

  private listLiteral(node: ListLit, facts: Facts, scopes: Scopes): Type {
    let element: Type = t.NEVER
    for (const item of node.items) {
      const found = this.check(item, facts, scopes)
      const joined = t.join(element, found)
      if (joined === null) {
        return this.report(
          'PGX208',
          `The elements of a list have one type; ${this.src(item)} is a ${t.name(found)}, the others are ${t.name(element)}.`,
          item,
          { expected: t.name(element), actual: t.name(found) }
        )
      }
      element = joined
    }
    return { k: 'list', elem: element }
  }

  private mapLiteral(node: MapLit, facts: Facts, scopes: Scopes): Type {
    const keys = node.entries.map(([key]) => key).filter(isStringLiteral).map((key) => key.value.value)
    if (keys.length === node.entries.length && new Set(keys).size === keys.length) {
      const fields = node.entries.map(
        ([key, value]) =>
          [(key as Node & { value: { value: string } }).value.value, { type: this.check(value, facts, scopes), required: true }] as const
      )
      if (fields.some(([, f]) => f.type.k === 'error')) return t.ERROR
      return t.objectOf(fields)
    }
    let valueType: Type = t.NEVER
    for (const [key, value] of node.entries) {
      const keyType = this.check(key, facts, scopes)
      if (!t.isString(keyType) && keyType.k !== 'error') {
        return this.report('PGX208', `The keys of a map are strings; ${this.src(key)} is ${an(keyType)}.`, key, {
          expected: 'string',
          actual: t.name(keyType)
        })
      }
      const found = this.check(value, facts, scopes)
      const joined = t.join(valueType, found)
      if (joined === null) {
        return this.report('PGX208', 'The values of a map with computed keys have one type.', value, {
          expected: t.name(valueType),
          actual: t.name(found)
        })
      }
      valueType = joined
    }
    return { k: 'map', value: valueType }
  }

  private coalesce(node: Coalesce, facts: Facts, scopes: Scopes): Type {
    const left = this.check(node.left, facts, scopes)
    const optional = this.takeOptionalRead(node.left)
    const right = this.check(node.right, facts, scopes)
    const srcLeft = this.src(node.left)
    const srcRight = this.src(node.right)
    let meant = srcLeft
    if (optional) meant = `has(${srcLeft}) ? ${srcLeft} : ${srcRight}`
    else if (left.k === 'nullable') meant = `${srcLeft} != null ? ${srcLeft} : ${srcRight}`
    this.report('PGX104', "'??' does not exist in CEL; choose a default with has() or a null test and '?:'.", [node.opStart, node.opStart + 2], {
      fix: `Write ${meant}.`,
      replacement: this.splice(node.start, node.end, meant)
    })
    return t.join(t.strip(left), right) ?? t.ERROR
  }

  // Narrowing.

  /** The facts a condition establishes when it is `truth`. */
  private factsOf(node: Node, truth: boolean): Facts {
    if (node.type === 'unary' && node.op === '!') return this.factsOf(node.operand, !truth)
    if (node.type === 'binary') {
      if (node.op === '&&') return truth ? this.factsOf(node.left, true).union(this.factsOf(node.right, true)) : NO_FACTS
      if (node.op === '||') return truth ? NO_FACTS : this.factsOf(node.left, false).union(this.factsOf(node.right, false))
      if (node.op === '==' || node.op === '!=') return this.equalityFacts(node.left, node.right, truth === (node.op === '=='))
      if (node.op === 'in' && truth && node.right.type === 'list') return this.tagFacts(node.left, node.right.items, true)
      return NO_FACTS
    }
    if (node.type === 'call' && node.name === 'has' && node.target === null && truth && node.args.length === 1) {
      const key = pathKey(pathOf(node.args[0] as Node))
      if (key !== null) return new Facts(new Set([key]))
    }
    return NO_FACTS
  }

  private equalityFacts(left: Node, right: Node, equal: boolean): Facts {
    const pairs: [Node, Node][] = [
      [left, right],
      [right, left]
    ]
    for (const [self, other] of pairs) {
      if (isNullLiteral(other)) {
        const key = pathKey(pathOf(self))
        if (key !== null && !equal) return new Facts(new Set(), new Set([key]))
        return NO_FACTS
      }
      if (isStringLiteral(other)) return this.tagFacts(self, [other], equal)
    }
    return NO_FACTS
  }

  private tagFacts(node: Node, literals: readonly Node[], positive: boolean): Facts {
    if (node.type !== 'select') return NO_FACTS
    let union = this.types.get(node.operand)
    if (union?.k === 'nullable') union = union.inner
    const key = pathKey(pathOf(node.operand))
    if (union?.k !== 'union' || node.field !== union.tag || key === null) return NO_FACTS
    // Only literal strings are known before the expression runs; a computed element could be
    // any tag, so a list with one says nothing about the variant.
    const tags = new Set<string>()
    for (const literal of literals) {
      if (!isStringLiteral(literal)) return NO_FACTS
      tags.add(literal.value.value)
    }
    const variants = positive ? tags : new Set(union.variants.map(([tag]) => tag).filter((tag) => !tags.has(tag)))
    return new Facts(new Set(), new Set(), new Map([[key, variants]]))
  }
}
