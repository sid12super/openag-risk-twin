'use client';

import { useEffect, useState } from 'react';
import { api, ApiError } from '@/lib/api';
import { ScenarioResponse, REGIME_DISPLAY_NAMES } from '@/lib/types';
import { Loading } from '@/components/Loading';
import { ErrorState } from '@/components/ErrorState';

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
          The note is grounded in the served band, live curve structure, and WASDE balance-sheet figures. It is a producer read of uncertainty, not a price target.
        </p>
      </div>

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
