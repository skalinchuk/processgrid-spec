// The revisions of the task set as this checker resolves them, on the layouts that the runner and
// the reference checker resolve too (`tests/fixtures/revision-layouts.json` of the benchmark), and
// on the task set of the benchmark itself.

import assert from 'node:assert/strict'
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, test } from 'node:test'
import { main } from '../src/cli.ts'
import { BENCH, latest, RevisionError, revisions, taskDirectories } from '../src/revisions.ts'

interface LayoutCase {
  readonly name: string
  readonly files: readonly string[]
  readonly revision: number
  readonly revisions?: readonly number[]
  readonly tasks?: readonly string[]
  readonly error?: string
}

const LAYOUTS = new URL('../../tests/fixtures/revision-layouts.json', import.meta.url)
const cases = (JSON.parse(readFileSync(LAYOUTS, 'utf8')) as { cases: LayoutCase[] }).cases

const layOut = (files: readonly string[]): string => {
  const bench = mkdtempSync(join(tmpdir(), 'checker-ts-revisions-'))
  for (const name of files) {
    const path = join(bench, name)
    mkdirSync(dirname(path), { recursive: true })
    writeFileSync(path, name.endsWith('/task.yaml') ? `id: ${dirname(path).split('/').at(-1) ?? ''}\n` : '')
  }
  return bench
}

describe('the shared revision layouts', () => {
  test('are there', () => {
    process.stdout.write(`# ${String(cases.length)} shared revision layouts\n`)
    assert.ok(cases.length > 0)
    assert.equal(new Set(cases.map((c) => c.name)).size, cases.length)
    assert.ok(cases.some((c) => c.error !== undefined) && cases.some((c) => c.error === undefined))
  })
  for (const layout of cases) {
    test(layout.name, () => {
      const bench = layOut(layout.files)
      if (layout.error !== undefined) {
        const message = layout.error
        assert.throws(
          () => taskDirectories(bench, layout.revision),
          (error: unknown) => error instanceof RevisionError && error.message.includes(message)
        )
        return
      }
      assert.deepEqual(revisions(bench), layout.revisions)
      assert.deepEqual(
        taskDirectories(bench, layout.revision).map((d) => relative(bench, d)),
        layout.tasks
      )
    })
  }
})

describe('the task set of the benchmark', () => {
  test('is the benchmark this checker belongs to', () => {
    assert.equal(BENCH, fileURLToPath(new URL('../..', import.meta.url)).replace(/\/$/, ''))
  })
  test('every revision has 34 tasks, and revision 2 replaces eight', () => {
    const known = revisions(BENCH)
    assert.deepEqual(known.slice(0, 2), [1, 2])
    assert.equal(latest(BENCH), known.at(-1))
    const first = taskDirectories(BENCH, 1)
    const second = taskDirectories(BENCH, 2)
    assert.equal(first.length, 34)
    assert.equal(second.length, 34)
    const revised = second.filter((d) => relative(BENCH, d).startsWith('revisions/2/'))
    assert.equal(revised.length, 8)
    assert.ok(first.every((d) => relative(BENCH, d).startsWith('tasks/')))
  })
})

describe('the command line on a revision', () => {
  // Revision 2 replaces the task `a`: its reference has an expression and a paired control there.
  const bench = layOut(['tasks/create/a/task.yaml', 'tasks/create/b/task.yaml'])
  const revised = join(bench, 'revisions/2/create/a')
  mkdirSync(join(revised, 'solutions/cel'), { recursive: true })
  mkdirSync(join(revised, 'wrong/misspelt-field/cel'), { recursive: true })
  writeFileSync(join(revised, 'task.yaml'), 'id: a\nfamily: create\ninexpressible: [jsonata, jmespath]\n')
  writeFileSync(join(revised, 'solutions/cel/p.yaml'), 'when: ${ input.volumeMl > 1.0 }\n')
  writeFileSync(join(revised, 'wrong/misspelt-field/expect.yaml'), "check: validity\nfield: 'volumMl'\n")
  writeFileSync(join(revised, 'wrong/misspelt-field/cel/p.yaml'), 'when: ${ input.volumMl > 1.0 }\n')
  const scope = { input: { type: 'object', properties: { volumeMl: { type: 'number' } }, required: ['volumeMl'], additionalProperties: false } }
  const jobOf = (solution: string, text: string): object => ({
    task: 'a', language: 'cel', solution, file: 'p.yaml', pointer: '/when', form: 'whole',
    value: '${' + text + '}', text, offset: 2, absentAllowed: false, scope,
    expectMisspelt: solution === 'reference' ? null : 'volumMl'
  })
  const write = (name: string, data: object): string => {
    const path = join(bench, name)
    writeFileSync(path, JSON.stringify(data))
    return path
  }
  const jobs = [jobOf('reference', ' input.volumeMl > 1.0 '), jobOf('misspelt-field', ' input.volumMl > 1.0 ')]
  const ofRevision2 = write('jobs-2.json', { formatVersion: 1, revision: 2, jobs })
  const ofNoRevision = write('jobs.json', { formatVersion: 1, jobs })
  const ofRevision3 = write('jobs-3.json', { formatVersion: 1, revision: 3, jobs })
  const lines: string[] = []
  const io = { out: (line: string) => lines.push(line), err: (line: string) => lines.push(line) }

  test('judges the tasks of the revision and names it', () => {
    const out = join(bench, 'out.json')
    assert.equal(main(['eligibility', '--jobs', ofRevision2, '--out', out, '--revision', '2', '--bench', bench], io), 0)
    const written = JSON.parse(readFileSync(out, 'utf8')) as { revision: number; tasks: { task: string; languages: Record<string, { category: string; pass: boolean | null }> }[] }
    assert.equal(written.revision, 2)
    assert.deepEqual(written.tasks.map((t) => t.task), ['a', 'b'])
    assert.deepEqual(written.tasks[0]?.languages.cel, { ...written.tasks[0]?.languages.cel, category: 'pair', pass: true })
    assert.ok(lines.includes('revision 2: 2 tasks, 2 jobs'))
  })

  test('revision 1 of the same benchmark has no pair', () => {
    const out = join(bench, 'out-1.json')
    const ofRevision1 = write('jobs-1.json', { formatVersion: 1, revision: 1, jobs: [] })
    assert.equal(main(['eligibility', '--jobs', ofRevision1, '--out', out, '--revision', '1', '--bench', bench], io), 0)
    const written = JSON.parse(readFileSync(out, 'utf8')) as { revision: number; summary: Record<string, { pairs: number }> }
    assert.equal(written.revision, 1)
    assert.equal(written.summary.cel?.pairs, 0)
  })

  test('refuses jobs of another revision, an unknown revision and mixed choices', () => {
    const out = join(bench, 'x.json')
    const refused: [string[], RegExp][] = [
      [['--jobs', ofNoRevision, '--revision', '2', '--bench', bench], /of revision null, not of revision 2/],
      [['--jobs', ofRevision2, '--tasks', join(bench, 'tasks')], /of revision 2, not of revision null/],
      [['--jobs', ofRevision3, '--revision', '3', '--bench', bench], /the task set has no revision 3: it has \[1, 2\]/],
      [['--jobs', ofRevision2, '--revision', '02'], /--revision 02 is not a revision number/],
      [['--jobs', ofRevision2, '--revision', '2', '--tasks', bench], /not allowed together/],
      [['--jobs', ofRevision2, '--bench', bench], /--bench is allowed only with --revision/]
    ]
    for (const [args, message] of refused) {
      lines.length = 0
      assert.equal(main(['eligibility', '--out', out, ...args], io), 2, args.join(' '))
      assert.ok(lines.some((line) => message.test(line)), `${args.join(' ')}: ${lines.join(' | ')}`)
    }
  })

  test('refuses a revision laid out against the rules', () => {
    const broken = layOut(['tasks/create/a/task.yaml', 'revisions/2/create/a/task.yml'])
    lines.length = 0
    assert.equal(main(['eligibility', '--jobs', ofRevision2, '--out', join(broken, 'x.json'), '--revision', '2', '--bench', broken], io), 2)
    assert.ok(lines.some((line) => line.includes('changes no task')), lines.join(' | '))
  })
})
