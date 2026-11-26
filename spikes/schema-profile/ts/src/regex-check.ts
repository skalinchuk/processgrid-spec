/**
 * Match strings against ECMA-262 regular expressions, for the differential test of the
 * portable regular-expression subset.
 *
 * Reads JSON from standard input: [{"pattern": string, "flags": string, "inputs": string[]}]
 * and writes one array per entry: for each input, true, false, or "error" when the
 * pattern does not compile with the flags.
 */
import { readFileSync } from "node:fs";

interface Entry {
  pattern: string;
  flags: string;
  inputs: string[];
}

type Outcome = boolean | "error";

function run(entry: Entry): Outcome[] {
  let regex: RegExp;
  try {
    regex = new RegExp(entry.pattern, entry.flags);
  } catch {
    return entry.inputs.map((): Outcome => "error");
  }
  return entry.inputs.map((input): Outcome => regex.test(input));
}

const entries = JSON.parse(readFileSync(0, "utf-8")) as Entry[];
process.stdout.write(`${JSON.stringify(entries.map(run))}\n`);
