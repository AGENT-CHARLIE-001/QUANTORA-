import { describe, expect, test, vi } from 'vitest'
import { DEFAULT_TIMEOUT_MS, MAX_FRAME_LENGTH } from '../../src/api/client'
import { collect, connect, contract, events, example, failure, json, ORIGIN, streamed } from './support'

const { stream_url: url } = example('q-001-accepted')
const documented = contract.paths['/api/v1/investigations/{id}/events']!.get!.responses['200']!.content['text/event-stream']!
  .example!
const tool = (id: number) =>
  `id: ${id}\nevent: tool_completed\ndata: {"tool":"reconstruct","outcome":"ok","elapsed_ms":24}\n\n`
const queued = (id: number, investigation: string) =>
  `id: ${id}\nevent: queued\ndata: {"investigation_id":"${investigation}"}\n\n`

async function read(...pieces: (string | Uint8Array)[]) {
  const { data } = await connect(() => events(streamed(pieces).body)).client.openEvents(url)
  return collect(data)
}

describe('opening', () => {
  test('uses the configured origin, the header credential and Last-Event-ID', async () => {
    const { client, calls } = connect(() => events(streamed([documented]).body))
    const { data, requestId } = await client.openEvents(url, { lastEventId: '41' })
    expect(requestId).toBe('req_s')
    expect((await collect(data)).at(-1)).toEqual({
      id: 6, event: 'terminal', data: { status: 'completed', investigation_id: 'inv_001' },
    })
    expect(calls[0]!.url).toBe(`${ORIGIN}/api/v1/investigations/inv_001/events`)
    expect(calls[0]!.headers.get('Accept')).toBe('text/event-stream')
    expect(calls[0]!.headers.get('Last-Event-ID')).toBe('41')
    expect(calls[0]!.headers.has('Authorization')).toBe(true)
  })

  test.each([
    'https://evil.example/api/v1/investigations/inv_001/events', '//evil.example/api/v1/investigations/inv_001/events',
    '/api/v1/api/v1/investigations/inv_001/events', '/investigations/inv_001/events',
    '/api/v1/investigations/../events', '/api/v1/investigations/inv_001/events?token=1', `${url}\n`, '',
  ])('refuses the stream URL %j', async (value) => {
    const { client, calls } = connect(() => events(streamed([]).body))
    expect(await failure(client.openEvents(value))).toMatchObject({ kind: 'invalid_request', path: 'stream_url' })
    expect(calls).toHaveLength(0)
  })

  test.each(['', '-1', 'abc', '1'.repeat(17), '1\n'])('refuses the Last-Event-ID %j', async (lastEventId) => {
    const { client } = connect(() => events(streamed([]).body))
    expect(await failure(client.openEvents(url, { lastEventId }))).toMatchObject({ path: 'Last-Event-ID' })
  })

  test('an expired window and a wrong content type fail before streaming', async () => {
    const expired = { ...example('error-409'), code: 'EVENT_WINDOW_EXPIRED' }
    expect(await failure(connect(() => json(expired, 409)).client.openEvents(url))).toMatchObject({
      kind: 'api', code: 'EVENT_WINDOW_EXPIRED',
    })
    expect(await failure(connect(() => json({})).client.openEvents(url))).toMatchObject({ reason: 'content_type' })
  })
})

describe('frames', () => {
  test('every split and every line ending gives the same events', async () => {
    const text = `\ufeff: hello\n\n${queued(1, 'दाम😀')}: heartbeat\n\nretry: 10\n${tool(2)}`
    for (const variant of [text, text.replaceAll('\n', '\r\n'), text.replaceAll('\n', '\r')]) {
      const bytes = new TextEncoder().encode(variant)
      for (let size = 1; size <= 40; size += 1) {
        const pieces = Array.from({ length: Math.ceil(bytes.length / size) }, (_, i) => bytes.slice(i * size, (i + 1) * size))
        expect(await read(...pieces)).toMatchObject([
          { id: 1, data: { investigation_id: 'दाम😀' } }, { id: 2, data: { tool: 'reconstruct' } },
        ])
      }
    }
  })

  test('joins several data lines and accepts a missing space', async () => {
    expect(await read('id:3\nevent:queued\ndata:{"investigation_id":\ndata: "inv_001"}\n\n')).toEqual([
      { id: 3, event: 'queued', data: { investigation_id: 'inv_001' } },
    ])
  })

  test('removes one leading space only, so an ID with two is not a number', async () => {
    expect(await failure(read(tool(1).replace('id: 1', 'id:  1')))).toMatchObject({ reason: 'schema' })
  })

  test('drops a frame that the end of the stream cut off', async () => {
    expect(await read(tool(1), tool(2).slice(0, -1))).toHaveLength(1)
  })

  test('a stream cut inside a character keeps the events before it and then fails', async () => {
    const cut = new TextEncoder().encode(queued(2, 'दाम').split('"}')[0]).slice(0, -1)
    const { data } = await connect(() => events(streamed([tool(1), cut]).body)).client.openEvents(url)
    expect((await data.next()).value).toMatchObject({ id: 1 })
    expect(await failure(data.next())).toMatchObject({ kind: 'invalid_response', reason: 'encoding' })
  })

  test('a frame does not inherit the ID or name of the one before', async () => {
    expect(await failure(read(tool(1), 'data: {"tool":"reconstruct","outcome":"ok","elapsed_ms":1}\n\n'))).toMatchObject({
      reason: 'schema',
    })
  })

  test.each([
    ['unknown event', tool(1).replace('tool_completed', 'secret'), 'schema'],
    ['unknown data field', tool(1).replace('"tool"', '"secret":1,"tool"'), 'schema'],
    ['lone surrogate', queued(1, 'secret\\ud800'), 'schema'],
    ['missing ID', tool(1).replace('id: 1\n', ''), 'schema'],
    ['zero ID', tool(0), 'schema'],
    ['ID in another form', tool(1).replace('id: 1', 'id: 0x1'), 'schema'],
    ['ID beyond exact integers', tool(1).replace('id: 1', 'id: 9999999999999999'), 'schema'],
    ['invalid JSON', 'id: 1\nevent: queued\ndata: {secret\n\n', 'invalid_json'],
    ['oversized line', `data: ${'x'.repeat(MAX_FRAME_LENGTH)}`, 'too_large'],
    ['oversized line that ends', `data: ${'x'.repeat(MAX_FRAME_LENGTH)}\n\n`, 'too_large'],
    ['oversized frame', `data: ${'x'.repeat(1000)}\n`.repeat(MAX_FRAME_LENGTH / 1000), 'too_large'],
    ['invalid UTF-8', new Uint8Array([100, 255, 10]), 'encoding'],
  ])('%s fails safely', async (_, piece, reason) => {
    expect(await failure(read(piece))).toMatchObject({ kind: 'invalid_response', reason, status: 200, requestId: 'req_s' })
  })

  test('heartbeats never add up to an oversized frame', async () => {
    expect(await read(`:${' '.repeat(1023)}\n`.repeat(MAX_FRAME_LENGTH / 512), tool(1))).toHaveLength(1)
  })
})

describe('lifetime', () => {
  test('the request timeout does not cut an open stream', async () => {
    vi.useFakeTimers()
    try {
      let signal: AbortSignal | null | undefined
      const { client } = connect((init) => {
        signal = init.signal
        return events(streamed([tool(1)], signal, 'hang').body)
      })
      const { data } = await client.openEvents(url)
      await vi.advanceTimersByTimeAsync(DEFAULT_TIMEOUT_MS * 10)
      expect(signal!.aborted).toBe(false)
      expect((await data.next()).value).toMatchObject({ id: 1 })
    } finally {
      vi.useRealTimers()
    }
  })

  test('aborting ends a waiting stream as cancelled and sends nothing else', async () => {
    const caller = new AbortController()
    const { client, calls } = connect((init) => events(streamed([tool(1)], init.signal, 'hang').body))
    const { data } = await client.openEvents(url, { signal: caller.signal })
    await data.next()
    const waiting = failure(data.next())
    caller.abort()
    expect(await waiting).toMatchObject({ kind: 'cancelled', outcomeUnknown: false })
    expect(calls).toHaveLength(1)
  })

  test('leaving the loop closes the connection and sends nothing else', async () => {
    const { body, state } = streamed([tool(1)], null, 'hang')
    const { client, calls } = connect(() => events(body))
    for await (const event of (await client.openEvents(url)).data) {
      expect(event.id).toBe(1)
      break
    }
    expect(state.closedByClient).toBe(true)
    expect(calls).toHaveLength(1)
  })

  test('a dropped connection is a network failure after the events before it', async () => {
    const { client } = connect(() => events(streamed([tool(1)], null, 'drop').body))
    const { data } = await client.openEvents(url)
    expect((await data.next()).value).toMatchObject({ id: 1 })
    expect(await failure(data.next())).toMatchObject({ kind: 'network' })
  })
})
