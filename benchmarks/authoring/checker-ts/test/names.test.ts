// The names-only checks of JSONata and JMESPath, beyond the cases they share with the Python
// prototype: what each follows, and what escapes it.

import assert from 'node:assert/strict'
import { describe, test } from 'node:test'
import type { Json } from '../src/diagnostics.ts'
import * as jmespath from '../src/jmespath.ts'
import * as jsonata from '../src/jsonata.ts'

const closed = (properties: Record<string, Json>): Json => ({
  type: 'object',
  properties,
  required: Object.keys(properties),
  additionalProperties: false
})
const ITEM = closed({ sku: { type: 'string' }, priceCents: { type: 'integer' } })
const SCHEMAS: Record<string, Json> = {
  input: closed({
    items: { type: 'array', items: ITEM },
    status: { type: 'string', enum: ['open', 'closed'] },
    closedAt: { type: ['string', 'null'] },
    lots: { type: 'object', additionalProperties: closed({ qty: { type: 'integer' } }) },
    payment: {
      anyOf: [
        closed({ method: { type: 'string', const: 'card' }, last4: { type: 'string' } }),
        closed({ method: { type: 'string', const: 'bank' }, iban: { type: 'string' } })
      ]
    }
  })
}

const actual = (found: { actual?: Json }[]): (Json | undefined)[] => found.map((d) => d.actual)

describe('JSONata', () => {
  const reported: [string, string][] = [
    ['input.items^(priceCent).sku', 'priceCent'],
    ['input.items^(>priceCents).skuu', 'skuu'],
    ['input.items{sku: priceCent}', 'priceCent'],
    ['input.items.{"s": skuu}', 'skuu'],
    ['input.payment.ibna', 'ibna'],
    ['input.status.x', 'x'],
    ['$.inptu.status', 'inptu'],
    ['-input.items[0].priceCnts', 'priceCnts'],
    ['input.closedAt.x', 'x'],
    ['$$.input.items.wrong', 'wrong']
  ]
  for (const [text, name] of reported) test(`reports ${name} in ${text}`, () => assert.deepEqual(actual(jsonata.checkNames(text, SCHEMAS)), [name]))

  const clean = [
    "input.payment.method = 'bank' ? input.payment.iban : input.payment.last4",
    'input.lots.anything.qty',
    "$sum(input.items.priceCents) > 0 and input.status = 'open'",
    'input.items[priceCents > 1 and sku != ""].sku',
    'input.items.*.wrong',
    'input.items.**.wrong'
  ]
  for (const text of clean) test(`no diagnostic on ${text}`, () => assert.deepEqual(jsonata.checkNames(text, SCHEMAS), []))

  test('a parse error is reported', () => {
    assert.deepEqual(jsonata.checkNames('input.(', SCHEMAS).map((d) => d.code), ['PGX001'])
  })
})

describe('JMESPath', () => {
  const reported: [string, string][] = [
    ['input.items[0:2].skuu', 'skuu'],
    ['input.items[].skuu', 'skuu'],
    ['max_by(input.items, &priceCent).sku', 'priceCent'],
    ['[input.status, input.stauts]', 'stauts'],
    ['input.payment.ibna', 'ibna'],
    ['input.lots.anything.qtty', 'qtty'],
    ['input.items | [0].skuu', 'skuu']
  ]
  for (const [text, name] of reported) test(`reports ${name} in ${text}`, () => assert.deepEqual(actual(jmespath.checkNames(text, SCHEMAS)), [name]))

  const clean = ['input.lots.*.wrong', 'input.items[*].sku', "input.status == 'open' && !input.closedAt", 'not_null(input.closedAt, `"open"`)']
  for (const text of clean) test(`no diagnostic on ${text}`, () => assert.deepEqual(jmespath.checkNames(text, SCHEMAS), []))

  test('a name that occurs again is located at its own occurrence', () => {
    const [found] = jmespath.checkNames('{sku: input.items[0].sku, x: input.items[0].skuu}', SCHEMAS)
    assert.equal(found?.start, '{sku: input.items[0].sku, x: input.items[0].'.length)
  })

  test('a parse error is reported', () => {
    assert.deepEqual(jmespath.checkNames('input.[', SCHEMAS).map((d) => d.code), ['PGX001'])
  })
})

describe('the root reference of JSONata', () => {
  test('a misspelt name after $$ is reported, in a predicate and in a lambda', () => {
    for (const [text, name] of [
      ['[input.items[priceCents >= $$.input.minimumCent]]', 'minimumCent'],
      ['$count(input.items[$not(sku in $$.input.skuz)])', 'skuz'],
      ['$map(input.items, function($i) { $$.inptu })', 'inptu']
    ] as const) {
      const found = jsonata.checkNames(text, { ...SCHEMAS, input: { ...(SCHEMAS.input as object), properties: { ...((SCHEMAS.input as { properties: object }).properties), minimumCents: { type: 'integer' }, skus: { type: 'array', items: { type: 'string' } } } } })
      assert.deepEqual(actual(found), [name], text)
    }
  })

  test('a correct name after $$ is accepted', () => {
    assert.deepEqual(jsonata.checkNames('input.items[priceCents > 0 and $$.input.status = "open"].sku', SCHEMAS), [])
  })
})
