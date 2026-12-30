import { parseBaseUrl } from './config'
import { ApiError, configurationError, invalidRequest } from './errors'
import type { InvalidReason, Issue } from './errors'
import { readFrames, readText, UnreadableBody } from './events'
import schemas from './generated/schemas.json'
import { OPERATIONS } from './operations'
import type { CallOptions, OperationId, RequestOptions, ResponseData, Schemas } from './operations'
import { createValidator, LONE_SURROGATE } from './validator'

export const validate = createValidator(schemas)

export const DEFAULT_TIMEOUT_MS = 15_000
export const MAX_TIMEOUT_MS = 120_000
// Provisional safety limits of this client, not of the contract. A larger answer is refused with
// reason too_large and never shortened.
/** Bytes, after the browser has undone any compression. */
export const MAX_RESPONSE_BYTES = 16 * 1024 * 1024
/** Characters as JavaScript counts them (UTF-16 units), in the data of one event. */
export const MAX_FRAME_LENGTH = 1024 * 1024

// Header rules are not part of the component schemas. The tests compare them with the contract.
export const HEADER_PATTERNS = {
  'Idempotency-Key': /^[!-~]{16,128}$/,
  'Last-Event-ID': /^[0-9]{1,16}$/,
}
const STREAM_URL = new RegExp(schemas.Accepted.properties.stream_url.pattern, 'u')

export type Credential = { bearer: string; apiKey?: never } | { apiKey: string; bearer?: never }

export type ClientOptions = {
  /** Origin only. Defaults to VITE_API_BASE_URL. */
  baseUrl?: string
  /** Called for each protected request. Keep the secret in memory, never in browser storage. */
  credential: () => Credential
  fetch?: typeof fetch
}

export type Result<Data> = { data: Data; status: number; requestId: string | null; traceId: string | null }

export type StreamOptions = CallOptions & { lastEventId?: string }

/** Nothing is retried. Every failure is thrown as an ApiError. */
export function createClient({
  baseUrl = import.meta.env.VITE_API_BASE_URL,
  credential,
  fetch: send = globalThis.fetch,
}: ClientOptions) {
  const origin = parseBaseUrl(baseUrl)

  async function request<Id extends OperationId>(
    id: Id,
    ...[given]: object extends RequestOptions<Id> ? [options?: RequestOptions<Id>] : [options: RequestOptions<Id>]
  ): Promise<Result<ResponseData<Id>>> {
    const operation = OPERATIONS[id]
    const options: Untyped = given ?? {}
    const { signal, timeoutMs = DEFAULT_TIMEOUT_MS } = options
    if (!(timeoutMs > 0 && timeoutMs <= MAX_TIMEOUT_MS)) throw invalidRequest('timeoutMs', 'range')

    const url = buildUrl(origin, operation.path, options)
    const headers = new Headers({ Accept: operation.stream ? 'text/event-stream' : 'application/json' })
    addContractHeaders(headers, options.header, operation.idempotencyKey)
    const body = operation.request && encodeBody(operation.request, options.body)
    if (body) headers.set('Content-Type', 'application/json')
    if (!operation.public) addCredential(headers, credential)

    const timeout = new AbortController()
    const combined = AbortSignal.any(signal ? [signal, timeout.signal] : [timeout.signal])
    const changesState = operation.method === 'POST' && !operation.public
    let sent = false
    let received = { status: 0, requestId: null as string | null }

    /** Turns whatever interrupted the call into an ApiError that carries no raw text. */
    const explain = (error: unknown) => {
      if (error instanceof ApiError) return error
      const outcomeUnknown = sent && changesState
      if (error instanceof UnreadableBody) return refuse(error.reason)
      if (!combined.aborted) {
        return new ApiError({ kind: 'network', message: 'The connection to the server failed.', outcomeUnknown })
      }
      return timeout.signal.aborted && combined.reason === timeout.signal.reason
        ? new ApiError({ kind: 'timeout', message: 'The server took too long to answer.', outcomeUnknown })
        : new ApiError({ kind: 'cancelled', message: 'The request was cancelled.', outcomeUnknown })
    }
    const refuse = (reason: InvalidReason, issue: Issue | null = null) =>
      new ApiError({
        kind: 'invalid_response',
        message: 'The server sent a response that does not match the contract.',
        outcomeUnknown: changesState,
        reason,
        issue,
        ...received,
      })

    const timer = setTimeout(() => timeout.abort(), timeoutMs)
    let response: Response | undefined
    try {
      combined.throwIfAborted()
      sent = true
      response = await send(url, {
        method: operation.method,
        headers,
        body,
        signal: combined,
        redirect: 'error',
        credentials: 'omit',
        cache: 'no-store',
      })
      received = { status: response.status, requestId: identifier(response.headers.get('X-Request-ID')) }

      if (response.status !== operation.success) {
        if (response.status < 400) throw refuse('unexpected_status')
        const error = await readJson(response)
        const issue = validate('Error', error) ?? misplacedFields(response.status, error as Schemas['Error'])
        if (issue) throw refuse('schema', issue)
        const { code, message, retryable, trace_id, fields = [] } = error as Schemas['Error']
        throw new ApiError({
          kind: 'api',
          code,
          message,
          retryable,
          traceId: trace_id,
          fields,
          retryAfterSeconds: parseRetryAfter(response.headers.get('Retry-After')),
          outcomeUnknown: changesState && response.status >= 500,
          ...received,
        })
      }

      if (operation.stream) {
        const events = decodeEvents(openBody(response, 'text/event-stream'), refuse, explain)
        return { data: events as ResponseData<Id>, ...received, traceId: null }
      }
      const data = await readJson(response)
      const issue = validate(operation.response, data)
      if (issue) throw refuse('schema', issue)
      const other = findMismatch(id, options, data)
      if (other) throw refuse('mismatch', other)
      return { data: data as ResponseData<Id>, ...received, traceId: (data as { trace_id?: string }).trace_id ?? null }
    } catch (error) {
      if (response?.body && !response.body.locked) response.body.cancel().catch(() => {})
      throw explain(error)
    } finally {
      clearTimeout(timer)
    }
  }

  /** Opens the stream_url of an accepted investigation, always on the configured origin. */
  async function openEvents(streamUrl: string, { lastEventId, ...options }: StreamOptions = {}) {
    if (!STREAM_URL.test(streamUrl)) throw invalidRequest('stream_url', 'pattern')
    return request('streamInvestigationEvents', {
      ...options,
      path: { id: streamUrl.split('/')[4]! },
      header: { 'Last-Event-ID': lastEventId },
    })
  }

  return { request, openEvents }
}

export type Client = ReturnType<typeof createClient>

/** The options of any operation, once the caller's types have been checked. */
type Untyped = CallOptions & {
  path?: Record<string, unknown>
  query?: Record<string, unknown>
  header?: Record<string, unknown>
  body?: unknown
}

function buildUrl(origin: string, template: string, { path = {}, query = {} }: Untyped) {
  const pathname = template.replace(/\{(\w+)\}/g, (_, name: string) => {
    const value = path[name]
    // URL parsing would resolve dot segments, even encoded ones, into another route.
    // A lone surrogate cannot be encoded at all.
    if (typeof value !== 'string' || /^\.{0,2}$|\p{Surrogate}/u.test(value)) {
      throw invalidRequest(`path.${name}`, 'invalid')
    }
    return encodeURIComponent(value)
  })
  const url = new URL(pathname, origin)
  for (const [name, value] of Object.entries(query)) {
    if (value === undefined) continue
    // Both would be sent as something else: U+FFFD, or the text NaN or Infinity.
    if (typeof value === 'number' ? !Number.isFinite(value) : LONE_SURROGATE.test(String(value))) {
      throw invalidRequest(`query.${name}`, 'invalid')
    }
    url.searchParams.set(name, String(value))
  }
  return url.href
}

function addContractHeaders(headers: Headers, given: Untyped['header'] = {}, needsKey = false) {
  for (const [name, pattern] of Object.entries(HEADER_PATTERNS)) {
    const value = given[name]
    if (value === undefined && !(needsKey && name === 'Idempotency-Key')) continue
    if (typeof value !== 'string' || !pattern.test(value)) throw invalidRequest(name, 'pattern')
    headers.set(name, value)
  }
}

function addCredential(headers: Headers, provider: ClientOptions['credential']) {
  let value: Credential | undefined
  try {
    value = provider()
  } catch {
    // Reported below. The provider's own error could hold the secret.
  }
  const secret = value?.bearer ?? value?.apiKey
  if (!value || (value.bearer !== undefined && value.apiKey !== undefined) || !secret || !/^[!-~]+$/.test(secret)) {
    throw configurationError('Sign in first. Exactly one usable credential is needed.')
  }
  if (value.bearer) headers.set('Authorization', `Bearer ${secret}`)
  else headers.set('X-API-Key', secret)
}

function encodeBody(schema: string, body: unknown) {
  let text: string | undefined
  try {
    text = JSON.stringify(body)
  } catch {
    // Circular or BigInt input. Reported below.
  }
  if (text === undefined) throw invalidRequest('body', 'invalid')
  // Checks what is sent, so an undefined property counts as absent.
  const issue = validate(schema, JSON.parse(text))
  if (issue) throw invalidRequest(issue.path, issue.rule)
  return text
}

function openBody(response: Response, expected: string) {
  const type = response.headers.get('Content-Type')?.split(';')[0]?.trim().toLowerCase()
  if (type !== expected) throw new UnreadableBody('content_type')
  if (!response.body) throw new UnreadableBody('empty_body')
  return response.body
}

async function readJson(response: Response): Promise<unknown> {
  let text = ''
  for await (const part of readText(openBody(response, 'application/json'), MAX_RESPONSE_BYTES)) text += part
  if (text.trim() === '') throw new UnreadableBody('empty_body')
  return parseJson(text)
}

function parseJson(text: string): unknown {
  try {
    return JSON.parse(text)
  } catch {
    throw new UnreadableBody('invalid_json') // The original message quotes the body.
  }
}

async function* decodeEvents(
  body: ReadableStream<Uint8Array>,
  refuse: (reason: InvalidReason, issue: Issue) => ApiError,
  explain: (error: unknown) => ApiError,
): AsyncGenerator<Schemas['Event'], void, void> {
  try {
    for await (const { id = '', event, data } of readFrames(readText(body), MAX_FRAME_LENGTH)) {
      const decoded = { id: HEADER_PATTERNS['Last-Event-ID'].test(id) ? Number(id) : null, event, data: parseJson(data) }
      const issue = validate('Event', decoded)
      if (issue) throw refuse('schema', issue)
      yield decoded as Schemas['Event']
    }
  } catch (error) {
    throw explain(error)
  }
}

/** Compares a valid answer with the request, so that no screen shows data it did not ask for. */
function findMismatch(id: OperationId, { path, query }: Untyped, data: unknown): Issue | null {
  let asked: Record<string, unknown> = {}
  let answered: Record<string, unknown> = {}
  if (id === 'listCandles') {
    const { instrument, interval, from_date, to_date, as_of, replay_at } = data as Schemas['Candles']
    asked = { ...query, as_of: instant(String(query?.as_of ?? replay_at)) }
    answered = { instrument_id: instrument.instrument_id, interval, from_date, to_date, as_of: instant(as_of) }
  } else if (path) {
    // Every route with an ID in its path belongs to an investigation.
    asked = { investigation_id: path.id }
    answered = { investigation_id: (data as Schemas['CancelResult']).investigation_id }
  }
  const name = Object.keys(answered).find((key) => answered[key] !== asked[key])
  return name === undefined ? null : { path: name, rule: 'mismatch' }
}

/** Equal for equal instants in any offset. Keeps the microseconds that Date drops. */
function instant(text: string) {
  const [, seconds, fraction = '', offset] = /^([^.]*?\d\d:\d\d:\d\d)(?:\.(\d+))?(.*)$/.exec(text) ?? []
  return `${Date.parse(`${seconds}${offset}`)}.${fraction.padEnd(6, '0')}`
}

/** The schema types fields on every error, but only a 422 VALIDATION_ERROR may carry it. */
function misplacedFields(status: number, { code, fields }: Schemas['Error']): Issue | null {
  return fields && (status !== 422 || code !== 'VALIDATION_ERROR') ? { path: 'fields', rule: 'unexpected' } : null
}

/** Null when absent or unusable. Browsers also hide this header unless the server exposes it. */
const identifier = (value: string | null) => (value && /^[!-~]{1,256}$/.test(value) ? value : null)

function parseRetryAfter(value: string | null) {
  const seconds = value && /^[0-9]+$/.test(value) ? Number(value) : NaN
  return Number.isSafeInteger(seconds) ? seconds : null
}
