'use client';

import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { TermStructure } from '@/lib/types';
import { EmptyLayer, SectionCard, StatusChip } from '@/components/SectionCard';

function structureTone(structure: TermStructure['structure']) {
  if (structure === 'contango') return 'carry' as const;
  if (structure === 'backwardation') return 'invert' as const;
  if (structure === 'flat') return 'flat' as const;
  return 'neutral' as const;
}

function structureLabel(structure: TermStructure['structure']) {
  if (structure === 'contango') return 'contango · carry';
  if (structure === 'backwardation') return 'backwardation · inverted';
  if (structure === 'flat') return 'flat';
  return 'curve unavailable';
}

function formatSigned(value: number | null | undefined, digits = 2, suffix = '') {
  if (value == null || Number.isNaN(value)) return '—';
  const sign = value > 0 ? '+' : '';
  return `${sign}${value.toFixed(digits)}${suffix}`;
}

export function ForwardCurveChart({ curve }: { curve?: TermStructure | null }) {
  if (!curve || curve.status === 'unavailable' || curve.points.filter((p) => p.price != null).length < 2) {
    return (
      <SectionCard kicker="Forward curve" title="Corn futures curve · next listed deliveries">
        <EmptyLayer message="Live delivery-month quotes are unavailable right now. The 30-day uncertainty cone above is unchanged." />
      </SectionCard>
    );
  }

  const chartData = curve.points.map((point) => ({
    ...point,
    tick: point.label.replace(/ 20(\d{2})$/, " '$1"),
    oldPrice: point.crop === 'old_crop' ? point.price : null,
    newPrice: point.crop === 'new_crop' ? point.price : null,
  }));

  const prices = curve.points.map((p) => p.price).filter((v): v is number => v != null);
  const min = Math.min(...prices);
  const max = Math.max(...prices);

  const CurveTooltip = ({
    active,
    payload,
  }: {
    active?: boolean;
    payload?: Array<{ payload: (typeof chartData)[number] }>;
  }) => {
    if (!active || !payload?.length) return null;
    const d = payload[0].payload;
    return (
      <div className="bg-[--surface] border border-[--line] rounded px-3 py-2 shadow-sm min-w-[12rem]">
        <p className="text-xs text-[--muted] font-mono">{d.label} · {d.contract}</p>
        <p className="text-sm font-mono text-[--ink] tabular-nums mt-1">
          {d.price == null ? 'no quote' : `${d.price.toFixed(2)}¢`}
        </p>
        <p className="text-xs font-mono text-[--muted] tabular-nums">
          vs front {formatSigned(d.spread_vs_front_cents, 2, '¢')} · {formatSigned(d.spread_vs_front_pct, 2, '%')}
        </p>
        <p className="text-xs uppercase tracking-wide text-[--muted] mt-1">
          {d.crop === 'new_crop' ? 'new crop' : 'old crop'}
        </p>
      </div>
    );
  };

  return (
    <SectionCard
      kicker="Forward curve"
      title="Corn futures curve · next listed deliveries"
      aside={<StatusChip label={structureLabel(curve.structure)} tone={structureTone(curve.structure)} />}
    >
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-4">
        <Metric label="Front" value={curve.front_contract ?? '—'} />
        <Metric
          label="Front → 12m"
          value={`${formatSigned(curve.front_to_12m_spread_cents, 2, '¢')} · ${formatSigned(curve.front_to_12m_spread_pct, 2, '%')}`}
        />
        <Metric
          label="Old / new spread"
          value={`${formatSigned(curve.old_new_spread_cents, 2, '¢')}`}
        />
        <Metric
          label="Jul vs Dec"
          value={`${curve.old_crop_contract ?? '—'} / ${curve.new_crop_contract ?? '—'}`}
        />
      </div>

      <div className="w-full h-72 md:h-80">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={chartData} margin={{ top: 8, right: 28, left: 0, bottom: 4 }}>
            <defs>
              <linearGradient id="curveFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="rgba(92, 107, 60, 0.28)" />
                <stop offset="100%" stopColor="rgba(92, 107, 60, 0.02)" />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--line)" opacity={0.5} />
            <XAxis
              dataKey="tick"
              stroke="var(--muted)"
              interval={0}
              padding={{ left: 8, right: 16 }}
              tick={{ fontSize: 11, fontFamily: 'var(--font-mono)', fill: 'var(--muted)' }}
              axisLine={{ stroke: 'var(--line)' }}
              tickLine={false}
            />
            <YAxis
              stroke="var(--muted)"
              domain={[Math.floor(min - 8), Math.ceil(max + 8)]}
              width={52}
              allowDecimals={false}
              tickFormatter={(v) => Math.round(v).toString()}
              tick={{ fontSize: 12, fontFamily: 'var(--font-mono)', fill: 'var(--muted)' }}
              axisLine={{ stroke: 'var(--line)' }}
              tickLine={false}
            />
            <Tooltip content={<CurveTooltip />} />
            <Area
              type="monotone"
              dataKey="price"
              fill="url(#curveFill)"
              stroke="none"
              connectNulls
              isAnimationActive
              animationDuration={600}
            />
            <Line
              type="monotone"
              dataKey="price"
              stroke="var(--ink)"
              strokeWidth={2}
              connectNulls
              dot={(props) => {
                const { cx, cy, payload } = props as {
                  cx?: number;
                  cy?: number;
                  payload?: { crop?: string; price?: number | null };
                };
                if (cx == null || cy == null || payload?.price == null) {
                  return <circle key={`empty-${cx}-${cy}`} cx={cx ?? 0} cy={cy ?? 0} r={0} fill="none" />;
                }
                const fill = payload.crop === 'new_crop' ? 'var(--band)' : 'var(--accent)';
                return (
                  <circle
                    key={`${payload.crop}-${cx}-${cy}`}
                    cx={cx}
                    cy={cy}
                    r={5}
                    fill={fill}
                    stroke="var(--surface)"
                    strokeWidth={2}
                  />
                );
              }}
              isAnimationActive
              animationDuration={600}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      <div className="flex flex-wrap gap-4 mt-3 text-xs text-[--muted]">
        <span className="inline-flex items-center gap-2">
          <span className="w-2.5 h-2.5 rounded-full bg-[--accent]" /> Old crop (Mar–Sep)
        </span>
        <span className="inline-flex items-center gap-2">
          <span className="w-2.5 h-2.5 rounded-full bg-[--band]" /> New crop (Dec)
        </span>
        {curve.status === 'partial' && <span>Partial quotes — missing months are left blank.</span>}
      </div>
      <p className="text-xs text-[--muted] mt-3 leading-relaxed">
        Five CBOT delivery months (Mar, May, Jul, Sep, Dec) spanning the next year. Curve shape is market context for carry and new-crop supply pressure. It does not move the random-walk center or the calibrated 80% band.
      </p>
    </SectionCard>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col gap-1">
      <span className="font-mono text-sm font-medium text-[--ink] tabular-nums">{value}</span>
      <span className="text-xs text-[--muted] uppercase tracking-wide">{label}</span>
    </div>
  );
}
