// The `${ ... }` embedding of expressions in manifest strings, independent of the language.
//
// A manifest string is a whole value (exactly one `${ ... }` and nothing else), a template
// (text with embedded expressions) or a literal (no `${`). `$${` stands for the text `${`.
// Offsets are in code points.

import { codePoints, diagnostic, type Diagnostic } from './diagnostics.ts'

export interface Text {
  readonly kind: 'text'
  readonly text: string
}

/** One embedded expression: its text and the offset of that text in the manifest string. */
export interface Embedded {
  readonly kind: 'embedded'
  readonly expression: string
  readonly offset: number
}

export interface Split {
  readonly parts: readonly (Text | Embedded)[]
  readonly whole: boolean
}

/** A manifest string whose `${ ... }` cannot be split. */
export class EmbeddingError extends Error {
  readonly diagnostic: Diagnostic

  constructor(found: Diagnostic) {
    super(found.message)
    this.diagnostic = found
  }
}

/** Split a manifest string into text and embedded expressions. */
export function split(value: string): Split {
  const cps = codePoints(value)
  const parts: (Text | Embedded)[] = []
  let text: string[] = []
  let i = 0
  const at = (prefix: string, index: number): boolean => cps.slice(index, index + prefix.length).join('') === prefix
  while (i < cps.length) {
    if (at('$${', i)) {
      text.push('${')
      i += 3
      continue
    }
    if (at('${', i)) {
      const end = closingBrace(cps, i + 2)
      if (end === null) {
        throw new EmbeddingError(
          diagnostic('PGX007', "The '${' has no closing '}'.", [i, cps.length], { fix: "Close the expression with '}'." })
        )
      }
      const inner = cps.slice(i + 2, end).join('')
      if (inner.trim() === '') {
        throw new EmbeddingError(diagnostic('PGX007', "The '${ }' holds no expression.", [i, end + 1]))
      }
      if (text.length > 0) {
        parts.push({ kind: 'text', text: text.join('') })
        text = []
      }
      parts.push({ kind: 'embedded', expression: inner, offset: i + 2 })
      i = end + 1
      continue
    }
    text.push(cps[i] ?? '')
    i++
  }
  if (text.length > 0) parts.push({ kind: 'text', text: text.join('') })
  const whole = parts.length === 1 && parts[0]?.kind === 'embedded' && value.startsWith('${') && value.endsWith('}')
  return { parts, whole }
}

/** The index of the `}` that ends an expression beginning at `start`. */
function closingBrace(cps: readonly string[], start: number): number | null {
  let depth = 0
  let quote: string | null = null
  for (let i = start; i < cps.length; i++) {
    const char = cps[i]
    if (quote !== null) {
      if (char === '\\') i++
      else if (char === quote) quote = null
    } else if (char === "'" || char === '"') quote = char
    else if (char === '{') depth++
    else if (char === '}') {
      if (depth === 0) return i
      depth--
    }
  }
  return null
}

/** The manifest string with the expression of `part` replaced by a NUL placeholder. */
export function withPlaceholder(value: string, part: Embedded): string {
  const cps = codePoints(value)
  return cps.slice(0, part.offset).join('') + '\u0000' + cps.slice(part.offset + codePoints(part.expression).length).join('')
}
