// What the TypeScript checker does beyond the prototype, by the profile: the adopted extension
// functions, the mapping of nullable schemas, and the details of literals and templates.

import assert from 'node:assert/strict'
import { describe, test } from 'node:test'
import * as cel from '../src/cel/api.ts'
import { ParseError, parse } from '../src/cel/parser.ts'
import * as t from '../src/cel/types.ts'
import { parseDuration, parseTimestamp } from '../src/cel/values.ts'
import { closest, pyRepr, type Json } from '../src/diagnostics.ts'

const closed = (properties: Record<string, Json>, required: string[] = Object.keys(properties)): Json => ({
  type: 'object',
  properties,
  required,
  additionalProperties: false
})

const SCHEMAS: Record<string, Json> = {
  input: closed({
    name: { type: 'string' },
    status: { type: 'string', enum: ['open', 'closed'] },
    counts: { type: 'array', items: { type: 'integer' } },
    weights: { type: 'array', items: { type: 'number' } },
    a: { type: 'integer' },
    b: { type: 'integer' },
    x: { type: 'number' },
    maybe: { type: ['integer', 'null'] }
  })
}

const codes = (text: string, schemas: Record<string, Json> = SCHEMAS): string[] =>
  cel.check(text, schemas).diagnostics.map((d) => d.code)
const typeOf = (text: string, schemas: Record<string, Json> = SCHEMAS): string => {
  const checked = cel.check(text, schemas)
  assert.deepEqual(checked.diagnostics, [], text)
  return t.name(checked.type)
}

describe('the functions of the extension libraries', () => {
  const cases: [string, string][] = [
    ['input.name.lowerAscii()', 'string'],
    ['input.status.upperAscii() == "OPEN"', 'bool'],
    ['input.counts.slice(0, 2)', 'list(int)'],
    ['input.counts.distinct()', 'list(int)'],
    ['[2, 1, 2].distinct()', 'list(int)'],
    ['math.greatest(input.a, input.b)', 'int'],
    ['math.least(input.x, 1.5)', 'double'],
    ['math.greatest(input.counts)', 'int'],
    ['math.least(input.weights)', 'double'],
    ['input.maybe != null ? math.greatest(input.maybe, 0) : 0', 'int']
  ]
  for (const [text, type] of cases) test(text, () => assert.equal(typeOf(text), type))

  const errors: [string, string][] = [
    ['input.a.lowerAscii()', 'PGX204'],
    ['input.name.lowerAscii(1)', 'PGX204'],
    ['input.counts.slice(0, 1.0)', 'PGX204'],
    ['input.name.slice(0, 1)', 'PGX204'],
    ['input.name.distinct()', 'PGX204'],
    ['math.greatest(input.a, input.x)', 'PGX115'],
    ['math.greatest(input.name)', 'PGX204'],
    ['math.greatest()', 'PGX204'],
    ['math.greatest([])', 'PGX204'],
    ['math.abs(input.a)', 'PGX204'],
    ['math.gretest(input.a)', 'PGX204'],
    ['math.greatest(input.maybe)', 'PGX206'],
    ['math', 'PGX201'],
    ['input.counts.map(math, math)', 'PGX211'],
    ['input.name.toUpperCase()', 'PGX111']
  ]
  for (const [text, code] of errors) test(`${text} is ${code}`, () => assert.deepEqual(codes(text).slice(0, 1), [code]))

  test('a JavaScript case conversion names the extension function', () => {
    const [found] = cel.checkManifestString('${ input.name.toUpperCase() }', SCHEMAS).diagnostics
    assert.equal(found?.replacement, '${ input.name.upperAscii() }')
  })

  test('a misspelt member of math is suggested', () => {
    const [found] = cel.check('math.gretest(input.a)', SCHEMAS).diagnostics
    assert.equal(found?.fix, "Replace 'gretest' with 'greatest'.")
  })
})

describe('the mapping of nullable schemas, by the profile', () => {
  const mapped: [Json, string][] = [
    [{ type: ['string', 'null'] }, 'string?'],
    [{ type: ['null', 'integer'] }, 'int?'],
    [{ type: ['string', 'null'], enum: ['a', null] }, 'string?'],
    [{ type: ['string', 'null'], enum: ['a', 'b'] }, 'string'],
    [{ type: ['string', 'null'], const: 'a' }, 'string'],
    [{ type: ['string', 'null'], enum: [null] }, 'null'],
    [{ anyOf: [{ type: 'integer' }, { type: 'null', description: 'Not known.' }] }, 'int?'],
    [{ oneOf: [{ type: 'null' }, { type: 'array', items: { type: 'string' } }] }, 'list(string)?'],
    [
      {
        anyOf: [
          closed({ kind: { type: 'string', const: 'a' } }),
          closed({ kind: { type: 'string', const: 'b' } }),
          { type: 'null' }
        ]
      },
      'union(kind: a|b)?'
    ],
    [{ anyOf: [{ type: 'null' }, { type: 'null' }] }, 'untyped'],
    [{ anyOf: [{ type: 'null', minimum: 1 }, { type: 'string' }] }, 'untyped'],
    [{ anyOf: [{ type: 'string' }, { type: 'integer' }, { type: 'null' }] }, 'untyped'],
    [{ type: ['string', 'integer'] }, 'untyped'],
    [{ type: 'object', properties: { a: { type: 'string' } }, additionalProperties: { type: 'string' } }, 'untyped'],
    [{ type: 'object', additionalProperties: 'yes' }, 'untyped'],
    [{ type: 'object', properties: [] }, 'untyped'],
    [{ type: 'object', additionalProperties: { type: 'integer' } }, 'map(string, int)'],
    [{ type: 'object' }, 'object(...)'],
    [{ oneOf: [] }, 'untyped'],
    [true, 'untyped'],
    [{ $ref: '#/$defs/missing' }, 'untyped'],
    [{ $ref: 'other.json' }, 'untyped'],
    [{ $defs: { n: { type: 'integer' } }, $ref: '#/$defs/n' }, 'int'],
    [
      { $defs: { node: { type: 'object', properties: { next: { $ref: '#/$defs/node' } }, additionalProperties: false } }, $ref: '#/$defs/node' },
      'object(next?: untyped)'
    ]
  ]
  for (const [schema, type] of mapped) test(JSON.stringify(schema), () => assert.equal(t.name(t.fromSchema(schema)), type))

  test('a nullable union is narrowed by a null test and then by its tag', () => {
    const schemas = {
      input: {
        anyOf: [
          closed({ kind: { type: 'string', const: 'a' }, n: { type: 'integer' } }),
          closed({ kind: { type: 'string', const: 'b' } }),
          { type: 'null' }
        ]
      }
    }
    assert.equal(typeOf("input != null && input.kind == 'a' ? input.n : 0", schemas), 'int')
    assert.deepEqual(codes('input.kind', schemas), ['PGX206'])
  })

  test('the detailed name of a type lists the strings of an enumeration', () => {
    assert.equal(t.detailedName(t.fromSchema({ type: 'array', items: { type: ['string', 'null'], enum: ['b', "it's", null] } })), `list(enum('b', "it's")?)`)
    assert.equal(t.detailedName(t.INT), 'int')
  })

  test('types are compared structurally', () => {
    const union = t.fromSchema({ anyOf: [closed({ kind: { type: 'string', const: 'a' } }), closed({ kind: { type: 'string', const: 'b' } })] })
    assert.ok(t.equal(union, t.fromSchema({ anyOf: [closed({ kind: { type: 'string', const: 'a' } }), closed({ kind: { type: 'string', const: 'b' } })] })))
    assert.ok(!t.equal(union, t.INT))
    assert.ok(t.equal({ k: 'untyped', pointer: '/a' }, { k: 'untyped', pointer: '/a' }))
    assert.ok(!t.equal(t.objectOf([['a', { type: t.INT, required: true }]]), t.objectOf([['a', { type: t.INT, required: false }]])))
    assert.equal(t.join(t.fromSchema({ type: 'object', additionalProperties: { type: 'integer' } }), t.fromSchema({ type: 'object', additionalProperties: { type: 'string' } })), null)
    assert.equal(t.name(t.join(t.NULL, { k: 'nullable', inner: t.INT }) ?? t.ERROR), 'int?')
  })
})

describe('literals, limits and templates', () => {
  test('timestamps', () => {
    assert.equal(parseTimestamp('1970-01-01T00:00:01Z'), 1_000_000_000n)
    assert.equal(parseTimestamp('1970-01-01T01:00:00+01:00'), 0n)
    assert.equal(parseTimestamp('1969-12-31T23:00:00-01:00'), 0n)
    assert.equal(parseTimestamp('2024-02-29T00:00:00.5Z'), 1709164800_500_000_000n)
    for (const wrong of ['2023-02-29T00:00:00Z', '2026-04-31T00:00:00Z', '2026-13-01T00:00:00Z', '0000-01-01T00:00:00Z', '2026-01-01T24:00:00Z', '2026-01-01T00:60:00Z', '2026-01-01T00:00:60Z', '2026-01-01t00:00:00Z', '0001-01-01T00:00:00+01:00']) {
      assert.equal(parseTimestamp(wrong), null, wrong)
    }
  })

  test('durations', () => {
    assert.equal(parseDuration('1h30m'), 5_400_000_000_000n)
    assert.equal(parseDuration('-1.5h'), -5_400_000_000_000n)
    assert.equal(parseDuration('1.25s500ms'), 1_750_000_000n)
    assert.equal(parseDuration('.5us1ns'), 501n)
    assert.equal(parseDuration('0'), 0n)
    for (const wrong of ['', '-', '1d', '1', '2 days', '315576000001s']) assert.equal(parseDuration(wrong), null, wrong)
  })

  test('the limits of length and depth', () => {
    assert.throws(() => parse('1 + '.repeat(1024) + '1'), (e: unknown) => e instanceof ParseError && e.diagnostic.code === 'PGX005')
    assert.throws(() => parse('['.repeat(33) + ']'.repeat(33)), (e: unknown) => e instanceof ParseError && e.diagnostic.code === 'PGX005')
    assert.doesNotThrow(() => parse('('.repeat(30) + '1' + ')'.repeat(30)))
  })

  test('offsets count code points', () => {
    const [found] = cel.checkManifestString("😀 ${ '😀' + input.nmae }", SCHEMAS).diagnostics
    assert.ok(found)
    assert.equal(found.start, Array.from("😀 ${ '😀' + input.").length)
    assert.equal(found.replacement, "😀 ${ '😀' + input.name }")
  })

  test('a template takes only values that become text', () => {
    assert.deepEqual(cel.checkManifestString('Counts ${ input.counts }', SCHEMAS).diagnostics.map((d) => d.code), ['PGX216'])
    assert.deepEqual(cel.checkManifestString('Status ${ input.status } of ${ input.name }', SCHEMAS).diagnostics, [])
    const literal = cel.checkManifestString('No expression here', SCHEMAS)
    assert.ok(literal.literal)
  })

  test('helpers', () => {
    assert.equal(pyRepr("a'b"), `"a'b"`)
    assert.equal(pyRepr('a\'"\\\n\r\t\u0001'), `'a\\'"\\\\\\n\\r\\t\\x01'`)
    assert.equal(closest('ab', ['xyz']), null)
    assert.equal(closest('stauts', ['status', 'state']), 'status')
  })

  test('only errors of its own are thrown by the parser and the checker', () => {
    assert.deepEqual(codes('input.name.matches(\'[a-\')'), ['PGX212'])
    assert.deepEqual(codes("timestamp('2026-02-30T00:00:00Z')"), ['PGX218'])
  })
})
