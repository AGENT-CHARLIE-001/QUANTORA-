import type { Schemas } from '../api/operations'
import { addDays, dayCount, istDate } from './format'

export type Range = { interval: Schemas['Candles']['interval']; from: string; to: string }

/** The longest range, counting both dates. API contracts section 8. */
const LIMITS = { '1m': 2, '1d': 366 }
const NAMES = { '1m': 'Minute', '1d': 'Daily' }
const isDate = (text: string) => /^\d{4}-\d\d-\d\d$/.test(text) && text >= '0001-01-01' && !Number.isNaN(Date.parse(text))

/** Why the range cannot be asked for, or null. */
export function rangeProblem({ interval, from, to }: Range) {
  if (!isDate(from) || !isDate(to)) return 'Enter both dates.'
  if (from > to) return 'The first date is after the last date.'
  const days = dayCount(from, to)
  return days > LIMITS[interval] ? `${NAMES[interval]} bars cover at most ${LIMITS[interval]} dates. This range has ${days}.` : null
}

export const lastThirtyDays = (replayAt: string): Range => {
  const to = istDate(replayAt)
  return { interval: '1d', from: addDays(to, -29), to }
}

/** Minutes when the whole trade fits, otherwise days, ending with the exit. */
export function rangeOfTrade({ opened_at, closed_at }: Schemas['Trade'], replayAt: string | undefined): Range {
  const from = istDate(opened_at)
  const to = istDate(closed_at ?? replayAt ?? opened_at)
  if (dayCount(from, to) <= LIMITS['1m']) return { interval: '1m', from, to }
  const earliest = addDays(to, 1 - LIMITS['1d'])
  return { interval: '1d', from: from > earliest ? from : earliest, to }
}

/** Keeps the last date. Minutes need a short range, and one or two days are too few for days. */
export function withInterval({ from, to }: Range, interval: Range['interval']): Range {
  if (!isDate(from) || !isDate(to)) return { interval, from, to }
  const start = addDays(to, interval === '1m' ? -1 : -29)
  return { interval, to, from: interval === '1m' ? (from > start ? from : start) : from < start ? from : start }
}
