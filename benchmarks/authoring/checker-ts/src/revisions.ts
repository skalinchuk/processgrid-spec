// The revisions of the task set: which task directories make up each revision, read as the
// runner and the reference checker read them (the rules are in the README of the benchmark,
// section "Revisions of the task set").
//
// Revision 1 is the task set under `tasks/`. Revision `n`, from 2 on, is revision `n - 1` with the
// task directories under `revisions/<n>/<family>/<task-id>/`: each is a whole task directory that
// replaces the task of the same identifier, or adds a task when the revision before has none of
// that identifier. A task keeps its family. The revisions are numbered from 2 without a gap, and
// each changes at least one task. Under `tasks/` and under a revision there is nothing but the
// directories of the families, and in each family nothing but directories that hold `task.yaml`;
// nothing is passed over. The layouts of `tests/fixtures/revision-layouts.json` of the benchmark
// are resolved by this module, the runner and the reference checker alike.

import { existsSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

export const TASKS = 'tasks'
export const REVISIONS = 'revisions'
export const FIRST = 1
export const FAMILIES = ['create', 'change', 'repair'] as const
const TASK_FILE = 'task.yaml'
const NUMBER = /^[1-9][0-9]*$/

/** The benchmark this checker belongs to: the directory above its own. */
export const BENCH = fileURLToPath(new URL('../..', import.meta.url)).replace(/\/$/, '')

/** A revision that does not exist, or revisions that are not laid out as the rules say. */
export class RevisionError extends Error {}

const isDirectory = (path: string): boolean => existsSync(path) && statSync(path).isDirectory()
const isFile = (path: string): boolean => existsSync(path) && statSync(path).isFile()
const entries = (directory: string): string[] => (isDirectory(directory) ? readdirSync(directory).sort() : [])
/** A list as the runner and the reference checker write one in their messages: `[2, 3]`. */
const shown = (numbers: readonly number[]): string => `[${numbers.join(', ')}]`
const familiesShown = `(${FAMILIES.map((f) => `'${f}'`).join(', ')})`

/** Every revision of the task set of the benchmark at `bench`, in order, from 1. */
export function revisions(bench: string): number[] {
  if (!isDirectory(join(bench, TASKS))) throw new RevisionError(`${join(bench, TASKS)} is not a directory`)
  const folder = join(bench, REVISIONS)
  const found: number[] = []
  for (const name of entries(folder)) {
    const entry = join(folder, name)
    if (!isDirectory(entry) || !NUMBER.test(name) || Number(name) <= FIRST) {
      throw new RevisionError(`${entry} is not a revision: a directory named by a number from 2`)
    }
    found.push(Number(name))
  }
  found.sort((a, b) => a - b)
  const expected = found.map((_, i) => FIRST + 1 + i)
  if (found.some((n, i) => n !== expected[i])) {
    throw new RevisionError(`the revisions under ${folder} are ${shown(found)}, not ${shown(expected)}`)
  }
  return [FIRST, ...found]
}

/** The latest revision of the task set. */
export function latest(bench: string): number {
  return revisions(bench).at(-1) ?? FIRST
}

/** The task directories `<family>/<task-id>/` directly below `root`, by identifier, and what else
 * is there. Nothing below `root` is passed over. */
function tasksOf(root: string): { found: Map<string, string>; unexpected: string[] } {
  const found = new Map<string, string>()
  const unexpected: string[] = []
  for (const name of entries(root)) {
    const family = join(root, name)
    if (!isDirectory(family) || !(FAMILIES as readonly string[]).includes(name)) {
      unexpected.push(`${family} is not the directory of a family: one of ${familiesShown}`)
      continue
    }
    for (const id of entries(family)) {
      const directory = join(family, id)
      if (!isDirectory(directory) || !isFile(join(directory, TASK_FILE))) {
        unexpected.push(`${directory} is not a task directory: it holds no ${TASK_FILE}`)
        continue
      }
      const before = found.get(id)
      if (before !== undefined) throw new RevisionError(`${directory} and ${before} share an identifier`)
      found.set(id, directory)
    }
  }
  return { found, unexpected }
}

const familyOf = (directory: string): string => directory.split('/').at(-2) ?? ''
const idOf = (directory: string): string => directory.split('/').at(-1) ?? ''

/** The task directories of a revision, ordered by family and identifier. */
export function taskDirectories(bench: string, revision: number): string[] {
  const known = revisions(bench)
  if (!known.includes(revision)) throw new RevisionError(`the task set has no revision ${String(revision)}: it has ${shown(known)}`)
  const { found: tasks, unexpected } = tasksOf(join(bench, TASKS))
  if (unexpected[0] !== undefined) throw new RevisionError(unexpected[0])
  for (let number = FIRST + 1; number <= revision; number++) {
    const { found: changed, unexpected: stray } = tasksOf(join(bench, REVISIONS, String(number)))
    if (changed.size === 0) {
      const beside = stray[0] === undefined ? '' : `; ${stray[0]}`
      throw new RevisionError(`revision ${String(number)} changes no task${beside}`)
    }
    if (stray[0] !== undefined) throw new RevisionError(stray[0])
    for (const [id, directory] of changed) {
      const before = tasks.get(id)
      if (before !== undefined && familyOf(before) !== familyOf(directory)) {
        throw new RevisionError(`${directory} moves the task ${id} to another family`)
      }
      tasks.set(id, directory)
    }
  }
  const key = (d: string): string => `${familyOf(d)}/${idOf(d)}`
  return [...tasks.values()].sort((a, b) => (key(a) < key(b) ? -1 : key(a) > key(b) ? 1 : 0))
}
