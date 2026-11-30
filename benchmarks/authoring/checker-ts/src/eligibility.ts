// The paired controls of every task, judged in TypeScript: the TypeScript column of the
// eligibility table of the authoring benchmark.
//
// The input is the list of expression jobs that the reference checker exports: every
// expression of the reference solution and of the wrong solution `misspelt-field` of every task
// and language, with the JSON Schemas of its scope. A language passes the pair of a task when
// no expression of the reference solution has a diagnostic, and some expression of the wrong
// solution has a diagnostic that names the misspelt field. Nothing is evaluated.

import * as cel from './cel/api.ts'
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

/** One expression to judge. */
export interface Job {
  readonly task: string
  readonly language: Language
  readonly solution: 'reference' | 'misspelt-field'
  readonly file: string
  readonly pointer: string
  readonly form: 'whole' | 'template'
  /** The expression source between `${` and `}`, verbatim. */
  readonly text: string
  readonly scope: Readonly<Record<string, Json>>
  readonly expectMisspelt: string | null
  /** Optional: the whole manifest string, and the code-point offset of `text` in it. */
  readonly value?: string
  readonly offset?: number
}

export class JobError extends Error {}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** Read the jobs file: an array of jobs, or an object with a member `jobs`. */
export function readJobs(data: unknown): Job[] {
  const list = isRecord(data) ? data.jobs : data
  if (!Array.isArray(list)) throw new JobError('the jobs file holds neither an array of jobs nor an object with "jobs"')
  return list.map((raw, i) => {
    const where = `job ${String(i)}`
    if (!isRecord(raw)) throw new JobError(`${where} is not an object`)
    const text = (key: string): string => {
      const value = raw[key]
      if (typeof value !== 'string') throw new JobError(`${where}: "${key}" is not a string`)
      return value
    }
    const language = text('language')
    if (!(LANGUAGES as readonly string[]).includes(language)) throw new JobError(`${where}: unknown language "${language}"`)
    const solution = text('solution')
    if (solution !== 'reference' && solution !== 'misspelt-field') throw new JobError(`${where}: unknown solution "${solution}"`)
    const form = text('form')
    if (form !== 'whole' && form !== 'template') throw new JobError(`${where}: unknown form "${form}"`)
    const scope = raw.scope
    if (!isRecord(scope)) throw new JobError(`${where}: "scope" is not an object`)
    const expect = raw.expectMisspelt ?? null
    if (expect !== null && typeof expect !== 'string') throw new JobError(`${where}: "expectMisspelt" is neither a string nor null`)
    const job: Job = {
      task: text('task'),
      language: language as Language,
      solution,
      file: text('file'),
      pointer: text('pointer'),
      form,
      text: text('text'),
      scope: scope as Record<string, Json>,
      expectMisspelt: expect
    }
    if (typeof raw.value === 'string' && typeof raw.offset === 'number') {
      return { ...job, value: raw.value, offset: raw.offset }
    }
    return job
  })
}

/** The manifest string a job's expression is in, and the offset of the expression, when known. */
function manifest(job: Job): { value: string; offset: number } | null {
  if (job.value !== undefined && job.offset !== undefined) return { value: job.value, offset: job.offset }
  if (job.form === 'whole') return { value: '${' + job.text + '}', offset: 2 }
  return null
}

/** The diagnostics of one expression, relative to the expression. */
export function judge(language: Language, text: string, scope: Readonly<Record<string, Json>>, form: 'whole' | 'template'): Diagnostic[] {
  if (language === 'jsonata') return jsonata.checkNames(text, scope)
  if (language === 'jmespath') return jmespath.checkNames(text, scope)
  const checked = cel.check(text, scope)
  const out = [...checked.diagnostics]
  if (form === 'template' && !cel.isTemplatable(checked)) out.push(cel.templateTypeDiagnostic(checked.type, 0, codePoints(text).length))
  return out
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
  const found = judge(job.language, job.text, job.scope, job.form)
  const where = manifest(job)
  const placed = found.map((d) => {
    if (where === null) return shifted(d, 0, null)
    const cps = codePoints(where.value)
    const end = where.offset + codePoints(job.text).length
    return shifted(d, where.offset, cps.slice(0, where.offset).join('') + '\u0000' + cps.slice(end).join(''))
  })
  const location = { source: job.file, pointer: job.pointer, spanInManifest: where !== null }
  const diagnostics = placed.map((d) => toSpec(d, location))
  const named = (field: string): boolean =>
    placed.some((d) => {
      if (!(d.actual === field || d.message.includes(`'${field}'`))) return false
      // The span must cover the name.
      const text = codePoints(where === null ? job.text : where.value)
      return text.slice(d.start, d.end).join('').includes(field)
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
