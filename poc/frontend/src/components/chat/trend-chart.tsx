// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useMemo } from 'react'
import { CartesianGrid, Line, LineChart, XAxis, YAxis } from 'recharts'
import { format } from 'date-fns'

import { ChartContainer, ChartLegend, ChartLegendContent, ChartTooltip, ChartTooltipContent, type ChartConfig } from '@/components/ui/chart'
import type { TrendData } from '@/lib/chatTurns'

/*
 * history.get / trend.get 的折线图。数据整形在 lib/chatTurns.toTrendData（有单测），
 * 这里只画：一个监控项一条线，颜色走 --chart-1..5 令牌，深浅色主题各自生效。
 */
export function TrendChart({ data, label }: { data: TrendData; label: string }) {
  const config = useMemo<ChartConfig>(
    () =>
      Object.fromEntries(
        data.series.map((s, i) => [s.key, { label: s.label, color: `var(--chart-${(i % 5) + 1})` }]),
      ),
    [data.series],
  )
  return (
    <figure aria-label={label} className="rounded-lg border border-border/70 bg-card p-3">
      <ChartContainer config={config} className="aspect-auto h-56 w-full">
        <LineChart data={data.rows} margin={{ left: 4, right: 8, top: 8 }}>
          <CartesianGrid vertical={false} />
          <XAxis
            dataKey="clock"
            type="number"
            scale="time"
            domain={['dataMin', 'dataMax']}
            tickLine={false}
            axisLine={false}
            minTickGap={32}
            tickFormatter={(v: number) => format(v * 1000, 'MM-dd HH:mm')}
          />
          <YAxis tickLine={false} axisLine={false} width={48} />
          <ChartTooltip
            content={
              <ChartTooltipContent
                labelFormatter={(_, p) => {
                  const c = Number(p?.[0]?.payload?.clock)
                  return Number.isFinite(c) ? format(c * 1000, 'yyyy-MM-dd HH:mm:ss') : ''
                }}
              />
            }
          />
          {data.series.length > 1 && <ChartLegend content={<ChartLegendContent />} />}
          {data.series.map((s) => (
            <Line
              key={s.key}
              dataKey={s.key}
              type="monotone"
              stroke={`var(--color-${s.key})`}
              strokeWidth={1.5}
              dot={false}
              connectNulls
              isAnimationActive={false}
            />
          ))}
        </LineChart>
      </ChartContainer>
    </figure>
  )
}
