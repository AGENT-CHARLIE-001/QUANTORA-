import { afterEach, describe, expect, test, vi } from 'vitest'
import { DEFAULT_TIMEOUT_MS, HEADER_PATTERNS, MAX_RESPONSE_BYTES } from '../../src/api/client'
import type { OperationId, Schemas } from '../../src/api/operations'
import { OPERATIONS } from '../../src/api/operations'
import { connect, contract, events, example, failure, json, KEY, ORIGIN, streamed, TOKEN } from './support'

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const path = { id: 'inv_001' }
const order = { header: { 'Idempotency-Key': KEY }, body: { preview_id: 'pv_007', confirmed: true } } as const
const advance = {
  header: { 'Idempotency-Key': KEY },
  body: { expected_revision: 8, to: '2026-12-15T15:30:00+05:30' },
}
const receipt = {
  order_id: 'ord_008', trade_id: 'trd_008', fill_id: 'fill_008', status: 'filled', simulated: true,
  quantity: 100, price: '200.00', cash_after: '80000.00', account_revision: 8,
}
const config: Schemas['RuleConfig'] = {
  max_risk: '1000.00', max_projected_daily_loss: '3000.00', max_entries: 5, max_exposure_pct: '25.00',
  earliest_entry_ist: '09:30', require_above_sma20: false,
}
const portfolio = {
  account_id: 'acct_demo', account_revision: 7, dataset_id: 'fixture-v1', as_of: '2026-12-15T10:00:00+05:30',
  replay_at: '2026-12-15T10:00:00+05:30', simulated: true, cash: '100000.00', realised_gross_pnl: '0.00',
  unrealised_gross_pnl: '0.00', equity: '100000.00', positions: [], missing_marks: [],
}
const candles = {
  instrument_id: 'sim_abc', interval: '1d', from_date: '2026-12-10', to_date: '2026-12-15',
  as_of: '2026-12-15T12:00:00+05:30',
} as const

/** One call to every operation, with a reply that matches the contract. */
const exchanges: { [Id in OperationId]: { options?: object; reply: unknown; url: string } } = {
  getHealth: { reply: { status: 'ready' }, url: '/api/v1/health' },
  createToken: {
    options: { body: { login: 'demo-learner', password: 'synthetic' } },
    reply: { access_token: 'synthetic', token_type: 'Bearer', expires_in: 900 },
    url: '/api/v1/auth/token',
  },
  getPortfolio: {
    options: { query: { as_of: '2026-12-15T10:00:00+05:30' } },
    reply: portfolio,
    url: '/api/v1/portfolio?as_of=2026-12-15T10%3A00%3A00%2B05%3A30',
  },
  listTrades: {
    options: { query: { symbol: 'M&M', segment: undefined, limit: 25 } },
    reply: { items: [], next_cursor: null },
    url: '/api/v1/trades?symbol=M%26M&limit=25',
  },
  listInstruments: {
    options: { query: { symbol_prefix: 'A&' } },
    reply: example('market-instruments'),
    url: '/api/v1/market/instruments?symbol_prefix=A%26',
  },
  listCandles: {
    options: { query: candles },
    reply: example('market-candles'),
    url:
      '/api/v1/market/candles?instrument_id=sim_abc&interval=1d&from_date=2026-12-10&to_date=2026-12-15' +
      '&as_of=2026-12-15T12%3A00%3A00%2B05%3A30',
  },
  createRuleVersion: {
    options: { body: { expected_version: 1, effective_at: '2026-12-16T09:15:00+05:30', config } },
    reply: { rule_id: 'rule_1', version: 2, effective_at: '2026-12-16T09:15:00+05:30', config },
    url: '/api/v1/rules',
  },
  createPaperPreview: {
    options: { body: { instrument_id: 'sim_abc', segment: 'intraday', side: 'buy', quantity: 100, stop: '190.00' } },
    reply: {
      status: 'compliant', preview_id: 'pv_007', expires_at: '2026-12-23T08:01:00Z', replay_at: '2026-12-15T10:00:00+05:30',
      quote: { id: 'q7', price: '200.00', source: 'fixture-v1', at: '2026-12-15T10:00:00+05:30' }, rule_version: 1,
      checks: [
        { rule: 'planned_risk', actual: '1000.00', threshold: '1000.00', state: 'pass' },
        { rule: 'daily_entries', actual: 1, threshold: 5, state: 'pass' },
      ],
      evidence: ['q7'],
    },
    url: '/api/v1/paper/previews',
  },
  createPaperOrder: { options: order, reply: receipt, url: '/api/v1/paper/orders' },
  advancePaperClock: {
    options: advance,
    reply: { replay_at: '2026-12-15T15:30:00+05:30', account_revision: 9, auto_closed_trade_ids: [], unresolved_trade_ids: [] },
    url: '/api/v1/paper/advance',
  },
  createInvestigation: {
    options: { body: example('q-001-request') }, reply: example('q-001-accepted'), url: '/api/v1/investigations',
  },
  getInvestigation: { options: { path }, reply: example('q-001-completed'), url: '/api/v1/investigations/inv_001' },
  streamInvestigationEvents: { options: { path }, reply: null, url: '/api/v1/investigations/inv_001/events' },
  clarifyInvestigation: {
    options: { path, body: { expected_revision: 4, field: 'trade_id', value: 'Q-001' } },
    reply: { ...example('q-001-accepted'), revision: 5 },
    url: '/api/v1/investigations/inv_001/clarify',
  },
  cancelInvestigation: {
    options: { path },
    reply: { investigation_id: 'inv_001', revision: 4, status: 'cancelled' },
    url: '/api/v1/investigations/inv_001/cancel',
  },
}

const inContract = Object.entries(contract.paths).flatMap(([route, methods]) =>
  Object.entries(methods).map(([method, operation]) => ({ route, method: method.toUpperCase(), ...operation })),
)

describe('every operation in the contract', () => {
  test('there are 15 and the client has exactly those', () => {
    expect(inContract).toHaveLength(15)
    expect(Object.keys(OPERATIONS).sort()).toEqual(inContract.map(({ operationId }) => operationId).sort())
  })

  test.each(inContract)('$operationId is described and sent as the contract says', async (operation) => {
    const id = operation.operationId as OperationId
    const mine = OPERATIONS[id]
    const name = (ref?: { $ref: string }) => ref?.$ref.split('/').at(-1)
    const [status] = Object.keys(operation.responses).filter((code) => code.startsWith('2'))
    const [type, content] = Object.entries(operation.responses[status!]!.content)[0]!
    const header = operation.parameters?.find((parameter) => parameter.in === 'header')
    expect({
      method: mine.method, path: mine.path, success: String(mine.success), request: mine.request, response: mine.response,
      public: mine.public ?? false, stream: mine.stream ?? false, idempotencyKey: mine.idempotencyKey ?? false,
    }).toEqual({
      method: operation.method, path: operation.route, success: status,
      request: name(operation.requestBody?.content['application/json']?.schema),
      response: name(content['x-sse-event-schema'] ?? content.schema),
      public: operation.security.length === 0, stream: type === 'text/event-stream', idempotencyKey: header?.required ?? false,
    })
    if (header) expect(HEADER_PATTERNS[header.name as 'Last-Event-ID'].source).toBe(header.schema.pattern)

    const { options, reply, url } = exchanges[id]
    const { client, calls } = connect(() => (mine.stream ? events(streamed([]).body) : json(reply, mine.success)))
    const result = await client.request(id as 'getHealth', options as object)
    expect(result).toMatchObject({ status: mine.success, requestId: mine.stream ? 'req_s' : 'req_1' })
    if (!mine.stream) expect(result.data).toEqual(reply)
    expect(calls).toHaveLength(1)
    expect(calls[0]!.url).toBe(ORIGIN + url)
    expect(calls[0]!.url.match(/\/api\/v1/g)).toHaveLength(1)
    expect(calls[0]!.init).toMatchObject({ method: operation.method, redirect: 'error', credentials: 'omit', cache: 'no-store' })
    expect(calls[0]!.headers.get('Accept')).toBe(type)
    expect(calls[0]!.headers.get('Authorization')).toBe(mine.public ? null : `Bearer ${TOKEN}`)
    expect(calls[0]!.headers.get('Content-Type')).toBe(mine.request ? 'application/json' : null)
    if (!mine.request) expect(calls[0]!.init.body).toBeUndefined()
  })
})

describe('Q-001', () => {
  const load = async (name: string) => {
    const reply = example(name)
    const { client } = connect(() => json(reply))
    return (await client.request('getInvestigation', { path: { id: reply.investigation_id } })).data as Schemas['Report']
  }

  test('completed amounts are the exact strings the server sent', async () => {
    const report = await load('q-001-completed')
    expect(Object.fromEntries(report.findings.map((finding) => [finding.kind, 'inr' in finding && finding.inr]))).toEqual({
      gross_pnl: '-4500.00', planned_risk: '2000.00', limit_excess: '1000.00', loss_beyond_plan: '2500.00',
    })
    expect(report.workflow_results.F01).toMatchObject({ gross_pnl: '-4500.00', planned_risk: '2000.00', loss_beyond_plan: '2500.00' })
  })

  test('a missing stop keeps the gross amount and leaves the comparisons unavailable', async () => {
    const { findings, workflow_results: results } = await load('q-001-missing-stop')
    expect(findings).toEqual([{ kind: 'gross_pnl', inr: '-4500.00', evidence: ['E1', 'E2'] }])
    expect(results.F01).toMatchObject({ gross_pnl: '-4500.00', planned_risk: { state: 'unavailable' } })
    expect(results.F02).toMatchObject({
      coverage: { numerator: 0, denominator: 1 },
      assessments: [{ state: 'unknown', rules: [{ observed: null, limit_excess: { state: 'unavailable' } }] }],
    })
  })

  test.each([
    ['q-001-failed', 'failed'], ['q-001-partial', 'partial'], ['q-001-cancelled', 'cancelled'],
    ['q-001-needs-clarification', 'needs_clarification'], ['f02-partial', 'partial'], ['f03-completed', 'completed'],
    ['f04-completed', 'completed'], ['f05-violation', 'completed'],
  ])('%s arrives unchanged', async (name, status) => {
    const { client, calls } = connect(() => json(example(name)))
    const { data, traceId } = await client.request('getInvestigation', { path: { id: example(name).investigation_id } })
    expect(calls).toHaveLength(1)
    expect(data).toEqual(example(name))
    expect(data.status).toBe(status)
    expect(traceId).toBe(data.trace_id)
  })
})

describe('market candles', () => {
  const load = async (name: string, query: object = {}) =>
    (await connect(() => json(example(name))).client.request('listCandles', { query: { ...candles, ...query } })).data

  test('bars keep the order and the exact strings of the server, and simulated data says so', async () => {
    const { series, bars } = await load('market-candles')
    expect(series).toMatchObject({ mode: 'offline_replay', provenance: 'synthetic' })
    expect(bars.map(({ at, close }) => [at, close])).toEqual([
      ['2026-12-10T15:30:00+05:30', '1494.00'], ['2026-12-11T15:30:00+05:30', '1478.00'], ['2026-12-14T15:30:00+05:30', '1498.00'],
    ])
  })

  test('an empty range keeps its series, and an unavailable one has none', async () => {
    const empty = await load('market-candles-empty', { from_date: '2026-12-12', to_date: '2026-12-13' })
    expect(empty).toMatchObject({ series: { provenance: 'synthetic' }, bars: [] })
    const day = '2026-11-16'
    const unavailable = await load('market-candles-unavailable', { from_date: day, to_date: day, as_of: `${day}T12:00:00+05:30` })
    expect(unavailable).toMatchObject({ series: null, bars: [] })
  })

  test('no market data is a 404, and a refused date names its field', async () => {
    const read = (body: unknown, status: number) =>
      failure(connect(() => json(body, status)).client.request('listCandles', { query: candles }))
    expect(await read(example('q-001-denied-404'), 404)).toMatchObject({ kind: 'api', status: 404, fields: [] })
    expect(await read(example('market-candles-422'), 422)).toMatchObject({
      kind: 'api', status: 422, fields: [{ path: 'as_of', code: 'out_of_range' }],
    })
  })

  test.each([
    ['a live series', { series: { ...example('market-candles').series, mode: 'live' } }, 'series'],
    ['a numeric price', { bars: [{ ...example('market-candles').bars[0], close: 1494 }] }, 'bars[0].close'],
    ['an absent series', { series: undefined }, 'series'],
  ])('refuses %s', async (_, change, at) => {
    const { client } = connect(() => json({ ...example('market-candles'), ...change }))
    expect(await failure(client.request('listCandles', { query: candles }))).toMatchObject({ reason: 'schema', issue: { path: at } })
  })
})

describe('an answer to another request', () => {
  const mismatch = (at: string) => ({ kind: 'invalid_response', reason: 'mismatch', issue: { path: at, rule: 'mismatch' }, status: 200 })
  const answer = (change: object, query: object = {}) =>
    connect(() => json({ ...example('market-candles'), ...change })).client.request('listCandles', { query: { ...candles, ...query } })

  test.each([
    ['instrument_id', { instrument: { ...example('market-candles').instrument, instrument_id: 'sim_secret' } }],
    ['interval', { interval: '1m' }],
    ['from_date', { from_date: '2026-12-09' }],
    ['to_date', { to_date: '2026-12-14' }],
    ['as_of', { as_of: '2026-12-15T11:59:59+05:30' }],
    ['as_of', { as_of: '2026-12-15T12:00:00.000001+05:30' }],
    ['as_of', { as_of: '2026-12-15T12:00:00Z' }],
  ])('candles with another %s are refused', async (at, change) => {
    expect(await failure(answer(change))).toMatchObject(mismatch(at))
  })

  test.each(['2026-12-15T06:30:00Z', '2026-12-15T12:00:00.000+05:30', '2026-12-15T12:00:00.000000+05:30'])(
    'as_of %s is the same instant and is accepted',
    async (as_of) => {
      expect((await answer({ as_of })).data.as_of).toBe(as_of)
    },
  )

  test('without as_of the answer must be at replay_at', async () => {
    expect((await answer({}, { as_of: undefined })).data.bars).toHaveLength(3)
    const earlier = answer({ as_of: '2026-12-14T12:00:00+05:30' }, { as_of: undefined })
    expect(await failure(earlier)).toMatchObject(mismatch('as_of'))
  })

  test('an empty and an unavailable answer are compared too', async () => {
    for (const name of ['market-candles-empty', 'market-candles-unavailable']) {
      expect(await failure(answer(example(name)))).toMatchObject({ reason: 'mismatch' })
    }
  })

  test('a foreign investigation is refused, and a command then has an unknown outcome', async () => {
    const send = async (id: 'getInvestigation' | 'clarifyInvestigation' | 'cancelInvestigation') => {
      const { options, reply } = exchanges[id]
      const foreign = { ...(reply as object), investigation_id: 'inv_secret' }
      const { client, calls } = connect(() => json(foreign, OPERATIONS[id].success))
      const refusal = await failure(client.request(id as 'getInvestigation', options as { path: { id: string } }))
      expect(calls).toHaveLength(1)
      return refusal
    }
    const refused = { reason: 'mismatch', issue: { path: 'investigation_id' } }
    expect(await send('getInvestigation')).toMatchObject({ ...refused, outcomeUnknown: false })
    expect(await send('clarifyInvestigation')).toMatchObject({ ...refused, status: 202, outcomeUnknown: true })
    expect(await send('cancelInvestigation')).toMatchObject({ ...refused, outcomeUnknown: true })
  })
})

test('decimals keep every digit, and null stays null', async () => {
  const amounts = { cash: '99999999999999.999999', realised_gross_pnl: '-0.10', unrealised_gross_pnl: null, equity: null }
  const { client } = connect(() => json({ ...portfolio, ...amounts, missing_marks: ['sim_abc'] }))
  expect((await client.request('getPortfolio')).data).toMatchObject(amounts)
  const numeric = connect(() => json({ ...portfolio, cash: 100000 }))
  expect(await failure(numeric.client.request('getPortfolio'))).toMatchObject({
    kind: 'invalid_response', reason: 'schema', issue: { path: 'cash', rule: 'type' }, status: 200, requestId: 'req_1',
  })
})

describe('error envelopes', () => {
  const envelope = (code: string) => ({ code, message: 'Synthetic.', retryable: false, trace_id: 'tr_9' })
  const read = (reply: () => Response) => failure(connect(reply).client.request('getInvestigation', { path }))

  test.each([
    [401, envelope('UNAUTHENTICATED')], [403, envelope('FORBIDDEN')], [404, example('q-001-denied-404')],
    [409, example('error-409')], [413, envelope('TOO_LARGE')], [422, example('validation-422')],
    [429, example('error-429')], [500, envelope('INTERNAL')], [503, envelope('UNAVAILABLE')],
  ])('%i keeps the safe details', async (status, body) => {
    expect(await read(() => json(body, status, { 'Retry-After': '30' }))).toEqual({
      kind: 'api', status, code: body.code, message: body.message, retryable: body.retryable, traceId: body.trace_id,
      fields: body.fields ?? [], requestId: 'req_1', retryAfterSeconds: 30, outcomeUnknown: false,
    })
  })

  test('fields are refused on anything but a 422 VALIDATION_ERROR', async () => {
    const refused = { kind: 'invalid_response', reason: 'schema', issue: { path: 'fields' } }
    expect(await read(() => json(example('validation-422'), 404))).toMatchObject(refused)
    expect(await read(() => json({ ...example('validation-422'), code: 'OTHER' }, 422))).toMatchObject(refused)
  })

  test.each([
    ['0', 0], ['30', 30], [null, null], ['-1', null], ['1.5', null], ['soon', null], ['9'.repeat(30), null],
    ['Wed, 21 Oct 2026 07:28:00 GMT', null],
  ])('Retry-After %s gives %s', async (value, seconds) => {
    const headers: Record<string, string> = value === null ? {} : { 'Retry-After': value }
    expect(await read(() => json(example('error-429'), 429, headers))).toMatchObject({ retryAfterSeconds: seconds })
  })

  test('headers that the browser hides are null and the error survives', async () => {
    const reply = () =>
      new Response(JSON.stringify(example('error-429')), { status: 429, headers: { 'Content-Type': 'application/json' } })
    expect(await read(reply)).toMatchObject({ kind: 'api', code: 'RATE_LIMITED', requestId: null, retryAfterSeconds: null })
  })

  test('an unusable request ID is dropped', async () => {
    const reply = () => json(example('error-429'), 429, { 'X-Request-ID': 'a b' })
    expect(await read(reply)).toMatchObject({ requestId: null })
  })
})

describe('malformed responses', () => {
  const html = '<html>secret</html>'
  test.each([
    ['HTML with a success status', () => new Response(html, { headers: { 'Content-Type': 'text/html' } }), 'content_type'],
    ['HTML from a proxy', () => new Response(html, { status: 502, headers: { 'Content-Type': 'text/html' } }), 'content_type'],
    ['no content type', () => new Response(new Uint8Array([123, 125])), 'content_type'],
    ['another JSON type', () => json('{}', 200, { 'Content-Type': 'application/json-seq' }), 'content_type'],
    ['no body', () => new Response(null, { headers: { 'Content-Type': 'application/json' } }), 'empty_body'],
    ['a blank body', () => json(' \n'), 'empty_body'],
    ['cut off JSON', () => json('{"status":"secr'), 'invalid_json'],
    ['HTML labelled as JSON', () => json(html), 'invalid_json'],
    ['invalid UTF-8', () => new Response(new Uint8Array([34, 255, 34]), { headers: { 'Content-Type': 'application/json' } }), 'encoding'],
    ['another success status', () => json({ status: 'ready' }, 201), 'unexpected_status'],
    ['no content', () => new Response(null, { status: 204 }), 'unexpected_status'],
    ['an unknown field', () => json({ status: 'ready', secret: 1 }), 'schema'],
    ['a lone surrogate in an error', () => json({ ...example('error-409'), message: 'secret\ud800' }, 409), 'schema'],
    ['an envelope without a code', () => json({ message: 'secret' }, 500), 'schema'],
  ])('%s', async (_, reply, reason) => {
    expect(await failure(connect(reply).client.request('getHealth'))).toMatchObject({ kind: 'invalid_response', reason })
  })

  test('a body cut inside a character is refused, even after complete JSON', async () => {
    const cut = (text: string) => new TextEncoder().encode(text).slice(0, -1)
    for (const text of ['{"status":"दाम', '{"status":"ready"}😀']) {
      const { client } = connect(() => new Response(cut(text), { headers: { 'Content-Type': 'application/json' } }))
      expect(await failure(client.request('getHealth'))).toMatchObject({ kind: 'invalid_response', reason: 'encoding' })
    }
  })

  test('a body over the limit is refused and closed', async () => {
    const piece = new Uint8Array(1024 * 1024).fill(32)
    const { body, state } = streamed(Array(MAX_RESPONSE_BYTES / piece.length + 1).fill(piece), null, 'hang')
    const { client } = connect(() => new Response(body, { headers: { 'Content-Type': 'application/json' } }))
    expect(await failure(client.request('getHealth'))).toMatchObject({ reason: 'too_large' })
    expect(state.closedByClient).toBe(true)
  })

  test('a refused body is closed without being read', async () => {
    const { body, state } = streamed(['<html>'], null, 'hang')
    const { client } = connect(() => new Response(body, { headers: { 'Content-Type': 'text/html' } }))
    await failure(client.request('getHealth'))
    expect(state.closedByClient).toBe(true)
  })
})

describe('interrupted calls', () => {
  const never = (init: RequestInit) =>
    new Promise<Response>((_, reject) => init.signal!.addEventListener('abort', () => reject(init.signal!.reason)))
  const halfBody = (init: RequestInit) =>
    new Response(streamed(['{"status":'], init.signal, 'hang').body, { headers: { 'Content-Type': 'application/json' } })
  const stages = [['headers', never], ['body', halfBody]] as const

  test.each(stages)('the timeout covers the %s', async (_, reply) => {
    vi.useFakeTimers()
    const { client } = connect(reply)
    let settled = false
    const result = failure(client.request('getHealth')).finally(() => (settled = true))
    await vi.advanceTimersByTimeAsync(DEFAULT_TIMEOUT_MS - 1)
    expect(settled).toBe(false)
    await vi.advanceTimersByTimeAsync(1)
    expect(await result).toMatchObject({ kind: 'timeout', outcomeUnknown: false })
  })

  test.each(stages)('cancelling during the %s is not a timeout', async (_, reply) => {
    const caller = new AbortController()
    const { client } = connect(reply)
    const result = failure(client.request('getHealth', { signal: caller.signal }))
    setTimeout(() => caller.abort(new Error('secret reason')), 5)
    expect(await result).toMatchObject({ kind: 'cancelled' })
  })

  test('cancelling first sends nothing, so the outcome is known', async () => {
    const { client, calls } = connect(() => json(receipt, 201))
    const call = client.request('createPaperOrder', { ...order, signal: AbortSignal.abort() })
    expect(await failure(call)).toMatchObject({ kind: 'cancelled', outcomeUnknown: false })
    expect(calls).toHaveLength(0)
  })

  test('a network failure hides the original text', async () => {
    const { client } = connect(() => Promise.reject(new TypeError('connect secret-host')))
    expect(await failure(client.request('getHealth'))).toEqual({
      kind: 'network', message: 'The connection to the server failed.', outcomeUnknown: false,
    })
  })

  test.each([0, -1, NaN, Infinity, 120_001])('refuses a timeout of %s', async (timeoutMs) => {
    const { client, calls } = connect(() => json({ status: 'ready' }))
    expect(await failure(client.request('getHealth', { timeoutMs }))).toMatchObject({ kind: 'invalid_request' })
    expect(calls).toHaveLength(0)
  })

  test('no timer is left behind', async () => {
    vi.useFakeTimers()
    await connect(() => json({ status: 'ready' })).client.request('getHealth')
    expect(vi.getTimerCount()).toBe(0)
  })
})

describe('commands that change state', () => {
  const server = (status: number) => () => json({ ...example('error-409'), code: 'SYNTHETIC', retryable: true }, status)
  const html = () => new Response('<html>', { status: 502, headers: { 'Content-Type': 'text/html' } })

  test.each([
    ['network failure', () => Promise.reject(new TypeError()), true],
    ['500', server(500), true],
    ['503', server(503), true],
    ['proxy page', html, true],
    ['unreadable success', () => json('{', 201), true],
    ['409', server(409), false],
    ['429', server(429), false],
  ])('after a %s the order is sent once and outcomeUnknown is right', async (_, reply, outcomeUnknown) => {
    const { client, calls } = connect(reply)
    expect(await failure(client.request('createPaperOrder', order))).toMatchObject({ outcomeUnknown })
    expect(calls).toHaveLength(1)
  })

  test('a timed out order can be reconciled with the same key', async () => {
    let replies = 0
    const { client, calls } = connect((init) =>
      (replies += 1) === 1
        ? new Promise((_, reject) => init.signal!.addEventListener('abort', () => reject(init.signal!.reason)))
        : json(receipt, 201),
    )
    const first = await failure(client.request('createPaperOrder', { ...order, timeoutMs: 5 }))
    expect(first).toMatchObject({ kind: 'timeout', outcomeUnknown: true })
    expect((await client.request('createPaperOrder', order)).data).toEqual(receipt)
    expect(calls.map(({ headers }) => headers.get('Idempotency-Key'))).toEqual([KEY, KEY])
    expect(calls[0]!.init.body).toBe(calls[1]!.init.body)
  })

  test.each([undefined, '', 'short', 'x'.repeat(129), 'sixteen chars ok?', 'k'.repeat(16) + '\n', 'é'.repeat(16)])(
    'refuses the idempotency key %j',
    async (key) => {
      const { client, calls } = connect(() => json(receipt, 201))
      const header = { 'Idempotency-Key': key as string }
      const expected = { kind: 'invalid_request', path: 'Idempotency-Key', outcomeUnknown: false }
      expect(await failure(client.request('createPaperOrder', { ...order, header }))).toMatchObject(expected)
      expect(await failure(client.request('advancePaperClock', { ...advance, header }))).toMatchObject(expected)
      expect(calls).toHaveLength(0)
    },
  )

  test('an investigation that may have started is reported as unknown and sent once', async () => {
    const { client, calls } = connect(() => Promise.reject(new TypeError()))
    const call = client.request('createInvestigation', { body: example('q-001-request') })
    expect(await failure(call)).toMatchObject({ kind: 'network', outcomeUnknown: true })
    expect(calls).toHaveLength(1)
  })

  test('a failed login does not claim that state changed', async () => {
    const { client } = connect(server(500))
    const call = client.request('createToken', { body: { login: 'a', password: 'b' } })
    expect(await failure(call)).toMatchObject({ outcomeUnknown: false })
  })
})

describe('requests', () => {
  test.each(['', '.', '..', '\ud800'])('refuses the path ID %j', async (id) => {
    const { client, calls } = connect(() => json({}))
    expect(await failure(client.request('getInvestigation', { path: { id } }))).toMatchObject({ path: 'path.id' })
    expect(calls).toHaveLength(0)
  })

  test.each([
    ['symbol', '\ud800secret'], ['symbol', 'secret\udc00'], ['limit', NaN], ['limit', Infinity],
  ])('refuses the query value %s=%j', async (name, value) => {
    const { client, calls } = connect(() => json({ items: [], next_cursor: null }))
    expect(await failure(client.request('listTrades', { query: { [name]: value } }))).toMatchObject({
      kind: 'invalid_request', path: `query.${name}`,
    })
    expect(calls).toHaveLength(0)
  })

  test.each(['😀', 'दाम', 'é', 'NaN'])('sends the text %s unchanged', async (text) => {
    const trades = connect(() => json({ items: [], next_cursor: null }))
    await trades.client.request('listTrades', { query: { symbol: text } })
    expect(new URL(trades.calls[0]!.url).searchParams.get('symbol')).toBe(text)
    const jobs = connect(() => json(example('q-001-accepted'), 202))
    await jobs.client.request('createInvestigation', { body: { question: text } })
    expect(JSON.parse(String(jobs.calls[0]!.init.body))).toEqual({ question: text })
  })

  test('refuses a lone surrogate in a body, at any depth', async () => {
    const { client, calls } = connect(() => json(example('q-001-accepted'), 202))
    const send = (body: Schemas['InvestigationCommand']) => failure(client.request('createInvestigation', { body }))
    expect(await send({ question: 'secret\ud800' })).toMatchObject({ kind: 'invalid_request', path: 'question', rule: 'surrogate' })
    const claims = await send({ workflows: ['F04'], inputs: { F04: { claims: ['ABC rose 2%', '\udc00secret'] } } })
    expect(claims).toMatchObject({ kind: 'invalid_request' })
    expect(calls).toHaveLength(0)
  })

  test('refuses a lone surrogate in a response, and keeps valid text', async () => {
    const read = (account_id: string) => connect(() => json({ ...portfolio, account_id })).client.request('getPortfolio')
    expect(await failure(read('secret\ud800'))).toMatchObject({ reason: 'schema', issue: { path: 'account_id', rule: 'surrogate' } })
    expect((await read('दाम😀')).data.account_id).toBe('दाम😀')
  })

  test('an ID cannot change the route', async () => {
    const { client, calls } = connect(() => json(example('q-001-denied-404'), 404))
    await failure(client.request('getInvestigation', { path: { id: '../rules?x=1#é/' } }))
    expect(calls[0]!.url).toBe(`${ORIGIN}/api/v1/investigations/..%2Frules%3Fx%3D1%23%C3%A9%2F`)
  })

  test('an invalid body is not sent, and an undefined property counts as absent', async () => {
    const { client, calls } = connect(() => json(example('q-001-accepted'), 202))
    const bad = client.request('createInvestigation', { body: { question: ' ' } })
    expect(await failure(bad)).toMatchObject({ kind: 'invalid_request', path: 'question', rule: 'pattern' })
    const circular: Record<string, unknown> = {}
    circular.question = circular
    expect(await failure(client.request('createInvestigation', { body: circular }))).toMatchObject({ path: 'body' })
    expect(calls).toHaveLength(0)
    await client.request('createInvestigation', { body: { question: 'Why?', thread_id: undefined } })
    expect(calls[0]!.init.body).toBe('{"question":"Why?"}')
  })
})

describe('credentials', () => {
  test('an API key goes only in its own header', async () => {
    const { client, calls } = connect(() => json(portfolio), { credential: () => ({ apiKey: TOKEN }) })
    await client.request('getPortfolio')
    expect(calls[0]!.headers.get('X-API-Key')).toBe(TOKEN)
    expect(calls[0]!.headers.has('Authorization')).toBe(false)
  })

  test.each([
    ['none', undefined], ['both', { bearer: 'secret', apiKey: 'secret' }], ['empty', { bearer: '' }],
    ['unsafe', { bearer: 'secret\r\nX-Evil: 1' }], ['empty object', {}],
  ])('%s is refused before sending', async (_, value) => {
    const { client, calls } = connect(() => json(portfolio), { credential: () => value as { bearer: string } })
    expect(await failure(client.request('getPortfolio'))).toMatchObject({ kind: 'configuration' })
    expect(calls).toHaveLength(0)
  })

  test('a provider that throws is reported without its message', async () => {
    const credential = () => {
      throw new Error('secret')
    }
    expect(await failure(connect(() => json({}), { credential }).client.request('getPortfolio'))).toMatchObject({
      kind: 'configuration',
    })
  })

  test('the credential reaches neither URL, body, log nor browser storage', async () => {
    const logs = (['log', 'info', 'warn', 'error', 'debug'] as const).map((level) => vi.spyOn(console, level))
    const store = vi.spyOn(Storage.prototype, 'setItem')
    const { client, calls } = connect(() => json(example('error-409'), 409))
    await failure(client.request('createPaperOrder', order))
    expect(calls[0]!.url + calls[0]!.init.body).not.toContain(TOKEN)
    for (const spy of [...logs, store]) expect(spy).not.toHaveBeenCalled()
    expect(document.cookie).toBe('')
  })
})
