import { createServer } from '../../dashboard/harness/data'

/**
 * The synthetic server of the dashboard harness behind a login, with rules and a movable clock.
 * `name` picks one case: login-wrong, login-limited, login-down, forbidden, rules-conflict, rules-invalid,
 * rules-unknown, clock-unknown, clock-conflict, clock-stale, slow-writes, or a case of the dashboard harness.
 */
export function createProtectedServer(name: string, paper: boolean) {
  const inner = createServer(name, paper)
  let issued = 0
  let accepted = ''
  let replayAt: string | null = null
  let moves = 0
  let uncertain = 1
  const stored = new Map<string, unknown>()
  const answer = (body: unknown, status = 200, headers: Record<string, string> = {}) =>
    new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', 'X-Request-ID': 'req_harness', ...headers } })
  const refuse = (status: number, code: string, message: string, more: object = {}, headers = {}) =>
    answer({ code, message, retryable: false, trace_id: 'tr_harness', ...more }, status, headers)
  const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

  const handle = async (input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> => {
    const path = new URL(String(input)).pathname.replace('/api/v1', '')
    const headers = new Headers(init.headers)
    const body = init.body ? JSON.parse(String(init.body)) : null
    if (path === '/auth/token') {
      await wait(name === 'slow-login' ? 60_000 : 150)
      if (name === 'login-wrong') return refuse(401, 'UNAUTHENTICATED', 'Sign-in failed.')
      if (name === 'login-limited') return refuse(429, 'RATE_LIMITED', 'Too many requests.', {}, { 'Retry-After': '42' })
      if (name === 'login-down') return refuse(503, 'UNAVAILABLE', 'The service is not available.', {}, { 'Retry-After': '1' })
      accepted = `synthetic-harness-token-${++issued}`
      return answer({ access_token: accepted, token_type: 'Bearer', expires_in: 900 })
    }
    const allowed = headers.get('Authorization') === `Bearer ${accepted}`
    if (!allowed) return refuse(401, 'UNAUTHENTICATED', 'Sign in first.')
    const isWrite = ['/rules', '/paper/advance', '/paper/orders'].includes(path)
    if (isWrite && name === 'slow-writes') await wait(4000)
    if (isWrite && name === 'forbidden') return refuse(403, 'FORBIDDEN', 'This credential does not allow this request.')

    if (path === '/rules') {
      await wait(150)
      if (name === 'rules-conflict') return refuse(409, 'CONFLICT', 'The rule version is not the newest one.')
      if (name === 'rules-invalid') {
        return refuse(422, 'VALIDATION_ERROR', 'Check the indicated fields.', {
          fields: [{ path: 'effective_at', code: 'out_of_range' }, { path: 'config.max_risk', code: 'out_of_range' }],
        })
      }
      if (name === 'rules-unknown') return refuse(503, 'UNAVAILABLE', 'The service is not available.')
      return answer({ rule_id: `rule_v${body.expected_version + 1}`, version: body.expected_version + 1, effective_at: body.effective_at, config: body.config }, 201)
    }

    if (path === '/paper/advance') {
      await wait(150)
      const key = headers.get('Idempotency-Key')!
      if (stored.has(key)) return answer(stored.get(key))
      if (name === 'clock-conflict') return refuse(409, 'IDEMPOTENCY_CONFLICT', 'This key was used with other contents.')
      if (name === 'clock-stale') return refuse(409, 'CONFLICT', 'The account changed.')
      const account = await portfolio(input, init)
      if (Date.parse(body.to) <= Date.parse(account.replay_at)) {
        return refuse(422, 'VALIDATION_ERROR', 'Check the indicated fields.', { fields: [{ path: 'to', code: 'out_of_range' }] })
      }
      replayAt = body.to
      moves += 1
      const closes = body.to >= '2026-12-15T15:30'
      const done = {
        replay_at: replayAt, account_revision: account.account_revision + 1,
        auto_closed_trade_ids: closes ? ['trd_008', 'trd_010'] : [], unresolved_trade_ids: closes ? ['trd_012'] : [],
      }
      stored.set(key, done)
      if (name === 'clock-unknown' && uncertain-- > 0) throw new TypeError('connection lost')
      return answer(done)
    }

    const response = await inner(input, init)
    if (!response.ok || !replayAt) return response
    if (path === '/portfolio') return answer(await portfolio(input, init))
    if (path === '/paper/previews') {
      const preview = await response.json()
      return answer({ ...preview, replay_at: replayAt, quote: { ...preview.quote, at: replayAt } })
    }
    return response
  }

  async function portfolio(input: RequestInfo | URL, init: RequestInit) {
    const url = new URL('/api/v1/portfolio', String(input))
    const account = await (await inner(url, { ...init, method: 'GET' })).json()
    return { ...account, account_revision: account.account_revision + moves, ...(replayAt && { replay_at: replayAt, as_of: replayAt }) }
  }

  return { fetch: handle, revoke: () => void (accepted = '') }
}
