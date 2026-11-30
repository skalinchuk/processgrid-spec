// Runs the TypeScript checker on one case of the parity fixture, in the form the fixture records.

import * as cel from '../src/cel/api.ts'
import * as t from '../src/cel/types.ts'
import type { Diagnostic, Json } from '../src/diagnostics.ts'
import * as jmespath from '../src/jmespath.ts'
import * as jsonata from '../src/jsonata.ts'

export interface ParityCase {
  origin: string
  language: 'cel' | 'jsonata' | 'jmespath'
  kind: 'expression' | 'manifest'
  scope: string
  text: string
  diagnostics: Diagnostic[]
  type?: string
}

export interface Parity {
  schemas: Record<string, Record<string, Json>>
  cases: ParityCase[]
}

export function run(fixture: Parity, c: ParityCase): { diagnostics: Diagnostic[]; type?: string } {
  const schemas = fixture.schemas[c.scope] ?? {}
  if (c.language === 'jsonata') return { diagnostics: jsonata.checkNames(c.text, schemas) }
  if (c.language === 'jmespath') return { diagnostics: jmespath.checkNames(c.text, schemas) }
  if (c.kind === 'manifest') return { diagnostics: [...cel.checkManifestString(c.text, schemas).diagnostics] }
  const checked = cel.check(c.text, schemas)
  const ok = checked.node !== null && checked.diagnostics.length === 0
  return ok ? { diagnostics: [...checked.diagnostics], type: t.name(checked.type) } : { diagnostics: [...checked.diagnostics] }
}
