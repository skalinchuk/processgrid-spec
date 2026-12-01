// The eligibility command on the paired controls: every pair of the controls fixture passes,
// every diagnostic is valid against the diagnostic schema of the specification, and a pair
// fails for each reason it can fail.

import assert from 'node:assert/strict'
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { describe, test } from 'node:test'
import { Ajv2020 } from 'ajv/dist/2020.js'
import { main } from '../src/cli.ts'
import type { Json } from '../src/diagnostics.ts'
import { eligibility, judgeJob, readJobs, readMatrix, topLevelList, topLevelScalar, type Job, type MatrixCell } from '../src/eligibility.ts'

const here = (path: string): URL => new URL(path, import.meta.url)
const diagnosticSchema = JSON.parse(readFileSync(here('../../../../schemas/common/diagnostic.schema.json'), 'utf8')) as object
const validate = new Ajv2020({ strict: false }).compile(diagnosticSchema)
const controls = JSON.parse(readFileSync(here('./fixtures/controls.json'), 'utf8')) as { jobs: unknown[] }

type Cell = { pass: boolean; problems?: string[]; reference: { diagnostics: Json[] }; wrong: { diagnostics: Json[]; named: boolean } }
type Summary = { cells: number; passed: number; pairs: number; inexpressible: number; noExpression: number; missing: number; allPassed: boolean }
type Result = { summary: Record<string, Summary>; tasks: { task: string; languages: Record<string, Cell> }[] }

// Every task and language that has jobs is a pair: the matrix of a jobs file without its tasks.
const pairsOf = (jobs: readonly Job[]): MatrixCell[] => {
  const keys = [...new Set(jobs.map((j) => `${j.task} ${j.language}`))].sort()
  return keys.map((key) => {
    const [task = '', language = 'cel'] = key.split(' ')
    return { task, language: language as Job['language'], category: 'pair' }
  })
}
const run = (jobs: unknown): Result => {
  const read = readJobs(jobs)
  return eligibility(read, pairsOf(read)) as unknown as Result
}
const counts = (pairs: number, passed = pairs): Summary => ({
  cells: pairs,
  passed,
  pairs,
  inexpressible: 0,
  noExpression: 0,
  missing: 0,
  allPassed: pairs > 0 && passed === pairs
})

// A task set written into a temporary directory: path relative to the task set, and text.
const writeTasks = (files: Record<string, string>): string => {
  const root = mkdtempSync(join(tmpdir(), 'checker-ts-tasks-'))
  for (const [path, text] of Object.entries(files)) {
    mkdirSync(dirname(join(root, path)), { recursive: true })
    writeFileSync(join(root, path), text)
  }
  return root
}
const MATRIX_TASKS = {
  'create/a-task/task.yaml': 'id: a-task\nfamily: create\ninexpressible:\n  - jmespath\nchecks:\n  assertions: []\n',
  'create/a-task/solutions/cel/p.yaml': 'when: ${ input.volumeMl > 1.0 }\n',
  'create/a-task/solutions/jsonata/p.yaml': 'when: ${ input.volumeMl > 1.0 }\n',
  'create/a-task/wrong/misspelt-field/expect.yaml': "check: validity\nfield: 'volumMl'\n",
  'create/a-task/wrong/misspelt-field/cel/p.yaml': 'when: ${ input.volumMl > 1.0 }\n',
  'create/a-task-b/task.yaml': 'id: a-task-b\nfamily: create\ninexpressible: [cel]\n',
  'create/a-task-b/solutions/jsonata/p.yaml': 'when: true\n',
  'create/a-task-b/solutions/jmespath/p.yaml': 'when: true\n'
}
const file = (jobs: Job[]): unknown => ({ formatVersion: 1, jobs })

const scope: Record<string, Json> = {
  input: { type: 'object', properties: { volumeMl: { type: 'number' } }, required: ['volumeMl'], additionalProperties: false }
}
const job = (overrides: Partial<Job>): Job => {
  const text = overrides.text ?? ' input.volumeMl > 1.0 '
  return {
    task: 't',
    language: 'cel',
    solution: 'reference',
    file: 'p.yaml',
    pointer: '/spec/when',
    form: 'whole',
    value: '${' + text + '}',
    text,
    offset: 2,
    absentAllowed: false,
    scope,
    expectMisspelt: null,
    ...overrides
  }
}

describe('the controls fixture', () => {
  const result = run(controls)

  test('every pair passes in every language', () => {
    assert.deepEqual(result.summary, { cel: counts(7), jsonata: counts(7), jmespath: counts(6) })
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
  const problems = (jobs: Job[], language = 'cel'): string[] | undefined => run(file(jobs)).tasks[0]?.languages[language]?.problems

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

  test('a template expression is placed in its manifest string and checked as a whole value', () => {
    const value = 'Volume ${ input.volumMl } ml'
    const judged = judgeJob(job({ form: 'template', solution: 'misspelt-field', value, text: ' input.volumMl ', offset: 9, expectMisspelt: 'volumMl' }))
    assert.ok(judged.names('volumMl'))
    const [found] = judged.diagnostics
    assert.ok(found)
    assert.ok(validate(found))
    assert.deepEqual(found.span, { start: 16, end: 23 })
    assert.deepEqual(found.fix, {
      description: "Replace 'volumMl' with 'volumeMl'.",
      replacement: { pointer: '/spec/when', value: 'Volume ${ input.volumeMl } ml' }
    })
    assert.deepEqual(judgeJob(job({ form: 'template', value: 'All ${ input }', text: ' input ', offset: 6 })).diagnostics, [])
  })
})

describe('the rules of the jobs', () => {
  const optional: Record<string, Json> = {
    input: { type: 'object', properties: { note: { type: 'string' } }, required: [], additionalProperties: false }
  }
  const codes = (overrides: Partial<Job>): Json[] => judgeJob(job({ scope: optional, ...overrides })).diagnostics.map((d) => d.code ?? null)

  test('absentAllowed lets a plain path read an optional field', () => {
    assert.deepEqual(codes({ text: ' input.note ', absentAllowed: true }), [])
    assert.deepEqual(codes({ text: ' input.note ', absentAllowed: false }), ['PGX205'])
    assert.deepEqual(codes({ text: ' input.note.size() ', absentAllowed: true }), ['PGX205'])
  })

  test('without a scope an expression is only parsed', () => {
    for (const language of ['cel', 'jsonata', 'jmespath'] as const) {
      assert.deepEqual(codes({ language, scope: null, text: ' input.anything.atAll ' }), [], language)
    }
    assert.deepEqual(codes({ scope: null, text: ' input.a === 1 ' }), ['PGX101'])
    assert.deepEqual(codes({ scope: null, text: ' input.( ' }), ['PGX001'])
    assert.deepEqual(codes({ language: 'jsonata', scope: null, text: ' input.( ' }), ['PGX001'])
    assert.deepEqual(codes({ language: 'jmespath', scope: null, text: ' input.[ ' }), ['PGX001'])
  })
})

describe('the matrix', () => {
  test('every task and language is a cell of one category, from the task directories alone', () => {
    const cells = readMatrix(writeTasks(MATRIX_TASKS))
    assert.deepEqual(
      cells.map((c) => `${c.task} ${c.language} ${c.category}`),
      [
        'a-task cel pair',
        'a-task jsonata missing',
        'a-task jmespath inexpressible',
        'a-task-b cel inexpressible',
        'a-task-b jsonata no-expression',
        'a-task-b jmespath no-expression'
      ]
    )
    const result = eligibility([], cells) as unknown as Result
    assert.deepEqual(result.summary.jsonata, { cells: 2, passed: 0, pairs: 0, inexpressible: 0, noExpression: 1, missing: 1, allPassed: false })
    assert.deepEqual(result.summary.cel, { cells: 2, passed: 0, pairs: 1, inexpressible: 1, noExpression: 0, missing: 0, allPassed: false })
    const languages = result.tasks.find((t) => t.task === 'a-task')?.languages ?? {}
    assert.equal(languages.jsonata?.pass, false)
    assert.deepEqual(languages.jmespath, { category: 'inexpressible', pass: null, inexpressible: true })
    assert.deepEqual(languages.cel?.problems, [
      'the reference solution has no expression to judge',
      'the task has no control misspelt-field with a field for this language'
    ])
  })

  test('a task set without tasks is an error', () => {
    assert.throws(() => readMatrix(writeTasks({ 'README.md': 'nothing' })), /no task below/)
  })

  test('the YAML it reads: top-level lists and scalars', () => {
    assert.deepEqual(topLevelList('a: 1\n', 'inexpressible'), [])
    assert.deepEqual(topLevelList('inexpressible: ["cel", jmespath]\n', 'inexpressible'), ['cel', 'jmespath'])
    assert.equal(topLevelScalar('field: \n', 'field'), null)
    assert.equal(topLevelScalar('field: "x"\n', 'field'), 'x')
  })
})

describe('reading the jobs', () => {
  test('a file valid against the schema is read', () => {
    assert.equal(readJobs(file([job({})])).length, 1)
  })
  const wrong: [unknown, RegExp][] = [
    [[job({})], /must be object/],
    [{ jobs: [] }, /must have required property 'formatVersion'/],
    [file([{ ...job({}), language: 'xpath' } as unknown as Job]), /\/jobs\/0\/language must be equal to one of the allowed values/],
    [file([{ ...job({}), offset: 1 }]), /\/jobs\/0\/offset must be >= 2/],
    [file([{ ...job({}), extra: 1 } as Job]), /must NOT have additional properties/],
    [file([{ ...job({}), expectMisspelt: 3 } as unknown as Job]), /expectMisspelt must be string,null/]
  ]
  for (const [data, message] of wrong) test(String(message), () => assert.throws(() => readJobs(data), message))
})

describe('the command line', () => {
  const dir = mkdtempSync(join(tmpdir(), 'checker-ts-'))
  const lines: string[] = []
  const io = { out: (line: string) => lines.push(line), err: (line: string) => lines.push(line) }

  const jobs = fileURLToPathLike(here('./fixtures/controls.json'))

  test('writes the result and prints the summary', () => {
    const out = join(dir, 'out.json')
    const tasks = writeTasks({ 'repair/b/task.yaml': 'id: b\n', 'repair/b/solutions/cel/p.yaml': 'kind: Policy\n' })
    assert.equal(main(['eligibility', '--jobs', jobs, '--out', out, '--tasks', tasks], io), 0)
    const written = JSON.parse(readFileSync(out, 'utf8')) as { ecosystem: string }
    assert.equal(written.ecosystem, 'typescript')
    assert.ok(lines.includes('cel: 0/0 pairs passed; 0 inexpressible, 1 without an expression, 0 missing, of 1 cells'))
  })

  test('a missing cell fails the command, after the result is written', () => {
    const out = join(dir, 'missing.json')
    assert.equal(main(['eligibility', '--jobs', jobs, '--out', out, '--tasks', writeTasks(MATRIX_TASKS)], io), 1)
    assert.ok(lines.includes('checker-ts: 1 cells have no paired control'))
    assert.equal((JSON.parse(readFileSync(out, 'utf8')) as Result).summary.jsonata?.missing, 1)
  })

  test('the task set of the benchmark is the default', () => {
    assert.notEqual(main(['eligibility', '--jobs', jobs, '--out', join(dir, 'default.json')], io), 2)
  })

  test('usage errors exit with 2', () => {
    const bad = join(dir, 'bad.json')
    writeFileSync(bad, '{"formatVersion": 1, "jobs": 1}')
    assert.equal(main([], io), 2)
    assert.equal(main(['eligibility', '--jobs', bad], io), 2)
    assert.equal(main(['eligibility', '--unknown'], io), 2)
    assert.equal(main(['eligibility', '--jobs', bad, '--out', join(dir, 'x.json')], io), 2)
    assert.equal(main(['eligibility', '--jobs', join(dir, 'missing.json'), '--out', join(dir, 'x.json')], io), 2)
    assert.equal(main(['eligibility', '--jobs', jobs, '--out', join(dir, 'x.json'), '--tasks', join(dir, 'none')], io), 2)
  })
})

function fileURLToPathLike(url: URL): string {
  return decodeURIComponent(url.pathname)
}
