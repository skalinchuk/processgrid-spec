// Diagnostics of expressions, in the diagnostic format of the specification.
//
// A diagnostic is first produced relative to the text of one expression: its span is a pair of
// zero-based code-point offsets into that text, and its replacement, when there is one, is the
// whole corrected expression. The embedding layer then shifts the span to the manifest string
// and turns the replacement into the corrected manifest string.

export type Json = null | boolean | number | string | Json[] | { [key: string]: Json }

/** One finding about an expression. `expected` and `actual` are left out when undefined. */
export interface Diagnostic {
  readonly code: string
  readonly message: string
  readonly start: number
  readonly end: number
  readonly expected?: Json
  readonly actual?: Json
  readonly fix?: string
  readonly replacement?: string
}

export interface DiagnosticOptions {
  expected?: Json
  actual?: Json
  fix?: string | null
  replacement?: string | null
}

/** Build a diagnostic; `expected` and `actual` are left out unless given. */
export function diagnostic(
  code: string,
  message: string,
  span: readonly [number, number],
  options: DiagnosticOptions = {}
): Diagnostic {
  const out: {
    code: string
    message: string
    start: number
    end: number
    expected?: Json
    actual?: Json
    fix?: string
    replacement?: string
  } = { code, message, start: span[0], end: span[1] }
  if (options.expected !== undefined) out.expected = options.expected
  if (options.actual !== undefined) out.actual = options.actual
  if (options.fix !== undefined && options.fix !== null) out.fix = options.fix
  if (options.replacement !== undefined && options.replacement !== null) {
    out.replacement = options.replacement
  }
  return out
}

/**
 * The diagnostic moved by `offset`, with the replacement embedded in `whole`: the manifest
 * string with a NUL placeholder where the corrected expression goes. `null` drops the
 * replacement, because the manifest string it belongs in is not known.
 */
export function shifted(found: Diagnostic, offset: number, whole: string | null): Diagnostic {
  const out: { -readonly [K in keyof Diagnostic]: Diagnostic[K] } = {
    ...found,
    start: found.start + offset,
    end: found.end + offset
  }
  if (found.replacement !== undefined) {
    if (whole === null) delete out.replacement
    else out.replacement = whole.replace('\u0000', () => found.replacement ?? '')
  }
  return out
}

/** Where a diagnostic is reported: the file, the JSON pointer, and whether the span is known. */
export interface Location {
  readonly source?: string
  readonly pointer: string
  /** Whether the start and end of the diagnostic count from the start of the manifest string. */
  readonly spanInManifest: boolean
}

/** Render a diagnostic in the format of `schemas/common/diagnostic.schema.json`. */
export function toSpec(found: Diagnostic, where: Location): { [key: string]: Json } {
  const out: { [key: string]: Json } = { code: found.code, severity: 'error' }
  if (where.source !== undefined) out.source = where.source
  out.pointer = where.pointer
  if (where.spanInManifest) out.span = { start: found.start, end: Math.max(found.start, found.end) }
  out.message = where.spanInManifest
    ? found.message
    : `${found.message} (at offset ${String(found.start)} of the expression)`
  if (found.expected !== undefined) out.expected = found.expected
  if (found.actual !== undefined) out.actual = found.actual
  if (found.fix !== undefined) {
    const fix: { [key: string]: Json } = { description: found.fix }
    if (found.replacement !== undefined && where.spanInManifest) {
      fix.replacement = { pointer: where.pointer, value: found.replacement }
    }
    out.fix = fix
  }
  return out
}

// Text is handled as a sequence of Unicode code points, as the specification counts spans.

/** The code points of a string. */
export function codePoints(text: string): string[] {
  return Array.from(text)
}

/** The number of code points of a string. */
export function cpLength(text: string): number {
  return codePoints(text).length
}

/** The code-point offset of a UTF-16 offset into `text`. */
export function cpOffset(text: string, utf16: number): number {
  return cpLength(text.slice(0, utf16))
}

/** Return `text` with the code points from `start` to `end` replaced by `replacement`. */
export function splice(text: string, start: number, end: number, replacement: string): string {
  const cps = codePoints(text)
  return cps.slice(0, start).join('') + replacement + cps.slice(end).join('')
}

/** The candidate most similar to `name`, if one is close enough to be a typo. */
export function closest(name: string, candidates: Iterable<string>): string | null {
  let best: [number, string] | null = null
  const limit = cpLength(name) <= 3 ? 1 : 2
  for (const candidate of [...candidates].sort(compareCodePoints)) {
    const distance = osaDistance(name.toLowerCase(), candidate.toLowerCase())
    if (distance <= limit && (best === null || distance < best[0])) best = [distance, candidate]
  }
  return best === null ? null : best[1]
}

/** Optimal string alignment distance: edits, with adjacent transpositions counted once. */
export function osaDistance(left: string, right: string): number {
  const a = codePoints(left)
  const b = codePoints(right)
  const rows: number[][] = []
  for (let i = 0; i <= a.length; i++) {
    rows.push(Array.from({ length: b.length + 1 }, (_, j) => (i === 0 ? j : j === 0 ? i : 0)))
  }
  const at = (i: number, j: number): number => rows[i]?.[j] ?? 0
  for (let i = 1; i <= a.length; i++) {
    const row = rows[i] ?? []
    for (let j = 1; j <= b.length; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1
      let value = Math.min(at(i - 1, j) + 1, at(i, j - 1) + 1, at(i - 1, j - 1) + cost)
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) {
        value = Math.min(value, at(i - 2, j - 2) + 1)
      }
      row[j] = value
    }
  }
  return at(a.length, b.length)
}

/** Order strings by code point, as Python and the profile do. */
export function compareCodePoints(a: string, b: string): number {
  const x = codePoints(a)
  const y = codePoints(b)
  for (let i = 0; i < Math.min(x.length, y.length); i++) {
    const d = (x[i]?.codePointAt(0) ?? 0) - (y[i]?.codePointAt(0) ?? 0)
    if (d !== 0) return d
  }
  return x.length - y.length
}

/** A string quoted as Python's repr() quotes it, so that messages read the same in both. */
export function pyRepr(value: string): string {
  const quote = value.includes("'") && !value.includes('"') ? '"' : "'"
  let out = quote
  for (const char of value) {
    const code = char.codePointAt(0) ?? 0
    if (char === '\\') out += '\\\\'
    else if (char === quote) out += `\\${quote}`
    else if (char === '\n') out += '\\n'
    else if (char === '\r') out += '\\r'
    else if (char === '\t') out += '\\t'
    else if (code < 0x20 || code === 0x7f) out += `\\x${code.toString(16).padStart(2, '0')}`
    else out += char
  }
  return out + quote
}
