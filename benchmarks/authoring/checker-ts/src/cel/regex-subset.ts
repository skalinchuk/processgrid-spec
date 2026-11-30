// The portable regular-expression subset of the type profile, for the pattern of `matches`.
//
// Only the check is needed here: whether a pattern is inside the subset, and if not, where and
// why. The subset is defined in `profiles/json-schema-profile.md`, "Portable regular
// expressions"; this follows the parser of the expression spike and reads the same list of
// patterns in its tests.

import { codePoints, pyRepr } from '../diagnostics.ts'

const CLASS_ESCAPES = new Set(['d', 'w', 's'])
const NEGATED_ESCAPES = new Set(['D', 'W', 'S'])
const CONTROL_ESCAPES = new Set(['t', 'n', 'v', 'f', 'r'])
const IDENTITY = new Set(['^', '$', '\\', '.', '*', '+', '?', '(', ')', '[', ']', '{', '}', '|', '/'])
const HEX = /^[0-9a-fA-F]+$/

// Escapes that other dialects define and the subset forbids, with the reason.
const FORBIDDEN_ESCAPES: Record<string, string> = {
  p: "Unicode property escapes (\\p{...}) are not understood by Python's re",
  P: "Unicode property escapes (\\P{...}) are not understood by Python's re",
  b: 'word boundaries are not in the subset',
  B: 'word boundaries are not in the subset',
  k: 'named backreferences are not in the subset',
  A: '\\A is specific to Python; use ^',
  Z: '\\Z is specific to Python; use $',
  z: '\\z is not in the subset; use $',
  G: '\\G is not in the subset',
  c: 'control escapes (\\cX) are not in the subset; use \\xHH',
  '0': '\\0 is octal in Python and NUL in ECMA-262; use \\x00',
  N: 'named characters (\\N{...}) are specific to Python',
  U: '\\U is specific to Python; use \\u for the BMP or write the character'
}

class PatternError extends Error {
  constructor(position: number, reason: string) {
    super(`at offset ${String(position)}: ${reason}`)
  }
}

type Atom = 'anchor' | 'item'

class Parser {
  private readonly text: string[]
  private pos = 0

  constructor(pattern: string) {
    this.text = codePoints(pattern)
  }

  private error(reason: string, position?: number): PatternError {
    return new PatternError(position ?? this.pos, reason)
  }

  private peek(ahead = 0): string | undefined {
    return this.text[this.pos + ahead]
  }

  private take(): string {
    const char = this.text[this.pos] ?? ''
    this.pos++
    return char
  }

  private startsWith(prefix: string): boolean {
    return this.text.slice(this.pos, this.pos + prefix.length).join('') === prefix
  }

  parse(): void {
    this.alternation()
    if (this.pos < this.text.length) throw this.error("unbalanced ')'")
  }

  private alternation(): void {
    this.sequence()
    while (this.peek() === '|') {
      this.take()
      this.sequence()
    }
  }

  private sequence(): void {
    for (let char = this.peek(); char !== undefined && char !== '|' && char !== ')'; char = this.peek()) {
      this.term()
    }
  }

  private term(): void {
    const start = this.pos
    const char = this.take()
    let atom: Atom = 'item'
    if (char === '^' || char === '$') atom = 'anchor'
    else if (char === '(') this.group(start)
    else if (char === '[') this.charClass(start)
    else if (char === '\\') this.escape(false)
    else if ('*+?'.includes(char)) throw this.error(`quantifier ${pyRepr(char)} has nothing to repeat`, start)
    else if (char === '{') throw this.error("'{' must be escaped unless it starts a quantifier", start)
    else if (char === '}' || char === ']') throw this.error(`${pyRepr(char)} must be escaped`, start)
    else if (char !== '.') this.literal(char, start)
    this.quantified(atom)
  }

  private literal(char: string, start: number): number {
    const code = char.codePointAt(0) ?? 0
    if (code >= 0xd800 && code <= 0xdfff) throw this.error('surrogate code points are not in the subset', start)
    return code
  }

  private quantified(atom: Atom): void {
    const char = this.peek()
    if (char === undefined || !'*+?{'.includes(char)) return
    if (atom === 'anchor') throw this.error('an anchor cannot be repeated')
    const start = this.pos
    this.take()
    if (char === '{') this.braces(start)
    if (this.peek() === '?') this.take()
    const next = this.peek()
    if (next !== undefined && '*+?{'.includes(next)) {
      throw this.error('a quantifier cannot follow a quantifier', this.pos)
    }
  }

  private braces(start: number): void {
    const low = this.digits()
    if (low === null) throw this.error("'{' must be followed by a number", start)
    let high: bigint | null = low
    if (this.peek() === ',') {
      this.take()
      high = this.digits()
    }
    if (this.peek() !== '}') throw this.error('unterminated quantifier', start)
    this.take()
    if (high !== null && high < low) throw this.error('quantifier bounds out of order', start)
  }

  private digits(): bigint | null {
    const begin = this.pos
    for (let c = this.peek(); c !== undefined && c >= '0' && c <= '9'; c = this.peek()) this.take()
    return this.pos > begin ? BigInt(this.text.slice(begin, this.pos).join('')) : null
  }

  private group(start: number): void {
    if (this.peek() === '?') {
      if (this.startsWith('?:')) this.pos += 2
      else {
        const rest = this.text.slice(this.pos, this.pos + 3).join('')
        if (['?=', '?!', '?<=', '?<!'].some((p) => rest.startsWith(p))) {
          throw this.error('lookaround is not in the subset', start)
        }
        if (rest.startsWith('?<') || rest.startsWith('?P')) {
          throw this.error('named groups are not in the subset', start)
        }
        throw this.error("inline flags and other '(?' groups are not in the subset", start)
      }
    }
    this.alternation()
    if (this.peek() !== ')') throw this.error("missing ')'", start)
    this.take()
  }

  private escape(inClass: boolean): void {
    const start = this.pos - 1
    if (this.peek() === undefined) throw this.error('pattern ends with a backslash', start)
    const char = this.take()
    if (CLASS_ESCAPES.has(char)) return
    if (NEGATED_ESCAPES.has(char)) {
      if (inClass) throw this.error(`\\${char} is not allowed inside a character class`, start)
      return
    }
    this.singleEscape(char, start, inClass)
  }

  private singleEscape(char: string, start: number, inClass: boolean): number {
    if (CONTROL_ESCAPES.has(char)) return 0
    if (char === 'x') return this.hexDigits(2, start)
    if (char === 'u') {
      const code = this.hexDigits(4, start)
      if (code >= 0xd800 && code <= 0xdfff) {
        throw this.error('escapes of surrogate code points are not in the subset', start)
      }
      return code
    }
    if (IDENTITY.has(char) || (inClass && char === '-')) return char.codePointAt(0) ?? 0
    const forbidden = FORBIDDEN_ESCAPES[char]
    if (forbidden !== undefined) throw this.error(forbidden, start)
    if (char >= '1' && char <= '9') throw this.error('backreferences are not in the subset', start)
    throw this.error(`\\${char} is not an escape of the subset`, start)
  }

  private hexDigits(count: number, start: number): number {
    const digits = this.text.slice(this.pos, this.pos + count).join('')
    if (digits.length !== count || !HEX.test(digits)) {
      throw this.error(`expected ${String(count)} hexadecimal digits`, start)
    }
    this.pos += count
    return parseInt(digits, 16)
  }

  /** One class member: its single code point, or null when it is a class escape. */
  private classAtom(): number | null {
    const start = this.pos
    const char = this.take()
    if (char === '\\') {
      const next = this.peek()
      if (next !== undefined && CLASS_ESCAPES.has(next)) {
        this.take()
        return null
      }
      if (next === undefined) throw this.error('pattern ends with a backslash', start)
      if (NEGATED_ESCAPES.has(next)) {
        throw this.error(`\\${next} is not allowed inside a character class`, start)
      }
      return this.singleEscape(this.take(), start, true)
    }
    if (char === '[') throw this.error("'[' must be escaped inside a character class", start)
    return this.literal(char, start)
  }

  private charClass(start: number): void {
    if (this.peek() === '^') this.take()
    let first = true
    for (;;) {
      const char = this.peek()
      if (char === undefined) throw this.error("missing ']'", start)
      if (char === ']') {
        if (first) throw this.error('an empty character class is not in the subset', start)
        this.take()
        return
      }
      const atomStart = this.pos
      if (this.startsWith('&&') || this.startsWith('~~') || this.startsWith('||')) {
        throw this.error("doubled '&', '~' or '|' in a class is reserved for set operations", atomStart)
      }
      if (char === '-' && !first && this.peek(1) !== ']') {
        throw this.error("'-' must be first or last in a class, or escaped, unless it forms a range", atomStart)
      }
      const low = this.classAtom()
      const after = this.peek(1)
      if (this.peek() === '-' && after !== undefined && after !== ']') {
        this.take()
        const high = this.classAtom()
        if (low === null || high === null) throw this.error('a range must be between two single characters', atomStart)
        if (low > 0x7f || high > 0x7f) throw this.error('a range must be between two ASCII characters', atomStart)
        if (high < low) throw this.error('range out of order', atomStart)
      }
      first = false
    }
  }
}

/** Null when the pattern is in the subset, otherwise the reason it is not. */
export function patternProblem(pattern: string): string | null {
  try {
    new Parser(pattern).parse()
  } catch (error) {
    if (error instanceof PatternError) return error.message
    throw error
  }
  return null
}
