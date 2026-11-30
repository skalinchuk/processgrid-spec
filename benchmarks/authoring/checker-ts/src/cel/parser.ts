// Lexer and recursive-descent parser of the restricted CEL profile.
//
// `parse` returns a syntax tree and the diagnostics of the mistakes it recovered from, or
// throws `ParseError` with the one diagnostic that stopped it. Mistakes carried over from
// JavaScript are recognised here when they are visible in the tokens; the checker recognises
// the rest. Offsets are in code points.

import { codePoints, diagnostic, pyRepr, type Diagnostic } from '../diagnostics.ts'
import type { Binary, Ident, Literal, Node, Scalar } from './nodes.ts'

export const MAX_LENGTH = 4096
export const MAX_DEPTH = 32
const INT_MAX = 2n ** 63n - 1n

const KEYWORDS = new Set(['true', 'false', 'null', 'in'])
const RESERVED = new Set([
  'as',
  'break',
  'const',
  'continue',
  'else',
  'for',
  'function',
  'if',
  'import',
  'let',
  'loop',
  'package',
  'namespace',
  'return',
  'var',
  'void',
  'while'
])

// Longest first, so that `===` is not read as `==` followed by `=`.
const PUNCTUATION = [
  '===',
  '!==',
  '==',
  '!=',
  '<=',
  '>=',
  '&&',
  '||',
  '?.',
  '??',
  '=>',
  '<',
  '>',
  '!',
  '+',
  '-',
  '*',
  '/',
  '%',
  '?',
  ':',
  '.',
  ',',
  '(',
  ')',
  '[',
  ']',
  '{',
  '}',
  '=',
  '&',
  '|',
  '`'
]

const ESCAPES: Record<string, string> = { '\\': '\\', "'": "'", '"': '"', n: '\n', r: '\r', t: '\t' }

// Operators of other languages, with the CEL operator that replaces them.
const OPERATOR_MISTAKES: Record<string, readonly [string, string, string]> = {
  '===': ['PGX101', '==', "'===' is not an operator of CEL; equality is written '=='."],
  '!==': ['PGX102', '!=', "'!==' is not an operator of CEL; inequality is written '!='."],
  '=': ['PGX109', '==', "A single '=' is not a comparison; equality is written '=='."],
  '&': ['PGX110', '&&', "'&' is not an operator of CEL; logical and is written '&&'."],
  '|': ['PGX110', '||', "'|' is not an operator of CEL; logical or is written '||'."],
  and: ['PGX110', '&&', "'and' is not an operator of CEL; logical and is written '&&'."],
  or: ['PGX110', '||', "'or' is not an operator of CEL; logical or is written '||'."]
}
const RELATIONS = new Set(['<', '<=', '>', '>=', '==', '!=', 'in'])

type TokenKind = 'ident' | 'int' | 'double' | 'string' | 'punct' | 'end'

interface Token {
  readonly kind: TokenKind
  readonly text: string
  readonly value: bigint | number | string | null
  readonly start: number
  readonly end: number
}

/** A syntax error the parser cannot recover from. */
export class ParseError extends Error {
  readonly diagnostic: Diagnostic

  constructor(found: Diagnostic) {
    super(found.message)
    this.diagnostic = found
  }
}

/** A syntax tree, with the diagnostics of the mistakes the parser recovered from. */
export interface Parsed {
  readonly node: Node
  readonly diagnostics: readonly Diagnostic[]
}

const isDigit = (c: string | undefined): boolean => c !== undefined && c >= '0' && c <= '9'
const isIdentStart = (c: string | undefined): boolean => c !== undefined && /^[_a-zA-Z]$/.test(c)
const isIdentPart = (c: string | undefined): boolean => c !== undefined && /^[_a-zA-Z0-9]$/.test(c)

function digitsEnd(cps: readonly string[], i: number): number {
  let j = i
  while (isDigit(cps[j])) j++
  return j
}

function exponentEnd(cps: readonly string[], i: number): number | null {
  if (cps[i] !== 'e' && cps[i] !== 'E') return null
  let j = i + 1
  if (cps[j] === '+' || cps[j] === '-') j++
  const end = digitsEnd(cps, j)
  return end > j ? end : null
}

/** A number at `i`: `DIGIT* . DIGIT+ EXPONENT?`, `DIGIT+ EXPONENT` or `DIGIT+`. */
function scanNumber(cps: readonly string[], i: number): { end: number; double: boolean } | null {
  const whole = digitsEnd(cps, i)
  if (cps[whole] === '.') {
    const fraction = digitsEnd(cps, whole + 1)
    if (fraction > whole + 1) return { end: exponentEnd(cps, fraction) ?? fraction, double: true }
  }
  if (whole === i) return null
  const exponent = exponentEnd(cps, whole)
  if (exponent !== null) return { end: exponent, double: true }
  return { end: whole, double: false }
}

/** Split an expression, given as code points, into tokens. */
function tokenize(cps: readonly string[]): Token[] {
  const tokens: Token[] = []
  const text = (a: number, b: number): string => cps.slice(a, b).join('')
  let i = 0
  while (i < cps.length) {
    const char = cps[i] ?? ''
    if (' \t\r\n'.includes(char)) {
      i++
      continue
    }
    if (char === '/' && cps[i + 1] === '/') {
      throw new ParseError(
        diagnostic(
          'PGX006',
          'Comments are not part of the profile; a manifest is YAML and has its own.',
          [i, cps.length],
          { actual: 'comment' }
        )
      )
    }
    const next = cps[i + 1]
    if (char === "'" || char === '"' || ('rRbB'.includes(char) && next !== undefined && `'"`.includes(next))) {
      const token = scanString(cps, i)
      tokens.push(token)
      i = token.end
      continue
    }
    const number = scanNumber(cps, i)
    if (number !== null) {
      const end = number.end
      const after = cps[end]
      if ((char === '0' && (next === 'x' || next === 'X')) || after === 'u' || after === 'U') {
        throw new ParseError(
          diagnostic(
            'PGX006',
            'Hexadecimal and unsigned integer literals are not part of the profile.',
            [i, end + 1],
            { actual: text(i, end + 1) }
          )
        )
      }
      const literal = text(i, end)
      tokens.push(
        number.double
          ? { kind: 'double', text: literal, value: Number(literal), start: i, end }
          : { kind: 'int', text: literal, value: BigInt(literal), start: i, end }
      )
      i = end
      continue
    }
    if (isIdentStart(char)) {
      let end = i + 1
      while (isIdentPart(cps[end])) end++
      tokens.push({ kind: 'ident', text: text(i, end), value: null, start: i, end })
      i = end
      continue
    }
    let matched = false
    for (const punct of PUNCTUATION) {
      if (text(i, i + punct.length) !== punct) continue
      // `?.5` is a conditional followed by a double, not optional chaining.
      if (punct === '?.' && isDigit(cps[i + 2])) continue
      tokens.push({ kind: 'punct', text: punct, value: null, start: i, end: i + punct.length })
      i += punct.length
      matched = true
      break
    }
    if (!matched) {
      throw new ParseError(
        diagnostic('PGX001', `The character ${pyRepr(char)} is not part of the language.`, [i, i + 1], {
          actual: char
        })
      )
    }
  }
  tokens.push({ kind: 'end', text: '', value: null, start: cps.length, end: cps.length })
  return tokens
}

function scanString(cps: readonly string[], start: number): Token {
  let i = start
  let raw = false
  if (cps[i] === 'b' || cps[i] === 'B') {
    throw new ParseError(
      diagnostic('PGX006', 'Bytes literals are not part of the profile.', [i, i + 1], { actual: 'bytes' })
    )
  }
  if (cps[i] === 'r' || cps[i] === 'R') {
    raw = true
    i++
  }
  const quote = cps[i] ?? ''
  if (cps[i + 1] === quote && cps[i + 2] === quote) {
    throw new ParseError(
      diagnostic('PGX006', 'Triple-quoted strings are not part of the profile.', [start, i + 3], {
        actual: 'triple-quoted string'
      })
    )
  }
  i++
  const chars: string[] = []
  while (i < cps.length) {
    const char = cps[i] ?? ''
    if (char === quote) {
      return { kind: 'string', text: cps.slice(start, i + 1).join(''), value: chars.join(''), start, end: i + 1 }
    }
    if (char === '\r' || char === '\n') break
    if (char === '\\' && !raw) {
      const escape = cps[i + 1] ?? ''
      const known = ESCAPES[escape]
      if (known !== undefined) {
        chars.push(known)
        i += 2
        continue
      }
      const hex = cps.slice(i + 2, i + 6).join('')
      if (escape === 'u' && /^[0-9a-fA-F]{4}$/.test(hex)) {
        const point = parseInt(hex, 16)
        if (point < 0xd800 || point > 0xdfff) {
          chars.push(String.fromCodePoint(point))
          i += 6
          continue
        }
      }
      throw new ParseError(
        diagnostic('PGX008', `The escape '\\${escape}' is not allowed in a string.`, [i, i + 2], {
          actual: `\\${escape}`,
          fix: "Use one of \\\\, \\', \\\", \\n, \\r, \\t or \\uXXXX."
        })
      )
    }
    chars.push(char)
    i++
  }
  throw new ParseError(
    diagnostic('PGX002', 'The string literal is not terminated.', [start, i], { fix: `Close the string with ${quote}.` })
  )
}

/** Parse an expression of the profile. */
export function parse(text: string): Parsed {
  const cps = codePoints(text)
  if (cps.length > MAX_LENGTH) {
    throw new ParseError(
      diagnostic('PGX005', `The expression is longer than ${String(MAX_LENGTH)} characters.`, [0, cps.length], {
        expected: MAX_LENGTH,
        actual: cps.length
      })
    )
  }
  const backtick = cps.indexOf('`')
  if (backtick >= 0) {
    throw new ParseError(
      diagnostic('PGX107', 'Backtick template literals do not exist in CEL.', [backtick, backtick + 1], {
        fix: "Write the text in the manifest string around ${ ... }, or concatenate strings with '+'."
      })
    )
  }
  const parser = new Parser(cps, tokenize(cps))
  const node = parser.expr()
  if (parser.peek().kind !== 'end') throw parser.unexpected(parser.peek(), ['end of expression'])
  return { node, diagnostics: parser.recovered }
}

function splice(cps: readonly string[], start: number, end: number, replacement: string): string {
  return cps.slice(0, start).join('') + replacement + cps.slice(end).join('')
}

function literal(value: Scalar, start: number, end: number): Literal {
  return { type: 'literal', value, start, end }
}

function binary(op: string, left: Node, right: Node, opStart: number): Binary {
  return { type: 'binary', op, left, right, opStart, start: left.start, end: right.end }
}

class Parser {
  private pos = 0
  private depth = 0
  readonly recovered: Diagnostic[] = []
  private readonly cps: readonly string[]
  private readonly tokens: readonly Token[]

  constructor(cps: readonly string[], tokens: readonly Token[]) {
    this.cps = cps
    this.tokens = tokens
  }

  private slice(start: number, end: number): string {
    return this.cps.slice(start, end).join('').trim()
  }

  // Token helpers.

  peek(ahead = 0): Token {
    const last = this.tokens[this.tokens.length - 1] as Token
    return this.tokens[Math.min(this.pos + ahead, this.tokens.length - 1)] ?? last
  }

  private next(): Token {
    const token = this.peek()
    this.pos++
    return token
  }

  private at(...texts: string[]): boolean {
    const token = this.peek()
    return (token.kind === 'punct' || token.kind === 'ident') && texts.includes(token.text)
  }

  private expect(text: string): Token {
    const token = this.peek()
    if (token.kind === 'punct' && token.text === text) return this.next()
    throw this.unexpected(token, [text])
  }

  unexpected(token: Token, allowed: string[]): ParseError {
    const wanted = allowed.map(pyRepr).join(' or ')
    if (token.kind === 'end') {
      return new ParseError(
        diagnostic('PGX003', `The expression ends where ${wanted} is needed.`, [token.start, token.end], {
          expected: allowed
        })
      )
    }
    const mistake = this.tokenMistake(token)
    if (mistake !== null) return new ParseError(mistake)
    return new ParseError(
      diagnostic('PGX001', `Unexpected ${pyRepr(token.text)}; expected ${wanted}.`, [token.start, token.end], {
        expected: allowed,
        actual: token.text
      })
    )
  }

  private tokenMistake(token: Token): Diagnostic | null {
    if (token.text === '?.') {
      return diagnostic(
        'PGX103',
        "Optional chaining '?.' does not exist in CEL; test presence with has().",
        [token.start, token.end],
        { fix: 'Write has(a.b) ? a.b.c : <default> instead of a.b?.c.' }
      )
    }
    if (token.text === '=>') {
      return diagnostic(
        'PGX106',
        'Arrow functions do not exist in CEL; a macro takes the variable as its first argument.',
        [token.start, token.end],
        { fix: 'Write list.filter(x, <predicate>) instead of list.filter(x => <predicate>).' }
      )
    }
    return null
  }

  /** Record a mistake in an operator and continue as if `replacement` had been written. */
  private recover(token: Token, code: string, message: string, replacement: string): void {
    this.recovered.push(
      diagnostic(code, message, [token.start, token.end], {
        actual: token.text,
        expected: replacement,
        fix: `Replace '${token.text}' with '${replacement}'.`,
        replacement: splice(this.cps, token.start, token.end, replacement)
      })
    )
  }

  private enter(token: Token): void {
    this.depth++
    if (this.depth > MAX_DEPTH) {
      throw new ParseError(
        diagnostic('PGX005', `The expression is nested more than ${String(MAX_DEPTH)} deep.`, [token.start, token.end], {
          expected: MAX_DEPTH,
          actual: this.depth
        })
      )
    }
  }

  private leave(): void {
    this.depth--
  }

  // Grammar.

  expr(): Node {
    this.enter(this.peek())
    const cond = this.conditionalOr()
    if (this.at('??')) {
      const token = this.next()
      const right = this.expr()
      this.leave()
      return { type: 'coalesce', left: cond, right, opStart: token.start, start: cond.start, end: right.end }
    }
    if (this.at('?')) {
      this.next()
      const then = this.conditionalOr()
      this.expect(':')
      const otherwise = this.expr()
      this.leave()
      return { type: 'cond', cond, then, otherwise, start: cond.start, end: otherwise.end }
    }
    this.leave()
    return cond
  }

  private logical(op: '&&' | '||', mistakes: [string, string], operand: () => Node): Node {
    let left = operand()
    for (;;) {
      const token = this.peek()
      if (this.at(op)) this.next()
      else if (this.at(...mistakes)) {
        const [code, replacement, message] = OPERATOR_MISTAKES[token.text] as readonly [string, string, string]
        this.next()
        this.recover(token, code, message, replacement)
      } else return left
      const right = operand()
      left = binary(op, left, right, token.start)
    }
  }

  private conditionalOr(): Node {
    return this.logical('||', ['|', 'or'], () => this.conditionalAnd())
  }

  private conditionalAnd(): Node {
    return this.logical('&&', ['&', 'and'], () => this.relation())
  }

  private relop(): string | null {
    const token = this.peek()
    if (token.kind === 'punct' && RELATIONS.has(token.text)) {
      this.next()
      return token.text
    }
    if (token.kind === 'ident' && token.text === 'in') {
      this.next()
      return 'in'
    }
    if (token.kind === 'punct' && ['===', '!==', '='].includes(token.text)) {
      const [code, replacement, message] = OPERATOR_MISTAKES[token.text] as readonly [string, string, string]
      this.next()
      this.recover(token, code, message, replacement)
      return replacement
    }
    return null
  }

  private relation(): Node {
    const left = this.addition()
    const opToken = this.peek()
    const op = this.relop()
    if (op === null) return left
    const right = this.addition()
    let node: Node = binary(op, left, right, opToken.start)
    const second = this.peek()
    const op2 = this.relop()
    if (op2 !== null) {
      const third = this.addition()
      const middle = this.slice(right.start, right.end)
      this.recovered.push(
        diagnostic('PGX116', "Comparisons do not chain; combine them with '&&'.", [left.start, third.end], {
          fix: `Write ${this.slice(left.start, right.end)} && ${middle} ${op2} ${this.slice(third.start, third.end)}.`,
          replacement: splice(this.cps, second.start, second.end, `&& ${middle} ${op2}`)
        })
      )
      node = {
        type: 'binary',
        op: '&&',
        left: node,
        right: binary(op2, right, third, second.start),
        opStart: second.start,
        start: left.start,
        end: third.end
      }
    }
    return node
  }

  private addition(): Node {
    let left = this.multiplication()
    while (this.at('+', '-')) {
      const token = this.next()
      const right = this.multiplication()
      left = binary(token.text, left, right, token.start)
    }
    return left
  }

  private multiplication(): Node {
    let left = this.unary()
    while (this.at('*', '/', '%')) {
      const token = this.next()
      const right = this.unary()
      left = binary(token.text, left, right, token.start)
    }
    return left
  }

  private unary(): Node {
    const token = this.peek()
    if (this.at('!')) {
      this.next()
      this.enter(token)
      const operand = this.unary()
      this.leave()
      return { type: 'unary', op: '!', operand, start: token.start, end: operand.end }
    }
    if (token.kind === 'ident' && token.text === 'not' && startsOperand(this.peek(1))) {
      this.next()
      this.recover(token, 'PGX110', "'not' is not an operator of CEL; logical not is written '!'.", '!')
      const operand = this.unary()
      return { type: 'unary', op: '!', operand, start: token.start, end: operand.end }
    }
    if (token.kind === 'ident' && token.text === 'typeof' && startsOperand(this.peek(1))) {
      throw new ParseError(
        diagnostic(
          'PGX118',
          "'typeof' does not exist in CEL; types are checked before the expression runs.",
          [token.start, token.end],
          { fix: 'Remove the test of the type: the checker already knows every type.' }
        )
      )
    }
    if (this.at('-')) {
      this.next()
      this.enter(token)
      const operand = this.unary()
      this.leave()
      if (operand.type === 'literal' && operand.value.kind === 'int' && operand.value.value === INT_MAX + 1n) {
        return literal({ kind: 'int', value: -operand.value.value }, token.start, operand.end)
      }
      return { type: 'unary', op: '-', operand, start: token.start, end: operand.end }
    }
    return this.member()
  }

  private member(): Node {
    let node = this.primary()
    for (;;) {
      if (this.at('.')) {
        this.next()
        const name = this.peek()
        if (name.kind !== 'ident') throw this.unexpected(name, ['field name'])
        if (KEYWORDS.has(name.text)) {
          throw new ParseError(
            diagnostic('PGX004', `'${name.text}' is a keyword and cannot be a field name.`, [name.start, name.end], {
              actual: name.text,
              fix: `Select the field with an index: ['${name.text}'].`
            })
          )
        }
        this.next()
        if (this.at('(')) {
          this.enter(name)
          const [args, end] = this.arguments()
          this.leave()
          node = { type: 'call', target: node, name: name.text, args, nameStart: name.start, start: node.start, end }
        } else {
          node = { type: 'select', operand: node, field: name.text, fieldStart: name.start, start: node.start, end: name.end }
        }
      } else if (this.at('[')) {
        const token = this.next()
        this.enter(token)
        const index = this.expr()
        this.leave()
        const close = this.expect(']')
        node = { type: 'index', operand: node, index, start: node.start, end: close.end }
      } else if (this.at('?.')) {
        throw this.unexpected(this.peek(), [])
      } else return node
    }
  }

  private arguments(): [Node[], number] {
    this.expect('(')
    const args: Node[] = []
    if (this.at(')')) return [args, this.next().end]
    for (;;) {
      const arrow = this.arrowVariable()
      if (arrow !== null) {
        // `x => body`: reported, and read as the two arguments `x, body`.
        args.push(arrow)
        continue
      }
      args.push(this.expr())
      if (this.at(',')) {
        this.next()
        continue
      }
      return [args, this.expect(')').end]
    }
  }

  private arrowVariable(): Ident | null {
    const first = this.peek()
    const second = this.peek(1)
    if (!(first.kind === 'ident' && second.kind === 'punct' && second.text === '=>')) return null
    this.next()
    this.next()
    this.recovered.push(
      diagnostic(
        'PGX106',
        'Arrow functions do not exist in CEL; a macro takes the variable as its first argument.',
        [second.start, second.end],
        {
          fix: `Write ${first.text}, <predicate> instead of ${first.text} => <predicate>.`,
          replacement: splice(this.cps, first.end, second.end, ',')
        }
      )
    )
    return { type: 'ident', name: first.text, start: first.start, end: first.end }
  }

  private primary(): Node {
    const token = this.peek()
    if (token.kind === 'int') {
      this.next()
      const value = token.value as bigint
      if (value > INT_MAX + 1n || (value === INT_MAX + 1n && !this.afterMinus(token))) {
        throw new ParseError(
          diagnostic('PGX009', 'The integer literal is outside the range of int.', [token.start, token.end], {
            actual: token.text
          })
        )
      }
      return literal({ kind: 'int', value }, token.start, token.end)
    }
    if (token.kind === 'double') {
      this.next()
      return literal({ kind: 'double', value: token.value as number }, token.start, token.end)
    }
    if (token.kind === 'string') {
      this.next()
      return literal({ kind: 'string', value: token.value as string }, token.start, token.end)
    }
    if (token.kind === 'ident') {
      this.next()
      if (token.text === 'true' || token.text === 'false') {
        return literal({ kind: 'bool', value: token.text === 'true' }, token.start, token.end)
      }
      if (token.text === 'null') return literal({ kind: 'null' }, token.start, token.end)
      if (RESERVED.has(token.text) || token.text === 'in') {
        throw new ParseError(
          diagnostic('PGX004', `'${token.text}' is a reserved word and cannot be used as a name.`, [token.start, token.end], {
            actual: token.text
          })
        )
      }
      if (this.at('{')) {
        throw new ParseError(
          diagnostic('PGX006', "Message construction 'Name{...}' is not part of the profile.", [token.start, this.peek().end], {
            actual: 'message construction',
            fix: "Build an object with a map literal: {'field': value}."
          })
        )
      }
      if (this.at('(')) {
        this.enter(token)
        const [args, end] = this.arguments()
        this.leave()
        return { type: 'call', target: null, name: token.text, args, nameStart: token.start, start: token.start, end }
      }
      return { type: 'ident', name: token.text, start: token.start, end: token.end }
    }
    if (token.kind === 'punct') {
      if (token.text === '(') {
        this.next()
        const node = this.expr()
        this.expect(')')
        return node
      }
      if (token.text === '[') return this.listLiteral()
      if (token.text === '{') return this.mapLiteral()
      if (token.text === '.' && this.peek(1).kind === 'ident') {
        throw new ParseError(
          diagnostic('PGX006', "Names with a leading '.' are not part of the profile.", [token.start, this.peek(1).end], {
            actual: 'leading dot'
          })
        )
      }
    }
    throw this.unexpected(token, ['an operand'])
  }

  private afterMinus(token: Token): boolean {
    const index = this.tokens.indexOf(token)
    return index > 0 && this.tokens[index - 1]?.text === '-'
  }

  private listLiteral(): Node {
    const open = this.next()
    this.enter(open)
    const items: Node[] = []
    while (!this.at(']')) {
      items.push(this.expr())
      if (!this.at(',')) break
      this.next()
    }
    const close = this.expect(']')
    this.leave()
    return { type: 'list', items, start: open.start, end: close.end }
  }

  private mapLiteral(): Node {
    const open = this.next()
    this.enter(open)
    const entries: [Node, Node][] = []
    while (!this.at('}')) {
      const key = this.expr()
      this.expect(':')
      entries.push([key, this.expr()])
      if (!this.at(',')) break
      this.next()
    }
    const close = this.expect('}')
    this.leave()
    return { type: 'map', entries, start: open.start, end: close.end }
  }
}

function startsOperand(token: Token): boolean {
  if (token.kind === 'ident' || token.kind === 'int' || token.kind === 'double' || token.kind === 'string') {
    return token.text !== 'in'
  }
  return token.kind === 'punct' && ['(', '[', '{', '!', '-'].includes(token.text)
}
