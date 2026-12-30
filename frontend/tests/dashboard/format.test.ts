import { expect, test } from 'vitest'
import { addDays, count, dateText, dayCount, inr, istDate, micros, percent, timeText } from '../../src/dashboard/format'

test.each([
  ['100500.00', '₹1,00,500.00'],
  ['0.00', '₹0.00'],
  ['999.5', '₹999.50'],
  ['1000', '₹1,000.00'],
  ['20000.00', '₹20,000.00'],
  ['-4500.00', '−₹4,500.00'],
  // Beyond what a JavaScript number holds. Number() would print ...99998 or round to 1e14.
  ['99999999999999.999999', '₹10,00,00,00,00,00,000.00 (exactly ₹9,99,99,99,99,99,999.999999)'],
  ['90071992547409.93', '₹9,00,71,99,25,47,409.93'],
  ['000100.10', '₹100.10'],
  // Rounding never hides that a limit was passed.
  ['1000.004', '₹1,000.00 (exactly ₹1,000.004)'],
  ['1.005', '₹1.01 (exactly ₹1.005)'],
  ['-0.004', '₹0.00 (exactly −₹0.004)'],
  ['-0.00', '₹0.00'],
])('inr(%s)', (value, text) => expect(inr(value)).toBe(text))

test('a signed amount shows a gain with a plus, a loss with a minus and zero with neither', () => {
  expect(inr('500.00', true)).toBe('+₹500.00')
  expect(inr('-500.00', true)).toBe('−₹500.00')
  expect(inr('0.00', true)).toBe('₹0.00')
})

test('counts and percentages', () => {
  expect(count(421000)).toBe('4,21,000')
  expect(count(9007199254740991)).toBe('9,00,71,99,25,47,40,991')
  expect(percent('20.00')).toBe('20.00%')
})

test('instants are shown in India time and keep a fraction', () => {
  expect(timeText('2026-12-15T04:45:00Z')).toBe('15 Dec 2026, 10:15:00 IST')
  expect(timeText('2026-12-15T10:15:00.000001+05:30')).toBe('15 Dec 2026, 10:15:00.000001 IST')
  expect(timeText('2026-12-15T10:15:00.500+05:30')).toBe('15 Dec 2026, 10:15:00.5 IST')
  expect(dateText('2026-12-15')).toBe('15 Dec 2026')
})

test('a session date follows Asia/Kolkata', () => {
  expect(istDate('2026-12-10T19:00:00Z')).toBe('2026-12-11')
  expect(istDate('2026-12-10T18:29:59.999999Z')).toBe('2026-12-10')
  expect(istDate('9999-12-31T18:29:59.999999Z')).toBe('9999-12-31')
})

test('instants compare exactly, in any offset', () => {
  expect(micros('2026-12-15T10:15:00+05:30')).toBe(micros('2026-12-15T04:45:00.0Z'))
  expect(micros('2026-12-15T10:15:00.000001+05:30') - micros('2026-12-15T10:15:00+05:30')).toBe(1n)
})

test('calendar arithmetic counts both dates', () => {
  expect(dayCount('2026-12-14', '2026-12-15')).toBe(2)
  expect(dayCount('2028-01-01', '2028-12-31')).toBe(366)
  expect(addDays('2026-12-31', 1)).toBe('2027-01-01')
  expect(addDays('2026-03-01', -1)).toBe('2026-02-28')
})
