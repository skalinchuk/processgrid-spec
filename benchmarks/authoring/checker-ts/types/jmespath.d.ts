// The library ships without types; only what this checker uses is declared.
declare module 'jmespath' {
  /** Parse an expression into the library's syntax tree; throws on a syntax error. */
  export function compile(expression: string): unknown
  /** Evaluate an expression against a document. */
  export function search(data: unknown, expression: string): unknown
  const jmespath: { compile: typeof compile; search: typeof search }
  export default jmespath
}
