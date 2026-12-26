// @vitest-environment node
import { createServer } from 'node:http'
import type { RequestListener, Server } from 'node:http'
import type { AddressInfo } from 'node:net'
import { afterEach, expect, test } from 'vitest'
import { createClient } from '../../src/api/client'
import { collect, example, failure, TOKEN } from './support'

// The other tests replace fetch. These use the real one against a server on this computer.
let server: Server

async function start(listener: RequestListener) {
  server = createServer(listener)
  await new Promise<void>((ready) => server.listen(0, '127.0.0.1', ready))
  const { port } = server.address() as AddressInfo
  return createClient({ baseUrl: `http://127.0.0.1:${port}`, credential: () => ({ bearer: TOKEN }) })
}

afterEach(() => {
  server.closeAllConnections()
  server.close()
})

const path = { id: 'inv_001' }
const jsonType = { 'Content-Type': 'application/json', 'X-Request-ID': 'req_1' }

test('reads a report', async () => {
  const client = await start((request, response) => {
    response.writeHead(request.headers.authorization === `Bearer ${TOKEN}` ? 200 : 401, jsonType)
    response.end(JSON.stringify(example('q-001-completed')))
  })
  expect(await client.request('getInvestigation', { path })).toEqual({
    data: example('q-001-completed'), status: 200, requestId: 'req_1', traceId: 'tr_001',
  })
})

test('never follows a redirect', async () => {
  const visited: (string | undefined)[] = []
  const client = await start((request, response) => {
    visited.push(request.url)
    response.writeHead(307, { Location: '/elsewhere' }).end()
  })
  expect(await failure(client.request('getPortfolio'))).toMatchObject({ kind: 'network' })
  expect(visited).toEqual(['/api/v1/portfolio'])
})

test('times out while the body is stalled, and tells a cancellation apart', async () => {
  const client = await start((_, response) => response.writeHead(200, jsonType).write('{"status":'))
  expect(await failure(client.request('getHealth', { timeoutMs: 200 }))).toMatchObject({ kind: 'timeout' })
  expect(await failure(client.request('getHealth', { signal: AbortSignal.timeout(200) }))).toMatchObject({ kind: 'cancelled' })
})

test('reports a truncated body and an absent server as network failures', async () => {
  const client = await start((_, response) => {
    response.writeHead(200, { ...jsonType, 'Content-Length': '100' }).write('{"status":')
    setTimeout(() => response.destroy(), 20)
  })
  expect(await failure(client.request('getHealth'))).toMatchObject({ kind: 'network' })
  await new Promise((closed) => server.close(closed))
  expect(await failure(client.request('getHealth'))).toMatchObject({ kind: 'network' })
})

test('a stream outlives the timeout, and leaving it closes the connection', async () => {
  let closed: Promise<void> | undefined
  const client = await start((_, response) => {
    closed = new Promise((done) => response.on('close', done))
    response.writeHead(200, { 'Content-Type': 'text/event-stream' }).write(': open\n\n')
    setTimeout(() => response.write('id: 1\nevent: queued\ndata: {"investigation_id":"inv_001"}\n\n'), 400)
  })
  const { data } = await client.openEvents('/api/v1/investigations/inv_001/events', { timeoutMs: 200 })
  for await (const event of data) {
    expect(event).toEqual({ id: 1, event: 'queued', data: { investigation_id: 'inv_001' } })
    break
  }
  await closed
})

test('a finished stream ends normally', async () => {
  const client = await start((_, response) =>
    response
      .writeHead(200, { 'Content-Type': 'text/event-stream' })
      .end('id: 2\nevent: terminal\ndata: {"status":"failed","investigation_id":"inv_001"}\n\n'),
  )
  expect(await collect((await client.request('streamInvestigationEvents', { path })).data)).toHaveLength(1)
})
