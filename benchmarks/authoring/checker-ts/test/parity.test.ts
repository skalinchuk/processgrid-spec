// Parity with the Python prototype of the expression spike: on every static case of its test
// tables and intents, and on every misspelt name derived from the intents, the TypeScript
// checker reports exactly the diagnostics the prototype reports, member for member, and the
// same type. The fixture is written by scripts/export-parity.py.

import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { describe, test } from 'node:test'
import { patternProblem } from '../src/cel/regex-subset.ts'
import { run, type Parity, type ParityCase } from './parity-lib.ts'

const fixture = JSON.parse(readFileSync(new URL('./fixtures/parity.json', import.meta.url), 'utf8')) as Parity

// Where the TypeScript checker deliberately differs from the prototype, and why.
const DIVERGENCES: Record<string, string> = {
  // The profile adopts lowerAscii and upperAscii from the strings extension; the prototype
  // predates that and says that the profile has no case conversion.
  'cel ${ input.id.toLowerCase() }': 'names lowerAscii() as the counterpart, with a replacement',
  // The prototype does not follow a slice through `[:2]`; the library's tree makes it plain.
  'jmespath input.items[:2].suk': 'follows the slice and reports the misspelt name',
  // The prototype does not follow the root reference `$$`; it is the document of the scopes.
  'jsonata $count(input.readings[value > $$.state.limti])': 'follows $$ and reports the misspelt name',
  'jsonata [input.items[priceCents >= $$.input.minPriceCenst].sku]': 'follows $$ and reports the misspelt name'
}

const key = (c: ParityCase): string => `${c.language} ${c.text}`

describe('parity with the Python prototype', () => {
  for (const c of fixture.cases) {
    const name = `${c.origin}: ${c.language} ${c.text}`
    if (key(c) in DIVERGENCES) {
      test(`${name} (deliberate divergence)`, () => {
        assert.notDeepEqual(run(fixture, c).diagnostics, c.diagnostics)
      })
      continue
    }
    test(name, () => {
      const found = run(fixture, c)
      assert.deepEqual(JSON.parse(JSON.stringify(found.diagnostics)), c.diagnostics)
      assert.equal(found.type, c.type)
    })
  }

  test('every divergence is in the fixture', () => {
    const keys = new Set(fixture.cases.map(key))
    for (const divergence of Object.keys(DIVERGENCES)) assert.ok(keys.has(divergence), divergence)
  })

  test('the fixture covers the tables, the mistakes and the misspelt names of every language', () => {
    const origins = new Set(fixture.cases.map((c) => c.origin.replace(/^intent .*?(, misspelt)?$/, 'intent$1')))
    for (const origin of ['cel value table', 'cel type errors', 'mistakes catalogue', 'unions', 'paths', 'schema mapping', 'adapters misspelt', 'intent', 'intent, misspelt']) {
      assert.ok(origins.has(origin), origin)
    }
    for (const language of ['cel', 'jsonata', 'jmespath']) {
      const misspelt = fixture.cases.filter((c) => c.language === language && c.origin.endsWith('misspelt'))
      assert.ok(misspelt.length >= 20, `${language}: ${String(misspelt.length)} misspelt cases`)
    }
    assert.ok(fixture.cases.length >= 800)
  })
})

describe('the portable subset of regular expressions', () => {
  for (const { pattern, problem } of (fixture as Parity & { patterns: { pattern: string; problem: string | null }[] }).patterns) {
    test(JSON.stringify(pattern), () => {
      assert.equal(patternProblem(pattern), problem)
    })
  }
})
