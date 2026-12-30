import type { EChartsCoreOption } from 'echarts/core'
import type { Schemas } from '../api/operations'
import { addDays, count, dateText, inr, istDate, istMinute, micros, timeText } from './format'

type Candles = Schemas['Candles']
type Fill = Schemas['Fill']

const MINUTE = 60_000_000n

// The canvas cannot read the theme of shell.css, so its colours are repeated here.
const INK = '#1b2533'
const MUTED = '#4a5768'
const RULE = '#c5ced8'
const ACCENT = '#0a5566'

/** A fill with the bar that covers it. Null means that no returned bar does, so it has no marker. */
export type PlacedFill = { fill: Fill; index: number | null; evidence?: string | null }

/** Puts each fill in the bar that the contract names. `at` is the close of a bar. */
// ponytail: fills × bars, at most 1,000 bars. Sort and merge if a trade ever has thousands of fills.
export function placeFills({ interval, bars }: Candles, fills: Fill[]): PlacedFill[] {
  const closes = bars.map(({ at }) => ({ close: micros(at), date: istDate(at) }))
  return fills.map((fill) => {
    const time = micros(fill.executed_at)
    const date = istDate(fill.executed_at)
    const index = closes.findIndex((bar, i) => {
      if (interval === '1d') return bar.date === date
      const opening = bar.close - MINUTE
      // The opening instant of a session has no earlier bar, so it belongs to the first one.
      return time <= bar.close && (time > opening || (time === opening && closes[i - 1]?.date !== bar.date))
    })
    return { fill, index: index === -1 ? null : index }
  })
}

/** The axis: every bar, plus an empty place for each date or minute that was skipped between two bars. */
function buildSlots({ interval, bars }: Candles) {
  const slots: { label: string; bar: number | null }[] = []
  bars.forEach(({ at }, bar) => {
    const before = bars[bar - 1]?.at
    const date = istDate(at)
    if (before && interval === '1d') {
      for (let day = addDays(istDate(before), 1); day < date; day = addDays(day, 1)) slots.push({ label: dateText(day), bar: null })
    } else if (before && istDate(before) === date) {
      for (let time = micros(before) + MINUTE; time < micros(at); time += MINUTE) {
        slots.push({ label: minuteLabel(new Date(Number(time / 1000n)).toISOString()), bar: null })
      }
    }
    slots.push({ label: interval === '1d' ? dateText(date) : minuteLabel(at), bar })
  })
  return slots
}

const minuteLabel = (at: string) => `${dateText(istDate(at)).slice(0, -5)}, ${istMinute(at)}`

/** Numbers are used here for positions only. Every printed amount is the server's own string. */
export function chartOption(candles: Candles, placed: PlacedFill[], stop: string | null): EChartsCoreOption {
  const { bars } = candles
  const slots = buildSlots(candles)
  const labels = slots.map(({ label }) => label)
  const slotOf = new Map(slots.flatMap(({ bar }, slot) => (bar === null ? [] : [[bar, slot] as const])))
  const drawn = placed.flatMap(({ fill, index, evidence }) =>
    index === null ? [] : [{ fill, evidence, slot: slotOf.get(index)! }],
  )

  const markers = (side: Fill['side'], name: string, below: boolean) => {
    const own = drawn.filter(({ fill }) => fill.side === side)
    return {
      name,
      type: 'scatter',
      data: own.map(({ fill, slot }) => [slot, Number(fill.price)]),
      symbol: 'triangle',
      symbolRotate: below ? 0 : 180,
      symbolSize: 13,
      z: 5,
      itemStyle: { color: ACCENT, borderColor: '#fff', borderWidth: 1 },
      label: {
        show: true,
        position: below ? 'bottom' : 'top',
        color: INK,
        fontWeight: 600,
        backgroundColor: '#fff',
        padding: [2, 4],
        // A function, because a template string would replace {b} inside server text.
        formatter: ({ dataIndex }: { dataIndex: number }) => {
          const evidence = own[dataIndex]?.evidence
          return evidence ? `${name} · ${evidence}` : name
        },
      },
    }
  }

  const slotsOf = (side: Fill['side']) => drawn.filter(({ fill }) => fill.side === side).map(({ slot }) => slot)
  const stopLine = stop !== null && drawn.length > 0 && {
    name: 'Planned stop',
    type: 'line',
    data: [slotsOf('buy')[0] ?? 0, slotsOf('sell').at(-1) ?? slots.length - 1].map((slot) => [slot, Number(stop)]),
    symbol: 'diamond',
    // Otherwise ECharts hides the end points, with their label, between two axis labels.
    showAllSymbol: true,
    symbolSize: 9,
    z: 4,
    itemStyle: { color: INK },
    lineStyle: { color: INK, type: 'dashed', width: 1.5 },
    label: {
      show: true,
      position: 'top',
      color: INK,
      fontWeight: 600,
      backgroundColor: '#fff',
      padding: [2, 4],
      formatter: ({ dataIndex }: { dataIndex: number }) => (dataIndex === 1 ? `Stop ${inr(stop)}` : ''),
    },
  }

  const axis = { type: 'category', data: labels, axisLine: { lineStyle: { color: MUTED } }, axisTick: { show: false } }
  return {
    animation: false,
    textStyle: { fontFamily: 'Segoe UI, system-ui, sans-serif', color: MUTED },
    grid: [
      { left: 64, right: 16, top: 24, height: 236 },
      { left: 64, right: 16, top: 284, height: 60 },
    ],
    axisPointer: { link: [{ xAxisIndex: 'all' }] },
    tooltip: {
      trigger: 'axis',
      confine: true,
      // Draws on the canvas. The default would build HTML from the text.
      renderMode: 'richText',
      axisPointer: { type: 'cross', label: { show: false } },
      formatter: (params: { seriesType: string; dataIndex: number }[]) => {
        const slot = slots[params.find(({ seriesType }) => seriesType === 'candlestick')?.dataIndex ?? -1]
        if (!slot) return ''
        const bar = slot.bar === null ? undefined : bars[slot.bar]
        if (!bar) return `${slot.label}\nNo bar was returned`
        return [
          `Bar closing ${timeText(bar.at)}`,
          `Open ${inr(bar.open)}`,
          `High ${inr(bar.high)}`,
          `Low ${inr(bar.low)}`,
          `Close ${inr(bar.close)}`,
          `Volume ${count(bar.volume)} shares`,
        ].join('\n')
      },
    },
    xAxis: [
      { ...axis, axisLabel: { show: false } },
      { ...axis, gridIndex: 1, axisLabel: { color: MUTED, hideOverlap: true, alignMaxLabel: 'right' } },
    ],
    yAxis: [
      { scale: true, splitNumber: 5, axisLabel: { color: MUTED, formatter: count }, splitLine: { lineStyle: { color: RULE } } },
      { gridIndex: 1, splitNumber: 2, axisLabel: { color: MUTED, hideOverlap: true, formatter: count }, splitLine: { show: false } },
    ],
    dataZoom:
      slots.length > 60
        ? [
            {
              type: 'slider', xAxisIndex: [0, 1], top: 376, height: 24, brushSelect: false, showDetail: false,
              borderColor: RULE, fillerColor: 'rgb(10 85 102 / 12%)', handleStyle: { borderColor: ACCENT }, moveHandleSize: 0,
              dataBackground: { lineStyle: { color: MUTED }, areaStyle: { color: RULE } },
              selectedDataBackground: { lineStyle: { color: ACCENT }, areaStyle: { color: RULE } },
            },
          ]
        : [],
    series: [
      {
        name: 'Price',
        type: 'candlestick',
        // ECharts reads open, close, low, high.
        data: slots.map(({ bar }) => {
          const { open, close, low, high } = bars[bar ?? -1] ?? {}
          return open === undefined ? '-' : [open, close, low, high].map(Number)
        }),
        // Hollow and filled bodies tell a rise from a fall without colour.
        itemStyle: { color: '#fff', color0: INK, borderColor: ACCENT, borderColor0: INK },
      },
      {
        name: 'Volume',
        type: 'bar',
        xAxisIndex: 1,
        yAxisIndex: 1,
        data: slots.map(({ bar }) => bars[bar ?? -1]?.volume ?? '-'),
        itemStyle: { color: MUTED },
      },
      markers('buy', 'Buy', true),
      markers('sell', 'Sell', false),
      ...(stopLine ? [stopLine] : []),
    ],
  }
}
