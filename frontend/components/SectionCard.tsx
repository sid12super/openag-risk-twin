'use client';

import { ReactNode } from 'react';

interface SectionCardProps {
  kicker: string;
  title?: string;
  aside?: ReactNode;
  children: ReactNode;
}

export function SectionCard({ kicker, title, aside, children }: SectionCardProps) {
  return (
    <section className="bg-[--surface] rounded border border-[--line] p-4 md:p-5 shadow-[0_1px_0_rgba(26,26,23,0.03)] transition-shadow duration-300 hover:shadow-sm">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between mb-4">
        <div>
          <p className="text-xs uppercase tracking-widest text-[--muted]">{kicker}</p>
          {title && (
            <h2 className="font-display text-lg text-[--ink] mt-1 leading-snug">{title}</h2>
          )}
        </div>
        {aside ? <div className="w-fit max-w-full">{aside}</div> : null}
      </div>
      {children}
    </section>
  );
}

export function EmptyLayer({ message }: { message: string }) {
  return (
    <div className="rounded border border-dashed border-[--line] bg-[--bg] px-4 py-8 text-center">
      <p className="text-sm text-[--muted]">{message}</p>
    </div>
  );
}

export function StatusChip({
  label,
  tone = 'neutral',
}: {
  label: string;
  tone?: 'neutral' | 'carry' | 'invert' | 'flat';
}) {
  const tones = {
    neutral: 'bg-[--line] text-[--ink]',
    carry: 'bg-[rgba(79,122,74,0.14)] text-[--live]',
    invert: 'bg-[rgba(163,54,54,0.12)] text-[--down]',
    flat: 'bg-[rgba(201,138,43,0.16)] text-[--band]',
  };
  return (
    <span className={`inline-flex w-fit items-center px-2.5 py-1 rounded text-xs font-mono uppercase tracking-wide ${tones[tone]}`}>
      {label}
    </span>
  );
}
