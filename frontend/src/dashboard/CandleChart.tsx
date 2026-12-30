import { BarChart, CandlestickChart, LineChart, ScatterChart } from 'echarts/charts'
import { DataZoomComponent, GridComponent, TooltipComponent } from 'echarts/components'
import { init, use as register } from 'echarts/core'
import type { EChartsCoreOption } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { useEffect, useRef, useState } from 'react'
import { StatePanel } from '../shell/StatePanel'

register([BarChart, CandlestickChart, LineChart, ScatterChart, DataZoomComponent, GridComponent, TooltipComponent, CanvasRenderer])

/** Draws an option. Memoise it. The caller shows the same values in a table. */
export function CandleChart({ option, label }: { option: EChartsCoreOption; label: string }) {
  const box = useRef<HTMLDivElement>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    const element = box.current
    if (!element) return
    try {
      const chart = init(element)
      const observer = new ResizeObserver(() => chart.resize())
      observer.observe(element)
      chart.setOption(option)
      return () => {
        observer.disconnect()
        chart.dispose()
      }
    } catch {
      setFailed(true)
    }
  }, [option])

  if (failed) {
    return <StatePanel kind="error" title="The chart cannot be drawn">The table below holds the same values.</StatePanel>
  }
  return <div ref={box} role="img" aria-label={label} className="h-102 w-full border border-rule bg-white" />
}
