import type { Schemas } from './operations'

/** Why a response was refused. The response text itself is never kept. */
export type InvalidReason =
  | 'unexpected_status'
  | 'content_type'
  | 'empty_body'
  | 'too_large'
  | 'encoding'
  | 'invalid_json'
  | 'schema'
  /** Valid, but it answers another request. */
  | 'mismatch'

/** Where a value broke the contract. Holds contract names and array positions only. */
export type Issue = { path: string; rule: string }

type Common = {
  /** Plain text. Render it as text, never as HTML. */
  message: string
  /**
   * True when a command that changes state may have taken effect. Check the current state, or
   * repeat the same request with the same Idempotency-Key. Never send it again with a new key.
   */
  outcomeUnknown: boolean
}

type Received = { status: number; requestId: string | null }

export type Failure = Common &
  (
    | { kind: 'configuration' }
    | ({ kind: 'invalid_request' } & Issue)
    | { kind: 'network' }
    | { kind: 'timeout' }
    | { kind: 'cancelled' }
    | ({
        kind: 'api'
        code: string
        /** The server's own advice. This client never retries by itself. */
        retryable: boolean
        traceId: string
        /** Rejected inputs, on a 422 only. */
        fields: Schemas['FieldIssue'][]
        retryAfterSeconds: number | null
      } & Received)
    | ({ kind: 'invalid_response'; reason: InvalidReason; issue: Issue | null } & Received)
  )

/** The only error this module throws. No cause is attached, because causes can quote raw input. */
export class ApiError extends Error {
  override readonly name = 'ApiError'
  readonly failure: Failure

  constructor(failure: Failure) {
    super(failure.message)
    this.failure = failure
  }
}

export function configurationError(message: string) {
  return new ApiError({ kind: 'configuration', message, outcomeUnknown: false })
}

export function invalidRequest(path: string, rule: string) {
  return new ApiError({
    kind: 'invalid_request',
    message: `The request was not sent because ${path} is not valid.`,
    outcomeUnknown: false,
    path,
    rule,
  })
}
