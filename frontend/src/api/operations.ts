import type { components, operations, paths } from './generated/schema'

export type Schemas = components['schemas']
export type OperationId = keyof operations

type Equal<A, B> = [A] extends [B] ? ([B] extends [A] ? true : false) : false
type SchemaName<T> = { [Name in keyof Schemas]: Equal<Schemas[Name], T> extends true ? Name : never }[keyof Schemas]

type Route<Id extends OperationId> = {
  [Path in keyof paths]:
    | (paths[Path]['get'] extends operations[Id] ? { method: 'GET'; path: Path } : never)
    | (paths[Path]['post'] extends operations[Id] ? { method: 'POST'; path: Path } : never)
}[keyof paths]

type SuccessStatus<Id extends OperationId> = Extract<keyof operations[Id]['responses'], 200 | 201 | 202>
type Content<Id extends OperationId> = operations[Id]['responses'][SuccessStatus<Id>] extends { content: infer C } ? C : never
type Json<T> = T extends { 'application/json': infer Body } ? Body : never
type RequestBody<Id extends OperationId> = operations[Id] extends { requestBody: { content: infer C } } ? Json<C> : never

/** What a successful call returns. The event stream yields validated events instead of text. */
export type ResponseData<Id extends OperationId> =
  Content<Id> extends { 'text/event-stream': string } ? AsyncGenerator<Schemas['Event'], void, void> : Json<Content<Id>>

type Spec<Id extends OperationId> = Route<Id> & {
  success: SuccessStatus<Id>
  response: Content<Id> extends { 'text/event-stream': string } ? 'Event' : SchemaName<Json<Content<Id>>>
} & ([RequestBody<Id>] extends [never] ? { request?: never } : { request: SchemaName<RequestBody<Id>> }) &
  (operations[Id]['parameters'] extends { header: { 'Idempotency-Key': string } }
    ? { idempotencyKey: true }
    : { idempotencyKey?: never }) & {
    /** Sent without a credential. */
    public?: true
    stream?: Content<Id> extends { 'text/event-stream': string } ? true : never
  }

// Types vanish at runtime, so the values are repeated here. A mismatch does not compile.
export const OPERATIONS: { [Id in OperationId]: Spec<Id> } = {
  getHealth: { method: 'GET', path: '/api/v1/health', success: 200, response: 'Health', public: true },
  createToken: {
    method: 'POST', path: '/api/v1/auth/token', success: 200, request: 'Login', response: 'Token', public: true,
  },
  getPortfolio: { method: 'GET', path: '/api/v1/portfolio', success: 200, response: 'Portfolio' },
  listTrades: { method: 'GET', path: '/api/v1/trades', success: 200, response: 'TradePage' },
  listInstruments: { method: 'GET', path: '/api/v1/market/instruments', success: 200, response: 'InstrumentList' },
  listCandles: { method: 'GET', path: '/api/v1/market/candles', success: 200, response: 'Candles' },
  createRuleVersion: {
    method: 'POST', path: '/api/v1/rules', success: 201, request: 'RuleCommand', response: 'RuleVersion',
  },
  createPaperPreview: {
    method: 'POST', path: '/api/v1/paper/previews', success: 200, request: 'PreviewCommand', response: 'Preview',
  },
  createPaperOrder: {
    method: 'POST', path: '/api/v1/paper/orders', success: 201, request: 'Confirm', response: 'Receipt',
    idempotencyKey: true,
  },
  advancePaperClock: {
    method: 'POST', path: '/api/v1/paper/advance', success: 200, request: 'Advance', response: 'Advanced',
    idempotencyKey: true,
  },
  // Has no idempotency key. When outcomeUnknown is true a job may exist that no route can find, so
  // tell the user and never resend by yourself.
  createInvestigation: {
    method: 'POST', path: '/api/v1/investigations', success: 202, request: 'InvestigationCommand', response: 'Accepted',
  },
  getInvestigation: {
    method: 'GET', path: '/api/v1/investigations/{id}', success: 200, response: 'Investigation',
  },
  streamInvestigationEvents: {
    method: 'GET', path: '/api/v1/investigations/{id}/events', success: 200, response: 'Event', stream: true,
  },
  clarifyInvestigation: {
    method: 'POST', path: '/api/v1/investigations/{id}/clarify', success: 202, request: 'ClarifyCommand',
    response: 'Accepted',
  },
  cancelInvestigation: {
    method: 'POST', path: '/api/v1/investigations/{id}/cancel', success: 200, response: 'CancelResult',
  },
}

export type CallOptions = {
  /** Aborting stops waiting, and closes an open event stream. It never cancels an investigation. */
  signal?: AbortSignal
  /** Covers the whole response, or only the headers of an event stream. */
  timeoutMs?: number
}

export type RequestOptions<Id extends OperationId> = CallOptions &
  Pick<operations[Id]['parameters'], 'path' | 'query' | 'header'> &
  ([RequestBody<Id>] extends [never] ? { body?: never } : { body: RequestBody<Id> })
