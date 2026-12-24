'use client';

import {
  ComposedChart, Line, Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
} from 'recharts';
import { addCalendarDays } from '@/lib/dates';
import { HistoryPoint, Interval80 } from '@/lib/types';

interface IntervalChartProps {
  history: HistoryPoint[];
  interval80: Interval80;
  point: number;
  asOf: string;
  horizonDays: number;
}

export function IntervalChart({ history, interval80, point, asOf, horizonDays }: IntervalChartProps) {
  const forecastDateStr = addCalendarDays(asOf, horizonDays);

  const lastIdx = history.length - 1;
  const lastClose = history[lastIdx]?.close ?? point;

  // Cone: band pinched at the last actual, widening to [low, high] at the horizon.
  const chartData = [
    ...history.map((h, i) => ({
      date: h.date,
      close: h.close,
      band: i === lastIdx ? [lastClose, lastClose] : (null as null | number[]),
      forecast: i === lastIdx ? lastClose : (null as null | number),
    })),
    {
      date: forecastDateStr,
      close: null as null | number,
      band: [interval80.low, interval80.high] as number[],
      forecast: point as null | number,
    },
  ];

  const CustomTooltip = ({
    active,
    payload,
  }: {
    active?: boolean;
    payload?: Array<{
      payload: {
        date: string;
        close: number | null;
        forecast: number | null;
      };
    }>;
  }) => {
    if (!active || !payload || !payload.length) return null;
    const d = payload[0].payload;
    return (
      <div className="bg-[--surface] border border-[--line] rounded px-3 py-2 shadow-sm">
        <p className="text-xs text-[--muted] font-mono">{d.date}</p>
        {d.close != null && (
          <p className="text-sm font-mono text-[--ink] tabular-nums">{d.close.toFixed(2)}</p>
        )}
        {d.forecast != null && d.close == null && (
          <p className="text-sm font-mono text-[--accent] tabular-nums">
            forecast {d.forecast.toFixed(2)} · band {interval80.low.toFixed(2)}–{interval80.high.toFixed(2)}
          </p>
        )}
      </div>
    );
  };

  return (
    <div className="w-full h-72 md:h-80">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={chartData} margin={{ top: 8, right: 28, left: 0, bottom: 4 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--line)" opacity={0.5} />
          <XAxis dataKey="date" stroke="var(--muted)" minTickGap={40} tickFormatter={(d: string) => d.slice(5)}
            padding={{ left: 4, right: 12 }}
            tick={{ fontSize: 12, fontFamily: 'var(--font-mono)', fill: 'var(--muted)' }}
            axisLine={{ stroke: 'var(--line)' }} tickLine={false} />
          <YAxis stroke="var(--muted)" domain={['dataMin - 30', 'dataMax + 30']} width={52}
            allowDecimals={false} tickCount={5}
            tickFormatter={(v) => Math.round(v).toString()}
            tick={{ fontSize: 12, fontFamily: 'var(--font-mono)', fill: 'var(--muted)' }}
            axisLine={{ stroke: 'var(--line)' }} tickLine={false} />
          <Tooltip content={<CustomTooltip />} />
          <Area type="monotone" dataKey="band" fill="rgba(201, 138, 43, 0.18)" stroke="none"
            connectNulls isAnimationActive animationDuration={500} />
          <Line type="monotone" dataKey="close" stroke="var(--ink)" dot={false}
            strokeWidth={2} connectNulls isAnimationActive animationDuration={500} />
          <Line type="linear" dataKey="forecast" stroke="var(--accent)" strokeDasharray="4 3"
            dot={{ fill: 'var(--accent)', r: 4 }} strokeWidth={2} connectNulls isAnimationActive animationDuration={500} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}