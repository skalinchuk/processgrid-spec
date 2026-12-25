// The command line: `checker-ts eligibility --jobs FILE --out FILE [--tasks DIR | --revision N
// [--bench DIR]]`, run as `bin/checker-ts.js` or directly as `node src/cli.ts`. The table has a cell
// for every task below DIR, by default the tasks under `tasks/` of the benchmark (revision 1,
// written without a revision as the first tables were), or for every task of the revision N of
// the task set of the benchmark at `--bench` (by default the benchmark of this checker), resolved
// as `revisions.ts` says; the table then names the revision, and the jobs must name the same one.
//
// Exit status: 0 when the result was written and no cell is missing, 1 when it was written but a
// task whose reference holds an expression has no paired control for some language, 2 on a usage
// error, an unreadable jobs file or task set, a revision that does not exist or is not laid out as
// the rules say, or jobs of another revision. Whether the pairs passed is in the result, not in
// the exit status.

import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { parseArgs } from 'node:util'
import { eligibility, JobError, LANGUAGES, readJobsFile, readMatrix } from './eligibility.ts'
import { BENCH, TASKS as TASKS_DIRECTORY, RevisionError, taskDirectories } from './revisions.ts'

const USAGE = 'usage: checker-ts eligibility --jobs FILE --out FILE [--tasks DIR | --revision N [--bench DIR]]'
const TASKS = join(BENCH, TASKS_DIRECTORY)

export interface Output {
  out: (line: string) => void
  err: (line: string) => void
}

const console_: Output = {
  out: (line) => process.stdout.write(line + '\n'),
  err: (line) => process.stderr.write(line + '\n')
}

export function main(argv: readonly string[], io: Output = console_): number {
  const [command, ...rest] = argv
  if (command !== 'eligibility') {
    io.err(USAGE)
    return 2
  }
  let jobsPath: string | undefined
  let outPath: string | undefined
  let tasksPath: string | undefined
  let revision: number | null = null
  let bench: string
  try {
    const { values } = parseArgs({
      args: [...rest],
      options: {
        jobs: { type: 'string' },
        out: { type: 'string' },
        tasks: { type: 'string' },
        revision: { type: 'string' },
        bench: { type: 'string' }
      },
      strict: true,
      allowPositionals: false
    })
    jobsPath = values.jobs
    outPath = values.out
    tasksPath = values.tasks
    bench = values.bench ?? BENCH
    if (values.revision !== undefined) {
      if (!/^[1-9][0-9]*$/.test(values.revision)) throw new Error(`--revision ${values.revision} is not a revision number`)
      if (tasksPath !== undefined) throw new Error('--revision and --tasks are not allowed together')
      revision = Number(values.revision)
    } else if (values.bench !== undefined) {
      throw new Error('--bench is allowed only with --revision')
    }
  } catch (error) {
    io.err(`${error instanceof Error ? error.message : String(error)}\n${USAGE}`)
    return 2
  }
  if (jobsPath === undefined || outPath === undefined) {
    io.err(USAGE)
    return 2
  }
  let jobs
  try {
    const read = readJobsFile(JSON.parse(readFileSync(jobsPath, 'utf8')))
    if (read.revision !== revision) {
      throw new JobError(`they are of revision ${String(read.revision)}, not of revision ${String(revision)}`)
    }
    jobs = read.jobs
  } catch (error) {
    if (error instanceof JobError || error instanceof SyntaxError || (error as NodeJS.ErrnoException).code !== undefined) {
      io.err(`checker-ts: cannot read the jobs in ${jobsPath}: ${(error as Error).message}`)
      return 2
    }
    throw error
  }
  let matrix
  const where = revision === null ? (tasksPath ?? TASKS) : `revision ${String(revision)} of ${bench}`
  try {
    matrix = readMatrix(revision === null ? (tasksPath ?? TASKS) : taskDirectories(bench, revision))
  } catch (error) {
    if (!(error instanceof JobError || error instanceof RevisionError || (error as NodeJS.ErrnoException).code !== undefined)) throw error
    io.err(`checker-ts: cannot read the tasks of ${where}: ${(error as Error).message}`)
    return 2
  }
  if (revision !== null) {
    io.out(`revision ${String(revision)}: ${String(matrix.length / LANGUAGES.length)} tasks, ${String(jobs.length)} jobs`)
  }
  const result = eligibility(jobs, matrix, revision)
  writeFileSync(outPath, JSON.stringify(result, null, 2) + '\n', 'utf8')
  const summary = result.summary as Record<string, Record<'cells' | 'passed' | 'pairs' | 'inexpressible' | 'noExpression' | 'missing', number>>
  let missing = 0
  for (const language of LANGUAGES) {
    const counts = summary[language]
    if (counts === undefined) continue
    missing += counts.missing
    io.out(
      `${language}: ${String(counts.passed)}/${String(counts.pairs)} pairs passed; ${String(counts.inexpressible)} inexpressible, ` +
        `${String(counts.noExpression)} without an expression, ${String(counts.missing)} missing, of ${String(counts.cells)} cells`
    )
  }
  if (missing > 0) io.err(`checker-ts: ${String(missing)} cells have no paired control`)
  return missing > 0 ? 1 : 0
}

// Run as a program, `node src/cli.ts eligibility …`, as well as through bin/checker-ts.js.
if (import.meta.main) process.exitCode = main(process.argv.slice(2))
