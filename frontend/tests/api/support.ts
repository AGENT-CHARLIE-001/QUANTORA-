import { readFileSync } from 'node:fs'
import { expect } from 'vitest'
import { createClient } from '../../src/api/client'
import type { ClientOptions } from '../../src/api/client'
import { ApiError } from '../../src/api/errors'
import type { Failure } from '../../src/api/errors'

export const ORIGIN = 'http://127.0.0.1:8001'
export const TOKEN = 'synthetic-token-never-real'
export const KEY = 'intent-0123456789abcdef'

type Operation = {
  operationId: string
  security: unknown[]
  parameters?: { name: string; in: string; required: boolean; schema: { pattern?: string } }[]
  requestBody?: { content: Record<string, { schema: { $ref: string } }> }
  responses: Record<string, { content: Record<string, { schema: { $ref: string }; 'x-sse-event-schema'?: { $ref: string }; example?: string }> }>
}
type Contract = {
  paths: Record<string, Record<string, Operation>>
  components: { schemas: Record<string, unknown>; examples: Record<string, { value: unknown }> }
}

// Read in place, so a missing contract file fails the run. Vitest starts in frontend/.
const read = (path: string) => JSON.parse(readFileSync(`../contracts/${path}`, 'utf8'))
export const example = (name: string) => read(`examples/${name}.json`)
export const contract: Contract = read('openapi.json')

export function json(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(typeof body === 'string' ? body : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', 'X-Request-ID': 'req_1', ...headers },
  })
}

/** A body delivered in the given pieces. It fails when the signal aborts, as a real one does. */
export function streamed(pieces: (string | Uint8Array)[], signal?: AbortSignal | null, end: 'close' | 'hang' | 'drop' = 'close') {
  const state = { closedByClient: false }
  const queue = pieces.map((piece) => (typeof piece === 'string' ? new TextEncoder().encode(piece) : piece))
  const body = new ReadableStream<Uint8Array>({
    start: (controller) => signal?.addEventListener('abort', () => controller.error(signal.reason)),
    pull(controller) {
      const next = queue.shift()
      if (next) controller.enqueue(next)
      else if (end === 'close') controller.close()
      else if (end === 'drop') controller.error(new TypeError('terminated secret-detail'))
      else return new Promise<void>(() => {})
    },
    cancel: () => void (state.closedByClient = true),
  })
  return { body, state }
}

export function events(body: ReadableStream<Uint8Array>, type = 'text/event-stream; charset=utf-8') {
  return new Response(body, { headers: { 'Content-Type': type, 'X-Request-ID': 'req_s' } })
}

/** A client over a synthetic fetch that records every call. */
export function connect(reply: (init: RequestInit) => Response | Promise<Response>, options: Partial<ClientOptions> = {}) {
  const calls: { url: string; init: RequestInit; headers: Headers }[] = []
  const client = createClient({
    baseUrl: ORIGIN,
    credential: () => ({ bearer: TOKEN }),
    fetch: async (url, init = {}) => {
      calls.push({ url: String(url), init, headers: new Headers(init.headers) })
      return reply(init)
    },
    ...options,
  })
  return { client, calls }
}

/** Resolves to the failure of a call that must fail, after checking that nothing private leaked. */
export async function failure(call: Promise<unknown> | (() => unknown)): Promise<Failure> {
  try {
    await (typeof call === 'function' ? call() : call)
  } catch (error) {
    expect(error).toBeInstanceOf(ApiError)
    const { failure, stack, cause } = error as ApiError
    expect(cause).toBeUndefined()
    expect(`${stack}${JSON.stringify(failure)}`).not.toMatch(/synthetic-token|secret|<html/)
    return failure
  }
  throw new Error('The call succeeded')
}

export async function collect<T>(items: AsyncIterable<T>) {
  const all: T[] = []
  for await (const item of items) all.push(item)
  return all
}
