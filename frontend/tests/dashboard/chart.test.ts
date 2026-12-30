import { expect, test } from 'vitest'
import type { Schemas } from '../../src/api/operations'
import { chartOption, placeFills } from '../../src/dashboard/chart'
import { example } from '../api/support'

const bar = (at: string, close = '100.00'): Schemas['Candle'] => ({
  id: `b-${at}`, at, available_at: at, open: '99.00', high: '101.50', low: '98.25', close, volume: 1000,
})
const minute = (time: string, date = '2026-12-15') => bar(`${date}T${time}:00+05:30`)
const candles = (interval: '1m' | '1d', bars: Schemas['Candle'][]): Schemas['Candles'] => ({
  ...example('market-candles'), interval, bars,
})
const fill = (executed_at: string, side: 'buy' | 'sell' = 'buy', price = '1500.00'): Schemas['Fill'] => ({
  fill_id: `f-${executed_at}`, order_id: 'o1', side, quantity: 100, price, executed_at,
})
const placedAt = (data: Schemas['Candles'], executed_at: string) => {
  const index = placeFills(data, [fill(executed_at)])[0]!.index
  return index === null ? null : data.bars[index]!.at
}
// The parts of the option object that these tests read.
type Read = {
  xAxis: { data: string[] }[]
  yAxis: { axisLabel: { formatter?: (value: number) => string } }[]
  tooltip: { renderMode: string; formatter: (params: unknown) => string }
  series: { type: string; name: string; data: unknown[]; label?: { formatter: (p: { dataIndex: number }) => string } }[]
}
const read = (...args: Parameters<typeof chartOption>) => chartOption(...args) as unknown as Read
const series = (option: Read, name: string) => option.series.find((item) => item.name === name)

test('candles are mapped as open, close, low, high', () => {
  const option = read(example('market-candles'), [], null)
  // Copied by hand from contracts/examples/market-candles.json. 12 and 13 December have no bar.
  expect(series(option, 'Price')!.data).toEqual([
    [1474, 1494, 1468, 1500], [1494, 1478, 1472, 1500], '-', '-', [1478, 1498, 1472, 1504],
  ])
  expect(series(option, 'Volume')!.data).toEqual([419000, 420000, '-', '-', 421000])
  expect(option.xAxis[0]!.data).toHaveLength(5)
  expect(option.xAxis[1]!.data).toEqual(option.xAxis[0]!.data)
})

test('a missing minute stays a gap and is never filled', () => {
  const option = read(candles('1m', [minute('10:14'), minute('10:15'), minute('10:17')]), [], null)
  expect(option.xAxis[0]!.data).toEqual(['15 Dec, 10:14', '15 Dec, 10:15', '15 Dec, 10:16', '15 Dec, 10:17'])
  expect(series(option, 'Price')!.data[2]).toBe('-')
  expect(series(option, 'Volume')!.data[2]).toBe('-')
})

test('the night between two sessions is not drawn as missing minutes', () => {
  const option = read(candles('1m', [minute('15:30', '2026-12-14'), minute('09:16')]), [], null)
  expect(option.xAxis[0]!.data).toEqual(['14 Dec, 15:30', '15 Dec, 09:16'])
})

test('a fill belongs to the 1m bar that covers the minute up to and including its close', () => {
  const data = candles('1m', [minute('09:16'), minute('09:17'), minute('10:15'), minute('10:17')])
  expect(placedAt(data, '2026-12-15T10:15:00+05:30')).toContain('T10:15')
  expect(placedAt(data, '2026-12-15T04:45:00Z')).toContain('T10:15')
  expect(placedAt(data, '2026-12-15T10:14:00.000001+05:30')).toContain('T10:15')
  // 10:14:00 closes the previous bar, and 10:15:00.000001 opens the next. Neither is here.
  expect(placedAt(data, '2026-12-15T10:14:00+05:30')).toBeNull()
  expect(placedAt(data, '2026-12-15T10:15:00.000001+05:30')).toBeNull()
  expect(placedAt(data, '2026-12-15T10:16:30+05:30')).toContain('T10:17')
})

test('a fill at the opening instant belongs to the first bar of that date only', () => {
  const data = candles('1m', [minute('15:30', '2026-12-14'), minute('09:16'), minute('09:18')])
  expect(placedAt(data, '2026-12-15T09:15:00+05:30')).toContain('T09:16')
  expect(placedAt(data, '2026-12-15T09:17:00+05:30')).toBeNull()
})

test('a fill belongs to the 1d bar of its India date', () => {
  const data = candles('1d', [bar('2026-12-14T15:30:00+05:30'), bar('2026-12-16T15:30:00+05:30')])
  expect(placedAt(data, '2026-12-14T10:15:00+05:30')).toContain('2026-12-14')
  expect(placedAt(data, '2026-12-15T19:00:00Z')).toContain('2026-12-16')
  expect(placedAt(data, '2026-12-15T10:15:00+05:30')).toBeNull()
})

const session = candles('1m', [minute('10:14'), minute('10:15'), minute('10:16'), minute('10:17')])
const entry = fill('2026-12-15T10:15:00+05:30')
const exit = fill('2026-12-15T10:17:00+05:30', 'sell', '1455.00')

test('entry, exit and planned stop are drawn at their own prices', () => {
  const placed = placeFills(session, [entry, exit])
  const option = read(session, placed.map((item, i) => ({ ...item, evidence: `E${i + 1}` })), '1480.00')
  expect(series(option, 'Buy')!.data).toEqual([[1, 1500]])
  expect(series(option, 'Sell')!.data).toEqual([[3, 1455]])
  expect(series(option, 'Buy')!.label!.formatter({ dataIndex: 0 })).toBe('Buy · E1')
  expect(series(option, 'Sell')!.label!.formatter({ dataIndex: 0 })).toBe('Sell · E2')
  // The stop covers the time the position was held.
  expect(series(option, 'Planned stop')!.data).toEqual([[1, 1480], [3, 1480]])
  expect(series(option, 'Planned stop')!.label!.formatter({ dataIndex: 1 })).toBe('Stop ₹1,480.00')
})

test('without a stop, or without any drawn fill, no stop is drawn', () => {
  expect(series(read(session, placeFills(session, [entry]), null), 'Planned stop')).toBeUndefined()
  const elsewhere = placeFills(session, [fill('2026-12-15T11:42:00+05:30')])
  const option = read(session, elsewhere, '1480.00')
  expect(series(option, 'Planned stop')).toBeUndefined()
  expect(series(option, 'Buy')!.data).toEqual([])
})

test('the tooltip prints the server amounts as text and never builds HTML', () => {
  const data = candles('1m', [{ ...minute('10:14'), open: '1.10', close: '90071992547409.93' }, minute('10:16')])
  const { tooltip, series: all } = read(data, [], null)
  expect(tooltip.renderMode).toBe('richText')
  const at = (dataIndex: number) => tooltip.formatter([{ seriesType: 'bar', dataIndex: 9 }, { seriesType: 'candlestick', dataIndex }])
  expect(at(0)).toBe(
    'Bar closing 15 Dec 2026, 10:14:00 IST\nOpen ₹1.10\nHigh ₹101.50\nLow ₹98.25\nClose ₹9,00,71,99,25,47,409.93\nVolume 1,000 shares',
  )
  expect(at(1)).toBe('15 Dec, 10:15\nNo bar was returned')
  expect(all.every((item) => !('html' in item))).toBe(true)
})

test('hostile evidence text stays literal in a marker label', () => {
  const evidence = '<img/src=x/onerror=alert(1)>{b}'
  const option = read(session, placeFills(session, [entry]).map((item) => ({ ...item, evidence })), null)
  expect(series(option, 'Buy')!.label!.formatter({ dataIndex: 0 })).toBe(`Buy · ${evidence}`)
})

test('axis labels are grouped like the table', () => {
  const [price, volume] = read(example('market-candles'), [], null).yAxis
  expect(volume!.axisLabel.formatter?.(400000)).toBe('4,00,000')
  expect(price!.axisLabel.formatter?.(100000)).toBe('1,00,000')
  expect(price!.axisLabel.formatter?.(123456.25)).toBe('1,23,456.25')
  expect(volume!.axisLabel.formatter?.(0)).toBe('0')
})
