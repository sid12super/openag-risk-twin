'use client';

import { FeatureGroup, ModelCardResponse } from '@/lib/types';
import { formatCoverage, formatScore, regimeName } from '@/lib/format';
import { SectionCard, StatusChip } from '@/components/SectionCard';

function clamp(value: number, min: number, max: number) {
  return Math.min(Math.max(value, min), max);
}

function LiftRow({
  label,
  baseline,
  served,
  format,
  lowerIsBetter,
}: {
  label: string;
  baseline: number;
  served: number;
  format: (value: number) => string;
  lowerIsBetter: boolean;
}) {
  const max = Math.max(baseline, served, 1e-9);
  const improved = lowerIsBetter ? served <= baseline : served >= baseline;
  const delta = served - baseline;
  const deltaLabel = `${delta > 0 ? '+' : ''}${format(delta)}`;

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-xs uppercase tracking-widest text-[--muted]">{label}</p>
        <p className={`text-xs font-mono tabular-nums ${improved ? 'text-[--live]' : 'text-[--down]'}`}>
          {deltaLabel}
        </p>
      </div>
      <div className="space-y-1.5">
        <BarTrack label="Baseline" value={baseline} max={max} tone="muted" display={format(baseline)} />
        <BarTrack label="Served" value={served} max={max} tone="accent" display={format(served)} />
      </div>
    </div>
  );
}

function BarTrack({
  label,
  value,
  max,
  tone,
  display,
}: {
  label: string;
  value: number;
  max: number;
  tone: 'muted' | 'accent';
  display: string;
}) {
  const width = `${clamp((value / max) * 100, 2, 100)}%`;
  return (
    <div className="grid grid-cols-[4.75rem_1fr_3.75rem] items-center gap-2">
      <span className="text-[11px] uppercase tracking-wide text-[--muted]">{label}</span>
      <div className="h-2 rounded bg-[--line] overflow-hidden">
        <div
          className={`h-full rounded ${tone === 'accent' ? 'bg-[--accent]' : 'bg-[--muted]'}`}
          style={{ width }}
        />
      </div>
      <span className="text-xs font-mono text-[--ink] tabular-nums text-right">{display}</span>
    </div>
  );
}

function CoverageTrack({
  baseline,
  served,
  bandLow,
  bandHigh,
}: {
  baseline: number;
  served: number;
  bandLow: number;
  bandHigh: number;
}) {
  const min = 0.7;
  const max = 0.9;
  const pos = (value: number) => `${clamp(((value - min) / (max - min)) * 100, 0, 100)}%`;
  const bandLeft = pos(bandLow);
  const bandWidth = `${clamp(((bandHigh - bandLow) / (max - min)) * 100, 0, 100)}%`;
  const inside = served >= bandLow && served <= bandHigh;

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-xs uppercase tracking-widest text-[--muted]">Coverage band</p>
        <p className={`text-xs font-mono tabular-nums ${inside ? 'text-[--live]' : 'text-[--down]'}`}>
          {formatCoverage(bandLow)}–{formatCoverage(bandHigh)}
        </p>
      </div>
      <div className="relative h-8">
        <div className="absolute inset-x-0 top-3 h-2 rounded bg-[--line]" />
        <div
          className="absolute top-3 h-2 rounded bg-[rgba(201,138,43,0.35)]"
          style={{ left: bandLeft, width: bandWidth }}
        />
        <span
          className="absolute top-2 h-4 w-1 -translate-x-1/2 rounded-sm bg-[--muted]"
          style={{ left: pos(baseline) }}
          title={`Baseline ${formatCoverage(baseline)}`}
        />
        <span
          className="absolute top-2 h-4 w-1 -translate-x-1/2 rounded-sm bg-[--accent]"
          style={{ left: pos(served) }}
          title={`Served ${formatCoverage(served)}`}
        />
        <span className="absolute left-0 top-0 text-[10px] font-mono text-[--muted]">70%</span>
        <span className="absolute right-0 top-0 text-[10px] font-mono text-[--muted]">90%</span>
      </div>
      <p className="text-xs text-[--muted] leading-relaxed">
        Gray mark is the {formatCoverage(baseline)} baseline. The accent mark is the served
        {' '}{formatCoverage(served)} interval. The shaded span is the promotion band.
      </p>
    </div>
  );
}

export function FeatureGroups({ groups }: { groups: FeatureGroup[] }) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
      {groups.map((group) => (
        <article key={group.id} className="bg-[--bg] border border-[--line] rounded p-4 min-w-0">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p className="font-mono text-2xl font-medium text-[--ink] tabular-nums leading-none">
                {group.count}
              </p>
              <h3 className="font-display text-base text-[--ink] mt-2 leading-snug">{group.label}</h3>
            </div>
            <StatusChip label={group.lag} />
          </div>
          {group.symbols.length > 0 && (
            <p className="text-xs font-mono text-[--muted] mt-2 break-words">
              {group.symbols.join(' · ')}
            </p>
          )}
          <div className="flex flex-wrap gap-1.5 mt-3">
            {group.features.map((feature) => (
              <span
                key={feature}
                className="px-2 py-0.5 bg-[--line] text-[--ink] rounded text-xs font-mono"
              >
                {feature}
              </span>
            ))}
          </div>
        </article>
      ))}
    </div>
  );
}

export function IntervalLiftPanel({ card }: { card: ModelCardResponse }) {
  const lift = card.interval_lift;
  if (!lift) return null;

  const bandLow = lift.coverage_band[0] ?? 0.78;
  const bandHigh = lift.coverage_band[1] ?? 0.84;
  const worst = lift.regimes.find((row) => row.regime === lift.served.worst_regime);
  return (
    <SectionCard
      kicker="Interval lift"
      title={`${lift.served_feature_count}-feature band vs ${lift.baseline_feature_count}-feature baseline`}
      aside={
        <span className="text-xs font-mono text-[--muted]">{lift.variant}</span>
      }
    >
      <p className="text-sm text-[--ink] leading-relaxed max-w-3xl">
        Walk-forward scores for the calibrated 80% interval. The random-walk point stays fixed
        {card.evaluation.rmse != null ? ` (RMSE ${formatScore(card.evaluation.rmse, 4)})` : ''}.
        Lower tail pinball and Winkler mean a tighter band; coverage is judged against the
        {' '}{formatCoverage(bandLow)}–{formatCoverage(bandHigh)} promotion band.
      </p>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6 mt-5">
        <LiftRow
          label="Tail pinball"
          baseline={lift.baseline.pinball_tail_mean}
          served={lift.served.pinball_tail_mean}
          format={(value) => formatScore(value, 5)}
          lowerIsBetter
        />
        <LiftRow
          label="Winkler"
          baseline={lift.baseline.winkler}
          served={lift.served.winkler}
          format={(value) => formatScore(value, 5)}
          lowerIsBetter
        />
      </div>

      <div className="mt-6">
        <CoverageTrack
          baseline={lift.baseline.coverage}
          served={lift.served.coverage}
          bandLow={bandLow}
          bandHigh={bandHigh}
        />
      </div>

      {worst && (
        <div className="mt-5 pl-4 border-l-4 border-[--accent] max-w-2xl">
          <p className="text-sm text-[--ink] leading-relaxed">
            {regimeName(worst.regime)} coverage moved from {formatCoverage(worst.baseline_coverage)} to{' '}
            {formatCoverage(worst.served_coverage)}
            {worst.n != null ? ` across ${worst.n} walk-forward rows` : ''}.
            This is the worst-covered regime on the served interval.
          </p>
        </div>
      )}

      {lift.regimes.length > 0 && (
        <div className="mt-5 space-y-3">
          <p className="text-xs uppercase tracking-widest text-[--muted]">Regime coverage</p>
          {lift.regimes.map((row) => {
            const worstRow = row.regime === lift.served.worst_regime;
            return (
              <div
                key={row.regime}
                className={`rounded border px-3 py-2 ${worstRow ? 'border-[--accent] bg-[rgba(92,107,60,0.04)]' : 'border-[--line]'}`}
              >
                <div className="flex flex-wrap items-baseline justify-between gap-2 mb-2">
                  <span className="text-sm text-[--ink]">{regimeName(row.regime)}</span>
                  <span className="text-xs font-mono text-[--muted] tabular-nums">
                    {formatCoverage(row.baseline_coverage)} → {formatCoverage(row.served_coverage)}
                  </span>
                </div>
                <BarTrack
                  label={`${lift.baseline_feature_count}-feat`}
                  value={row.baseline_coverage}
                  max={1}
                  tone="muted"
                  display={formatCoverage(row.baseline_coverage)}
                />
                <div className="mt-1">
                  <BarTrack
                    label={`${lift.served_feature_count}-feat`}
                    value={row.served_coverage}
                    max={1}
                    tone="accent"
                    display={formatCoverage(row.served_coverage)}
                  />
                </div>
              </div>
            );
          })}
        </div>
      )}
      <p className="text-xs text-[--muted] mt-3 leading-relaxed">
        Regime coverage is diagnostic context for the band. The highlighted row is the worst-covered regime on the served interval.
      </p>
    </SectionCard>
  );
}
