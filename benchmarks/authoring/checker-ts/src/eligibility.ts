// The paired controls of every task, judged in TypeScript: the TypeScript column of the
// eligibility table of the authoring benchmark.
//
// The table has one cell for every task of the task set and every language, enumerated from the
// task directories themselves, never from the jobs, so that a task without jobs cannot drop out
// of it. A cell is a `pair`, judged from the expression jobs that the reference checker exports;
// `inexpressible` or `no-expression`, not applicable and not measured; or `missing`, a task whose
// reference holds an expression but that has no control `misspelt-field` for the language.
//
// A language passes the pair of a task when no expression of the reference solution has a
// diagnostic, and some expression of the wrong solution has a diagnostic that names the misspelt
// field. Nothing is evaluated.

import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { Ajv2020, type ValidateFunction } from 'ajv/dist/2020.js'
import * as cel from './cel/api.ts'
import { isPlainPath } from './cel/nodes.ts'
import { ParseError, parse } from './cel/parser.ts'
import { codePoints, shifted, toSpec, type Diagnostic, type Json } from './diagnostics.ts'
import * as jmespath from './jmespath.ts'
import * as jsonata from './jsonata.ts'

export const VERSION = '0.1.0'
export const LANGUAGES = ['cel', 'jsonata', 'jmespath'] as const
export type Language = (typeof LANGUAGES)[number]

export const IMPLEMENTATIONS: Record<Language, string> = {
  cel: 'in-house TypeScript port of the parser and type checker of the restricted CEL profile, with the adopted extension functions; no evaluator',
  jsonata: `${jsonata.LIBRARY}, with the names-only check against the schemas over its syntax tree`,
  jmespath: `${jmespath.LIBRARY}, with the names-only check against the schemas over its syntax tree`
}

/** One expression to judge, as `expression-jobs.schema.json` of the reference checker defines it. */
export interface Job {
  readonly task: string
  readonly language: Language
  readonly solution: 'reference' | 'misspelt-field'
  readonly file: string
  readonly pointer: string
  readonly form: 'whole' | 'template'
  /** The whole manifest string that holds the expression, verbatim. */
  readonly value: string
  /** The expression source between `${` and `}`, verbatim. */
  readonly text: string
  /** The code-point offset of `text` in `value`. */
  readonly offset: number
  /** Whether a plain path may read a field that may be absent without a presence test. */
  readonly absentAllowed: boolean
  /** The schema of each variable, or null when the expression is only parsed. */
  readonly scope: Readonly<Record<string, Json>> | null
  readonly expectMisspelt: string | null
}

export class JobError extends Error {}

// The schema of the jobs file is the reference checker's; this checker reads it from there.
const JOBS_SCHEMA = new URL('../../checker/expression-jobs.schema.json', import.meta.url)
let validateJobs: ValidateFunction | undefined

/** The jobs file, valid against `expression-jobs.schema.json`: its jobs, and the revision of the
 * task set they were written for, or null when they were written from a directory of tasks. */
export function readJobsFile(data: unknown): { revision: number | null; jobs: Job[] } {
  validateJobs ??= new Ajv2020({ allErrors: false, strict: true }).compile(JSON.parse(readFileSync(JOBS_SCHEMA, 'utf8')) as object)
  if (!validateJobs(data)) {
    const [first] = validateJobs.errors ?? []
    const where = first === undefined ? '' : first.instancePath || '/'
    throw new JobError(`the jobs do not match expression-jobs.schema.json: ${where} ${first?.message ?? ''}`.trim())
  }
  const valid = data as { revision?: number; jobs: Job[] }
  return { revision: valid.revision ?? null, jobs: valid.jobs }
}

/** Read the jobs file, valid against `expression-jobs.schema.json`. */
export function readJobs(data: unknown): Job[] {
  return readJobsFile(data).jobs
}

/** The diagnostics of one expression, relative to the expression. */
export function judge(job: Pick<Job, 'language' | 'text' | 'scope' | 'absentAllowed'>): Diagnostic[] {
  const { language, text, scope } = job
  if (scope === null) return parseOnly(language, text)
  if (language === 'jsonata') return jsonata.checkNames(text, scope)
  if (language === 'jmespath') return jmespath.checkNames(text, scope)
  // Every expression is checked as a whole value, as the reference checker does.
  const checked = cel.check(text, scope)
  if (job.absentAllowed && checked.node !== null && isPlainPath(checked.node)) {
    // A plain path that is the value of a member may read an absent field: the member is left out.
    return checked.diagnostics.filter((d) => d.code !== 'PGX205')
  }
  return [...checked.diagnostics]
}

/** The syntax errors of an expression whose scope is not known. */
function parseOnly(language: Language, text: string): Diagnostic[] {
  if (language !== 'cel') {
    // Against no scopes every name is unknown: only the syntax errors are kept.
    const check = language === 'jsonata' ? jsonata.checkNames : jmespath.checkNames
    return check(text, {}).filter((d) => d.code !== 'PGX202')
  }
  try {
    return [...parse(text).diagnostics]
  } catch (error) {
    if (error instanceof ParseError) return [error.diagnostic]
    throw error
  }
}

export interface Judged {
  readonly job: Job
  /** In the format of the specification. */
  readonly diagnostics: { [key: string]: Json }[]
  /** Whether one of the diagnostics names `field`. */
  readonly names: (field: string) => boolean
}

/** Judge one job and render its diagnostics in the format of the specification. */
export function judgeJob(job: Job): Judged {
  const cps = codePoints(job.value)
  const end = job.offset + codePoints(job.text).length
  const placeholder = cps.slice(0, job.offset).join('') + '\u0000' + cps.slice(end).join('')
  const placed = judge(job).map((d) => shifted(d, job.offset, placeholder))
  const diagnostics = placed.map((d) => toSpec(d, { source: job.file, pointer: job.pointer, spanInManifest: true }))
  const named = (field: string): boolean =>
    placed.some((d) => {
      if (!(d.actual === field || d.message.includes(`'${field}'`))) return false
      // The span must cover the name.
      return cps.slice(d.start, d.end).join('').includes(field)
    })
  return { job, diagnostics, names: named }
}

type Cell = { [key: string]: Json }

export const CATEGORIES = ['pair', 'inexpressible', 'no-expression', 'missing'] as const
export type Category = (typeof CATEGORIES)[number]
const COUNTS: Record<Category, 'pairs' | 'inexpressible' | 'noExpression' | 'missing'> = {
  pair: 'pairs',
  inexpressible: 'inexpressible',
  'no-expression': 'noExpression',
  missing: 'missing'
}

/** The category of one task in one language, decided from the task directory alone. */
export interface MatrixCell {
  readonly task: string
  readonly language: Language
  readonly category: Category
}

function filesBelow(directory: string): string[] {
  if (!existsSync(directory)) return []
  return readdirSync(directory, { recursive: true, encoding: 'utf8' })
    .map((name) => join(directory, name))
    .filter((path) => statSync(path).isFile())
    .sort()
}

/** Paths ordered segment by segment, as the reference checker orders its task directories. */
function byPathSegments(a: string, b: string): number {
  const left = a.split('/')
  const right = b.split('/')
  for (let i = 0; i < Math.min(left.length, right.length); i++) {
    const [x, y] = [left[i] ?? '', right[i] ?? '']
    if (x !== y) return x < y ? -1 : 1
  }
  return left.length - right.length
}

/** The items of the block list `key:` at the top of a YAML document in canonical form. */
export function topLevelList(text: string, key: string): string[] {
  const lines = text.split('\n')
  const start = lines.findIndex((line) => line.startsWith(`${key}:`))
  if (start < 0) return []
  const inline = lines[start]?.slice(key.length + 1).trim() ?? ''
  if (inline.startsWith('[')) return inline.slice(1, -1).split(',').map(unquote).filter((item) => item !== '')
  const items: string[] = []
  for (const line of lines.slice(start + 1)) {
    const item = /^\s*- (.*)$/.exec(line)
    if (item === null) break
    items.push(unquote(item[1] ?? ''))
  }
  return items
}

/** The scalar `key:` at the top of a YAML document in canonical form, or null. */
export function topLevelScalar(text: string, key: string): string | null {
  const line = text.split('\n').find((l) => l.startsWith(`${key}:`))
  if (line === undefined) return null
  const value = unquote(line.slice(key.length + 1))
  return value === '' ? null : value
}

function unquote(raw: string): string {
  const value = raw.trim()
  return /^(['"]).*\1$/.test(value) ? value.slice(1, -1) : value
}

/** Every cell of the table: every task below the directory `tasks`, or every task directory of
 * the list `tasks` (the task directories of a revision, `revisions.ts`), in every language. */
export function readMatrix(tasks: string | readonly string[]): MatrixCell[] {
  const directories =
    typeof tasks === 'string'
      ? filesBelow(tasks)
          .filter((path) => path.endsWith('/task.yaml'))
          .map((path) => path.slice(0, -'/task.yaml'.length))
          .sort(byPathSegments)
      : [...tasks]
  if (directories.length === 0) throw new JobError(typeof tasks === 'string' ? `no task below ${tasks}` : 'the list of task directories holds no task')
  const cells: MatrixCell[] = []
  for (const directory of directories) {
    const text = readFileSync(join(directory, 'task.yaml'), 'utf8')
    const task = topLevelScalar(text, 'id') ?? directory.split('/').at(-1) ?? directory
    const inexpressible = topLevelList(text, 'inexpressible')
    const control = join(directory, 'wrong', 'misspelt-field')
    const expect = join(control, 'expect.yaml')
    const field = existsSync(expect) ? topLevelScalar(readFileSync(expect, 'utf8'), 'field') : null
    for (const language of LANGUAGES) {
      let category: Category
      if (inexpressible.includes(language)) category = 'inexpressible'
      else if (!filesBelow(join(directory, 'solutions', language)).some((path) => readFileSync(path, 'utf8').includes('${'))) category = 'no-expression'
      else if (field === null || filesBelow(join(control, language)).length === 0) category = 'missing'
      else category = 'pair'
      cells.push({ task, language, category })
    }
  }
  return cells
}

function pair(jobs: readonly Job[]): Cell {
  const reference = jobs.filter((j) => j.solution === 'reference').map(judgeJob)
  const wrong = jobs.filter((j) => j.solution === 'misspelt-field').map(judgeJob)
  const problems: string[] = []
  const referenceDiagnostics = reference.flatMap((r) => r.diagnostics)
  if (reference.length === 0) problems.push('the reference solution has no expression to judge')
  if (referenceDiagnostics.length > 0) problems.push('the reference solution has diagnostics')
  const field = wrong.map((w) => w.job.expectMisspelt).find((f) => f !== null) ?? null
  const cell: Cell = {
    category: 'pair',
    reference: { expressions: reference.length, diagnostics: referenceDiagnostics }
  }
  if (field === null || wrong.length === 0) {
    problems.push('the task has no control misspelt-field with a field for this language')
    cell.wrong = { expressions: wrong.length, diagnostics: [], named: false }
  } else {
    const named = wrong.some((w) => w.names(field))
    cell.wrong = { field, expressions: wrong.length, diagnostics: wrong.flatMap((w) => w.diagnostics), named }
    if (!named) problems.push(`no diagnostic names the misspelt field '${field}'`)
  }
  cell.pass = problems.length === 0
  if (problems.length > 0) cell.problems = problems
  return cell
}

function notMeasured(cell: MatrixCell): Cell {
  if (cell.category === 'inexpressible') return { category: 'inexpressible', pass: null, inexpressible: true }
  if (cell.category === 'no-expression') return { category: 'no-expression', pass: null }
  return {
    category: 'missing',
    pass: false,
    problems: [`the reference solution holds an expression, but the task has no control misspelt-field for ${cell.language}`]
  }
}

type Counts = Record<'cells' | 'passed' | 'pairs' | 'inexpressible' | 'noExpression' | 'missing', number>

/** The table: one cell for every task and language of the matrix, the pairs judged from the jobs;
 * it names the revision of the task set when one is given. */
export function eligibility(jobs: readonly Job[], matrix: readonly MatrixCell[], revision: number | null = null): { [key: string]: Json } {
  const counts = Object.fromEntries(
    LANGUAGES.map((l) => [l, { cells: 0, passed: 0, pairs: 0, inexpressible: 0, noExpression: 0, missing: 0 }])
  ) as Record<Language, Counts>
  const rows = new Map<string, Cell>()
  for (const entry of matrix) {
    const cell =
      entry.category === 'pair' ? pair(jobs.filter((j) => j.task === entry.task && j.language === entry.language)) : notMeasured(entry)
    const languages = rows.get(entry.task) ?? {}
    languages[entry.language] = cell
    rows.set(entry.task, languages)
    const mine = counts[entry.language]
    mine.cells += 1
    mine[COUNTS[entry.category]] += 1
    if (entry.category === 'pair' && cell.pass === true) mine.passed += 1
  }
  return {
    formatVersion: 2,
    ...(revision === null ? {} : { revision }),
    ecosystem: 'typescript',
    checker: { name: 'checker-ts', version: VERSION },
    implementations: { ...IMPLEMENTATIONS },
    summary: Object.fromEntries(
      LANGUAGES.map((l) => [
        l,
        { ...counts[l], allPassed: counts[l].pairs > 0 && counts[l].passed === counts[l].pairs && counts[l].missing === 0 }
      ])
    ),
    tasks: [...rows].map(([task, languages]) => ({ task, languages }))
  }
}
