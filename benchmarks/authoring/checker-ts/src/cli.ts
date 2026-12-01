// The command line: `checker-ts eligibility --jobs FILE --out FILE [--tasks DIR]`, run as
// `bin/checker-ts.js` or directly as `node src/cli.ts`. The table has a cell for every task below
// DIR, by default the task set of the benchmark, in every language.
//
// Exit status: 0 when the result was written and no cell is missing, 1 when it was written but a
// task whose reference holds an expression has no paired control for some language, 2 on a usage
// error or an unreadable jobs file or task set. Whether the pairs passed is in the result, not in
// the exit status.

import { readFileSync, writeFileSync } from 'node:fs'
import { parseArgs } from 'node:util'
import { fileURLToPath } from 'node:url'
import { eligibility, JobError, LANGUAGES, readJobs, readMatrix } from './eligibility.ts'

const USAGE = 'usage: checker-ts eligibility --jobs FILE --out FILE [--tasks DIR]'
const TASKS = fileURLToPath(new URL('../../tasks', import.meta.url))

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
  let tasksPath: string
  try {
    const { values } = parseArgs({
      args: [...rest],
      options: { jobs: { type: 'string' }, out: { type: 'string' }, tasks: { type: 'string' } },
      strict: true,
      allowPositionals: false
    })
    jobsPath = values.jobs
    outPath = values.out
    tasksPath = values.tasks ?? TASKS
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
    jobs = readJobs(JSON.parse(readFileSync(jobsPath, 'utf8')))
  } catch (error) {
    if (error instanceof JobError || error instanceof SyntaxError || (error as NodeJS.ErrnoException).code !== undefined) {
      io.err(`checker-ts: cannot read the jobs in ${jobsPath}: ${(error as Error).message}`)
      return 2
    }
    throw error
  }
  let matrix
  try {
    matrix = readMatrix(tasksPath)
  } catch (error) {
    io.err(`checker-ts: cannot read the tasks in ${tasksPath}: ${(error as Error).message}`)
    return 2
  }
  const result = eligibility(jobs, matrix)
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
