// Probes of the TypeScript-ecosystem libraries: can each report a wrong field name, a comparison
// of a number with a string, and a function applied to the wrong type before the expression runs?
// Every claim is an assertion; the program fails if a library behaves otherwise.

import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { Environment } from '@marcbachmann/cel-js'
import * as bufCel from '@bufbuild/cel'
import jsonata from 'jsonata'
import jmespath from 'jmespath'
import * as jmespathCommunity from '@jmespath-community/jmespath'

const data = { steps: { checkout: { output: { status: 'active', lateFee: 0.92 } } } }
const results = []
const record = (library, question, answer) => results.push(`${library}: ${question}: ${answer}`)

// @marcbachmann/cel-js: variables declared with a schema of field types are type-checked.
{
  const env = new Environment().registerVariable({
    name: 'steps',
    schema: { checkout: { output: { status: 'string', lateFee: 'double' } } }
  })
  assert.equal(env.check("steps.checkout.output.status == 'active'").valid, true)
  const misspelt = env.check("steps.checkout.output.stauts == 'active'")
  assert.equal(misspelt.valid, false)
  assert.match(misspelt.error.message, /No such key: stauts/)
  assert.equal(env.check("steps.checkout.output.lateFee > '1'").valid, false)
  assert.equal(env.check("steps.checkout.output.lateFee.startsWith('1')").valid, false)
  record('@marcbachmann/cel-js', 'wrong field name before running', 'yes (schema of field types)')
  record('@marcbachmann/cel-js', 'number compared with string before running', 'yes')
  record('@marcbachmann/cel-js', 'function on the wrong type before running', 'yes')

  // The schema has no notion of an optional field: reading one that is absent passes the check
  // and fails at run time. A dyn field is not checked at all.
  const loose = new Environment().registerVariable({ name: 'input', schema: { note: 'string', x: 'dyn' } })
  assert.equal(loose.check('input.note.size() > 0').valid, true)
  assert.throws(() => loose.evaluate('input.note.size() > 0', { input: {} }), /No such key: note/)
  assert.equal(loose.check('input.x.anything').valid, true)
  record('@marcbachmann/cel-js', 'optional field read without has() before running', 'no; error at run time')
}

// @bufbuild/cel: a checker exists inside the package but is not exported; with plain objects
// the misspelt field is found only when the expression runs.
{
  const exported = JSON.parse(
    readFileSync(new URL('./node_modules/@bufbuild/cel/package.json', import.meta.url))
  ).exports
  assert.deepEqual(Object.keys(exported).sort(), ['.', './ext'])
  assert.equal('check' in bufCel, false)
  const outcome = bufCel.run("steps.checkout.output.stauts == 'active'", data)
  assert.equal(bufCel.isCelError(outcome), true)
  assert.match(outcome.message, /field not found: stauts/)
  record('@bufbuild/cel', 'wrong field name before running', 'no public checker; an error value at run time')
}

// jsonata: no checker; a misspelt name evaluates to nothing. The parsed tree has positions, so a
// names-only check like the Python adapter's is possible.
{
  const expr = jsonata("steps.checkout.output.stauts = 'active'")
  assert.equal(await expr.evaluate(data), false)
  const tree = expr.ast()
  assert.equal(tree.lhs.type, 'path')
  assert.equal(tree.lhs.steps[3].value, 'stauts')
  assert.equal(typeof tree.lhs.steps[3].position, 'number')
  record('jsonata', 'wrong field name before running', 'no checker; names-only check feasible on ast() with positions')
}

// jmespath: no checker; a misspelt name evaluates to null. compile() gives a tree without
// positions.
{
  assert.equal(jmespath.search(data, "steps.checkout.output.stauts == 'active'"), false)
  const tree = jmespath.compile('steps.checkout.output.stauts')
  assert.equal(tree.type, 'Subexpression')
  assert.equal(JSON.stringify(tree).includes('position'), false)
  record('jmespath', 'wrong field name before running', 'no checker; names-only check feasible on compile(), no positions')
}

// @jmespath-community/jmespath: the community dialect adds arithmetic, the root reference and
// let, which the original library lacks; still no checker.
{
  const doc = { input: { a: 2, min: 2, items: [{ p: 1, s: 'a' }, { p: 3, s: 'b' }] } }
  assert.equal(jmespathCommunity.search(doc, 'input.a * `3`'), 6)
  assert.deepEqual(jmespathCommunity.search(doc, 'input.items[?p > $.input.min].s'), ['b'])
  assert.equal(jmespathCommunity.search(data, "steps.checkout.output.stauts == 'active'"), false)
  record('@jmespath-community/jmespath', 'wrong field name before running', 'no checker; dialect has arithmetic and $')
}

for (const line of results) console.log(line)
console.log('PASS  typescript probe')
