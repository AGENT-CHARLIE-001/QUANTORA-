/** Display only. Amounts are never converted to a number, so no digit is lost. */

const MINUS = '\u2212'

function group(digits: string) {
  return digits.replace(/^0+(?=\d)/, '').replace(/\B(?=(\d\d)+\d$)/g, ',')
}

/**
 * A decimal string in rupees at two decimals. When rounding would hide a digit the exact amount
 * follows, so an amount just over a limit never looks equal to it.
 */
export function inr(value: string, signed = false) {
  const [, sign, whole = '', fraction = ''] = /^(-?)(\d+)(?:\.(\d+))?$/.exec(value) ?? []
  const millionths = BigInt(whole + fraction.padEnd(6, '0'))
  const paise = String((millionths + 5000n) / 10000n).padStart(3, '0')
  const prefix = sign ? MINUS : signed ? '+' : ''
  const rounded = `${/[1-9]/.test(paise) ? prefix : ''}₹${group(paise.slice(0, -2))}.${paise.slice(-2)}`
  if (millionths % 10000n === 0n) return rounded
  return `${rounded} (exactly ${sign ? MINUS : ''}₹${group(whole)}.${fraction.replace(/0+$/, '')})`
}

/** A number with Indian grouping. Axis positions can have decimals, which stay ungrouped. */
export function count(value: number) {
  const [whole = '', fraction] = String(value).split('.')
  return group(whole) + (fraction ? `.${fraction}` : '')
}

export const percent = (value: string) => `${value}%`

const dateFormat = new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric' })
const timeFormat = new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', hour: '2-digit', minute: '2-digit', second: '2-digit' })
const DAY = 86_400_000

/** Splits off the fraction, because Date keeps milliseconds only. */
function parts(instant: string) {
  const [, seconds, fraction = '', offset] = /^(.{19})(?:\.(\d+))?(.*)$/.exec(instant) ?? []
  return { ms: Date.parse(`${seconds}${offset}`), fraction }
}

/** Microseconds since 1970, for exact comparison in any offset. */
export function micros(instant: string) {
  const { ms, fraction } = parts(instant)
  return BigInt(ms) * 1000n + BigInt(fraction.padEnd(6, '0'))
}

export const sameInstant = (a: string, b: string) => micros(a) === micros(b)

/** The same clock reading in India, held in a UTC date. India has had one fixed offset since 1945. */
const inIndia = (instant: string) => new Date(parts(instant).ms + 5.5 * 3_600_000)

/** The Asia/Kolkata calendar date of an instant, as YYYY-MM-DD. */
export const istDate = (instant: string) => inIndia(instant).toISOString().slice(0, 10)

/** The Asia/Kolkata clock time of an instant, as HH:mm. */
export const istMinute = (instant: string) => inIndia(instant).toISOString().slice(11, 16)

export const dateText = (date: string) => dateFormat.format(Date.parse(date))

export function timeText(instant: string) {
  const local = inIndia(instant)
  const fraction = parts(instant).fraction.replace(/0+$/, '')
  return `${dateFormat.format(local)}, ${timeFormat.format(local)}${fraction && `.${fraction}`} IST`
}

export const addDays = (date: string, days: number) => new Date(Date.parse(date) + days * DAY).toISOString().slice(0, 10)

/** Counts both dates. */
export const dayCount = (from: string, to: string) => (Date.parse(to) - Date.parse(from)) / DAY + 1
