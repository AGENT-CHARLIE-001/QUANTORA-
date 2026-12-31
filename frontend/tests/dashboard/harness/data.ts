import completed from '../../../../contracts/examples/q-001-completed.json'
import daily from '../../../../contracts/examples/market-candles.json'
import instruments from '../../../../contracts/examples/market-instruments.json'
import stale from '../../../../contracts/examples/error-409.json'
import type { Schemas } from '../../../src/api/operations'
import { f02Report, failedF01, openF01, unassessedReport, withF01 } from '../f02'

const CLOCK = '2026-12-15T12:00:00+05:30'
const rupees = (paise: number) => (paise / 100).toFixed(2)

/** The synthetic Q-001 minutes of LLD "Synthetic candles for the dashboard", up to 12:00. */
function minuteBars(): Schemas['Candle'][] {
  const anchors = [[0, 149000], [60, 150000], [147, 145500], [375, 146200]] as const
  const close = (n: number) => {
    const next = anchors.findIndex(([minute]) => minute >= n)
    const [b, B] = anchors[next]!
    if (b === n) return B
    const [a, A] = anchors[next - 1]!
    return A + Math.floor(((B - A) * (n - a)) / (b - a)) + (((37 * n) % 11) - 5) * 20
  }
  return Array.from({ length: 165 }, (_, i) => {
    const n = i + 1
    const minutes = 9 * 60 + 15 + n
    const at = `2026-12-15T${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}:00+05:30`
    const [open, end] = [close(n - 1), close(n)]
    return {
      id: `b-${n}`, at, available_at: at, open: rupees(open), close: rupees(end),
      high: rupees(Math.max(open, end) + 50), low: rupees(Math.min(open, end) - 50), volume: 1000 + ((53 * n) % 400),
    }
  })
}

const q001 = {
  trade_id: 'Q-001', instrument_id: 'sim_abc', symbol: 'ABC', segment: 'intraday', state: 'closed',
  opened_at: '2026-12-15T10:15:00+05:30', closed_at: '2026-12-15T11:42:00+05:30', gross_pnl: '-4500.00',
  fills: completed.sources.slice(0, 2).map(({ details }) => details),
}
const position = {
  trade_id: 'trd_008', instrument_id: 'sim_abc', symbol: 'ABC', segment: 'intraday', state: 'open', open_qty: 100,
  average_entry: '200.00', mark: '205.00', mark_at: '2026-12-15T10:30:00+05:30', source: 'fixture-a', unrealised_gross_pnl: '500.00',
}
const unpriced = { ...position, trade_id: 'trd_009', symbol: 'XYZ', segment: 'delivery', state: 'unresolved', mark: null, mark_at: null, source: null, unrealised_gross_pnl: null }

const reports: Record<string, () => Schemas['Report']> = {
  f02: f02Report,
  unassessed: unassessedReport,
  'f01-failed': () => withF01(failedF01),
  'f01-open': () => withF01(openF01),
}

const check = (rule: string, actual: unknown, threshold: unknown, state = 'pass') => ({ rule, actual, threshold, state })

/** Answers like the server would, for one case named in the address of the harness page. */
export function createServer(name: string, paper: boolean) {
  let step = 0
  let failures = name === 'unknown' ? 1 : 0
  let orders = 0
  const answer = (body: unknown, status = 200) =>
    new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', 'X-Request-ID': 'req_harness' } })
  const refuse = (status: number, code: string, message: string) => answer({ code, message, retryable: false, trace_id: 'tr_harness' }, status)

  const clock = paper ? '2026-12-15T10:00:00+05:30' : CLOCK
  const account = () => {
    const base = {
      account_id: 'acct_demo', account_revision: 7 + step, dataset_id: paper ? 'simulator-v1' : 'fixture-v1', as_of: clock,
      replay_at: clock, simulated: true, cash: '100000.00', realised_gross_pnl: paper ? '0.00' : '-4500.00',
      unrealised_gross_pnl: '0.00' as string | null, equity: '100000.00' as string | null, positions: [] as unknown[], missing_marks: [] as string[],
    }
    if (name === 'unavailable') return { ...base, unrealised_gross_pnl: null, equity: null, positions: [position, unpriced], missing_marks: ['sim_abc'] }
    if (paper && step === 1) return { ...base, cash: '80000.00', unrealised_gross_pnl: '500.00', equity: '100500.00', positions: [position] }
    if (paper && step === 2) return { ...base, cash: '100500.00', realised_gross_pnl: '500.00', equity: '100500.00' }
    return base
  }

  return async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const { pathname, searchParams: query } = new URL(String(input))
    await new Promise((resolve) => setTimeout(resolve, name === 'slow' ? 60_000 : 60))
    init.signal?.throwIfAborted()
    if (name === 'denied') return refuse(403, 'FORBIDDEN', 'This action is not permitted.')
    if (name === 'error') return refuse(503, 'UNAVAILABLE', 'The service is not available.')
    switch (pathname.replace('/api/v1', '')) {
      case '/portfolio':
        return answer(account())
      case '/trades': {
        const hostile = { ...q001, trade_id: '<img/src=x/onerror=alert(1)>', symbol: '<b>ABC</b>' }
        const second = {
          ...q001, trade_id: 'Q-002',
          fills: q001.fills.map((fill, i) => ({ ...fill, fill_id: `f2${i + 1}`, order_id: `o2${i + 1}` })),
        }
        if (name in reports) return answer({ items: [q001, second], next_cursor: null })
        return answer({ items: name === 'empty' ? [] : name === 'hostile' ? [hostile] : [q001], next_cursor: null })
      }
      case '/investigations/inv_001':
        return answer(reports[name]?.() ?? completed)
      case '/market/instruments':
        return answer({ ...instruments, replay_at: clock })
      case '/market/candles': {
        const range = { interval: query.get('interval'), from_date: query.get('from_date'), to_date: query.get('to_date') }
        const bars = range.interval === '1m' ? minuteBars() : daily.bars
        return answer({ ...daily, ...range, series: name === 'unavailable' ? null : daily.series, bars: name === 'empty' || name === 'unavailable' ? [] : bars })
      }
      case '/paper/previews': {
        const { side } = JSON.parse(String(init.body)) as { side: string }
        const refused = name === 'refused'
        return answer({
          status: refused ? 'violation' : 'compliant',
          preview_id: refused ? null : `pv_00${7 + step}`,
          expires_at: refused ? null : '2026-12-23T08:01:00Z',
          replay_at: clock,
          quote: { id: 'q7', price: side === 'buy' ? '200.00' : '205.00', source: 'simulator-v1', at: clock },
          rule_version: 1,
          checks:
            side === 'sell'
              ? [check('ownership', true, true), check('quantity', 100, 100), check('session', true, true), check('fill_price', '205.00', '205.00')]
              : [
                  check('stop_below_entry', '190.00', '200.00'),
                  check('planned_risk', refused ? '2000.00' : '1000.00', '1000.00', refused ? 'violation' : 'pass'),
                  check('projected_daily_loss', refused ? null : '1000.00', '3000.00', refused ? 'unknown' : 'pass'),
                  check('daily_entries', 1, 5),
                  check('exposure_pct', refused ? '40.00' : '20.00', '25.00', refused ? 'violation' : 'pass'),
                  check('cash_required', refused ? '40000.00' : '20000.00', '100000.00'),
                ],
          evidence: ['q7', 'rule-v1', 'acct_demo-rev7'],
        })
      }
      case '/paper/orders':
        if (name === 'late-refused') {
          await new Promise((resolve) => setTimeout(resolve, 3000))
          return answer(stale, 409)
        }
        if (name === 'stale') return answer(stale, 409)
        // The first order is filled, but its answer takes 3 s. Every repeat is refused with a 401.
        if (name === 'late') {
          if (orders++) return refuse(401, 'UNAUTHENTICATED', 'Sign in first.')
          await new Promise((resolve) => setTimeout(resolve, 3000))
        }
        if (failures-- > 0) throw new TypeError('connection lost')
        step += 1
        return answer({
          order_id: `ord_00${7 + step}`, trade_id: 'trd_008', fill_id: `fill_00${7 + step}`, status: 'filled', simulated: true, quantity: 100,
          price: step === 1 ? '200.00' : '205.00', cash_after: step === 1 ? '80000.00' : '100500.00', account_revision: 7 + step,
        }, 201)
      default:
        return refuse(404, 'NOT_FOUND', 'Resource not found.')
    }
  }
}
