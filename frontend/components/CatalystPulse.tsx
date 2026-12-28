'use client';

import Link from 'next/link';
import {
  BUCKET_LABELS,
  CatalystPulse as CatalystPulseData,
  CatalystTilt,
  TILT_LABELS,
} from '@/lib/types';
import { FEED_LABELS, formatUtc } from '@/lib/format';
import { SectionCard, StatusChip } from '@/components/SectionCard';

const TILT_TONE: Record<CatalystTilt, 'carry' | 'invert' | 'flat'> = {
  bullish: 'carry',
  bearish: 'invert',
  neutral: 'flat',
};

function isTilt(value: string): value is CatalystTilt {
  return value in TILT_LABELS;
}

export function CatalystPulse({ pulse }: { pulse: CatalystPulseData }) {
  const pulled = formatUtc(pulse.generated_at);
  const feeds = Object.entries(pulse.feed_status ?? {});

  return (
    <SectionCard
      kicker="Catalyst pulse"
      title="Filtered bucket tilts"
      aside={
        <Link
          href="/scenario"
          className="text-xs uppercase tracking-widest text-[--accent] hover:underline underline-offset-2"
        >
          Scenario
        </Link>
      }
    >
      <div className="text-xs text-[--muted] font-mono leading-relaxed space-y-0.5">
        <p>{pulse.as_of ? `As of ${pulse.as_of}` : 'Catalyst pull'}</p>
        {pulled ? <p>Pulled {pulled}</p> : null}
        <p>
          {pulse.item_count} filtered item{pulse.item_count === 1 ? '' : 's'}
        </p>
      </div>

      {feeds.length > 0 && (
        <ul className="flex flex-wrap gap-1.5 mt-3">
          {feeds.map(([key, status]) => (
            <li
              key={key}
              className="px-2 py-0.5 rounded bg-[--bg] border border-[--line] text-[11px] font-mono text-[--muted]"
            >
              {FEED_LABELS[key] ?? key} · {status}
            </li>
          ))}
        </ul>
      )}

      {pulse.buckets.length > 0 ? (
        <ul className="mt-4 space-y-3">
          {pulse.buckets.map((bucket) => {
            const tilt = isTilt(bucket.tilt) ? bucket.tilt : 'neutral';
            const label = bucket.bucket in BUCKET_LABELS ? BUCKET_LABELS[bucket.bucket] : bucket.bucket;
            return (
              <li key={bucket.bucket} className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs uppercase tracking-widest text-[--muted]">{label}</span>
                  <StatusChip label={TILT_LABELS[tilt]} tone={TILT_TONE[tilt]} />
                  <span className="text-[11px] font-mono text-[--muted] tabular-nums">
                    {bucket.item_count} · {bucket.similarity.toFixed(2)}
                  </span>
                </div>
                <p className="text-sm text-[--ink] leading-snug mt-1 break-words">{bucket.title}</p>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="text-sm text-[--muted] mt-4">No filtered catalysts in the latest pull.</p>
      )}

      <p className="text-xs text-[--muted] mt-4 leading-relaxed">
        Bucket tilts read the latest filtered items. They sit beside the calibrated 30-day range and do not redraw it.
      </p>
    </SectionCard>
  );
}
