#!/usr/bin/env node
// The command line of the checker; the sources are TypeScript, run by Node's type stripping.
import { main } from '../src/cli.ts'

process.exitCode = main(process.argv.slice(2))
