import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { StrictMode } from 'react'
import { describe, expect, test } from 'vitest'
import type { Schemas } from '../../src/api/operations'
import { PaperTrading } from '../../src/paper/PaperTrading'
import { json, refuse, serve } from '../dashboard/support'
import {
  account, advanced, button, checkOrder, conflict, moveClock, paperServer, placeOrder, receipt, region, reviewMove, settle,
  typeTime, user,
} from './support'

const REPEAT = 'Send the same confirmation again'
const CONTINUE = 'I have checked the account, continue'
const setup = () => {
  const server = paperServer()
  const open = () => render(<StrictMode><PaperTrading client={server.client} /></StrictMode>)
  return { ...server, open }
}
const moved = () => json(advanced)
const filled = () => json(receipt, 201)
const clock = () => region('Replay clock')
const preview = () => region('Preview')

describe('moving the replay clock', () => {
  test('sends the time in India, the revision on screen and one random key, after an explicit confirmation', async () => {
    const { open, sent, answer } = setup()
    open()
    const dialog = await reviewMove()
    expect(dialog.getByText('From').nextElementSibling).toHaveTextContent('15 Dec 2026, 10:00:00 IST')
    expect(dialog.getByText('To').nextElementSibling).toHaveTextContent('15 Dec 2026, 15:30:00 IST')
    expect(dialog.getByText('Account revision').nextElementSibling).toHaveTextContent('7')
    expect(sent('advance')).toHaveLength(0)
    await user.click(dialog.getByRole('button', { name: 'Go back' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(sent('advance')).toHaveLength(0)
    await moveClock()
    expect(sent('advance')).toHaveLength(1)
    expect(sent('advance')[0]!.body).toEqual({ expected_revision: 7, to: '2026-12-15T15:30:00+05:30' })
    expect(sent('advance')[0]!.key).toMatch(/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/)
    expect(screen.getByText('Moving the replay clock')).toBeVisible()
    await answer('advance', 0, moved())
  })

  test('shows the new time, the closed and the unresolved trades, and reads the account again', async () => {
    const { open, answer } = setup()
    open()
    await moveClock()
    await answer('advance', 0, moved())
    const result = within(region('Clock result'))
    expect(result.getByText('Replay clock').nextElementSibling).toHaveTextContent('15 Dec 2026, 15:30:00 IST')
    expect(within(result.getByRole('list', { name: 'Closed automatically' })).getByText('trd_011')).toBeVisible()
    expect(within(result.getByRole('list', { name: 'Left unresolved' })).getByText('trd_012')).toBeVisible()
    expect(result.getByText(/no usable price/)).toBeVisible()
    expect(await screen.findByText('acct_demo, revision 8')).toBeVisible()
    expect(screen.getByLabelText('New date and time (IST)')).toHaveValue('')
  })

  test('empty lists say none', async () => {
    const { open, answer } = setup()
    open()
    await moveClock()
    await answer('advance', 0, json({ ...advanced, auto_closed_trade_ids: [], unresolved_trade_ids: [] }))
    expect(within(region('Clock result')).getAllByText('None')).toHaveLength(2)
    expect(region('Clock result')).not.toHaveTextContent('usable price')
  })

  test('repeated clicks send one command', async () => {
    const { open, sent } = setup()
    open()
    await reviewMove()
    const go = button('Move the clock')
    act(() => {
      fireEvent.click(go)
      fireEvent.click(go)
      fireEvent.click(go)
    })
    await settle()
    expect(sent('advance')).toHaveLength(1)
  })

  test('an empty time is asked for and nothing is sent', async () => {
    const { open, sent } = setup()
    open()
    await waitFor(() => expect(button('Review the move')).toBeEnabled())
    await user.click(button('Review the move'))
    const field = screen.getByLabelText('New date and time (IST)')
    expect(field).toHaveFocus()
    expect(field).toHaveAccessibleDescription('Later than the time above. Enter a date and a time.')
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(sent('advance')).toHaveLength(0)
  })

  test('an earlier time is left to the server, whose 422 appears at the field', async () => {
    const { open, answer, sent } = setup()
    open()
    await moveClock('2026-12-15T09:00:00')
    expect(sent('advance')[0]!.body).toEqual({ expected_revision: 7, to: '2026-12-15T09:00:00+05:30' })
    await answer('advance', 0, refuse(422, 'VALIDATION_ERROR', 'Check the indicated fields.', { fields: [{ path: 'to', code: 'out_of_range' }] }))
    expect(screen.getByText('The clock did not move')).toBeVisible()
    const field = screen.getByLabelText('New date and time (IST)')
    expect(field).toHaveAccessibleDescription(/did not accept this: out of range/)
    expect(field).toBeInvalid()
    await typeTime()
    expect(field).not.toBeInvalid()
  })

  test.each([
    ['a stale revision', () => refuse(409, 'CONFLICT'), /The account changed in the meantime/],
    ['a 403', () => refuse(403, 'FORBIDDEN'), /does not include this permission.*Trace ID tr_777/],
    ['a 401', () => refuse(401, 'UNAUTHENTICATED'), /Sign in again/],
  ])('%s says that the clock did not move, and nothing is sent again', async (_, reply, text) => {
    const { open, answer, sent } = setup()
    open()
    await moveClock()
    await answer('advance', 0, reply())
    expect(screen.getByText('The clock did not move')).toBeVisible()
    expect(clock()).toHaveTextContent(text)
    expect(button('Review the move')).toBeEnabled()
    expect(sent('advance')).toHaveLength(1)
  })

  test('a checked order cannot be confirmed after the clock moved', async () => {
    const { open, answer } = setup()
    open()
    expect(await checkOrder()).toBeEnabled()
    await moveClock()
    expect(button('Review and confirm')).toBeDisabled()
    await answer('advance', 0, moved())
    expect(await screen.findByText(/The replay clock moved/)).toBeVisible()
    expect(button('Review and confirm')).toBeDisabled()
    // The ticket belongs to the reader and is not emptied by a clock move.
    expect(screen.getByLabelText('Quantity')).toHaveValue('100')
  })

  test('an unresolved position says so where it can be sold', async () => {
    const position: Schemas['Position'] = {
      trade_id: 'trd_012', instrument_id: 'sim_abc', symbol: 'ABC', segment: 'intraday', state: 'unresolved', open_qty: 100,
      average_entry: '200.00', mark: null, mark_at: null, source: null, unrealised_gross_pnl: null,
    }
    const { client } = serve({
      'GET /portfolio': () => json(account({ positions: [position], missing_marks: ['sim_abc'], equity: null, unrealised_gross_pnl: null })),
    })
    render(<PaperTrading client={client} />)
    await user.click(screen.getByRole('radio', { name: 'Sell, full exit' }))
    expect(await screen.findByRole('option', { name: /trd_012 · unresolved/ })).toBeInTheDocument()
  })
})

describe('an uncertain clock move', () => {
  const uncertain: [string, () => Response | Promise<Response>][] = [
    ['a lost connection', () => Promise.reject(new TypeError('failed'))],
    ['a 500', () => refuse(500, 'INTERNAL')],
    ['a 503', () => refuse(503, 'UNAVAILABLE')],
    ['an unreadable answer', () => json('{')],
  ]
  test.each(uncertain)('after %s only the reader repeats it, with the same key and body', async (_, fail) => {
    let attempts = 0
    const { client, to } = serve({ 'GET /portfolio': () => json(account()), 'POST /paper/advance': () => (attempts++ ? moved() : fail()) })
    render(<PaperTrading client={client} />)
    await moveClock()
    expect(await screen.findByText('The outcome is unknown')).toBeVisible()
    expect(clock()).toHaveTextContent('may or may not have been done')
    await settle()
    expect(to('POST /paper/advance')).toHaveLength(1)
    const again = button(REPEAT)
    act(() => {
      fireEvent.click(again)
      fireEvent.click(again)
      fireEvent.click(again)
    })
    await screen.findByRole('region', { name: 'Clock result' })
    const [first, second, third] = to('POST /paper/advance')
    expect([second!.key, second!.body]).toEqual([first!.key, first!.body])
    expect(third).toBeUndefined()
  })

  const UNKNOWN = /The outcome is unknown/
  const REFUSED = /The clock did not move/
  const answers: [string, () => Response, RegExp, RegExp][] = [
    ['a 200', moved, /Simulated, clock moved/, /Simulated, clock moved/],
    ['a 409', () => refuse(409, 'CONFLICT'), REFUSED, REFUSED],
    ['a 422', () => refuse(422, 'VALIDATION_ERROR'), REFUSED, UNKNOWN],
    ['a 401', () => refuse(401, 'UNAUTHENTICATED'), REFUSED, UNKNOWN],
    ['a 500', () => refuse(500, 'INTERNAL'), UNKNOWN, UNKNOWN],
  ]
  test.each(answers)('%s that arrives while the page is closed is shown on return', async (_, reply, first, repeated) => {
    for (const [attempts, text] of [[1, first], [2, repeated]] as const) {
      const { open, answer, sent } = setup()
      const before = open()
      await moveClock()
      if (attempts === 2) {
        await answer('advance', 0, refuse(500, 'INTERNAL'))
        await user.click(button(REPEAT))
      }
      before.unmount()
      await answer('advance', attempts - 1, reply())
      const after = open()
      expect(clock()).toHaveTextContent(text)
      expect(sent('advance')).toHaveLength(attempts)
      expect(new Set(sent('advance').map(({ key }) => key)).size).toBe(1)
      expect(window.localStorage.length + window.sessionStorage.length).toBe(0)
      after.unmount()
    }
  })

  test.each([
    ['a 409', () => refuse(409, 'CONFLICT')],
    ['a 401', () => refuse(401, 'UNAUTHENTICATED')],
    ['a 500', () => refuse(500, 'INTERNAL')],
    ['a key conflict', conflict],
  ])('a result wins over %s to the other attempt, in either order', async (_, reply) => {
    for (const resultFirst of [true, false]) {
      const { open, answer } = setup()
      const first = open()
      await moveClock()
      first.unmount()
      const second = open()
      await screen.findByText('acct_demo, revision 7')
      await user.click(button(REPEAT))
      if (resultFirst) await answer('advance', 0, moved())
      await answer('advance', 1, reply())
      if (!resultFirst) await answer('advance', 0, moved())
      expect(region('Clock result')).toHaveTextContent('trd_011')
      expect(screen.queryByText(/did not move|outcome is unknown/)).toBeNull()
      second.unmount()
    }
  })

  test('is never shown under another client', async () => {
    const { open, answer } = setup()
    const first = open()
    await moveClock()
    await answer('advance', 0, refuse(500, 'INTERNAL'))
    first.unmount()
    const other = setup()
    other.open()
    await settle()
    expect(screen.queryByText(UNKNOWN)).toBeNull()
    expect(button('Review the move')).toBeEnabled()
  })
})

describe('one place for orders and clock moves', () => {
  test('an unsettled clock move locks the ticket and says what is waiting and what to do', async () => {
    const { open, answer, sent } = setup()
    open()
    await moveClock()
    await answer('advance', 0, refuse(500, 'INTERNAL'))
    const ticket = region('Order ticket')
    expect(ticket).toHaveTextContent('Waiting for: Move the replay clock to 15 Dec 2026, 15:30:00 IST')
    expect(ticket).toHaveTextContent(/Orders wait until.*Under “Replay clock” you can see it, send the same confirmation again.*or refresh the account/)
    expect(button('Check this order')).toBeDisabled()
    expect(sent('orders')).toHaveLength(0)
  })

  test('an unsettled order locks the clock and says what is waiting and what to do', async () => {
    const { open, answer, sent } = setup()
    open()
    await placeOrder()
    expect(clock()).toHaveTextContent('Waiting for: Buy 100 ABC')
    await answer('orders', 0, refuse(500, 'INTERNAL'))
    expect(clock()).toHaveTextContent(/The clock waits until.*Under “Preview and confirmation”/)
    expect(button('Review the move')).toBeDisabled()
    await user.click(button(REPEAT))
    await answer('orders', 1, filled())
    await waitFor(() => expect(button('Review the move')).toBeEnabled())
    expect(clock()).not.toHaveTextContent('Waiting for')
    expect(sent('advance')).toHaveLength(0)
  })
})

describe('a key that the server knows with other contents', () => {
  const kinds = [
    { kind: 'orders', start: placeOrder, name: 'Buy 100 ABC', done: filled, shown: 'ord_008', box: preview },
    { kind: 'advance', start: moveClock, name: 'Move the replay clock to 15 Dec 2026, 15:30:00 IST', done: moved, shown: 'trd_011', box: clock },
  ] as const

  test.each(kinds)('$kind: stays unknown, offers no repeat and never claims that nothing happened', async ({ kind, start, box }) => {
    const { open, answer, sent } = setup()
    const first = open()
    await start()
    await answer(kind, 0, conflict())
    const check = () => {
      expect(box()).toHaveTextContent('The outcome is unknown')
      expect(box()).toHaveTextContent('already knows the key of this confirmation with other contents, so the earlier command may have gone through')
      expect(box()).toHaveTextContent('Look at the account and the trades')
      expect(box()).not.toHaveTextContent(/not placed|did not move|Nothing was placed|is safe/)
      expect(screen.queryByRole('button', { name: REPEAT })).toBeNull()
    }
    check()
    first.unmount()
    open()
    check()
    expect(sent(kind)).toHaveLength(1)
  })

  test.each(kinds)('$kind: the reader can go on, nothing is sent and the warning stays', async ({ kind, start, name }) => {
    const { open, answer, sent } = setup()
    const first = open()
    await start()
    await answer(kind, 0, conflict())
    await user.click(button(CONTINUE))
    const warned = () => {
      const panel = screen.getByText('An earlier command may have gone through').closest('[role]')!
      expect(within(panel as HTMLElement).getAllByRole('listitem').map(({ textContent }) => textContent)).toEqual([name])
      // The reminder ends with a receipt, and it says itself that this settles nothing.
      expect(panel).toHaveTextContent('That receipt is about the new command only and does not tell you what happened to this one')
    }
    warned()
    expect(sent(kind)).toHaveLength(1)
    first.unmount()
    open()
    warned()
    await waitFor(() => expect(button('Check this order')).toBeEnabled())
    expect(button('Review the move')).toBeEnabled()
    // Checking is not an answer about the earlier command. A receipt of a later one is.
    await placeOrder()
    warned()
    const attempt = kind === 'orders' ? 1 : 0
    await answer('orders', attempt, refuse(403, 'FORBIDDEN'))
    warned()
    const last = sent('orders')
    expect(new Set([...sent(kind), ...last].map(({ key }) => key)).size).toBe(2)
  })

  test('two commands that the reader went past keep one line each, and a late receipt takes only its own', async () => {
    const { open, answer, sent } = setup()
    const first = open()
    await placeOrder()
    first.unmount()
    const second = open()
    await screen.findByText('acct_demo, revision 7')
    await user.click(button(REPEAT))
    await answer('orders', 1, conflict())
    await user.click(button(CONTINUE))
    await moveClock()
    await answer('advance', 0, conflict())
    await user.click(button(CONTINUE))
    const lines = () => within(screen.getByRole('list', { name: 'Earlier commands' })).getAllByRole('listitem').map(({ textContent }) => textContent)
    const MOVE = 'Move the replay clock to 15 Dec 2026, 15:30:00 IST'
    expect(screen.getByText('2 earlier commands may have gone through')).toBeVisible()
    expect(lines()).toEqual([expect.stringContaining('Buy 100 ABC'), MOVE])
    second.unmount()
    open()
    expect(lines()).toHaveLength(2)
    await answer('orders', 0, filled())
    expect(lines()).toEqual([MOVE])
    expect(screen.getByText('An earlier command may have gone through')).toBeVisible()
    expect(region('Receipt')).toHaveTextContent('ord_008')
    expect(sent('orders')).toHaveLength(2)
    expect(sent('advance')).toHaveLength(1)
  })

  test('the reminder goes with the receipt of a later command, and nothing says that the earlier one is settled', async () => {
    const { open, answer } = setup()
    open()
    await moveClock()
    await answer('advance', 0, conflict())
    await user.click(button(CONTINUE))
    await placeOrder()
    await answer('orders', 0, filled())
    expect(region('Receipt')).toHaveTextContent('ord_008')
    expect(screen.queryByText('An earlier command may have gone through')).toBeNull()
    expect(document.body).not.toHaveTextContent(/settled|earlier command|resolved/i)
  })

  test.each(kinds)('$kind: a late receipt replaces the warning, and neither a newer command nor the ticket', async ({ kind, start, done, shown }) => {
    const { open, answer, sent } = setup()
    const first = open()
    await start()
    first.unmount()
    open()
    await screen.findByText('acct_demo, revision 7')
    await user.click(button(REPEAT))
    await answer(kind, 1, conflict())
    await user.click(button(CONTINUE))
    await moveClock('2026-12-16T10:00:00')
    const newer = sent('advance').length - 1
    await answer('advance', newer, refuse(500, 'INTERNAL'))
    await answer(kind, 0, done())
    expect(screen.queryByText('An earlier command may have gone through')).toBeNull()
    expect(screen.getByText(shown)).toBeVisible()
    expect(await screen.findByText('acct_demo, revision 8')).toBeVisible()
    expect(clock()).toHaveTextContent('The outcome is unknown')
    expect(clock()).toHaveTextContent('Move the replay clock to 16 Dec 2026, 10:00:00 IST')
  })

  test('a later ordinary refusal of another attempt does not settle it', async () => {
    const { open, answer } = setup()
    const first = open()
    await placeOrder()
    first.unmount()
    open()
    await screen.findByText('acct_demo, revision 7')
    await user.click(button(REPEAT))
    await answer('orders', 1, conflict())
    await answer('orders', 0, refuse(409, 'PREVIEW_STALE'))
    expect(preview()).toHaveTextContent('The outcome is unknown')
    expect(button(CONTINUE)).toBeVisible()
  })
})

describe('P206-F11 and P206-F12', () => {
  test('an answer survives a screen that is open for two frames', async () => {
    const { open, answer, sent } = setup()
    const first = open()
    await placeOrder()
    first.unmount()
    await answer('orders', 0, filled())
    const glance = open()
    await act(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))
    glance.unmount()
    open()
    expect(region('Receipt')).toHaveTextContent('ord_008')
    expect(sent('orders')).toHaveLength(1)
  })

  test('the next check ends it, also for later visits', async () => {
    const { open, answer } = setup()
    const first = open()
    await placeOrder()
    await answer('orders', 0, refuse(401, 'UNAUTHENTICATED'))
    await user.click(button('Check this order'))
    await screen.findByRole('button', { name: 'Review and confirm' })
    first.unmount()
    open()
    expect(screen.getByText('No order has been checked')).toBeVisible()
  })

  test.each([
    ['a second receipt', filled],
    ['a late failure', () => refuse(500, 'INTERNAL')],
    ['a late refusal', () => refuse(409, 'PREVIEW_STALE')],
    ['a late conflict', conflict],
  ])('%s for the same key changes neither the receipt nor a ticket that is being filled', async (_, late) => {
    const { open, answer, sent } = setup()
    const first = open()
    await placeOrder()
    first.unmount()
    open()
    await screen.findByText('acct_demo, revision 7')
    await user.click(button(REPEAT))
    await answer('orders', 1, filled())
    await user.type(screen.getByLabelText('Quantity'), '25')
    await answer('orders', 0, late())
    expect(screen.getByLabelText('Quantity')).toHaveValue('25')
    expect(region('Receipt')).toHaveTextContent('ord_008')
    expect(screen.queryByText(/outcome is unknown|not placed|out of date/)).toBeNull()
    expect(sent('orders')).toHaveLength(2)
  })
})

test('hostile trade IDs are shown as text', async () => {
  const hostile = '<img/src=x/onerror=alert(1)>'
  const { open, answer } = setup()
  const { container } = open()
  await moveClock()
  await answer('advance', 0, json({ ...advanced, auto_closed_trade_ids: [hostile] }))
  expect(screen.getByText(hostile)).toBeVisible()
  expect(container.querySelector('img, script, [onerror]')).toBeNull()
})
