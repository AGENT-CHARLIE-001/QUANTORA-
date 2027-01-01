import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect } from 'vitest'
import type { Schemas } from '../../src/api/operations'
import { json, later, portfolio, refuse, serve } from '../dashboard/support'

export const CLOCK = '2026-12-15T10:00:00+05:30'
export const account = (changes: Partial<Schemas['Portfolio']> = {}) =>
  portfolio({ dataset_id: 'simulator-v1', as_of: CLOCK, replay_at: CLOCK, cash: '100000.00', realised_gross_pnl: '0.00', equity: '100000.00', ...changes })
export const compliant: Schemas['Preview'] = {
  status: 'compliant', preview_id: 'pv_007', expires_at: '2026-12-23T08:01:00Z', replay_at: CLOCK, rule_version: 4,
  quote: { id: 'q7', price: '200.00', source: 'simulator-v1', at: CLOCK },
  checks: [
    { rule: 'stop_below_entry', actual: '190.00', threshold: '200.00', state: 'pass' },
    { rule: 'planned_risk', actual: '1000.00', threshold: '1000.00', state: 'pass' },
    { rule: 'projected_daily_loss', actual: '1000.00', threshold: '3000.00', state: 'pass' },
    { rule: 'daily_entries', actual: 1, threshold: 5, state: 'pass' },
    { rule: 'exposure_pct', actual: '20.00', threshold: '25.00', state: 'pass' },
    { rule: 'cash_required', actual: '20000.00', threshold: '100000.00', state: 'pass' },
  ],
  evidence: ['q7', 'rule-v4'],
}
export const receipt: Schemas['Receipt'] = {
  order_id: 'ord_008', trade_id: 'trd_008', fill_id: 'fill_008', status: 'filled', simulated: true,
  quantity: 100, price: '200.00', cash_after: '80000.00', account_revision: 8,
}
export const advanced: Schemas['Advanced'] = {
  replay_at: '2026-12-15T15:30:00+05:30', account_revision: 8, auto_closed_trade_ids: ['trd_011'], unresolved_trade_ids: ['trd_012'],
}

/** Answers to writes wait until the test releases them, and the account moves on when one succeeds. */
export function paperServer() {
  const waiting: Record<'orders' | 'advance', ReturnType<typeof later>[]> = { orders: [], advance: [] }
  let current = account()
  const hold = (kind: 'orders' | 'advance') => () => {
    waiting[kind].push(later())
    return waiting[kind].at(-1)!.response
  }
  const server = serve({
    'GET /portfolio': () => json(current),
    'POST /paper/previews': () => json({ ...compliant, replay_at: current.replay_at }),
    'POST /paper/orders': hold('orders'),
    'POST /paper/advance': hold('advance'),
  })
  const answer = async (kind: 'orders' | 'advance', attempt: number, response: Response) => {
    if (response.status === 201) current = account({ account_revision: 8, cash: '80000.00' })
    if (response.status === 200) current = account({ account_revision: 8, replay_at: advanced.replay_at, as_of: advanced.replay_at })
    waiting[kind][attempt]!.release(response)
    await settle()
  }
  return { ...server, answer, sent: (kind: 'orders' | 'advance') => server.to(`POST /paper/${kind}`) }
}

export const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 50)))
export const user = userEvent.setup()
export const button = (name: string | RegExp) => screen.getByRole('button', { name })
export const region = (name: string) => screen.getByRole('region', { name })

export async function fillTicket() {
  await screen.findByRole('option', { name: /ABC/ })
  await user.selectOptions(screen.getByRole('combobox', { name: 'Instrument' }), 'sim_abc')
  await user.type(screen.getByLabelText('Quantity'), '100')
  await user.type(screen.getByLabelText('Planned stop (₹)'), '190.00')
}
export async function checkOrder() {
  await fillTicket()
  await waitFor(() => expect(button('Check this order')).toBeEnabled())
  await user.click(button('Check this order'))
  return screen.findByRole('button', { name: 'Review and confirm' })
}
export async function placeOrder() {
  await user.click(await checkOrder())
  await user.click(button('Place simulated order'))
}
export const typeTime = async (value = '2026-12-15T15:30:00') => {
  await user.clear(screen.getByLabelText('New date and time (IST)'))
  await user.type(screen.getByLabelText('New date and time (IST)'), value)
}
export async function reviewMove(value?: string) {
  await waitFor(() => expect(button('Review the move')).toBeEnabled())
  await typeTime(value)
  await user.click(button('Review the move'))
  return within(screen.getByRole('dialog', { name: 'Confirm the clock move' }))
}
export async function moveClock(value?: string) {
  await reviewMove(value)
  await user.click(button('Move the clock'))
}
export const conflict = () => refuse(409, 'IDEMPOTENCY_CONFLICT')
