import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { StrictMode, Suspense, startTransition, use } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'
import { createClient } from '../../src/api/client'
import type { Schemas } from '../../src/api/operations'
import { ORIGIN } from '../api/support'
import { PaperTrading } from '../../src/paper/PaperTrading'
import { example, json, later, portfolio, refuse, serve } from '../dashboard/support'

// Copied from API contracts section 4. The account is the separate fresh one at 10:00.
const CLOCK = '2026-12-15T10:00:00+05:30'
const account = (changes: Partial<Schemas['Portfolio']> = {}) =>
  portfolio({ dataset_id: 'simulator-v1', as_of: CLOCK, replay_at: CLOCK, cash: '100000.00', realised_gross_pnl: '0.00', equity: '100000.00', ...changes })
const compliant: Schemas['Preview'] = {
  status: 'compliant',
  preview_id: 'pv_007',
  expires_at: '2026-12-23T08:01:00Z',
  replay_at: CLOCK,
  quote: { id: 'q7', price: '200.00', source: 'simulator-v1', at: CLOCK },
  rule_version: 1,
  checks: [
    { rule: 'stop_below_entry', actual: '190.00', threshold: '200.00', state: 'pass' },
    { rule: 'planned_risk', actual: '1000.00', threshold: '1000.00', state: 'pass' },
    { rule: 'projected_daily_loss', actual: '1000.00', threshold: '3000.00', state: 'pass' },
    { rule: 'daily_entries', actual: 1, threshold: 5, state: 'pass' },
    { rule: 'exposure_pct', actual: '20.00', threshold: '25.00', state: 'pass' },
    { rule: 'cash_required', actual: '20000.00', threshold: '100000.00', state: 'pass' },
  ],
  evidence: ['q7', 'rule-v1', 'acct_demo-rev7'],
}
const refused: Schemas['Preview'] = {
  ...compliant,
  status: 'violation',
  preview_id: null,
  expires_at: null,
  checks: [
    { rule: 'planned_risk', actual: '1000.004', threshold: '1000.00', state: 'violation' },
    { rule: 'exposure_pct', actual: null, threshold: '25.00', state: 'unknown' },
    { rule: 'existing_position', actual: true, threshold: false, state: 'violation' },
  ],
}
const receipt: Schemas['Receipt'] = {
  order_id: 'ord_008', trade_id: 'trd_008', fill_id: 'fill_008', status: 'filled', simulated: true,
  quantity: 100, price: '200.00', cash_after: '80000.00', account_revision: 8,
}
const position: Schemas['Position'] = {
  trade_id: 'trd_008', instrument_id: 'sim_abc', symbol: 'ABC', segment: 'intraday', state: 'open', open_qty: 100,
  average_entry: '200.00', mark: '205.00', mark_at: CLOCK, source: 'fixture-a', unrealised_gross_pnl: '500.00',
}

const server = (routes: Parameters<typeof serve>[0] = {}) =>
  serve({
    'GET /portfolio': () => json(account()),
    'POST /paper/previews': () => json(compliant),
    'POST /paper/orders': () => json(receipt, 201),
    ...routes,
  })
const user = userEvent.setup()
const button = (name: string | RegExp) => screen.getByRole('button', { name })
const REVIEW = 'Review and confirm'
const PLACE = 'Place simulated order'

async function fillTicket(quantity = '100', stop = '190.00') {
  await screen.findByRole('option', { name: /ABC/ })
  await user.selectOptions(screen.getByRole('combobox', { name: 'Instrument' }), 'sim_abc')
  await user.type(screen.getByLabelText('Quantity'), quantity)
  await user.type(screen.getByLabelText('Planned stop (₹)'), stop)
}
async function check() {
  await waitFor(() => expect(button('Check this order')).toBeEnabled())
  await user.click(button('Check this order'))
}
async function openConfirmation() {
  await fillTicket()
  await check()
  await user.click(await screen.findByRole('button', { name: REVIEW }))
}
const confirmOnce = async () => {
  await openConfirmation()
  await user.click(button(PLACE))
}

let now = 0
beforeEach(() => {
  now = 5_000
  vi.spyOn(performance, 'now').mockImplementation(() => now)
})
afterEach(() => vi.restoreAllMocks())

describe('ticket', () => {
  test('a buy sends the exact inputs, with the stop as the text that was typed', async () => {
    const { client, to } = server()
    render(<PaperTrading client={client} />)
    await fillTicket('100', '190.10')
    await check()
    await screen.findByText('Every check passed')
    expect(to('POST /paper/previews').map(({ body }) => body)).toEqual([
      { instrument_id: 'sim_abc', segment: 'intraday', side: 'buy', quantity: 100, stop: '190.10' },
    ])
    expect(to('POST /paper/orders')).toHaveLength(0)
  })

  test.each([
    ['0', '190', /whole number/],
    ['1.5', '190', /whole number/],
    ['1e3', '190', /whole number/],
    ['9007199254740992', '190', /whole number/],
    ['100', '0.00', /positive amount/],
    ['100', '1,000', /positive amount/],
    ['100', '1.1234567', /positive amount/],
  ])('quantity %s and stop %s are refused without a request', async (quantity, stop, message) => {
    const { client, to } = server()
    render(<PaperTrading client={client} />)
    await fillTicket(quantity, stop)
    await check()
    expect(screen.getByText(message)).toBeVisible()
    expect(document.activeElement).toHaveAttribute('aria-invalid', 'true')
    expect(document.activeElement).toHaveAccessibleDescription(message)
    expect(to('POST /paper/previews')).toHaveLength(0)
  })

  test('a full exit sends the trade and its whole quantity, and no stop', async () => {
    const { client, to } = server({ 'GET /portfolio': () => json(account({ positions: [position] })) })
    render(<PaperTrading client={client} />)
    await user.click(screen.getByRole('radio', { name: 'Sell, full exit' }))
    await user.selectOptions(await screen.findByLabelText('Position'), 'trd_008')
    expect(screen.queryByLabelText('Quantity')).toBeNull()
    expect(screen.queryByLabelText('Planned stop (₹)')).toBeNull()
    await check()
    await screen.findByText('Every check passed')
    expect(to('POST /paper/previews')[0]!.body).toEqual({
      instrument_id: 'sim_abc', segment: 'intraday', side: 'sell', quantity: 100, trade_id: 'trd_008',
    })
  })

  test('without an open position there is nothing to exit', async () => {
    render(<PaperTrading client={server().client} />)
    await user.click(screen.getByRole('radio', { name: 'Sell, full exit' }))
    expect(await screen.findByText('No open position to exit')).toBeVisible()
  })

  test('a denied account blocks the ticket and shows the trace ID', async () => {
    render(<PaperTrading client={server({ 'GET /portfolio': () => refuse(403, 'FORBIDDEN') }).client} />)
    const panel = (await screen.findByText('The account cannot be shown')).closest('[role]')!
    expect(panel).toHaveTextContent('Access denied')
    expect(panel).toHaveTextContent('Trace ID tr_777')
    expect(button('Check this order')).toBeDisabled()
  })
})

describe('preview', () => {
  test('shows every check with the server amounts, the quote and its time', async () => {
    render(<PaperTrading client={server().client} />)
    await fillTicket()
    await check()
    const table = await screen.findByRole('table', { name: /Checks/ })
    const rows = within(table).getAllByRole('row').slice(1).map((row) => [...row.children].map((cell) => cell.textContent))
    expect(rows).toEqual([
      ['Stop below the price', 'Pass', '₹190.00', '₹200.00'],
      ['Planned risk', 'Pass', '₹1,000.00', '₹1,000.00'],
      ['Projected loss for the day', 'Pass', '₹1,000.00', '₹3,000.00'],
      ['Entries for the day', 'Pass', '1', '5'],
      ['Exposure', 'Pass', '20.00%', '25.00%'],
      ['Cash needed', 'Pass', '₹20,000.00', '₹1,00,000.00'],
    ])
    const preview = within(screen.getByRole('region', { name: 'Preview' }))
    expect(preview.getByText('Price').nextElementSibling).toHaveTextContent('₹200.00')
    expect(preview.getByText('Price time').nextElementSibling).toHaveTextContent('15 Dec 2026, 10:00:00 IST')
  })

  test('a refused order shows why, keeps unknown apart from zero and cannot be confirmed', async () => {
    render(<PaperTrading client={server({ 'POST /paper/previews': () => json(refused) }).client} />)
    await fillTicket()
    await check()
    expect(await screen.findByText('This order breaks a rule')).toBeVisible()
    const table = screen.getByRole('table', { name: /Checks/ })
    expect(table).toHaveTextContent('₹1,000.00 (exactly ₹1,000.004)')
    const exposure = within(table).getByText('Exposure').closest('tr')!
    expect([...exposure.children].map((cell) => cell.textContent)).toEqual(['Exposure', 'Unknown', 'Unavailable', '25.00%'])
    expect(within(table).getByText('Position already open').closest('tr')).toHaveTextContent('ViolationYesNo')
    expect(screen.queryByRole('button', { name: REVIEW })).toBeNull()
  })

  test.each([
    ['incomplete', { status: 'incomplete', preview_id: null, expires_at: null, quote: null, checks: [] }],
    ['compliant without an ID', { preview_id: null }],
    ['a violation that carries an ID', { status: 'violation' }],
  ])('%s cannot be confirmed', async (_, changes) => {
    const { client } = server({ 'POST /paper/previews': () => json({ ...compliant, ...changes }) })
    render(<PaperTrading client={client} />)
    await fillTicket()
    await check()
    await screen.findByRole('region', { name: 'Preview' })
    await waitFor(() => expect(screen.queryByText('Checking the order')).toBeNull())
    expect(screen.queryByRole('button', { name: REVIEW })).toBeNull()
  })

  test('a 422 names the field', async () => {
    const reply = () => refuse(422, 'VALIDATION_ERROR', 'Check the indicated fields.', { fields: [{ path: 'quantity', code: 'out_of_range' }] })
    render(<PaperTrading client={server({ 'POST /paper/previews': reply }).client} />)
    await fillTicket()
    await check()
    expect(await screen.findByText('quantity: out of range')).toBeVisible()
    expect(screen.getByText('Trace ID tr_777')).toBeVisible()
  })

  test.each([
    ['quantity', () => user.type(screen.getByLabelText('Quantity'), '0')],
    ['stop', () => user.type(screen.getByLabelText('Planned stop (₹)'), '1')],
    ['segment', () => user.selectOptions(screen.getByLabelText('Segment'), 'delivery')],
    ['side', () => user.click(screen.getByRole('radio', { name: 'Sell, full exit' }))],
  ])('changing the %s disables confirmation', async (_, change) => {
    render(<PaperTrading client={server().client} />)
    await fillTicket()
    await check()
    expect(await screen.findByRole('button', { name: REVIEW })).toBeEnabled()
    await change()
    expect(button(REVIEW)).toBeDisabled()
    expect(screen.getByText(/The order was changed/)).toBeVisible()
  })

  test('an answer to an older ticket is ignored', async () => {
    const slow = later()
    const { client, to } = server({ 'POST /paper/previews': () => slow.response })
    render(<PaperTrading client={client} />)
    await fillTicket()
    await check()
    await user.type(screen.getByLabelText('Quantity'), '0')
    expect(to('POST /paper/previews')[0]!.signal.aborted).toBe(true)
    await act(async () => slow.release(json(compliant)))
    expect(screen.queryByText('Every check passed')).toBeNull()
  })

  test.each([
    ['revision', { account_revision: 8 }, /The account changed/],
    ['replay clock', { replay_at: '2026-12-15T10:01:00+05:30' }, /The replay clock moved/],
  ])('a new account %s disables confirmation', async (_, changes, reason) => {
    let current = account()
    render(<PaperTrading client={server({ 'GET /portfolio': () => json(current) }).client} />)
    await fillTicket()
    await check()
    expect(await screen.findByRole('button', { name: REVIEW })).toBeEnabled()
    current = account(changes)
    await user.click(button('Refresh'))
    expect(await screen.findByText(reason)).toBeVisible()
    expect(button(REVIEW)).toBeDisabled()
  })

  test('a preview made at another replay time than the account on screen cannot be confirmed', async () => {
    const { client } = server({ 'POST /paper/previews': () => json({ ...compliant, replay_at: '2026-12-15T04:31:00Z' }) })
    render(<PaperTrading client={client} />)
    await fillTicket()
    await check()
    expect(await screen.findByText(/The replay clock moved/)).toBeVisible()
    expect(button(REVIEW)).toBeDisabled()
  })

  test('60 seconds count from the moment the request was sent, whatever the PC clock says', async () => {
    vi.spyOn(Date, 'now').mockReturnValue(Date.parse('2030-01-01T00:00:00Z'))
    const slow = later()
    const { client, to } = server({ 'POST /paper/previews': () => slow.response })
    render(<PaperTrading client={client} />)
    await fillTicket()
    await check()
    now += 20_000
    await act(async () => slow.release(json(compliant)))
    expect(await screen.findByText('40 seconds left to confirm.')).toBeVisible()
    await user.click(button(REVIEW))
    // Not one tick has run since. The click itself must notice the time.
    now += 40_000
    await user.click(button(PLACE))
    expect(await screen.findByText(/This preview has expired/)).toBeVisible()
    expect(button(REVIEW)).toBeDisabled()
    expect(to('POST /paper/orders')).toHaveLength(0)
  })

  test('the countdown reaches the end by itself', async () => {
    render(<PaperTrading client={server().client} />)
    await fillTicket()
    await check()
    await screen.findByRole('button', { name: REVIEW })
    now += 60_000
    expect(await screen.findByText(/This preview has expired/, {}, { timeout: 3_000 })).toBeVisible()
    expect(button(REVIEW)).toBeDisabled()
  })
})

describe('confirmation', () => {
  test('nothing is ordered until that exact preview is confirmed, and going back orders nothing', async () => {
    const { client, to } = server()
    render(<PaperTrading client={client} />)
    await openConfirmation()
    const dialog = within(screen.getByRole('dialog', { name: 'Confirm this simulated order' }))
    expect(dialog.getByText('Buy 100 ABC')).toBeVisible()
    expect(dialog.getByText('Price').nextElementSibling).toHaveTextContent('₹200.00')
    expect(dialog.getByText('Cash needed').nextElementSibling).toHaveTextContent('₹20,000.00')
    expect(dialog.getByText('Preview').nextElementSibling).toHaveTextContent('pv_007')
    await user.click(dialog.getByRole('button', { name: 'Go back' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(to('POST /paper/orders')).toHaveLength(0)
  })

  test('sends the preview ID with one random key and shows the receipt', async () => {
    const { client, calls, to } = server()
    render(<PaperTrading client={client} />)
    await confirmOnce()
    const result = within(await screen.findByRole('region', { name: 'Receipt' }))
    for (const [name, value] of [['Order', 'ord_008'], ['Trade', 'trd_008'], ['Fill', 'fill_008'], ['Quantity', '100'], ['Price', '₹200.00'], ['Cash after', '₹80,000.00'], ['Account revision', '8']] as const) {
      expect(result.getByText(name).nextElementSibling).toHaveTextContent(value)
    }
    expect(result.getByText(/Simulated/)).toBeVisible()
    const [order] = to('POST /paper/orders')
    expect(order!.body).toEqual({ preview_id: 'pv_007', confirmed: true })
    expect(order!.key).toMatch(/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/)
    expect(JSON.stringify([window.localStorage, window.sessionStorage, document.title, window.location.href])).not.toContain(order!.key)
    expect(calls.every(({ query }) => Object.keys(query).length === 0)).toBe(true)
    // The preview is used, so it cannot be confirmed again.
    expect(screen.queryByRole('button', { name: REVIEW })).toBeNull()
  })

  test('a double click sends one request', async () => {
    const { client, to } = server({ 'POST /paper/orders': () => later().response })
    render(<PaperTrading client={client} />)
    await openConfirmation()
    const place = button(PLACE)
    // Both events reach the same button before React draws again.
    act(() => {
      fireEvent.click(place)
      fireEvent.click(place)
    })
    expect(await screen.findByText('Placing the simulated order')).toBeVisible()
    expect(to('POST /paper/orders')).toHaveLength(1)
  })

  test.each([
    ['a lost connection', () => Promise.reject(new TypeError('failed'))],
    ['a 500', () => refuse(500, 'INTERNAL')],
    ['an unreadable answer', () => json('{', 201)],
  ])('after %s the outcome is unknown, and only the reader repeats it with the same key', async (_, fail) => {
    let attempts = 0
    const { client, to } = server({ 'POST /paper/orders': () => (attempts++ ? json(receipt, 201) : fail()) })
    render(<PaperTrading client={client} />)
    await confirmOnce()
    expect(await screen.findByText('The outcome is unknown')).toBeVisible()
    expect(screen.getByText(/may or may not have been placed/)).toBeVisible()
    // A new order now could buy twice.
    expect(button('Check this order')).toBeDisabled()
    await act(() => new Promise((resolve) => setTimeout(resolve, 50)))
    expect(to('POST /paper/orders')).toHaveLength(1)
    now += 120_000 // A committed receipt is returned even after the preview expired.
    await user.click(button('Send the same confirmation again'))
    await screen.findByRole('region', { name: 'Receipt' })
    const [first, second] = to('POST /paper/orders')
    expect(second!.key).toBe(first!.key)
    expect(second!.body).toEqual(first!.body)
  })

  test('a repeat that is only refused at the door leaves the first outcome unknown', async () => {
    const replies = [() => refuse(500, 'INTERNAL'), () => refuse(401, 'UNAUTHENTICATED'), () => refuse(409, 'PREVIEW_STALE')]
    const { client, to } = server({ 'POST /paper/orders': () => replies.shift()!() })
    render(<PaperTrading client={client} />)
    await confirmOnce()
    await screen.findByText('The outcome is unknown')
    await user.click(button('Send the same confirmation again'))
    expect(await screen.findByText(/Sign in again/)).toBeVisible()
    expect(screen.getByText('The outcome is unknown')).toBeVisible()
    // A stored receipt is looked up first, so a 409 proves that this confirmation placed nothing.
    await user.click(button('Send the same confirmation again'))
    expect(await screen.findByText('The preview is out of date')).toBeVisible()
    expect(new Set(to('POST /paper/orders').map(({ key }) => key)).size).toBe(1)
  })

  test('an unknown outcome survives leaving the page and coming back', async () => {
    let attempts = 0
    const { client, to } = server({ 'POST /paper/orders': () => (attempts++ ? json(receipt, 201) : refuse(503, 'UNAVAILABLE')) })
    const first = render(<PaperTrading client={client} />)
    await confirmOnce()
    await screen.findByText('The outcome is unknown')
    first.unmount()
    render(<PaperTrading client={client} />)
    expect(screen.getByText('The outcome is unknown')).toBeVisible()
    await user.click(button('Send the same confirmation again'))
    await screen.findByRole('region', { name: 'Receipt' })
    expect(new Set(to('POST /paper/orders').map(({ key }) => key)).size).toBe(1)
  })

  /** Confirms, leaves while the first answer is pending, and comes back. Orders are answered in the given sequence. */
  async function leaveAndReturn(...rest: (() => Response | Promise<Response>)[]) {
    const first = later()
    const replies = [() => first.response, ...rest]
    let signedOut = false
    const { client, to } = server({ 'POST /paper/orders': () => replies.shift()!() })
    // The credential is the only part that a test can take away, so it goes through the real client.
    const request = client.request
    const guarded = {
      ...client,
      request: (...args: Parameters<typeof request>) =>
        signedOut ? createClient({ baseUrl: ORIGIN, credential: () => undefined as never }).request(...args) : request(...args),
    } as typeof client
    const screenOne = render(<PaperTrading client={guarded} />)
    await confirmOnce()
    screenOne.unmount()
    const screenTwo = render(<PaperTrading client={guarded} />)
    expect(screen.getByText('The outcome is unknown')).toBeVisible()
    await screen.findByText('acct_demo, revision 7')
    return { client: guarded, to, screenTwo, answerFirst: (response: Response) => act(async () => first.release(response)), signOut: () => (signedOut = true) }
  }
  const repeat = () => user.click(button('Send the same confirmation again'))
  const refusals: [string, (() => Response) | null][] = [
    ['a 401', () => refuse(401, 'UNAUTHENTICATED')],
    ['a 403', () => refuse(403, 'FORBIDDEN')],
    ['a 404', () => refuse(404, 'NOT_FOUND')],
    ['a 422', () => refuse(422, 'VALIDATION_ERROR')],
    ['a missing credential', null],
  ]

  test('a receipt that arrives after the page was left reaches the page that is open now', async () => {
    const { answerFirst, to } = await leaveAndReturn()
    await answerFirst(json(receipt, 201))
    expect(await screen.findByRole('region', { name: 'Receipt' })).toHaveTextContent('ord_008')
    expect(screen.queryByText('The outcome is unknown')).toBeNull()
    expect(to('POST /paper/orders')).toHaveLength(1)
  })

  test.each(refusals)('%s on a repeat never says that the order was not placed', async (_, reply) => {
    const { signOut } = await leaveAndReturn(...(reply ? [reply] : []))
    if (!reply) signOut()
    await repeat()
    expect(await screen.findByText('The last attempt got no certain answer')).toBeVisible()
    expect(screen.getByText('The outcome is unknown')).toBeVisible()
    expect(screen.queryByText(/not placed|Nothing was placed/)).toBeNull()
    expect(button('Check this order')).toBeDisabled()
  })

  test.each(refusals)('after a late receipt, %s cannot turn a filled order into one that was not placed', async (_, reply) => {
    const { answerFirst, signOut } = await leaveAndReturn(...(reply ? [reply] : []))
    if (!reply) signOut()
    await answerFirst(json(receipt, 201))
    // The receipt should have replaced this button. A screen that still offers it gets it pressed.
    const again = screen.queryByRole('button', { name: 'Send the same confirmation again' })
    if (again) await user.click(again)
    await act(() => new Promise((resolve) => setTimeout(resolve, 50)))
    expect(screen.queryByText(/The order was not placed/)).toBeNull()
    expect(screen.getByRole('region', { name: 'Receipt' })).toBeVisible()
  })

  test.each(refusals)('a late receipt wins over %s on the repeat, in either order', async (_, reply) => {
    for (const receiptFirst of [true, false]) {
      const second = later()
      const { answerFirst, signOut, screenTwo } = await leaveAndReturn(() => second.response)
      if (!reply) signOut()
      await repeat()
      const refuseRepeat = () => act(async () => reply && second.release(reply()))
      if (receiptFirst) {
        await answerFirst(json(receipt, 201))
        await refuseRepeat()
      } else {
        await refuseRepeat()
        await answerFirst(json(receipt, 201))
      }
      expect(await screen.findByRole('region', { name: 'Receipt' })).toHaveTextContent('ord_008')
      expect(screen.queryByText(/not placed|outcome is unknown/)).toBeNull()
      screenTwo.unmount()
    }
  })

  test('a late refusal of the first attempt does not settle a repeat that may have been placed', async () => {
    const { answerFirst } = await leaveAndReturn(() => refuse(500, 'INTERNAL'))
    await repeat()
    await screen.findByText('The last attempt got no certain answer')
    await answerFirst(refuse(401, 'UNAUTHENTICATED'))
    expect(screen.getByText('The outcome is unknown')).toBeVisible()
    expect(screen.queryByText(/not placed/)).toBeNull()
  })

  test.each([
    ['receipt', () => json(receipt, 201)],
    ['409', () => refuse(409, 'PREVIEW_CONSUMED')],
  ])('a late %s for an older order leaves a newer unknown one alone', async (_, late) => {
    const { client, answerFirst, screenTwo, to } = await leaveAndReturn(
      () => json(receipt, 201),
      () => refuse(500, 'INTERNAL'),
      () => json({ ...receipt, order_id: 'ord_010' }, 201),
    )
    await repeat()
    await screen.findByRole('region', { name: 'Receipt' })
    await confirmOnce()
    await screen.findByText('The outcome is unknown')
    await answerFirst(late())
    expect(screen.getByText('The outcome is unknown')).toBeVisible()
    screenTwo.unmount()
    render(<PaperTrading client={client} />)
    expect(screen.getByText('The outcome is unknown')).toBeVisible()
    await repeat()
    expect(await screen.findByText('ord_010')).toBeVisible()
    const keys = to('POST /paper/orders').map(({ key }) => key)
    expect(keys[1]).toBe(keys[0])
    expect(keys[2]).not.toBe(keys[0])
    expect(keys[3]).toBe(keys[2])
  })

  test('409 PREVIEW_STALE asks for a new preview and sends nothing by itself', async () => {
    const { client, calls, to } = server({ 'POST /paper/orders': () => json(example('error-409'), 409) })
    render(<PaperTrading client={client} />)
    await confirmOnce()
    const title = await screen.findByText('The preview is out of date')
    expect(title.closest('[role]')).toHaveTextContent('Out of date')
    expect(screen.getByText(/The replay price changed\. Review a new preview/)).toBeVisible()
    expect(screen.getByText('Trace ID tr_012')).toBeVisible()
    const sent = calls.length
    await act(() => new Promise((resolve) => setTimeout(resolve, 50)))
    expect(calls).toHaveLength(sent)
    expect(screen.queryByRole('button', { name: REVIEW })).toBeNull()
    await check()
    await user.click(await screen.findByRole('button', { name: REVIEW }))
    await user.click(button(PLACE))
    await waitFor(() => expect(to('POST /paper/orders')).toHaveLength(2))
    const [first, second] = to('POST /paper/orders')
    expect(second!.key).not.toBe(first!.key)
  })

  test('409 PREVIEW_CONSUMED tells the reader to look at the account first', async () => {
    render(<PaperTrading client={server({ 'POST /paper/orders': () => refuse(409, 'PREVIEW_CONSUMED') }).client} />)
    await confirmOnce()
    expect(await screen.findByText('This preview was already used')).toBeVisible()
    expect(screen.getByText(/Refresh the account before you order again/)).toBeVisible()
  })

  test('a refusal before the order says that nothing was placed', async () => {
    render(<PaperTrading client={server({ 'POST /paper/orders': () => refuse(403, 'FORBIDDEN') }).client} />)
    await confirmOnce()
    const panel = (await screen.findByText('The order was not placed')).closest('[role]')!
    expect(panel).toHaveTextContent('Access denied')
    expect(button('Check this order')).toBeEnabled()
  })

  test('buys and then exits: cash 1,00,000 to 80,000 to 1,00,500, as the server reports it', async () => {
    let step = 0
    const states = [
      account(),
      account({ account_revision: 8, cash: '80000.00', unrealised_gross_pnl: '500.00', equity: '100500.00', positions: [position] }),
      account({ account_revision: 9, cash: '100500.00', realised_gross_pnl: '500.00', equity: '100500.00' }),
    ]
    const receipts = [receipt, { ...receipt, order_id: 'ord_009', fill_id: 'fill_009', price: '205.00', cash_after: '100500.00', account_revision: 9 }]
    const { client } = server({
      'GET /portfolio': () => json(states[step]),
      'POST /paper/orders': () => json(receipts[step++], 201),
    })
    render(<PaperTrading client={client} />)
    const cash = () => within(screen.getByRole('region', { name: 'Account' })).getByText('Cash').nextElementSibling
    await waitFor(() => expect(cash()).toHaveTextContent('₹1,00,000.00'))
    await confirmOnce()
    await waitFor(() => expect(cash()).toHaveTextContent('₹80,000.00'))
    await user.click(screen.getByRole('radio', { name: 'Sell, full exit' }))
    await user.selectOptions(await screen.findByLabelText('Position'), 'trd_008')
    await check()
    await user.click(await screen.findByRole('button', { name: REVIEW }))
    await user.click(button(PLACE))
    await waitFor(() => expect(cash()).toHaveTextContent('₹1,00,500.00'))
    expect(await screen.findByText('ord_009')).toBeVisible()
  })
})

describe('an answer that arrives while no paper screen is open', () => {
  const REPEAT = 'Send the same confirmation again'
  const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 50)))
  /** The account of the server moves on when it fills an order, whoever is watching. */
  function away() {
    const answers: ReturnType<typeof later>[] = []
    let filled = false
    const backend = server({
      'GET /portfolio': () => json(filled ? account({ account_revision: 8, cash: '80000.00' }) : account()),
      'POST /paper/orders': () => {
        answers.push(later())
        return answers.at(-1)!.response
      },
    })
    const open = () => render(<StrictMode><PaperTrading client={backend.client} /></StrictMode>)
    const answer = async (attempt: number, response: Response) => {
      if (response.status === 201) filled = true
      answers[attempt]!.release(response)
      await settle()
    }
    return { ...backend, open, answer, orders: () => backend.to('POST /paper/orders') }
  }
  const filled = () => json(receipt, 201)
  const RECEIPT = /ord_008.*trd_008.*fill_008/
  const NOT_PLACED = /The order was not placed.*Refused by the server/
  const STALE = /The preview is out of date.*Refused by the server/
  const UNKNOWN = /The outcome is unknown/
  const answers: [string, () => Response, RegExp][] = [
    ['a 201', filled, RECEIPT],
    ['a 409', () => refuse(409, 'PREVIEW_STALE'), STALE],
    ['a 401', () => refuse(401, 'UNAUTHENTICATED'), NOT_PLACED],
    ['a 500', () => refuse(500, 'INTERNAL'), UNKNOWN],
  ]
  const result = () => screen.getByRole('region', { name: 'Preview' })

  test.each(answers)('%s to the only attempt is shown on return', async (_, reply, text) => {
    const { open, answer, orders } = away()
    const first = open()
    await confirmOnce()
    first.unmount()
    await answer(0, reply())
    open()
    expect(result()).toHaveTextContent(text)
    expect(screen.queryByText('No order has been checked')).toBeNull()
    await settle()
    expect(result()).toHaveTextContent(text)
    expect(orders()).toHaveLength(1)
    expect(window.localStorage.length + window.sessionStorage.length).toBe(0)
    expect(document.cookie).toBe('')
  })

  test('the account is read again when the receipt is shown', async () => {
    const { open, answer, to } = away()
    const first = open()
    await confirmOnce()
    first.unmount()
    await answer(0, filled())
    const before = to('GET /portfolio').length
    open()
    const figures = within(screen.getByRole('region', { name: 'Account' }))
    await waitFor(() => expect(figures.getByText('Cash').nextElementSibling).toHaveTextContent('₹80,000.00'))
    expect(to('GET /portfolio').length).toBeGreaterThan(before)
  })

  test.each([
    ...answers.slice(0, 2),
    ['a 401', () => refuse(401, 'UNAUTHENTICATED'), UNKNOWN],
    ['a 500', () => refuse(500, 'INTERNAL'), UNKNOWN],
  ] as typeof answers)('%s to a repeat is shown on return', async (_, reply, text) => {
    const { open, answer, orders } = away()
    const first = open()
    await confirmOnce()
    await answer(0, refuse(500, 'INTERNAL'))
    await user.click(button(REPEAT))
    first.unmount()
    await answer(1, reply())
    open()
    expect(result()).toHaveTextContent(text)
    expect(screen.queryByText(/The order was not placed/)).toBeNull()
    expect(orders()).toHaveLength(2)
    expect(orders()[1]!.key).toBe(orders()[0]!.key)
  })

  test.each([
    ['a 409', () => refuse(409, 'PREVIEW_CONSUMED')],
    ['a 401', () => refuse(401, 'UNAUTHENTICATED')],
    ['a 500', () => refuse(500, 'INTERNAL')],
  ])('a receipt wins over %s to the other attempt, in either order', async (_, reply) => {
    for (const receiptFirst of [true, false]) {
      const { open, answer } = away()
      const first = open()
      await confirmOnce()
      first.unmount()
      const second = open()
      await screen.findByText('acct_demo, revision 7')
      await user.click(button(REPEAT))
      second.unmount()
      if (receiptFirst) await answer(0, filled())
      await answer(1, reply())
      if (!receiptFirst) await answer(0, filled())
      const third = open()
      expect(result()).toHaveTextContent(RECEIPT)
      expect(screen.queryByText(/not placed|outcome is unknown|already used/)).toBeNull()
      third.unmount()
    }
  })

  test('a result is shown once, and a later order is neither blocked nor replaced by it', async () => {
    const { open, answer, orders } = away()
    const first = open()
    await confirmOnce()
    first.unmount()
    await answer(0, refuse(401, 'UNAUTHENTICATED'))
    const second = open()
    expect(result()).toHaveTextContent(NOT_PLACED)
    second.unmount()
    const third = open()
    expect(screen.getByText('No order has been checked')).toBeVisible()
    await confirmOnce()
    expect(orders()).toHaveLength(2)
    expect(orders()[1]!.key).not.toBe(orders()[0]!.key)
    third.unmount()
    await answer(1, json({ ...receipt, order_id: 'ord_009' }, 201))
    open()
    expect(result()).toHaveTextContent('ord_009')
  })

  test('a new order can follow on the screen that shows the old result', async () => {
    const { open, answer, orders } = away()
    const first = open()
    await confirmOnce()
    first.unmount()
    await answer(0, refuse(401, 'UNAUTHENTICATED'))
    const second = open()
    await confirmOnce()
    await answer(1, refuse(500, 'INTERNAL'))
    expect(result()).toHaveTextContent(UNKNOWN)
    second.unmount()
    open()
    expect(result()).toHaveTextContent(UNKNOWN)
    expect(orders()).toHaveLength(2)
  })

  test.each(answers)('%s is never shown under another client', async (_, reply, text) => {
    const { open, answer } = away()
    const first = open()
    await confirmOnce()
    first.unmount()
    await answer(0, reply())
    const other = render(<StrictMode><PaperTrading client={server().client} /></StrictMode>)
    await settle()
    expect(screen.getByText('No order has been checked')).toBeVisible()
    other.unmount()
    open()
    expect(result()).toHaveTextContent(text)
  })

  test('a drawing that React throws away does not use the result up', async () => {
    const { client, open, answer } = away()
    const first = open()
    await confirmOnce()
    first.unmount()
    await answer(0, filled())
    const never = new Promise<never>(() => {})
    const Waits = () => use(never)
    const box = document.body.appendChild(document.createElement('div'))
    const root = createRoot(box)
    await act(async () => root.render(<Suspense fallback="Waiting"><PaperTrading client={client} /><Waits /></Suspense>))
    expect(screen.getByText('Waiting')).toBeVisible()
    await act(async () => root.unmount())
    box.remove()
    open()
    expect(result()).toHaveTextContent(RECEIPT)
  })

  test('an answer between drawing the screen and showing it is not lost', async () => {
    const { client, open, answer } = away()
    const first = open()
    await confirmOnce()
    first.unmount()
    // A transition is drawn in slices, and other work runs between them.
    const drawn: string[] = []
    const Slow = ({ name }: { name: number }) => {
      if (name === 0 && !drawn.length) void answer(0, filled())
      drawn.push(document.querySelector('[aria-label="Preview"]') ? 'committed' : 'pending')
      now += 10
      return null
    }
    const box = document.body.appendChild(document.createElement('div'))
    const root = createRoot(box)
    vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', false)
    try {
      startTransition(() => root.render(<><PaperTrading client={client} />{Array.from({ length: 60 }, (_, i) => <Slow key={i} name={i} />)}</>))
      await new Promise((resolve) => setTimeout(resolve, 300))
      expect(box).toHaveTextContent(RECEIPT)
      expect(new Set(drawn)).toEqual(new Set(['pending']))
      root.unmount()
      await new Promise((resolve) => setTimeout(resolve, 20))
    } finally {
      vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
      box.remove()
    }
    open()
    expect(screen.getByText('No order has been checked')).toBeVisible()
  })

  test('while an order is on its way, the screen says that leaving is safe and reloading is not', async () => {
    const { open } = away()
    open()
    await confirmOnce()
    expect(result()).toHaveTextContent('Placing the simulated order')
    expect(result()).not.toHaveTextContent('Stay on this page')
    expect(result()).toHaveTextContent('If you open another section, the answer is shown when you come back.')
    expect(result()).toHaveTextContent('Do not close or reload the page')
  })
})

test('fast clicks on the repeat button send one request', async () => {
  let attempts = 0
  const { client, to } = server({ 'POST /paper/orders': () => (attempts++ ? later().response : refuse(500, 'INTERNAL')) })
  render(<PaperTrading client={client} />)
  await confirmOnce()
  const again = await screen.findByRole('button', { name: 'Send the same confirmation again' })
  // All three reach the same button before React draws again.
  act(() => {
    fireEvent.click(again)
    fireEvent.click(again)
    fireEvent.click(again)
  })
  expect(await screen.findByText('Placing the simulated order')).toBeVisible()
  expect(to('POST /paper/orders')).toHaveLength(2)
})

test('a second open screen cannot send another order while the first one is unsettled', async () => {
  const answer = later()
  const { client, to } = server({ 'POST /paper/orders': () => answer.response })
  const box = () => document.body.appendChild(document.createElement('div'))
  const one = render(<PaperTrading client={client} />, { container: box() })
  await openConfirmation()
  // The second screen prepares its own order. The first one is hidden so that the helpers find one screen.
  const place = button(PLACE)
  one.container.remove()
  const two = render(<PaperTrading client={client} />, { container: box() })
  await openConfirmation()
  document.body.append(one.container)
  fireEvent.click(place)
  await within(one.container).findByText('Placing the simulated order')
  fireEvent.click(within(two.container).getByRole('button', { name: PLACE }))
  expect(within(two.container).getByText('The outcome is unknown')).toBeVisible()
  expect(to('POST /paper/orders')).toHaveLength(1)
  await act(async () => answer.release(refuse(500, 'INTERNAL')))
  expect(await within(one.container).findByText('The outcome is unknown')).toBeVisible()
  expect(screen.queryByText('Placing the simulated order')).toBeNull()
})
