import { useEffect, useRef } from 'react'
import { init, use as registerCharts } from 'echarts/core'
import { BarChart } from 'echarts/charts'
import { GridComponent } from 'echarts/components'
import { SVGRenderer } from 'echarts/renderers'
import { labels } from './format'
import type { Method } from './api'

registerCharts([BarChart, GridComponent, SVGRenderer])

export interface Bar {
  method: Method
  value: number | null
  display: string
}

export default function Bars({
  rows,
  active,
  capture,
}: {
  rows: Bar[]
  active: Method
  capture: boolean
}) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const container = ref.current!
    const chart = init(container, undefined, { renderer: 'svg' })
    const values = rows.map((row) => row.value).filter((v) => v !== null)
    chart.setOption({
      animation: false,
      grid: { top: 0, bottom: 0, left: 0, right: 0 },
      xAxis: {
        type: 'value',
        show: false,
        min: Math.min(0, ...values),
        max: Math.max(capture ? 100 : 1, ...values),
      },
      yAxis: {
        type: 'category',
        show: false,
        inverse: true,
        data: rows.map((r) => labels[r.method]),
      },
      series: [
        {
          type: 'bar',
          silent: true,
          barWidth: 12,
          showBackground: true,
          backgroundStyle: { color: '#edf1f5', borderRadius: 3 },
          data: rows.map((row) => ({
            value: row.value,
            itemStyle: { color: row.method === active ? '#087f79' : '#7894b5', borderRadius: 3 },
          })),
        },
      ],
    })
    const observer = new ResizeObserver(() => chart.resize())
    observer.observe(container)
    return () => {
      observer.disconnect()
      chart.dispose()
    }
  }, [rows, active, capture])

  return (
    <div className="bars" aria-hidden="true">
      <div ref={ref} className="plot" />
      {rows.map((row) => (
        <div className="bar-label flex justify-between" key={row.method}>
          <span className={row.method === active ? 'active-bar' : ''}>{labels[row.method]}</span>
          <strong>{row.display}</strong>
        </div>
      ))}
    </div>
  )
}
