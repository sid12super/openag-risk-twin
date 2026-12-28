'use client';

import { useEffect, useState } from 'react';
import { api, ApiError } from '@/lib/api';
import { ModelCardResponse } from '@/lib/types';
import { formatCoverage, formatScore, regimeName } from '@/lib/format';
import { Loading } from '@/components/Loading';
import { ErrorState } from '@/components/ErrorState';
import { MetricReadout } from '@/components/MetricReadout';
import { FeatureGroups, IntervalLiftPanel } from '@/components/IntervalLiftPanel';
import { SectionCard } from '@/components/SectionCard';
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts';

export default function ModelCardPage() {
  const [data, setData] = useState<ModelCardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchData = async () => {
    setLoading(true);
    setError(null);
    try {
      const modelCard = await api.modelCard();
      setData(modelCard);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(`Couldn't reach the API. Retry.`);
      } else {
        setError(`Failed to load model card. Retry.`);
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, []);

  if (loading) return <Loading />;
  if (error) return <ErrorState message={error} onRetry={fetchData} />;
  if (!data) return <ErrorState message="No data available. Retry." onRetry={fetchData} />;

  const chartData = Object.entries(data.evaluation.per_year_rmse).map(([year, rmse]) => ({
    year,
    rmse,
  }));
  const pointIsRandomWalk = data.evaluation.skill_vs_rw === 0;
  const coverage = data.evaluation.coverage ?? data.interval_lift?.served.coverage ?? null;
  const winkler = data.evaluation.winkler ?? data.interval_lift?.served.winkler ?? null;
  const pinball = data.evaluation.pinball_tail_mean ?? data.interval_lift?.served.pinball_tail_mean ?? null;
  const worstRegime = data.evaluation.worst_regime ?? data.interval_lift?.served.worst_regime ?? null;
  const worstCoverage =
    data.evaluation.worst_regime_coverage ?? data.interval_lift?.served.worst_regime_coverage ?? null;
  const groups = data.feature_groups ?? [];

  return (
    <div className="space-y-8 animate-[fadeIn_400ms_ease-out]">
      <div>
        <p className="text-xs uppercase tracking-widest text-[--muted] mb-6">
          {data.model} · {data.features.length} features · {data.target}
        </p>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-6 mb-4">
          <MetricReadout
            label={pointIsRandomWalk ? 'Random-walk RMSE' : 'RMSE'}
            value={data.evaluation.rmse}
            display={formatScore(data.evaluation.rmse, 4)}
          />
          {coverage != null && (
            <MetricReadout label="Coverage" value={coverage} display={formatCoverage(coverage)} />
          )}
          {winkler != null && (
            <MetricReadout label="Winkler" value={winkler} display={formatScore(winkler, 5)} />
          )}
          {pinball != null && (
            <MetricReadout label="Tail pinball" value={pinball} display={formatScore(pinball, 5)} />
          )}
        </div>
        <div className="grid grid-cols-2 md:grid-cols-3 gap-6">
          <MetricReadout
            label="Point skill vs RW"
            value={data.evaluation.skill_vs_rw}
            decimals={2}
          />
          <div>
            <span className="font-mono text-base font-medium text-[--ink] tabular-nums">
              {data.evaluation.oos_period}
            </span>
            <span className="text-xs text-[--muted] uppercase tracking-wide block">Period</span>
          </div>
          {worstRegime && worstCoverage != null && (
            <div className="min-w-0">
              <span className="font-mono text-base font-medium text-[--ink] tabular-nums">
                {formatCoverage(worstCoverage)}
              </span>
              <span className="text-xs text-[--muted] uppercase tracking-wide block break-words">
                {regimeName(worstRegime)} coverage
              </span>
            </div>
          )}
        </div>
      </div>

      <IntervalLiftPanel card={data} />

      {groups.length > 0 ? (
        <SectionCard
          kicker="Feature groups"
          title={`${data.features.length} served interval features`}
        >
          <FeatureGroups groups={groups} />
          <p className="text-xs text-[--muted] mt-4 leading-relaxed">
            Lag badges describe when each block can be joined. They are not extra forecast inputs, and they do not move the random-walk center.
          </p>
        </SectionCard>
      ) : (
        <div className="space-y-4">
          <p className="text-xs uppercase tracking-widest text-[--muted]">Features</p>
          <div className="flex flex-wrap gap-2">
            {data.features.map((feature) => (
              <span
                key={feature}
                className="px-3 py-1 bg-[--line] text-[--ink] rounded text-sm font-mono"
              >
                {feature}
              </span>
            ))}
          </div>
        </div>
      )}

      <div className="space-y-4">
        <p className="text-xs uppercase tracking-widest text-[--muted]">
          {pointIsRandomWalk ? 'Random-walk RMSE by year' : 'Yearly RMSE'}
        </p>
        <div className="w-full h-48 bg-[--surface] rounded border border-[--line] p-4">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartData}>
              <CartesianGrid
                strokeDasharray="3 3"
                vertical={false}
                stroke="var(--line)"
                opacity={0.5}
              />
              <XAxis
                dataKey="year"
                stroke="var(--muted)"
                tick={{ fontSize: 12, fontFamily: 'var(--font-mono)', fill: 'var(--muted)' }}
                axisLine={{ stroke: 'var(--line)' }}
                tickLine={false}
              />
              <YAxis
                stroke="var(--muted)"
                tick={{ fontSize: 12, fontFamily: 'var(--font-mono)', fill: 'var(--muted)' }}
                axisLine={{ stroke: 'var(--line)' }}
                tickLine={false}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: 'var(--surface)',
                  border: '1px solid var(--line)',
                  borderRadius: '4px',
                }}
                cursor={{ fill: 'rgba(92, 107, 60, 0.05)' }}
              />
              <Bar dataKey="rmse" fill="var(--accent)" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="space-y-4 py-8 border-t border-[--line]">
        <p className="text-xs uppercase tracking-widest text-[--muted]">Framing</p>
        <div className="pl-4 border-l-4 border-[--accent] max-w-2xl">
          <p className="text-base leading-relaxed text-[--ink]">{data.framing}</p>
        </div>
        <p className="text-sm text-[--muted] max-w-2xl leading-relaxed">
          The dashboard also shows the live 1-year futures curve and the USDA WASDE balance sheet. Those panels are regime context for marketing decisions; they are not features of the random-walk center or the CQR interval.
        </p>
      </div>

      <div className="space-y-2 text-xs text-[--muted]">
        <p className="uppercase tracking-widest">Data sources</p>
        <ul className="list-disc list-inside space-y-1">
          {data.data_sources.map((source) => (
            <li key={source}>{source}</li>
          ))}
        </ul>
      </div>
    </div>
  );
}
