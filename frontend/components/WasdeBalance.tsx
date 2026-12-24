'use client';

import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { BalanceSheetYear, Fundamentals } from '@/lib/types';
import { EmptyLayer, SectionCard, StatusChip } from '@/components/SectionCard';

function fmt(value: number | null | undefined, digits = 0) {
  if (value == null || Number.isNaN(value)) return '—';
  return value.toLocaleString('en-US', {
    maximumFractionDigits: digits,
    minimumFractionDigits: digits,
  });
}

function momChip(label: string, value: number | null | undefined) {
  if (value == null || Number.isNaN(value)) {
    return (
      <span className="px-2.5 py-1 rounded bg-[--line] text-[--muted] text-xs font-mono">
        {label} —
      </span>
    );
  }
  const up = value > 0;
  const flat = value === 0;
  const tone = flat
    ? 'bg-[--line] text-[--ink]'
    : up
      ? 'bg-[rgba(79,122,74,0.14)] text-[--live]'
      : 'bg-[rgba(163,54,54,0.12)] text-[--down]';
  const sign = value > 0 ? '+' : '';
  return (
    <span className={`px-2.5 py-1 rounded text-xs font-mono tabular-nums ${tone}`}>
      {label} {sign}{fmt(value, 0)} mil bu
    </span>
  );
}

function cropTitle(sheet: BalanceSheetYear) {
  if (sheet.crop === 'new_crop') return `New-crop ${sheet.market_year}`;
  if (sheet.crop === 'old_crop') return `Current MY ${sheet.market_year}`;
  return `Prior MY ${sheet.market_year}`;
}

function BalanceBars({ sheet }: { sheet: BalanceSheetYear }) {
  const data = [
    { name: 'Production', value: sheet.production ?? 0 },
    { name: 'Total use', value: sheet.total_use ?? 0 },
    { name: 'Exports', value: sheet.exports ?? 0 },
    { name: 'Ending stocks', value: sheet.ending_stocks ?? 0 },
  ];
  return (
    <div className="w-full h-52">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 4, right: 12, left: 8, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke="var(--line)" opacity={0.5} />
          <XAxis
            type="number"
            stroke="var(--muted)"
            tick={{ fontSize: 11, fontFamily: 'var(--font-mono)', fill: 'var(--muted)' }}
            axisLine={{ stroke: 'var(--line)' }}
            tickLine={false}
          />
          <YAxis
            type="category"
            dataKey="name"
            width={96}
            stroke="var(--muted)"
            tick={{ fontSize: 12, fontFamily: 'var(--font-sans)', fill: 'var(--ink)' }}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip
            cursor={{ fill: 'rgba(92, 107, 60, 0.06)' }}
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const row = payload[0].payload as { name: string; value: number };
              return (
                <div className="bg-[--surface] border border-[--line] rounded px-3 py-2 shadow-sm">
                  <p className="text-xs text-[--muted]">{row.name}</p>
                  <p className="text-sm font-mono text-[--ink] tabular-nums">{fmt(row.value, 0)} mil bu</p>
                </div>
              );
            }}
          />
          <Bar dataKey="value" fill="var(--accent)" radius={[0, 4, 4, 0]} isAnimationActive animationDuration={600} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

function Gauge({
  label,
  value,
  max,
  suffix,
}: {
  label: string;
  value: number | null;
  max: number;
  suffix: string;
}) {
  const pct = value == null ? 0 : Math.max(0, Math.min(100, (value / max) * 100));
  return (
    <div>
      <div className="flex items-baseline justify-between mb-2">
        <span className="text-xs uppercase tracking-widest text-[--muted]">{label}</span>
        <span className="font-mono text-sm text-[--ink] tabular-nums">
          {value == null ? '—' : `${value.toFixed(1)}${suffix}`}
        </span>
      </div>
      <div className="h-2.5 rounded-full bg-[--line] overflow-hidden">
        <div
          className="h-full bg-[--band] transition-[width] duration-500 ease-out"
          style={{ width: `${pct}%` }}
        />
      </div>
      <div className="flex justify-between mt-1 text-[10px] font-mono text-[--muted] tabular-nums">
        <span>0{suffix}</span>
        <span>{max}{suffix}</span>
      </div>
    </div>
  );
}

function YearPanel({ sheet }: { sheet: BalanceSheetYear }) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <StatusChip label={cropTitle(sheet)} />
        {sheet.proj_est_flag && <StatusChip label={sheet.proj_est_flag} />}
      </div>
      <BalanceBars sheet={sheet} />
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <Gauge label="Stocks-to-use" value={sheet.stocks_to_use_pct} max={25} suffix="%" />
        <Gauge label="Export share of use" value={sheet.export_share_pct} max={40} suffix="%" />
      </div>
      <div className="flex flex-wrap gap-2">
        {momChip('Prod MoM', sheet.production_mom)}
        {momChip('Use MoM', sheet.total_use_mom)}
        {momChip('Exports MoM', sheet.exports_mom)}
        {momChip('Stocks MoM', sheet.ending_stocks_mom)}
      </div>
    </div>
  );
}

export function WasdeBalance({ fundamentals }: { fundamentals?: Fundamentals | null }) {
  if (!fundamentals || fundamentals.status === 'unavailable' || fundamentals.years.length === 0) {
    return (
      <SectionCard kicker="WASDE fundamentals" title="US corn balance sheet">
        <EmptyLayer message="The latest WASDE balance sheet is unavailable. Cached reports will fill this panel on the next successful refresh." />
      </SectionCard>
    );
  }

  const primary = fundamentals.new_crop ?? fundamentals.old_crop ?? fundamentals.years[fundamentals.years.length - 1];
  const comparison = fundamentals.new_crop
    ? fundamentals.old_crop
    : fundamentals.prior;

  return (
    <SectionCard
      kicker="WASDE fundamentals"
      title="US corn balance sheet & export pressure"
      aside={
        <StatusChip
          label={fundamentals.report_label ?? 'WASDE'}
          tone={fundamentals.status === 'partial' ? 'flat' : 'neutral'}
        />
      }
    >
      <div className={`grid gap-8 ${comparison ? 'lg:grid-cols-2' : 'grid-cols-1'}`}>
        {comparison && <YearPanel sheet={comparison} />}
        <YearPanel sheet={primary} />
      </div>
      <p className="text-xs text-[--muted] mt-4 leading-relaxed">
        Figures are USDA million bushels from the US corn supply-and-use table. MoM chips are revisions versus the prior WASDE for the same marketing year. Stocks-to-use and export share describe tightness and demand mix; they are not inputs to the 30-day point forecast.
      </p>
    </SectionCard>
  );
}
