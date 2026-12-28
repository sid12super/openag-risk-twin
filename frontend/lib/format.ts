import { REGIME_DISPLAY_NAMES, type RegimeLabel } from './types';

export function formatCoverage(value: number): string {
  return `${(value * 100).toFixed(1)}%`;
}

export function formatScore(value: number, digits = 5): string {
  return value.toFixed(digits);
}

export function regimeName(regime: string): string {
  if (regime in REGIME_DISPLAY_NAMES) {
    return REGIME_DISPLAY_NAMES[regime as RegimeLabel];
  }
  return regime;
}

export function formatUtc(iso: string | null | undefined): string | null {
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

export const FEED_LABELS: Record<string, string> = {
  open_meteo: 'Open-Meteo',
  drought: 'Drought Monitor',
  federal_register: 'Federal Register',
  farm_progress: 'Farm Progress',
  bing_news: 'News',
};
