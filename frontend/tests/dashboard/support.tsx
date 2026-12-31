import { vi } from 'vitest'
import { createClient } from '../../src/api/client'
import type { Schemas } from '../../src/api/operations'
import { example, json, ORIGIN, TOKEN } from '../api/support'

export { example, json }
export { f02Report, failedF01, openF01, unassessedReport, withF01 } from './f02'

// jsdom has no dialog behaviour, no ResizeObserver and no canvas. These stand-ins only let the
// components run. Focus, Escape and drawing are checked in a real browser.
HTMLDialogElement.prototype.showModal = function () {
  this.open = true
}
HTMLDialogElement.prototype.close = function () {
  this.open = false
}
export const observers = new Set<() => void>()
vi.stubGlobal(
  'ResizeObserver',
  class {
    constructor(readonly notify: () => void) {}
    observe = () => void observers.add(this.notify)
    disconnect = () => void observers.delete(this.notify)
  },
)
/** Stands in for the ECharts instance. Each test file passes it to vi.mock. */
export const chart = { setOption: vi.fn(), resize: vi.fn(), dispose: vi.fn() }
export const init = vi.fn((_element: HTMLElement) => chart)

export type Call = { method: string; path: string; query: Record<string, string>; body: unknown; key: string | null; signal: AbortSignal }
type Reply = (call: Call) => Response | Promise<Response>

export const portfolio = (changes: Partial<Schemas['Portfolio']> = {}): Schemas['Portfolio'] => ({
  account_id: 'acct_demo',
  account_revision: 7,
  dataset_id: 'fixture-v1',
  as_of: '2026-12-15T12:00:00+05:30',
  replay_at: '2026-12-15T12:00:00+05:30',
  simulated: true,
  cash: '100500.00',
  realised_gross_pnl: '-4500.00',
  unrealised_gross_pnl: '0.00',
  equity: '100500.00',
  positions: [],
  missing_marks: [],
  ...changes,
})

/** From API contracts section 3. */
export const q001: Schemas['Trade'] = {
  trade_id: 'Q-001',
  instrument_id: 'sim_abc',
  symbol: 'ABC',
  segment: 'intraday',
  state: 'closed',
  opened_at: '2026-12-15T10:15:00+05:30',
  closed_at: '2026-12-15T11:42:00+05:30',
  gross_pnl: '-4500.00',
  fills: [
    { fill_id: 'f1', order_id: 'o1', side: 'buy', quantity: 100, price: '1500.00', executed_at: '2026-12-15T10:15:00+05:30' },
    { fill_id: 'f2', order_id: 'o2', side: 'sell', quantity: 100, price: '1455.00', executed_at: '2026-12-15T11:42:00+05:30' },
  ],
}

const bar = (time: string, open: string, high: string, low: string, close: string, volume: number): Schemas['Candle'] => {
  const at = `2026-12-15T${time}:00+05:30`
  return { id: `b-${time}`, at, available_at: at, open, high, low, close, volume }
}
/** Two rows of the LLD seed table that hold the Q-001 fills, and the first bar of the day. */
export const minuteBars = [
  bar('09:16', '1490.00', '1490.50', '1489.46', '1489.96', 1053),
  bar('10:15', '1499.83', '1500.50', '1499.33', '1500.00', 1380),
  bar('11:42', '1454.71', '1455.50', '1454.21', '1455.00', 1191),
]

/** Answers a candle request with its own range, as the client requires. */
export const candlesFor = ({ query }: Call, changes: Partial<Schemas['Candles']> = {}) =>
  json({
    ...example('market-candles'),
    ...(query.interval === '1m' ? { bars: minuteBars } : {}),
    interval: query.interval,
    from_date: query.from_date,
    to_date: query.to_date,
    ...changes,
  })

export const refuse = (status: number, code: string, message = 'Refused by the server.', more: object = {}) =>
  json({ code, message, retryable: false, trace_id: 'tr_777', ...more }, status)

/** The real client over a fake fetch. A route that a test does not name uses the Q-001 account. */
export function serve(routes: Record<string, Reply> = {}) {
  const all: Record<string, Reply> = {
    'GET /portfolio': () => json(portfolio()),
    'GET /trades': () => json({ items: [q001], next_cursor: null }),
    'GET /market/instruments': () => json(example('market-instruments')),
    'GET /market/candles': (call) => candlesFor(call),
    'GET /investigations/inv_001': () => json(example('q-001-completed')),
    ...routes,
  }
  const calls: Call[] = []
  const client = createClient({
    baseUrl: ORIGIN,
    credential: () => ({ bearer: TOKEN }),
    fetch: async (input, init = {}) => {
      const url = new URL(String(input))
      const call: Call = {
        method: init.method ?? 'GET',
        path: url.pathname.replace('/api/v1', ''),
        query: Object.fromEntries(url.searchParams),
        body: init.body ? JSON.parse(String(init.body)) : undefined,
        key: new Headers(init.headers).get('Idempotency-Key'),
        signal: init.signal!,
      }
      calls.push(call)
      const reply = all[`${call.method} ${call.path}`]
      return reply ? reply(call) : json(example('q-001-denied-404'), 404)
    },
  })
  return { client, calls, to: (route: string) => calls.filter(({ method, path }) => `${method} ${path}` === route) }
}

/** A reply that waits until the test releases it. */
export function later() {
  let release!: (response: Response) => void
  const response = new Promise<Response>((resolve) => (release = resolve))
  return { response, release }
}
