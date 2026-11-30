// The paired controls of every task, judged in TypeScript: the TypeScript column of the
// eligibility table of the authoring benchmark.
//
// The input is the list of expression jobs that the reference checker exports: every
// expression of the reference solution and of the wrong solution `misspelt-field` of every task
// and language, with the JSON Schemas of its scope. A language passes the pair of a task when
// no expression of the reference solution has a diagnostic, and some expression of the wrong
// solution has a diagnostic that names the misspelt field. Nothing is evaluated.

import { readFileSync } from 'node:fs'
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

/** Read the jobs file, valid against `expression-jobs.schema.json`. */
export function readJobs(data: unknown): Job[] {
  validateJobs ??= new Ajv2020({ allErrors: false, strict: true }).compile(JSON.parse(readFileSync(JOBS_SCHEMA, 'utf8')) as object)
  if (!validateJobs(data)) {
    const [first] = validateJobs.errors ?? []
    const where = first === undefined ? '' : first.instancePath || '/'
    throw new JobError(`the jobs do not match expression-jobs.schema.json: ${where} ${first?.message ?? ''}`.trim())
  }
  return (data as { jobs: Job[] }).jobs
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

function pair(jobs: readonly Job[]): Cell {
  const reference = jobs.filter((j) => j.solution === 'reference').map(judgeJob)
  const wrong = jobs.filter((j) => j.solution === 'misspelt-field').map(judgeJob)
  const problems: string[] = []
  const referenceDiagnostics = reference.flatMap((r) => r.diagnostics)
  if (reference.length === 0) problems.push('the reference solution has no expression to judge')
  if (referenceDiagnostics.length > 0) problems.push('the reference solution has diagnostics')
  const field = wrong.map((w) => w.job.expectMisspelt).find((f) => f !== null) ?? null
  const cell: Cell = {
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

/** The paired controls of every task in the jobs, for each language. */
export function eligibility(jobs: readonly Job[]): { [key: string]: Json } {
  const tasks = [...new Set(jobs.map((j) => j.task))].sort()
  const counts = Object.fromEntries(LANGUAGES.map((l) => [l, { pairs: 0, passed: 0 }])) as Record<Language, { pairs: number; passed: number }>
  const rows: Json[] = []
  for (const task of tasks) {
    const languages: Cell = {}
    for (const language of LANGUAGES) {
      const mine = jobs.filter((j) => j.task === task && j.language === language)
      if (mine.length === 0) continue
      const cell = pair(mine)
      languages[language] = cell
      counts[language].pairs += 1
      if (cell.pass === true) counts[language].passed += 1
    }
    rows.push({ task, languages })
  }
  return {
    formatVersion: 1,
    ecosystem: 'typescript',
    checker: { name: 'checker-ts', version: VERSION },
    implementations: { ...IMPLEMENTATIONS },
    summary: Object.fromEntries(
      LANGUAGES.map((l) => [l, { ...counts[l], allPassed: counts[l].pairs > 0 && counts[l].passed === counts[l].pairs }])
    ),
    tasks: rows
  }
}
