// Canonical regime labels (machine labels from the detector)
export type RegimeLabel =
  | "calm_16_21"
  | "breakout_21"
  | "burst_spr21"
  | "high_21_22"
  | "cooling_22_23"
  | "burst_spr23"
  | "low_23_26";

// Scenario source
export type ScenarioSource = "stub" | "kimi-k2.6";

// Regime display names (machine label → human-readable name)
export const REGIME_DISPLAY_NAMES: Record<RegimeLabel, string> = {
  calm_16_21: "Calm (2016–21)",
  breakout_21: "Breakout (2021)",
  burst_spr21: "Spring Burst (2021)",
  high_21_22: "Sustained High (2021–22)",
  cooling_22_23: "Cooling (2022–23)",
  burst_spr23: "Spring Burst (2023)",
  low_23_26: "Reverted (2023–26)",
};

export interface HealthResponse {
  status: string;
}

export interface Interval80 {
  low: number;
  high: number;
}

export interface Regime {
  label: RegimeLabel;
  vol_pct: number;
}

export interface HistoryPoint {
  date: string;
  close: number;
}

export type CurveCrop = "old_crop" | "new_crop";
export type CurveStructure = "contango" | "backwardation" | "flat";
export type LayerStatus = "ok" | "partial" | "unavailable";
export type BalanceCrop = "prior" | "old_crop" | "new_crop";

export interface CurvePoint {
  contract: string;
  label: string;
  delivery_month: string;
  month_code: string;
  price: number | null;
  spread_vs_front_cents: number | null;
  spread_vs_front_pct: number | null;
  crop: CurveCrop;
}

export interface TermStructure {
  status: LayerStatus;
  as_of: string | null;
  points: CurvePoint[];
  front_contract: string | null;
  deferred_contract: string | null;
  front_to_12m_spread_cents: number | null;
  front_to_12m_spread_pct: number | null;
  structure: CurveStructure | null;
  old_crop_contract: string | null;
  new_crop_contract: string | null;
  old_new_spread_cents: number | null;
  old_new_spread_pct: number | null;
}

export interface BalanceSheetYear {
  market_year: string;
  crop: BalanceCrop;
  proj_est_flag: string | null;
  production: number | null;
  domestic_use: number | null;
  exports: number | null;
  total_use: number | null;
  ending_stocks: number | null;
  stocks_to_use_pct: number | null;
  export_share_pct: number | null;
  unit: string;
  production_mom: number | null;
  exports_mom: number | null;
  total_use_mom: number | null;
  ending_stocks_mom: number | null;
}

export interface Fundamentals {
  status: LayerStatus;
  report_date: string | null;
  report_label: string | null;
  unit: string;
  years: BalanceSheetYear[];
  old_crop: BalanceSheetYear | null;
  new_crop: BalanceSheetYear | null;
  prior: BalanceSheetYear | null;
}

export interface CatalystBucketTilt {
  bucket: CatalystBucket;
  tilt: CatalystTilt;
  similarity: number;
  title: string;
  item_count: number;
}

export interface CatalystPulse {
  as_of?: string | null;
  generated_at?: string | null;
  status?: string | null;
  item_count: number;
  feed_status: Record<string, string>;
  buckets: CatalystBucketTilt[];
}

export interface ForecastResponse {
  as_of: string;
  horizon_days: number;
  last_price: number;
  point: number;
  interval_80: Interval80;
  regime: Regime;
  history: HistoryPoint[];
  term_structure?: TermStructure | null;
  fundamentals?: Fundamentals | null;
  catalyst_pulse?: CatalystPulse | null;
}

export interface Evaluation {
  oos_period: string;
  rmse: number;
  skill_vs_rw: number;
  per_year_rmse: Record<string, number>;
  pinball_tail_mean?: number | null;
  winkler?: number | null;
  coverage?: number | null;
  width?: number | null;
  worst_regime?: string | null;
  worst_regime_coverage?: number | null;
}

export interface IntervalScore {
  pinball_tail_mean: number;
  winkler: number;
  coverage: number;
  width?: number | null;
  worst_regime?: string | null;
  worst_regime_coverage?: number | null;
}

export interface RegimeCoverage {
  regime: string;
  baseline_coverage: number;
  served_coverage: number;
  n?: number | null;
}

export interface FeatureGroup {
  id: string;
  label: string;
  count: number;
  features: string[];
  lag: string;
  symbols: string[];
}

export interface IntervalLift {
  variant: string;
  baseline_name: string;
  baseline_feature_count: number;
  served_feature_count: number;
  coverage_band: number[];
  served: IntervalScore;
  baseline: IntervalScore;
  regimes: RegimeCoverage[];
}

export interface ModelCardResponse {
  model: string;
  horizon_days: number;
  target: string;
  features: string[];
  evaluation: Evaluation;
  data_sources: string[];
  framing: string;
  feature_groups?: FeatureGroup[] | null;
  interval_lift?: IntervalLift | null;
}

export type CatalystBucket =
  | "us_brazil_weather"
  | "tariffs_trade"
  | "ag_biofuel_policy"
  | "exports_wasde"
  | "macro_geopolitics";

export type CatalystTilt = "bullish" | "bearish" | "neutral";

export const BUCKET_LABELS: Record<CatalystBucket, string> = {
  us_brazil_weather: "Weather",
  tariffs_trade: "Tariffs & trade",
  ag_biofuel_policy: "Policy & biofuels",
  exports_wasde: "Exports & WASDE",
  macro_geopolitics: "Macro",
};

export const BUCKET_ORDER: CatalystBucket[] = [
  "us_brazil_weather",
  "tariffs_trade",
  "ag_biofuel_policy",
  "exports_wasde",
  "macro_geopolitics",
];

export const TILT_LABELS: Record<CatalystTilt, string> = {
  bullish: "Bullish",
  bearish: "Bearish",
  neutral: "Neutral",
};

export interface ScenarioCatalyst {
  id: string;
  title: string;
  source: string;
  url: string;
  published_at: string | null;
  bucket: CatalystBucket;
  similarity: number;
  snippet: string;
}

export interface ScenarioCardSource {
  id: string;
  title: string;
  source: string;
  url: string;
}

export interface ScenarioCard {
  title: string;
  bucket: CatalystBucket;
  tilt: CatalystTilt;
  summary: string;
  sources: ScenarioCardSource[];
}

export interface ScenarioResponse {
  as_of: string;
  regime: RegimeLabel;
  narrative: string;
  source: ScenarioSource;
  catalysts?: ScenarioCatalyst[] | null;
  cards?: ScenarioCard[] | null;
  catalysts_as_of?: string | null;
  catalysts_generated_at?: string | null;
  feed_status?: Record<string, string> | null;
}
