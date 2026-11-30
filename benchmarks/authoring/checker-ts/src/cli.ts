// The command line: `checker-ts eligibility --jobs FILE --out FILE`, run as
// `bin/checker-ts.js` or directly as `node src/cli.ts`.
//
// Exit status: 0 when the result was written, 2 on a usage error or an unreadable jobs file.
// Whether the pairs passed is in the result, not in the exit status.

import { readFileSync, writeFileSync } from 'node:fs'
import { parseArgs } from 'node:util'
import { eligibility, JobError, LANGUAGES, readJobs } from './eligibility.ts'

const USAGE = 'usage: checker-ts eligibility --jobs FILE --out FILE'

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
  try {
    const { values } = parseArgs({
      args: [...rest],
      options: { jobs: { type: 'string' }, out: { type: 'string' } },
      strict: true,
      allowPositionals: false
    })
    jobsPath = values.jobs
    outPath = values.out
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
  const result = eligibility(jobs)
  writeFileSync(outPath, JSON.stringify(result, null, 2) + '\n', 'utf8')
  const summary = result.summary as Record<string, { pairs: number; passed: number }>
  for (const language of LANGUAGES) {
    const counts = summary[language]
    if (counts !== undefined) io.out(`${language}: ${String(counts.passed)}/${String(counts.pairs)} pairs passed`)
  }
  return 0
}

// Run as a program, `node src/cli.ts eligibility …`, as well as through bin/checker-ts.js.
if (import.meta.main) process.exitCode = main(process.argv.slice(2))
