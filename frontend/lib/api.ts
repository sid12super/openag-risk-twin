import * as types from './types';

const BASE = process.env.NEXT_PUBLIC_API_URL ?? 'https://openag-risk-twin.onrender.com';
const REQUEST_TIMEOUT_MS = 90_000;

class ApiError extends Error {
  constructor(
    message: string,
    public status?: number,
    public response?: Response,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function assertForecast(payload: unknown): types.ForecastResponse {
  if (!isRecord(payload)) {
    throw new ApiError('Forecast response was not an object');
  }
  const interval = payload.interval_80;
  const regime = payload.regime;
  if (
    typeof payload.as_of !== 'string' ||
    typeof payload.horizon_days !== 'number' ||
    typeof payload.last_price !== 'number' ||
    typeof payload.point !== 'number' ||
    !isRecord(interval) ||
    typeof interval.low !== 'number' ||
    typeof interval.high !== 'number' ||
    !isRecord(regime) ||
    typeof regime.label !== 'string' ||
    typeof regime.vol_pct !== 'number' ||
    !Array.isArray(payload.history)
  ) {
    throw new ApiError('Forecast response failed contract checks');
  }
  return payload as unknown as types.ForecastResponse;
}

function assertCardSource(value: unknown): boolean {
  return (
    isRecord(value) &&
    typeof value.id === 'string' &&
    typeof value.title === 'string' &&
    typeof value.source === 'string' &&
    typeof value.url === 'string'
  );
}

function assertScenario(payload: unknown): types.ScenarioResponse {
  if (
    !isRecord(payload) ||
    typeof payload.as_of !== 'string' ||
    typeof payload.regime !== 'string' ||
    typeof payload.narrative !== 'string' ||
    typeof payload.source !== 'string'
  ) {
    throw new ApiError('Scenario response failed contract checks');
  }
  if (payload.catalysts != null) {
    if (!Array.isArray(payload.catalysts)) {
      throw new ApiError('Scenario catalysts failed contract checks');
    }
    for (const item of payload.catalysts) {
      if (
        !isRecord(item) ||
        typeof item.id !== 'string' ||
        typeof item.title !== 'string' ||
        typeof item.source !== 'string' ||
        typeof item.url !== 'string' ||
        typeof item.bucket !== 'string' ||
        typeof item.similarity !== 'number'
      ) {
        throw new ApiError('Scenario catalysts failed contract checks');
      }
    }
  }
  if (payload.cards != null) {
    if (!Array.isArray(payload.cards)) {
      throw new ApiError('Scenario cards failed contract checks');
    }
    for (const card of payload.cards) {
      if (
        !isRecord(card) ||
        typeof card.title !== 'string' ||
        typeof card.bucket !== 'string' ||
        typeof card.tilt !== 'string' ||
        typeof card.summary !== 'string' ||
        !Array.isArray(card.sources) ||
        !card.sources.every(assertCardSource)
      ) {
        throw new ApiError('Scenario cards failed contract checks');
      }
    }
  }
  return payload as unknown as types.ScenarioResponse;
}

function assertModelCard(payload: unknown): types.ModelCardResponse {
  if (
    !isRecord(payload) ||
    typeof payload.model !== 'string' ||
    typeof payload.horizon_days !== 'number' ||
    typeof payload.target !== 'string' ||
    !Array.isArray(payload.features) ||
    !isRecord(payload.evaluation) ||
    !Array.isArray(payload.data_sources) ||
    typeof payload.framing !== 'string'
  ) {
    throw new ApiError('Model card response failed contract checks');
  }
  return payload as unknown as types.ModelCardResponse;
}

function assertHealth(payload: unknown): types.HealthResponse {
  if (!isRecord(payload) || typeof payload.status !== 'string') {
    throw new ApiError('Status response failed contract checks');
  }
  return payload as unknown as types.HealthResponse;
}

async function fetchJson(endpoint: string): Promise<unknown> {
  const url = `${BASE}${endpoint}`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

  try {
    const response = await fetch(url, { signal: controller.signal });

    if (!response.ok) {
      throw new ApiError(`Failed to fetch ${endpoint}`, response.status, response);
    }

    try {
      return await response.json();
    } catch {
      throw new ApiError(`Invalid JSON from ${endpoint}`, response.status, response);
    }
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new ApiError(`Timed out fetching ${endpoint}`);
    }
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

export const api = {
  health: async () => assertHealth(await fetchJson('/status')),
  forecast: async () => assertForecast(await fetchJson('/forecast')),
  scenario: async () => assertScenario(await fetchJson('/scenario')),
  modelCard: async () => assertModelCard(await fetchJson('/model-card')),
};

export { ApiError };
