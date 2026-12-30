import { describe, expect, test } from 'vitest'
import { validate } from '../../src/api/client'
import schemas from '../../src/api/generated/schemas.json'
import { createValidator } from '../../src/api/validator'
import { contract, example } from './support'

const one = (schema: unknown) => {
  const check = createValidator({ Subject: schema })
  return (value: unknown) => check('Subject', value)
}

test('the generated schemas are those of the contract', () => {
  expect(schemas).toEqual(contract.components.schemas)
})

test.each([
  ['InvestigationCommand', 'q-001-request'],
  ['Accepted', 'q-001-accepted'],
  ['Investigation', 'q-001-completed'],
  ['Investigation', 'q-001-missing-stop'],
  ['Investigation', 'q-001-partial'],
  ['Investigation', 'q-001-needs-clarification'],
  ['Investigation', 'q-001-failed'],
  ['Investigation', 'q-001-cancelled'],
  ['Investigation', 'f02-partial'],
  ['Investigation', 'f03-completed'],
  ['Investigation', 'f04-completed'],
  ['Investigation', 'f05-violation'],
  ['InstrumentList', 'market-instruments'],
  ['Candles', 'market-candles'],
  ['Candles', 'market-candles-empty'],
  ['Candles', 'market-candles-unavailable'],
  ['Error', 'market-candles-422'],
  ['Error', 'q-001-denied-404'],
  ['Error', 'error-409'],
  ['Error', 'error-429'],
  ['Error', 'validation-422'],
])('%s accepts %s', (schema, name) => {
  expect(validate(schema, example(name))).toBeNull()
})

test('the compact report is readable as CompactReport but is not a full response', () => {
  const compact = contract.components.examples.CompactReport!.value
  expect(validate('CompactReport', compact)).toBeNull()
  expect(validate('Investigation', compact)).toEqual({ path: 'workflow_results', rule: 'required' })
})

describe('schemas it cannot fully enforce', () => {
  test.each([
    ['an unknown keyword', { type: 'number' }],
    ['a list of types', { type: ['string', 'null'] }],
    ['multipleOf', { type: 'integer', multipleOf: 2 }],
    ['allOf', { allOf: [{ type: 'string' }] }],
    ['an unknown format', { type: 'string', format: 'uuid' }],
    ['a date without a pattern', { type: 'string', format: 'date' }],
    ['an invalid pattern', { type: 'string', pattern: '(' }],
    ['open objects by schema', { type: 'object', properties: {}, additionalProperties: { type: 'string' } }],
    ['a structured const', { const: {} }],
    ['uniqueItems on objects', { type: 'array', items: { type: 'object' }, uniqueItems: true }],
    ['a required key without a schema', { type: 'object', properties: {}, required: ['a'] }],
    ['a boolean schema', true],
    ['a missing reference', { $ref: '#/components/schemas/Absent' }],
    ['an inherited reference', { $ref: '#/components/schemas/constructor' }],
    ['a remote reference', { $ref: 'https://example.com/schema' }],
    ['oneOf without a discriminator', { oneOf: [{ type: 'string' }] }],
  ])('refuses %s', (_, schema) => {
    expect(() => one(schema)).toThrow(/schema|expression/i)
  })

  test('looks everywhere, not only at the schemas in use', () => {
    const nested = { type: 'object', properties: { a: { anyOf: [{ type: 'array', items: { contains: {} } }] } } }
    expect(() => createValidator({ Used: { type: 'string' }, Unused: nested })).toThrow('contains')
  })

  test('refuses a tag that leads to a branch with another tag', () => {
    const branch = (tag: string) => ({ type: 'object', properties: { kind: { const: tag } }, required: ['kind'] })
    const subject = (mapping: Record<string, string>) => ({
      A: branch('a'),
      B: branch('b'),
      Subject: {
        oneOf: [{ $ref: '#/components/schemas/A' }, { $ref: '#/components/schemas/B' }],
        discriminator: { propertyName: 'kind', mapping },
      },
    })
    const [a, b] = ['#/components/schemas/A', '#/components/schemas/B'] as const
    expect(createValidator(subject({ a, b }))('Subject', { kind: 'b' })).toBeNull()
    expect(() => createValidator(subject({ a: b, b: a }))).toThrow('discriminator')
    expect(() => createValidator(subject({ a }))).toThrow('oneOf')
  })
})

describe('values', () => {
  test.each([
    ['minimum', { type: 'integer', minimum: 2 }, 2, 1],
    ['maximum', { type: 'integer', maximum: 2 }, 2, 3],
    ['exclusiveMinimum', { type: 'integer', exclusiveMinimum: 2 }, 3, 2],
    ['minItems', { type: 'array', minItems: 1 }, [0], []],
    ['maxItems', { type: 'array', maxItems: 1 }, [0], [0, 0]],
    ['minProperties', { type: 'object', minProperties: 1 }, { a: 0 }, {}],
    ['pattern', { type: 'string', pattern: '^.$' }, '😀', '😀😀'],
    ['type', { type: 'integer' }, 2 ** 53 - 1, 2 ** 53],
    ['const', { const: false }, false, 0],
    ['enum', { enum: ['0', null] }, null, 0],
  ])('%s', (rule, schema, good, bad) => {
    expect(one(schema)(good)).toBeNull()
    expect(one(schema)(bad)).toEqual({ path: 'body', rule })
  })

  test('the length is checked before the pattern, which may be slow on long text', () => {
    const check = one({ type: 'string', maxLength: 3, pattern: '^a+$' })
    expect(check('bbbb')).toMatchObject({ rule: 'maxLength' })
    expect(check('bbb')).toMatchObject({ rule: 'pattern' })
  })

  test('a question may hold 4,000 characters outside the basic plane', () => {
    expect(validate('InvestigationCommand', { question: '😀'.repeat(4000) })).toBeNull()
    expect(validate('InvestigationCommand', { question: '😀'.repeat(4001) })).toEqual({ path: 'question', rule: 'maxLength' })
  })

  test.each([['code', 64], ['message', 500]])('an error %s may hold %i characters outside the basic plane', (key, limit) => {
    const error = example('error-409')
    expect(validate('Error', { ...error, [key]: '😀'.repeat(limit) })).toBeNull()
    expect(validate('Error', { ...error, [key]: '😀'.repeat(limit + 1) })).toEqual({ path: key, rule: 'maxLength' })
  })

  test('text must be valid Unicode', () => {
    const check = one({ type: 'string' })
    for (const good of ['', '😀', 'दाम', '\ud83d\ude00', '\ufffd', '\ufeff']) expect(check(good)).toBeNull()
    for (const bad of ['\ud83d', '\ude00', '\ude00\ud83d', 'a\ud83d😀']) expect(check(bad)).toEqual({ path: 'body', rule: 'surrogate' })
  })

  test('lengths count code points', () => {
    const check = one({ type: 'string', minLength: 2, maxLength: 3 })
    expect(check('😀😀😀')).toBeNull()
    expect(check('😀')).toMatchObject({ rule: 'minLength' })
    expect(check('😀😀😀😀')).toMatchObject({ rule: 'maxLength' })
  })

  test.each([
    ['2028-02-29', null],
    ['2026-02-29', 'format'],
    ['2026-02-30', 'format'],
    ['2026-13-01', 'format'],
    ['0000-01-01', 'format'],
    ['26-01-01', 'pattern'],
  ])('date %s', (value, rule) => {
    const check = one({ type: 'string', format: 'date', pattern: '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' })
    expect(check(value)?.rule ?? null).toBe(rule)
  })

  test.each(['2026-02-30T10:00:00Z', '2026-12-15T25:00:00Z', '2026-12-15T10:00:00'])('refuses the instant %s', (to) => {
    expect(validate('Advance', { expected_revision: 1, to })).toMatchObject({ path: 'to' })
  })

  test.each([0, -1, 1.5, 2 ** 53, 1e300, '1', null, true])('refuses the revision %s', (expected_revision) => {
    expect(validate('Advance', { expected_revision, to: '2026-12-15T15:30:00+05:30' })).toMatchObject({
      path: 'expected_revision',
    })
  })

  test('money is a decimal string and never a number', () => {
    const report = example('q-001-completed')
    report.findings[0].inr = -4500
    expect(validate('Investigation', report)).toEqual({ path: 'findings[0]', rule: 'anyOf' })
  })

  test('null, absent and zero stay different', () => {
    const report = example('q-001-missing-stop')
    const plan = report.sources[2].details
    delete plan.stop
    expect(validate('Investigation', report)).not.toBeNull()
    expect(validate('Error', { ...example('error-409'), fields: null })).toEqual({ path: 'fields', rule: 'type' })
    expect(validate('Login', { login: 'a', password: '' })).toEqual({ path: 'password', rule: 'minLength' })
    expect(validate('Fraction', { numerator: 0, denominator: 1 })).toBeNull()
  })

  test('duplicates are refused where the contract asks for unique items', () => {
    expect(validate('InvestigationCommand', { workflows: ['F01', 'F01'] })).toEqual({ path: 'workflows', rule: 'uniqueItems' })
  })

  test.each(['{"__proto__":{"admin":true}}', '{"constructor":1}', '{"secret-key":1}'])('refuses the unknown key in %s', (extra) => {
    const value = { ...JSON.parse('{"status":"ready"}') }
    const text = JSON.stringify(value).replace('}', `,${extra.slice(1)}`)
    expect(validate('Health', JSON.parse(text))).toEqual({ path: 'body', rule: 'additionalProperties' })
    expect(({} as Record<string, unknown>).admin).toBeUndefined()
  })

  test.each(['constructor', '__proto__', 'toString'])('an inherited name %s is not a tag', (event) => {
    expect(validate('Event', { id: 1, event, data: {} })).toEqual({ path: 'body', rule: 'discriminator' })
  })

  test('an inherited property does not satisfy a required one', () => {
    expect(validate('Health', Object.create({ status: 'ready' }))).toEqual({ path: 'status', rule: 'required' })
  })

  test('deep and huge input ends quickly', () => {
    const check = one({ type: 'object', properties: { next: { $ref: '#/components/schemas/Subject' } } })
    let deep: unknown = {}
    for (let i = 0; i < 100_000; i += 1) deep = { next: deep }
    expect(check(deep)).toMatchObject({ rule: 'depth' })
    expect(validate('InvestigationCommand', { trade_ids: Array(1_000_000).fill(1) })).toMatchObject({ rule: 'maxItems' })
  })
})
