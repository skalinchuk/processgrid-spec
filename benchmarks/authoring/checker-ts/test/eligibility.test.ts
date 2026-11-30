// The eligibility command on the paired controls: every pair of the controls fixture passes,
// every diagnostic is valid against the diagnostic schema of the specification, and a pair
// fails for each reason it can fail.

import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, test } from 'node:test'
import { Ajv2020 } from 'ajv/dist/2020.js'
import { main } from '../src/cli.ts'
import type { Json } from '../src/diagnostics.ts'
import { eligibility, judgeJob, readJobs, type Job } from '../src/eligibility.ts'

const here = (path: string): URL => new URL(path, import.meta.url)
const diagnosticSchema = JSON.parse(readFileSync(here('../../../../schemas/common/diagnostic.schema.json'), 'utf8')) as object
const validate = new Ajv2020({ strict: false }).compile(diagnosticSchema)
const controls = JSON.parse(readFileSync(here('./fixtures/controls.json'), 'utf8')) as { jobs: unknown[] }

type Cell = { pass: boolean; problems?: string[]; reference: { diagnostics: Json[] }; wrong: { diagnostics: Json[]; named: boolean } }
type Result = { summary: Record<string, { pairs: number; passed: number; allPassed: boolean }>; tasks: { task: string; languages: Record<string, Cell> }[] }

const run = (jobs: unknown): Result => eligibility(readJobs(jobs)) as unknown as Result

const scope: Record<string, Json> = {
  input: { type: 'object', properties: { volumeMl: { type: 'number' } }, required: ['volumeMl'], additionalProperties: false }
}
const job = (overrides: Partial<Job>): Job => ({
  task: 't',
  language: 'cel',
  solution: 'reference',
  file: 'p.yaml',
  pointer: '/spec/when',
  form: 'whole',
  text: ' input.volumeMl > 1.0 ',
  scope,
  expectMisspelt: null,
  ...overrides
})

describe('the controls fixture', () => {
  const result = run(controls)

  test('every pair passes in every language', () => {
    assert.deepEqual(result.summary, {
      cel: { pairs: 7, passed: 7, allPassed: true },
      jsonata: { pairs: 7, passed: 7, allPassed: true },
      jmespath: { pairs: 6, passed: 6, allPassed: true }
    })
  })

  test('a pair names the field only inside the span of a diagnostic', () => {
    const judged = judgeJob(job({ solution: 'misspelt-field', text: ' input.volumMl > 1.0 ', expectMisspelt: 'volumMl' }))
    assert.ok(judged.names('volumMl'))
    assert.ok(!judged.names('volumeMl'))
  })

  test('every diagnostic is valid against the diagnostic schema and names a file', () => {
    let count = 0
    for (const row of result.tasks) {
      for (const cell of Object.values(row.languages)) {
        for (const found of [...cell.reference.diagnostics, ...cell.wrong.diagnostics]) {
          assert.ok(validate(found), JSON.stringify(validate.errors))
          assert.equal(typeof (found as { source?: unknown }).source, 'string')
          count++
        }
      }
    }
    assert.ok(count >= 20)
  })
})

describe('a pair fails', () => {
  const problems = (jobs: Job[], language = 'cel'): string[] | undefined => run(jobs).tasks[0]?.languages[language]?.problems

  test('when the reference has a diagnostic', () => {
    const found = problems([job({ text: ' input.volumeMl > 1 + 0.5 ' }), job({ solution: 'misspelt-field', text: ' input.volumMl > 1.0 ', expectMisspelt: 'volumMl' })])
    assert.deepEqual(found, ['the reference solution has diagnostics'])
  })

  test('when the misspelt field is not named', () => {
    const found = problems([job({}), job({ solution: 'misspelt-field', text: ' input.volumeMl > 1.0 ', expectMisspelt: 'volumMl' })])
    assert.deepEqual(found, ["no diagnostic names the misspelt field 'volumMl'"])
  })

  test('when there is no control or no reference', () => {
    assert.deepEqual(problems([job({})]), ['the task has no control misspelt-field with a field for this language'])
    assert.deepEqual(problems([job({ solution: 'misspelt-field', text: ' input.volumMl > 1.0 ', expectMisspelt: 'volumMl' })]), [
      'the reference solution has no expression to judge'
    ])
  })

  test('a template with an unknown manifest string is placed relative to its expression', () => {
    const judged = judgeJob(job({ form: 'template', solution: 'misspelt-field', text: ' input.volumMl ', expectMisspelt: 'volumMl' }))
    assert.ok(judged.names('volumMl'))
    const [found] = judged.diagnostics
    assert.ok(validate(found))
    assert.equal(found?.span, undefined)
    assert.match(found?.message as string, /at offset 7 of the expression/)
    assert.deepEqual(found?.fix, { description: "Replace 'volumMl' with 'volumeMl'." })
  })

  test('a template expression whose type cannot become text', () => {
    const judged = judgeJob(job({ form: 'template', text: ' input ' }))
    assert.deepEqual(judged.diagnostics.map((d) => d.code), ['PGX216'])
  })
})

describe('reading the jobs', () => {
  test('a bare array is read too', () => {
    assert.equal(readJobs([job({})]).length, 1)
  })
  const wrong: [unknown, RegExp][] = [
    [{ nothing: 1 }, /neither an array/],
    [[1], /job 0 is not an object/],
    [[{ ...job({}), language: 'xpath' }], /unknown language/],
    [[{ ...job({}), solution: 'other' }], /unknown solution/],
    [[{ ...job({}), form: 'part' }], /unknown form/],
    [[{ ...job({}), scope: [] }], /"scope" is not an object/],
    [[{ ...job({}), expectMisspelt: 3 }], /"expectMisspelt"/],
    [[{ ...job({}), text: 3 }], /"text" is not a string/]
  ]
  for (const [data, message] of wrong) test(String(message), () => assert.throws(() => readJobs(data), message))
})

describe('the command line', () => {
  const dir = mkdtempSync(join(tmpdir(), 'checker-ts-'))
  const lines: string[] = []
  const io = { out: (line: string) => lines.push(line), err: (line: string) => lines.push(line) }

  test('writes the result and prints the summary', () => {
    const out = join(dir, 'out.json')
    assert.equal(main(['eligibility', '--jobs', fileURLToPathLike(here('./fixtures/controls.json')), '--out', out], io), 0)
    const written = JSON.parse(readFileSync(out, 'utf8')) as { ecosystem: string }
    assert.equal(written.ecosystem, 'typescript')
    assert.ok(lines.includes('cel: 7/7 pairs passed'))
  })

  test('usage errors exit with 2', () => {
    const bad = join(dir, 'bad.json')
    writeFileSync(bad, '{"jobs": 1}')
    assert.equal(main([], io), 2)
    assert.equal(main(['eligibility', '--jobs', bad], io), 2)
    assert.equal(main(['eligibility', '--unknown'], io), 2)
    assert.equal(main(['eligibility', '--jobs', bad, '--out', join(dir, 'x.json')], io), 2)
    assert.equal(main(['eligibility', '--jobs', join(dir, 'missing.json'), '--out', join(dir, 'x.json')], io), 2)
  })
})

function fileURLToPathLike(url: URL): string {
  return decodeURIComponent(url.pathname)
}
