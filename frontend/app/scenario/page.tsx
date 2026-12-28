'use client';

import { ReactNode, useEffect, useState } from 'react';
import { api, ApiError } from '@/lib/api';
import {
  BUCKET_LABELS,
  BUCKET_ORDER,
  CatalystBucket,
  CatalystTilt,
  REGIME_DISPLAY_NAMES,
  ScenarioCard,
  ScenarioResponse,
  TILT_LABELS,
} from '@/lib/types';
import { Loading } from '@/components/Loading';
import { ErrorState } from '@/components/ErrorState';
import { SectionCard, StatusChip } from '@/components/SectionCard';

const TILT_TONE: Record<CatalystTilt, 'carry' | 'invert' | 'flat'> = {
  bullish: 'carry',
  bearish: 'invert',
  neutral: 'flat',
};

function isBucket(value: string): value is CatalystBucket {
  return value in BUCKET_LABELS;
}

function isTilt(value: string): value is CatalystTilt {
  return value in TILT_LABELS;
}

function formatUtc(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'UTC',
    timeZoneName: 'short',
  }).format(parsed);
}

function ExternalLink({ href, children }: { href: string; children: ReactNode }) {
  if (!href) return <span className="text-sm text-[--ink]">{children}</span>;
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="text-sm text-[--accent] underline-offset-2 hover:underline break-words"
    >
      {children}
    </a>
  );
}

function CatalystCard({ card }: { card: ScenarioCard }) {
  const bucket = isBucket(card.bucket) ? BUCKET_LABELS[card.bucket] : card.bucket;
  const tilt = isTilt(card.tilt) ? card.tilt : 'neutral';
  return (
    <article className="bg-[--bg] border border-[--line] rounded p-4 h-full flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs uppercase tracking-widest text-[--muted]">{bucket}</span>
        <StatusChip label={TILT_LABELS[tilt]} tone={TILT_TONE[tilt]} />
      </div>
      <h3 className="font-display text-base text-[--ink] leading-snug">{card.title}</h3>
      <p className="text-sm leading-relaxed text-[--ink]">{card.summary}</p>
      <ul className="mt-auto space-y-1.5">
        {card.sources.map((source) => (
          <li key={source.id}>
            <ExternalLink href={source.url}>
              {source.source}: {source.title}
            </ExternalLink>
          </li>
        ))}
      </ul>
    </article>
  );
}

export default function ScenarioPage() {
  const [data, setData] = useState<ScenarioResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [generating, setGenerating] = useState(false);

  const fetchData = async () => {
    setLoading(true);
    setError(null);
    try {
      const scenario = await api.scenario();
      setData(scenario);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(`Couldn't reach the API. Retry.`);
      } else {
        setError(`Failed to load scenario. Retry.`);
      }
    } finally {
      setLoading(false);
    }
  };

  const handleGenerate = async () => {
    setGenerating(true);
    setError(null);
    try {
      const scenario = await api.scenario();
      setData(scenario);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(`Couldn't reach the API. Retry.`);
      } else {
        setError(`Failed to load scenario. Retry.`);
      }
    } finally {
      setGenerating(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, []);

  if (loading && !data) return <Loading />;
  if (error && !data) return <ErrorState message={error} onRetry={fetchData} />;
  if (!data) return <ErrorState message="No data available. Retry." onRetry={fetchData} />;

  const catalysts = data.catalysts ?? [];
  const cards = [...(data.cards ?? [])].sort((left, right) => {
    const leftRank = isBucket(left.bucket) ? BUCKET_ORDER.indexOf(left.bucket) : BUCKET_ORDER.length;
    const rightRank = isBucket(right.bucket) ? BUCKET_ORDER.indexOf(right.bucket) : BUCKET_ORDER.length;
    return leftRank - rightRank;
  });
  const pulled = formatUtc(data.catalysts_generated_at);

  return (
    <div className="space-y-8 animate-[fadeIn_400ms_ease-out]">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-xs uppercase tracking-widest text-[--muted]">
          SCENARIO · {REGIME_DISPLAY_NAMES[data.regime]}
        </p>
        <span className="text-xs uppercase tracking-widest bg-[--line] text-[--muted] px-3 py-1 rounded w-fit">
          {data.source}
        </span>
      </div>

      <div className="bg-[--surface] border border-[--line] rounded p-5 md:p-6 max-w-3xl">
        <p className="text-base leading-relaxed text-[--ink]">{data.narrative}</p>
        <p className="text-xs text-[--muted] mt-4 leading-relaxed">
          The note is grounded in the served band, live curve structure, and WASDE balance-sheet figures.
          Catalysts beside it are context. They do not redraw the calibrated 30-day cone.
        </p>
      </div>

      {cards.length > 0 && (
        <SectionCard
          kicker="Catalyst cards"
          title="What the latest drivers say"
          aside={
            pulled ? (
              <span className="text-xs text-[--muted] font-mono">Pulled {pulled}</span>
            ) : null
          }
        >
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 md:[&>*:last-child:nth-child(odd)]:col-span-2">
            {cards.map((card) => (
              <CatalystCard
                key={card.sources[0]?.id ?? `${card.bucket}-${card.title}`}
                card={card}
              />
            ))}
          </div>
        </SectionCard>
      )}

      {catalysts.length > 0 && (
        <SectionCard
          kicker="Verified items"
          title="Weather, policy, and news that cleared the filter"
          aside={
            data.catalysts_as_of ? (
              <span className="text-xs text-[--muted] font-mono">As of {data.catalysts_as_of}</span>
            ) : null
          }
        >
          <ul className="divide-y divide-[--line]">
            {catalysts.map((item) => (
              <li key={item.id} className="py-3 first:pt-0 last:pb-0">
                <div className="flex flex-col gap-1 sm:flex-row sm:items-baseline sm:justify-between sm:gap-4">
                  <ExternalLink href={item.url}>{item.title}</ExternalLink>
                  <span className="text-xs text-[--muted] font-mono shrink-0">
                    {isBucket(item.bucket) ? BUCKET_LABELS[item.bucket] : item.bucket}
                    {' · '}
                    match {item.similarity.toFixed(2)}
                  </span>
                </div>
                <p className="text-xs text-[--muted] mt-1">
                  {item.source}
                  {item.published_at ? ` · ${item.published_at}` : ''}
                </p>
                {item.snippet ? (
                  <p className="text-sm text-[--ink] mt-1 leading-relaxed">{item.snippet}</p>
                ) : null}
              </li>
            ))}
          </ul>
          <p className="text-xs text-[--muted] mt-4 leading-relaxed">
            Headlines below the similarity floor are left out. This list does not move the price band.
          </p>
        </SectionCard>
      )}

      {error && (
        <p className="text-sm text-[--down]" role="alert">
          {error}
        </p>
      )}

      <button
        onClick={handleGenerate}
        disabled={generating}
        className="px-4 py-2 bg-[--accent] text-white rounded text-sm font-medium hover:opacity-90 disabled:opacity-60 transition-opacity"
      >
        {generating ? 'Generating…' : 'Generate scenario'}
      </button>
    </div>
  );
}
