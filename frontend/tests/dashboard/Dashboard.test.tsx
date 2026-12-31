import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, test, vi } from 'vitest'
import type { Schemas } from '../../src/api/operations'
import { Dashboard } from '../../src/dashboard/Dashboard'
import { candlesFor, chart, example, f02Report, failedF01, init, json, later, minuteBars, observers, openF01, portfolio, q001, refuse, serve, unassessedReport, withF01 } from './support'
import type { Call } from './support'

vi.mock('echarts/core', async (original) => ({
  ...(await original<object>()),
  init: (await import('./support')).init,
}))
beforeEach(() => vi.clearAllMocks())

const user = userEvent.setup()
const region = (name: string | RegExp) => within(screen.getByRole('region', { name }))
const figure = (name: string) => within(screen.getByRole('region', { name: 'Account' })).getByText(name).nextElementSibling
const pickInstrument = async (label = 'ABC · NSE · sim_abc') => {
  await screen.findByRole('option', { name: label })
  await user.selectOptions(screen.getByRole('combobox', { name: 'Instrument' }), label)
}
const openQ001 = async () => user.click(await screen.findByRole('button', { name: 'Q-001' }))
const drawn = () => chart.setOption.mock.lastCall![0] as { series: { name: string; data: unknown[] }[] }

describe('account', () => {
  test('labels the data as simulated and shows the clock, dataset and server amounts', async () => {
    render(<Dashboard client={serve().client} />)
    await waitFor(() => expect(figure('Cash')).toHaveTextContent(/^₹1,00,500\.00$/))
    const status = region('Account status')
    expect(status.getByText('Simulated')).toBeVisible()
    expect(status.getByText('15 Dec 2026, 12:00:00 IST')).toBeVisible()
    expect(status.getByText('fixture-v1')).toBeVisible()
    expect(figure('Realised gross P&L')).toHaveTextContent(/^−₹4,500\.00$/)
    expect(figure('Unrealised gross P&L')).toHaveTextContent(/^₹0\.00$/)
  })

  test('shows loading first, and never an amount', () => {
    render(<Dashboard client={serve({ 'GET /portfolio': () => later().response }).client} />)
    expect(figure('Cash')).toHaveTextContent(/^Loading$/)
    expect(screen.queryByText(/₹/)).toBeNull()
  })

  test('a missing mark makes the totals unavailable, not zero, and an old mark shows its time', async () => {
    const position = {
      trade_id: 'T-1', instrument_id: 'sim_abc', symbol: 'ABC', segment: 'delivery', state: 'open', open_qty: 100,
      average_entry: '1500.00', mark: null, mark_at: null, source: null, unrealised_gross_pnl: null,
    } as const
    const positions = [
      position,
      { ...position, trade_id: 'T-2', symbol: 'XYZ', state: 'unresolved', mark: '10.00', mark_at: '2026-12-11T15:30:00+05:30', source: 'fixture-a', unrealised_gross_pnl: '5.00' } as const,
    ]
    const { client } = serve({
      'GET /portfolio': () => json(portfolio({ positions: [...positions], unrealised_gross_pnl: null, equity: null, missing_marks: ['sim_abc'] })),
    })
    render(<Dashboard client={client} />)
    const holdings = await screen.findByRole('table', { name: /Holdings/ })
    expect(figure('Unrealised gross P&L')).toHaveTextContent(/^Unavailable$/)
    expect(figure('Equity')).toHaveTextContent(/^Unavailable$/)
    expect(region('Account').getByText(/No price for sim_abc/)).toBeVisible()
    const [, first, second] = within(holdings).getAllByRole('row')
    expect(first).toHaveTextContent(/Unavailable/)
    expect(first).not.toHaveTextContent('₹0.00')
    expect(second).toHaveTextContent('Unresolved')
    expect(second).toHaveTextContent('11 Dec 2026, 15:30:00 IST')
    expect(document.body).not.toHaveTextContent(/\b(live|up to date)\b/i)
  })

  test('no holdings is empty, not unavailable', async () => {
    render(<Dashboard client={serve().client} />)
    expect(await screen.findByText('No open holdings')).toBeVisible()
  })

  test.each([
    [401, 'UNAUTHENTICATED', 'Access denied'],
    [403, 'FORBIDDEN', 'Access denied'],
    [503, 'UNAVAILABLE', 'Error'],
  ])('a %i shows its state and trace ID, and no amount', async (status, code, label) => {
    render(<Dashboard client={serve({ 'GET /portfolio': () => refuse(status, code) }).client} />)
    const panel = (await screen.findByText('The account cannot be shown')).closest('[role]')!
    expect(panel).toHaveTextContent(label)
    expect(panel).toHaveTextContent('Trace ID tr_777')
    expect(figure('Cash')).toHaveTextContent(/^Unavailable$/)
  })

  test('refresh hides the old amounts until the new answer arrives', async () => {
    const second = later()
    let count = 0
    const { client } = serve({ 'GET /portfolio': () => (count++ ? second.response : json(portfolio())) })
    render(<Dashboard client={client} />)
    await waitFor(() => expect(figure('Cash')).toHaveTextContent('₹1,00,500.00'))
    await user.click(screen.getByRole('button', { name: 'Refresh' }))
    expect(figure('Cash')).toHaveTextContent(/^Loading$/)
    await act(async () => second.release(json(portfolio({ cash: '1.00' }))))
    await waitFor(() => expect(figure('Cash')).toHaveTextContent('₹1.00'))
  })
})

describe('trades', () => {
  test('sends only the filters that are filled in', async () => {
    const { client, to } = serve()
    render(<Dashboard client={client} />)
    await screen.findByRole('button', { name: 'Q-001' })
    expect(to('GET /trades')[0]!.query).toEqual({})
    const trades = region('Trade history')
    await user.type(trades.getByLabelText('Symbol'), 'ABC')
    await user.selectOptions(trades.getByLabelText('Segment'), 'Intraday')
    await user.type(trades.getByLabelText('Entered from'), '2026-12-15')
    await user.click(trades.getByRole('button', { name: 'Apply filters' }))
    await waitFor(() => expect(to('GET /trades')).toHaveLength(2))
    expect(to('GET /trades')[1]!.query).toEqual({ symbol: 'ABC', segment: 'intraday', from_date: '2026-12-15' })
  })

  test('refuses a reversed date range without a request', async () => {
    const { client, to } = serve()
    render(<Dashboard client={client} />)
    await screen.findByRole('button', { name: 'Q-001' })
    const trades = region('Trade history')
    await user.type(trades.getByLabelText('Entered from'), '2026-12-16')
    await user.type(trades.getByLabelText('Entered to'), '2026-12-15')
    await user.click(trades.getByRole('button', { name: 'Apply filters' }))
    expect(trades.getByText('The first date is after the last date.')).toBeVisible()
    expect(to('GET /trades')).toHaveLength(1)
  })

  test('tells no trades apart from no matching trades', async () => {
    render(<Dashboard client={serve({ 'GET /trades': () => json({ items: [], next_cursor: null }) }).client} />)
    expect(await screen.findByText('No trades yet')).toBeVisible()
    const trades = region('Trade history')
    await user.type(trades.getByLabelText('Symbol'), 'XYZ')
    await user.click(trades.getByRole('button', { name: 'Apply filters' }))
    expect(await screen.findByText('No trades match these filters')).toBeVisible()
  })

  test('a stale cursor asks for the first page and does not fetch it by itself', async () => {
    const { client, to } = serve({
      'GET /trades': ({ query }) => (query.cursor ? refuse(409, 'CURSOR_STALE') : json({ items: [q001], next_cursor: 'c2' })),
    })
    render(<Dashboard client={client} />)
    await user.click(await screen.findByRole('button', { name: 'Next page' }))
    const first = await screen.findByRole('button', { name: 'Go to the first page' })
    expect(to('GET /trades').map(({ query }) => query)).toEqual([{}, { cursor: 'c2' }])
    await user.click(first)
    await screen.findByRole('button', { name: 'Q-001' })
    expect(to('GET /trades')[2]!.query).toEqual({})
  })

  test('an open trade has no result yet, not a zero', async () => {
    const open = { ...q001, trade_id: 'T-9', state: 'open', closed_at: null, gross_pnl: null, fills: [q001.fills[0]] }
    render(<Dashboard client={serve({ 'GET /trades': () => json({ items: [open], next_cursor: null }) }).client} />)
    const row = (await screen.findByRole('button', { name: 'T-9' })).closest('tr')!
    expect(row).toHaveTextContent('Open')
    expect(row).toHaveTextContent('Unavailable')
    expect(row).not.toHaveTextContent('₹0.00')
  })
})

describe('instruments', () => {
  test('leaves out an empty prefix and sends a filled one', async () => {
    const { client, to } = serve()
    render(<Dashboard client={client} />)
    await screen.findByRole('option', { name: /ABC/ })
    expect(to('GET /market/instruments')[0]!.query).toEqual({})
    const search = screen.getByRole('searchbox', { name: 'Symbol starts with' })
    await user.type(search, 'AB{Enter}')
    await waitFor(() => expect(to('GET /market/instruments')).toHaveLength(2))
    expect(to('GET /market/instruments')[1]!.query).toEqual({ symbol_prefix: 'AB' })
    await user.clear(search)
    await user.type(search, '   {Enter}')
    await waitFor(() => expect(to('GET /market/instruments')).toHaveLength(3))
    expect(to('GET /market/instruments')[2]!.query).toEqual({})
  })

  test('refuses a prefix with a space inside without a request', async () => {
    const { client, to } = serve()
    render(<Dashboard client={client} />)
    await screen.findByRole('option', { name: /ABC/ })
    await user.type(screen.getByRole('searchbox', { name: 'Symbol starts with' }), 'A B{Enter}')
    expect(screen.getByText('A symbol has no spaces.')).toBeVisible()
    expect(to('GET /market/instruments')).toHaveLength(1)
  })

  test('says that no instrument matches', async () => {
    const { client } = serve({ 'GET /market/instruments': () => json({ ...example('market-instruments'), items: [] }) })
    render(<Dashboard client={client} />)
    expect(await screen.findByText('No instrument matches')).toBeVisible()
  })

  test('a 422 names the field that failed', async () => {
    const { client } = serve({
      'GET /market/instruments': () => refuse(422, 'VALIDATION_ERROR', 'Check the indicated fields.', { fields: [{ path: 'symbol_prefix', code: 'out_of_range' }] }),
    })
    render(<Dashboard client={client} />)
    expect(await screen.findByText('symbol_prefix: out of range')).toBeVisible()
    expect(screen.getByText(/type more characters/i)).toBeVisible()
  })
})

describe('candles', () => {
  test('asks for 30 days of daily bars up to the replay date, and offers only 1d and 1m', async () => {
    const { client, to } = serve()
    render(<Dashboard client={client} />)
    expect(await screen.findByText('Select an instrument or a trade')).toBeVisible()
    await pickInstrument()
    await waitFor(() =>
      expect(to('GET /market/candles')[0]!.query).toEqual({ instrument_id: 'sim_abc', interval: '1d', from_date: '2026-11-16', to_date: '2026-12-15' }),
    )
    expect(screen.getAllByRole('radio').map((radio) => (radio as HTMLInputElement).value)).toEqual(['1d', '1m'])
  })

  test('the table and the chart carry the same bars', async () => {
    render(<Dashboard client={serve().client} />)
    await pickInstrument()
    const table = await screen.findByRole('table', { name: /Bars in this chart/ })
    const rows = within(table).getAllByRole('row').slice(1).map((row) => [...row.children].map((cell) => cell.textContent))
    expect(rows).toEqual([
      ['10 Dec 2026, 15:30:00 IST', '₹1,474.00', '₹1,500.00', '₹1,468.00', '₹1,494.00', '4,19,000'],
      ['11 Dec 2026, 15:30:00 IST', '₹1,494.00', '₹1,500.00', '₹1,472.00', '₹1,478.00', '4,20,000'],
      ['14 Dec 2026, 15:30:00 IST', '₹1,478.00', '₹1,504.00', '₹1,472.00', '₹1,498.00', '4,21,000'],
    ])
    expect(drawn().series[0]!.data.filter((item) => item !== '-')).toEqual([
      [1474, 1494, 1468, 1500], [1494, 1478, 1472, 1500], [1478, 1498, 1472, 1504],
    ])
  })

  test('labels synthetic prices, and shows the last bar beside the replay clock', async () => {
    render(<Dashboard client={serve().client} />)
    await pickInstrument()
    const market = region('Price chart')
    expect(await market.findByText('Simulated prices, synthetic')).toBeVisible()
    expect(market.getByText('Offline replay')).toBeVisible()
    expect(market.getByText('Last bar closed').nextElementSibling).toHaveTextContent('14 Dec 2026, 15:30:00 IST')
    expect(market.getByText('Replay clock').nextElementSibling).toHaveTextContent('15 Dec 2026, 12:00:00 IST')
    expect(document.body).not.toHaveTextContent(/\b(live|up to date|no trades took place|missing data)\b/i)
  })

  test('recorded prices are not called synthetic', async () => {
    const series = { ...example('market-candles').series, provenance: 'permitted' }
    render(<Dashboard client={serve({ 'GET /market/candles': (call) => candlesFor(call, { series }) }).client} />)
    await pickInstrument()
    expect(await screen.findByText('Recorded prices, approved for use')).toBeVisible()
    expect(screen.queryByText(/synthetic/)).toBeNull()
  })

  test('a null series is unavailable, and an empty list with a series is empty', async () => {
    let series: unknown = null
    const { client } = serve({ 'GET /market/candles': (call) => candlesFor(call, { series: series as null, bars: [] }) })
    render(<Dashboard client={client} />)
    await pickInstrument()
    const title = await screen.findByText('No bars of this timeframe are available')
    expect(title.closest('[role]')).toHaveTextContent('Unavailable')
    series = example('market-candles').series
    await user.click(screen.getByRole('radio', { name: '1 minute' }))
    const empty = await screen.findByText('No bar closed in this range')
    expect(empty.closest('[role]')).toHaveTextContent('Empty')
    expect(screen.queryByRole('table', { name: /Bars/ })).toBeNull()
    expect(init).not.toHaveBeenCalled()
  })

  test('switching to minutes shortens the range to two dates', async () => {
    const { client, to } = serve()
    render(<Dashboard client={client} />)
    await pickInstrument()
    await user.click(screen.getByRole('radio', { name: '1 minute' }))
    await waitFor(() => expect(to('GET /market/candles').at(-1)!.query).toMatchObject({ interval: '1m', from_date: '2026-12-14', to_date: '2026-12-15' }))
  })

  test('a range over the limit is explained, sends nothing and hides the old chart', async () => {
    const { client, to } = serve()
    render(<Dashboard client={client} />)
    await pickInstrument()
    await screen.findByRole('table', { name: /Bars/ })
    const from = screen.getByLabelText('From')
    await user.clear(from)
    await user.type(from, '2025-12-14')
    expect(await screen.findByText('Daily bars cover at most 366 dates. This range has 367.')).toBeVisible()
    expect(screen.queryByRole('table', { name: /Bars/ })).toBeNull()
    expect(to('GET /market/candles').map(({ query }) => query.from_date)).not.toContain('2025-12-14')
  })

  test('an older answer never appears under a newer choice', async () => {
    const slow = later()
    const seen: Call[] = []
    const { client } = serve({
      'GET /market/instruments': () => json({ ...example('market-instruments'), items: [example('market-candles').instrument, { ...example('market-candles').instrument, instrument_id: 'sim_xyz', symbol: 'XYZ' }] }),
      'GET /market/candles': (call) => {
        seen.push(call)
        return call.query.instrument_id === 'sim_abc'
          ? slow.response
          : candlesFor(call, { instrument: { ...example('market-candles').instrument, instrument_id: 'sim_xyz', symbol: 'XYZ' }, bars: [{ ...minuteBars[0]!, close: '1490.25' }] })
      },
    })
    render(<Dashboard client={client} />)
    await pickInstrument()
    await waitFor(() => expect(seen).toHaveLength(1))
    await pickInstrument('XYZ · NSE · sim_xyz')
    expect(await screen.findByText('₹1,490.25')).toBeVisible()
    expect(seen[0]!.signal.aborted).toBe(true)
    await act(async () => slow.release(candlesFor(seen[0]!)))
    expect(screen.queryByText('₹1,494.00')).toBeNull()
    expect(screen.getByText('₹1,490.25')).toBeVisible()
  })

  test('the old chart disappears at once when another timeframe is chosen', async () => {
    const { client } = serve({ 'GET /market/candles': (call) => (call.query.interval === '1m' ? later().response : candlesFor(call)) })
    render(<Dashboard client={client} />)
    await pickInstrument()
    await screen.findByRole('table', { name: /Bars/ })
    await user.click(screen.getByRole('radio', { name: '1 minute' }))
    expect(screen.queryByRole('table', { name: /Bars/ })).toBeNull()
    expect(screen.getByText('Loading bars')).toBeVisible()
  })

  test('says so when the replay clock moved between the account and the bars', async () => {
    const { client } = serve({
      'GET /market/candles': (call) => candlesFor(call, { as_of: '2026-12-15T06:31:00Z', replay_at: '2026-12-15T06:31:00Z' }),
    })
    render(<Dashboard client={client} />)
    await pickInstrument()
    expect(await screen.findByText('The replay clock has moved')).toBeVisible()
  })

  test('a failure shows its trace ID and no chart', async () => {
    render(<Dashboard client={serve({ 'GET /market/candles': () => refuse(500, 'INTERNAL') }).client} />)
    await pickInstrument()
    const panel = (await screen.findByText('The bars cannot be shown')).closest('[role]')!
    expect(panel).toHaveTextContent('Trace ID tr_777')
    expect(screen.queryByRole('table', { name: /Bars/ })).toBeNull()
  })

  test('an answer that breaks the contract is refused, not drawn', async () => {
    const { client } = serve({ 'GET /market/candles': (call) => candlesFor(call, { bars: [{ ...minuteBars[0]!, open: 1490 as never }] }) })
    render(<Dashboard client={client} />)
    await pickInstrument()
    expect(await screen.findByText('The bars cannot be shown')).toBeVisible()
    expect(screen.getByText(/Request ID req_1/)).toBeVisible()
  })

  test('the chart resizes with its container and is disposed with it', async () => {
    const { unmount } = render(<Dashboard client={serve().client} />)
    await pickInstrument()
    await screen.findByRole('table', { name: /Bars/ })
    expect(observers.size).toBe(1)
    observers.forEach((notify) => notify())
    expect(chart.resize).toHaveBeenCalled()
    unmount()
    expect(observers.size).toBe(0)
    expect(chart.dispose).toHaveBeenCalledTimes(init.mock.calls.length)
  })

  test('the table still works when the chart cannot be drawn', async () => {
    init.mockImplementationOnce(() => {
      throw new Error('no canvas')
    })
    render(<Dashboard client={serve().client} />)
    await pickInstrument()
    expect(await screen.findByText('The chart cannot be drawn')).toBeVisible()
    expect(screen.getByRole('table', { name: /Bars/ })).toBeVisible()
  })
})

describe('Q-001', () => {
  test('shows entry, exit and planned stop from the investigation', async () => {
    const { client, to } = serve()
    render(<Dashboard client={client} investigationId="inv_001" />)
    await openQ001()
    await waitFor(() => expect(to('GET /market/candles')[0]!.query).toMatchObject({ interval: '1m', from_date: '2026-12-15', to_date: '2026-12-15' }))
    const trade = within(await screen.findByRole('region', { name: 'Trade Q-001' }))
    expect(trade.getByText('Gross P&L').nextElementSibling).toHaveTextContent('−₹4,500.00')
    await waitFor(() => expect(trade.getByText('Planned stop').nextElementSibling).toHaveTextContent('₹1,480.00'))
    expect(trade.getByText('2 of 2 fills are drawn on the chart.')).toBeVisible()
    const rows = within(trade.getByRole('table')).getAllByRole('row').slice(1).map((row) => row.textContent)
    expect(rows[0]).toMatch(/Buy.*100.*₹1,500\.00.*10:15:00 IST.*Bar closing 10:15.*E1/)
    expect(rows[1]).toMatch(/Sell.*100.*₹1,455\.00.*11:42:00 IST.*Bar closing 11:42.*E2/)
    const { series } = drawn()
    const data = (name: string) => series.find((item) => item.name === name)?.data as number[][]
    expect(data('Buy').map(([, price]) => price)).toEqual([1500])
    expect(data('Sell').map(([, price]) => price)).toEqual([1455])
    expect(data('Planned stop').map(([, price]) => price)).toEqual([1480, 1480])
    expect(document.activeElement).toHaveTextContent('Price chart')
  })

  test('without an investigation the plan is unavailable and no stop is drawn', async () => {
    render(<Dashboard client={serve().client} />)
    await openQ001()
    const trade = within(await screen.findByRole('region', { name: 'Trade Q-001' }))
    expect(trade.getByText('Planned stop').nextElementSibling).toHaveTextContent('Unavailable')
    expect(trade.getByText(/No investigation is loaded/)).toBeVisible()
    await screen.findByRole('table', { name: /Bars/ })
    expect(drawn().series.map(({ name }) => name)).not.toContain('Planned stop')
  })

  test('a plan without a stop says none was recorded', async () => {
    render(<Dashboard client={serve().client} investigation={example('q-001-missing-stop')} />)
    await openQ001()
    const trade = within(await screen.findByRole('region', { name: 'Trade Q-001' }))
    expect(trade.getByText('Planned stop').nextElementSibling).toHaveTextContent('None recorded')
  })

  test('on daily bars both fills stay in the table and are counted as not drawn', async () => {
    render(<Dashboard client={serve().client} investigationId="inv_001" />)
    await openQ001()
    await user.click(screen.getByRole('radio', { name: '1 day' }))
    const trade = within(screen.getByRole('region', { name: 'Trade Q-001' }))
    expect(await trade.findByText(/2 of 2 fills are not drawn/)).toBeVisible()
    expect(trade.getAllByText('Not drawn')).toHaveLength(2)
    expect(drawn().series.map(({ name }) => name)).not.toContain('Planned stop')
  })

  test('a 404 for the bars of an own trade keeps the trade visible', async () => {
    const { client } = serve({ 'GET /market/candles': () => json(example('q-001-denied-404'), 404) })
    render(<Dashboard client={client} />)
    await openQ001()
    expect(await screen.findByText('No market data for this trade')).toBeVisible()
    expect(within(screen.getByRole('region', { name: 'Trade Q-001' })).getByText('Gross P&L').nextElementSibling).toHaveTextContent('−₹4,500.00')
  })

  test('a 404 for any other instrument is only not found', async () => {
    const { client } = serve({ 'GET /market/candles': () => json(example('q-001-denied-404'), 404) })
    render(<Dashboard client={client} />)
    await pickInstrument()
    expect(await screen.findByText('Instrument not found')).toBeVisible()
  })

  test('the evidence drawer lists findings, sources, limits and the hypothetical sale apart', async () => {
    render(<Dashboard client={serve().client} investigationId="inv_001" />)
    await openQ001()
    await user.click(await screen.findByRole('button', { name: 'Show evidence' }))
    const drawer = within(screen.getByRole('dialog', { name: 'Evidence for trade Q-001' }))
    const findings = within(drawer.getByRole('heading', { name: 'Findings' }).closest('section')!)
    for (const [name, amount] of [['Gross P&L', '−₹4,500.00'], ['Planned risk', '₹2,000.00'], ['Above the risk limit', '₹1,000.00'], ['Loss beyond the plan', '₹2,500.00']] as const) {
      expect(findings.getByText(name).closest('li')).toHaveTextContent(amount)
    }
    const e3 = drawer.getByRole('listitem', { name: 'Source E3' })
    expect(e3).toHaveTextContent('fixture-v1/Q-001/plan-v1')
    expect(e3).toHaveTextContent('₹1,480.00')
    expect(drawer.getByText('Gross amounts exclude charges. Exit price does not establish intent.')).toBeVisible()
    const hypothetical = drawer.getByRole('heading', { name: /Hypothetical/ }).closest('section')!
    expect(hypothetical).toHaveTextContent('−₹2,000.00')
    expect(hypothetical).toHaveTextContent('Execution at the planned stop was not guaranteed.')
    await user.click(drawer.getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  test('a marker link opens the drawer at its own source', async () => {
    render(<Dashboard client={serve().client} investigationId="inv_001" />)
    await openQ001()
    await user.click(await screen.findByRole('button', { name: 'Evidence E2' }))
    expect(screen.getByRole('listitem', { name: 'Source E2' })).toHaveFocus()
  })

  test('findings about another trade are not shown as findings of this one', async () => {
    const other = { ...q001, trade_id: 'Q-002' }
    render(<Dashboard client={serve({ 'GET /trades': () => json({ items: [other], next_cursor: null }) }).client} investigationId="inv_001" />)
    await user.click(await screen.findByRole('button', { name: 'Q-002' }))
    await user.click(await screen.findByRole('button', { name: 'Show evidence' }))
    const drawer = within(screen.getByRole('dialog'))
    expect(await drawer.findByText('The loaded investigation does not cover this trade')).toBeVisible()
    expect(drawer.queryByText('₹2,000.00')).toBeNull()
  })

  const openEvidence = async (report: Schemas['Report'], trade = 'Q-001') => {
    const trades = [q001, { ...q001, trade_id: 'Q-002', fills: q001.fills.map((fill) => ({ ...fill, fill_id: `${fill.fill_id}1`, order_id: `${fill.order_id}1` })) }]
    trades[1]!.fills[0] = { ...trades[1]!.fills[0]!, fill_id: 'f21', order_id: 'o21' }
    const { client } = serve({
      'GET /trades': () => json({ items: trades, next_cursor: null }),
      'GET /investigations/inv_001': () => json(report),
    })
    render(<Dashboard client={client} investigationId="inv_001" />)
    await user.click(await screen.findByRole('button', { name: trade }))
    await user.click(await screen.findByRole('button', { name: 'Show evidence' }))
    const dialog = screen.getByRole('dialog', { name: `Evidence for trade ${trade}` })
    await within(dialog).findByRole('heading', { name: 'Findings' })
    return { dialog, drawer: within(dialog) }
  }
  const sourceIds = (dialog: HTMLElement) => [...dialog.querySelectorAll<HTMLElement>('[data-source]')].map((item) => item.dataset.source)

  test.each([
    ['only F02', (report: Schemas['Report']) => report],
    ['a failed F01', (report: Schemas['Report']): Schemas['Report'] => ({
      ...report, workflows: ['F01', 'F02'], workflow_results: { ...report.workflow_results, F01: { status: 'failed', reason: 'The trade could not be read.' } },
    })],
    ['an F01 about the open trade itself', (report: Schemas['Report']): Schemas['Report'] => ({
      ...report, workflows: ['F01', 'F02'], workflow_results: { ...report.workflow_results, F01: { trade_id: 'Q-001', open_quantity: 100, reason: 'Still open.', evidence: ['E4'] } },
    })],
  ])('with %s, the amounts and sources of Q-002 never appear under Q-001', async (_, build) => {
    const { dialog, drawer } = await openEvidence(build(f02Report()))
    expect(dialog).not.toHaveTextContent('₹2,000.00')
    expect(dialog).not.toHaveTextContent('Q-002')
    expect(dialog).not.toHaveTextContent('₹1,480.00')
    expect(drawer.getByText('2 findings are not shown, because the report does not tie them to this trade.')).toBeVisible()
    expect(drawer.getByText('2 sources are not shown, because the report does not tie them to this trade.')).toBeVisible()
    expect(sourceIds(dialog)).toEqual(['E4', 'E5'])
    const rule = drawer.getByRole('heading', { name: 'Rule check of this trade' }).closest('section')!
    expect(rule).toHaveTextContent(/Planned risk.*Pass.*₹500\.00.*₹1,000\.00.*₹0\.00/)
    expect(rule).not.toHaveTextContent('Violation')
    expect(within(drawer.getByRole('listitem', { name: 'Source E5' })).getByText('Plan of trade').nextElementSibling).toHaveTextContent('Q-001')
    expect(drawer.queryByRole('heading', { name: /Hypothetical/ })).toBeNull()
  })

  test('the violating trade of the same report shows its own typed result', async () => {
    const { dialog, drawer } = await openEvidence(f02Report(), 'Q-002')
    const rule = drawer.getByRole('heading', { name: 'Rule check of this trade' }).closest('section')!
    expect(rule).toHaveTextContent(/Planned risk.*Violation.*₹2,000\.00.*₹1,000\.00.*₹1,000\.00/)
    expect(sourceIds(dialog)).toEqual(['E1', 'E3'])
    expect(dialog).not.toHaveTextContent('₹500.00')
  })

  test('with Q-001 as the violating trade, its amounts come from its own rule check', async () => {
    const report = f02Report()
    const text = JSON.stringify(report).replaceAll('Q-002', 'Q-X').replaceAll('Q-001', 'Q-002').replaceAll('Q-X', 'Q-001')
      .replaceAll('"f21"', '"fx"').replaceAll('"f1"', '"f21"').replaceAll('"fx"', '"f1"').replaceAll('"o21"', '"ox"').replaceAll('"o1"', '"o21"').replaceAll('"ox"', '"o1"')
    const { dialog, drawer } = await openEvidence(JSON.parse(text))
    const rule = drawer.getByRole('heading', { name: 'Rule check of this trade' }).closest('section')!
    expect(rule).toHaveTextContent(/Planned risk.*Violation.*₹2,000\.00.*₹1,000\.00.*₹1,000\.00/)
    expect(sourceIds(dialog)).toEqual(['E1', 'E3'])
    expect(dialog).not.toHaveTextContent('₹500.00')
  })

  test('an excess that only another trade has is withheld even when F01 is about this trade', async () => {
    const report: Schemas['Report'] = example('q-001-completed')
    const strategy = report.workflow_results.F02 as Schemas['Strategy']
    strategy.assessments[0]!.trade_id = 'Q-002'
    const { drawer } = await openEvidence(report)
    expect(drawer.getByText('Loss beyond the plan').closest('li')).toHaveTextContent('₹2,500.00')
    expect(drawer.queryByText('Above the risk limit')).toBeNull()
    expect(drawer.getByText('1 finding is not shown, because the report does not tie it to this trade.')).toBeVisible()
  })

  test('findings, sources and the hypothetical sale of the F01 trade stay away from another assessed trade', async () => {
    const report: Schemas['Report'] = example('q-001-completed')
    report.workflow_results.F02 = f02Report().workflow_results.F02
    // Q-002 cites only its own two sources. Q-001 keeps F01, its findings and its hypothetical sale.
    const [other, own] = (report.workflow_results.F02 as Schemas['Strategy']).assessments
    other!.rules[0]!.evidence = ['E4', 'E5']
    own!.rules[0]!.evidence = ['E1', 'E3']
    const [buy, plan] = f02Report().sources
    report.sources.push({ ...buy!, id: 'E4' }, { ...plan!, id: 'E5' })
    const { dialog, drawer } = await openEvidence(report, 'Q-002')
    expect(drawer.queryByText('Gross P&L')).toBeNull()
    expect(drawer.queryByText('Loss beyond the plan')).toBeNull()
    expect(drawer.queryByRole('heading', { name: 'Hypothetical sale at the stop' })).toBeNull()
    expect(sourceIds(dialog)).toEqual(['E4', 'E5'])
  })

  const UNNAMED = 'The report does not say which trade this was about.'

  test('a trade left out of the rule check shows its own reason, and no other one', async () => {
    const { dialog, drawer } = await openEvidence(unassessedReport())
    const gap = drawer.getByText('The rules of this trade could not be read').closest('[role]')!
    expect(gap).toHaveTextContent('The rule lookup timed out.')
    expect(dialog).not.toHaveTextContent('No rule version was effective at entry.')
    expect(dialog).not.toHaveTextContent(/does not cover this trade/)
    expect(dialog).not.toHaveTextContent('₹2,000.00')
    expect(drawer.queryByRole('heading', { name: 'Rule check of this trade' })).toBeNull()
  })

  test('a trade without an active rule says so', async () => {
    const report = unassessedReport()
    ;(report.workflow_results.F02 as Schemas['Strategy']).unassessed!.forEach((entry) => {
      entry.trade_id = entry.trade_id === 'Q-001' ? 'T-201' : 'Q-001'
    })
    const { dialog, drawer } = await openEvidence(report)
    const gap = drawer.getByText('No rule applied to this trade').closest('[role]')!
    expect(gap).toHaveTextContent('No rule version was effective at entry.')
    expect(dialog).not.toHaveTextContent('The rule lookup timed out.')
  })

  test('the reasons of unassessed trades stay away from an assessed one', async () => {
    const { dialog } = await openEvidence(unassessedReport(), 'Q-002')
    expect(dialog).not.toHaveTextContent('The rule lookup timed out.')
    expect(dialog).not.toHaveTextContent('No rule version was effective at entry.')
  })

  test.each(['Q-001', 'Q-002'])('a failed F01 shows its reason to %s without tying it to that trade', async (trade) => {
    const { drawer } = await openEvidence(withF01(failedF01), trade)
    const gap = drawer.getByText('The trade autopsy in this report failed').closest('[role]')!
    expect(gap).toHaveTextContent('The trade could not be read.')
    expect(gap).toHaveTextContent(UNNAMED)
  })

  test('a failed F01 also shows its reason to a trade that the report does not name', async () => {
    const report = withF01(failedF01)
    const strategy = report.workflow_results.F02 as Schemas['Strategy']
    strategy.assessments.find(({ trade_id }) => trade_id === 'Q-001')!.trade_id = 'Q-003'
    render(<Dashboard client={serve().client} investigation={report} />)
    await openQ001()
    await user.click(await screen.findByRole('button', { name: 'Show evidence' }))
    const dialog = screen.getByRole('dialog')
    expect(within(dialog).getByText('The loaded investigation names no result for this trade')).toBeVisible()
    expect(dialog).toHaveTextContent('The trade could not be read.')
    expect(dialog).toHaveTextContent(UNNAMED)
    expect(dialog).not.toHaveTextContent('₹')
  })

  test('a failed rule check shows its reason beside the findings of F01', async () => {
    const { drawer } = await openEvidence({ ...example('q-001-partial'), investigation_id: 'inv_001' })
    const gap = drawer.getByText('The rule check in this report failed').closest('[role]')!
    expect(gap).toHaveTextContent('The strategy rules could not be read in time.')
    expect(drawer.getByText('Loss beyond the plan').closest('li')).toHaveTextContent('₹2,500.00')
  })

  test('an F01 about an open trade shows its reason under that trade only', async () => {
    const own = await openEvidence(withF01(openF01))
    const gap = own.drawer.getByText('This trade was still open, so it has no trade autopsy').closest('[role]')!
    expect(gap).toHaveTextContent(openF01.reason)
    expect(gap).not.toHaveTextContent(UNNAMED)
    cleanup()
    const other = await openEvidence(withF01(openF01), 'Q-002')
    expect(other.dialog).not.toHaveTextContent(openF01.reason)
  })

  test('an unknown rule amount is unavailable and never zero', async () => {
    const { drawer } = await openEvidence({ ...example('q-001-missing-stop'), investigation_id: 'inv_001' })
    const rule = within(drawer.getByRole('heading', { name: 'Rule check of this trade' }).closest('section')!)
    expect(rule.getByText('Result').nextElementSibling).toHaveTextContent('Unknown')
    expect(rule.getByText('This trade').nextElementSibling).toHaveTextContent(/^Unavailable$/)
    expect(rule.getByText('Limit').nextElementSibling).toHaveTextContent('₹1,000.00')
    expect(rule.getByText('Above the limit').nextElementSibling).toHaveTextContent(/^Unavailable$/)
    expect(rule.getByText('No recorded stop at entry.')).toBeVisible()
  })

  test('the full Q-001 report withholds nothing', async () => {
    const { dialog } = await openEvidence(example('q-001-completed'))
    expect(sourceIds(dialog)).toEqual(['E1', 'E2', 'E3'])
    expect(dialog).not.toHaveTextContent(/not shown/)
  })

  test.each([
    ['q-001-failed', /failed/i],
    ['q-001-cancelled', /cancelled/i],
    ['q-001-needs-clarification', /waiting for an answer/i],
  ])('%s gives no plan and says why', async (name, reason) => {
    render(<Dashboard client={serve().client} investigation={example(name)} />)
    await openQ001()
    const trade = within(await screen.findByRole('region', { name: 'Trade Q-001' }))
    expect(trade.getByText('Planned stop').nextElementSibling).toHaveTextContent('Unavailable')
    expect(trade.getByText(reason)).toBeVisible()
  })
})

test('hostile server text is shown as text', async () => {
  const hostile = '<img/src=x/onerror=alert(1)>'
  const { client } = serve({
    'GET /trades': () => json({ items: [{ ...q001, trade_id: hostile, symbol: '<script>alert(1)</script>' }], next_cursor: null }),
    'GET /market/candles': () => refuse(500, 'INTERNAL', '<b onclick=alert(1)>boom</b>'),
  })
  const { container } = render(<Dashboard client={client} />)
  await user.click(await screen.findByRole('button', { name: hostile }))
  expect(await screen.findByText(/<b onclick=alert\(1\)>boom<\/b>/)).toBeVisible()
  expect(container.querySelector('img, script, b, [onclick], [onerror]')).toBeNull()
})

test('only reads, and only with the documented routes', async () => {
  const { client, calls } = serve()
  render(<Dashboard client={client} investigationId="inv_001" />)
  await openQ001()
  await screen.findByRole('table', { name: /Bars/ })
  expect(new Set(calls.map(({ method }) => method))).toEqual(new Set(['GET']))
  expect(calls.every(({ path }) => !path.endsWith('/events'))).toBe(true)
  expect(window.localStorage.length + window.sessionStorage.length).toBe(0)
})
