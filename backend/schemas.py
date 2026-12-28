"""OpenAg Risk Twin — API response contract (FROZEN at Week 5).

This module is the single source of truth for the API contract. The frontend
`frontend/lib/types.ts` mirrors these shapes; the live pipeline must conform to
them exactly. Changes here are contract changes — they break the dashboard if
the mirror and the OpenAPI snapshot are not updated in lockstep.
"""

from __future__ import annotations

from datetime import date as Date
from typing import Literal

from pydantic import BaseModel, Field, model_validator

# --- Canonical enums -------------------------------------------------------

# The seven canonical regimes from notebooks/01_regime_analysis (the detector's
# own labels). The stub's "reverted" is a human placeholder for "low_23_26" --
# the API emits the machine label; the frontend maps label -> display name.
RegimeLabel = Literal[
    "calm_16_21",
    "breakout_21",
    "burst_spr21",
    "high_21_22",
    "cooling_22_23",
    "burst_spr23",
    "low_23_26",
]

ScenarioSource = Literal["stub", "kimi-k2.6"]
CatalystBucket = Literal[
    "us_brazil_weather",
    "tariffs_trade",
    "ag_biofuel_policy",
    "exports_wasde",
    "macro_geopolitics",
]
CatalystTilt = Literal["bullish", "bearish", "neutral"]
CurveCrop = Literal["old_crop", "new_crop"]
CurveStructure = Literal["contango", "backwardation", "flat"]
LayerStatus = Literal["ok", "partial", "unavailable"]
BalanceCrop = Literal["prior", "old_crop", "new_crop"]


# --- Leaf models -----------------------------------------------------------

class HealthResponse(BaseModel):
    status: str


class Interval80(BaseModel):
    """80% prediction interval, in PRICE (cents).

    Live: low = last_price * exp(q10_return); high = last_price * exp(q90_return).
    Never the raw return quantiles.
    """

    low: float = Field(description="80% interval lower bound, price in cents")
    high: float = Field(description="80% interval upper bound, price in cents")

    @model_validator(mode="after")
    def _ordered(self) -> "Interval80":
        if not self.low < self.high:
            raise ValueError(
                f"interval not ordered: low={self.low} >= high={self.high}"
            )
        return self


class Regime(BaseModel):
    label: RegimeLabel
    vol_pct: float = Field(
        ge=0, le=100, description="realized-vol percentile rank, 0-100 (NOT 0-1)"
    )


class HistoryPoint(BaseModel):
    date: Date = Field(
        description="trading day, ISO YYYY-MM-DD; ascending in history[]"
    )
    close: float = Field(description="settlement close, price in cents")


class Evaluation(BaseModel):
    oos_period: str
    rmse: float
    skill_vs_rw: float = Field(description="1 - RMSE/RMSE_rw; negative = worse than RW")
    per_year_rmse: dict[str, float] = Field(
        description="keys are 4-digit year strings 2020..2026"
    )
    pinball_tail_mean: float | None = Field(
        default=None,
        description="mean of served q10/q90 pinball; omitted by older artifacts",
    )
    winkler: float | None = Field(
        default=None,
        description="Winkler interval score for the served 80% band",
    )
    coverage: float | None = Field(
        default=None,
        description="marginal coverage of the served 80% band, 0-1",
    )
    width: float | None = Field(
        default=None,
        description="mean width of the served interval, in log-return units",
    )
    worst_regime: str | None = None
    worst_regime_coverage: float | None = Field(
        default=None,
        description="coverage inside the worst-covered regime, 0-1",
    )


class IntervalScore(BaseModel):
    """Walk-forward interval scores. Lower pinball and Winkler are tighter bands."""

    pinball_tail_mean: float
    winkler: float
    coverage: float
    width: float | None = None
    worst_regime: str | None = None
    worst_regime_coverage: float | None = None


class RegimeCoverage(BaseModel):
    """One regime's interval coverage, baseline versus the served model."""

    regime: str
    baseline_coverage: float
    served_coverage: float
    n: int | None = None


class FeatureGroup(BaseModel):
    """One served feature block, with the publication lag used at join time."""

    id: str
    label: str
    count: int = Field(ge=1)
    features: list[str] = Field(min_length=1)
    lag: str
    symbols: list[str] = Field(default_factory=list)


class IntervalLift(BaseModel):
    """Walk-forward lift of the served interval versus the 8-feature baseline.

    The random-walk point stays fixed. These scores describe the calibrated
    band only and are not a directional forecast.
    """

    variant: str
    baseline_name: str = "baseline"
    baseline_feature_count: int
    served_feature_count: int
    coverage_band: list[float] = Field(
        min_length=2,
        max_length=2,
        description="promotion coverage band, inclusive, as fractions",
    )
    served: IntervalScore
    baseline: IntervalScore
    regimes: list[RegimeCoverage] = Field(default_factory=list)


class CurvePoint(BaseModel):
    """One listed CBOT corn delivery on the live 1-year curve."""

    contract: str
    label: str
    delivery_month: str = Field(description="YYYY-MM delivery month")
    month_code: str
    price: float | None = Field(default=None, description="settlement, cents/bu")
    spread_vs_front_cents: float | None = None
    spread_vs_front_pct: float | None = None
    crop: CurveCrop


class TermStructure(BaseModel):
    """Live corn futures curve. Context only — not a point-forecast input."""

    status: LayerStatus
    as_of: Date | None = None
    points: list[CurvePoint] = Field(default_factory=list)
    front_contract: str | None = None
    deferred_contract: str | None = None
    front_to_12m_spread_cents: float | None = None
    front_to_12m_spread_pct: float | None = None
    structure: CurveStructure | None = None
    old_crop_contract: str | None = None
    new_crop_contract: str | None = None
    old_new_spread_cents: float | None = Field(
        default=None,
        description="old-crop (Jul if listed) minus new-crop Dec, cents",
    )
    old_new_spread_pct: float | None = None


class BalanceSheetYear(BaseModel):
    market_year: str
    crop: BalanceCrop
    proj_est_flag: str | None = None
    production: float | None = None
    domestic_use: float | None = None
    exports: float | None = None
    total_use: float | None = None
    ending_stocks: float | None = None
    stocks_to_use_pct: float | None = None
    export_share_pct: float | None = None
    unit: str = "Million Bushels"
    production_mom: float | None = None
    exports_mom: float | None = None
    total_use_mom: float | None = None
    ending_stocks_mom: float | None = None


class Fundamentals(BaseModel):
    """Latest USDA WASDE US corn balance sheet. Context only."""

    status: LayerStatus
    report_date: Date | None = None
    report_label: str | None = None
    unit: str = "Million Bushels"
    years: list[BalanceSheetYear] = Field(default_factory=list)
    old_crop: BalanceSheetYear | None = None
    new_crop: BalanceSheetYear | None = None
    prior: BalanceSheetYear | None = None


# --- Endpoint response models ---------------------------------------------

class CatalystBucketTilt(BaseModel):
    """Lead tilt for one catalyst bucket. Context beside the cone, not a forecast."""

    bucket: CatalystBucket
    tilt: CatalystTilt
    similarity: float = Field(ge=-1, le=1)
    title: str
    item_count: int = Field(ge=1)


class CatalystPulse(BaseModel):
    """Compact catalyst freshness and bucket tilts for the forecast view.

    Built from catalysts.json at serve time. It does not enter the interval
    model and does not redraw the calibrated 30-day cone.
    """

    as_of: Date | None = None
    generated_at: str | None = None
    status: str | None = None
    item_count: int = Field(ge=0)
    feed_status: dict[str, str] = Field(default_factory=dict)
    buckets: list[CatalystBucketTilt] = Field(default_factory=list)


class ForecastResponse(BaseModel):
    as_of: Date = Field(description="forecast anchor date; == history[-1].date")
    horizon_days: int = Field(description="forecast horizon; v1 is 30 only")
    last_price: float = Field(
        description="close on as_of, price in cents; == history[-1].close"
    )
    point: float = Field(description="point (median) forecast, price in cents")
    interval_80: Interval80
    regime: Regime
    history: list[HistoryPoint] = Field(min_length=1)
    term_structure: TermStructure | None = Field(
        default=None,
        description="optional live 1-year corn curve; omitted by older artifacts",
    )
    fundamentals: Fundamentals | None = Field(
        default=None,
        description="optional WASDE US corn balance sheet; omitted by older artifacts",
    )
    catalyst_pulse: CatalystPulse | None = Field(
        default=None,
        description=(
            "optional catalyst freshness and bucket tilts; omitted when "
            "catalysts.json is missing. Context only — does not move the band."
        ),
    )

    @model_validator(mode="after")
    def _coherent(self) -> "ForecastResponse":
        # The cone apex sits at (as_of, last_price); the price line ends at
        # (as_of, history[-1].close). They must coincide or the cone floats
        # off the price line.
        last = self.history[-1]
        if last.date != self.as_of:
            raise ValueError(f"history tail date {last.date} != as_of {self.as_of}")
        if abs(last.close - self.last_price) > 0.05:
            raise ValueError(
                f"history tail close {last.close} != last_price {self.last_price}"
            )
        # Median must sit inside the 80% band.
        if not self.interval_80.low <= self.point <= self.interval_80.high:
            raise ValueError(
                f"point {self.point} outside interval "
                f"[{self.interval_80.low}, {self.interval_80.high}]"
            )
        # History must be strictly ascending in date.
        dates = [h.date for h in self.history]
        if dates != sorted(dates) or len(set(dates)) != len(dates):
            raise ValueError(
                "history dates not strictly ascending / contain duplicates"
            )
        return self


class ScenarioCatalyst(BaseModel):
    """One filtered weather, policy, or news item. Context only."""

    id: str
    title: str
    source: str
    url: str
    published_at: str | None = None
    bucket: CatalystBucket
    similarity: float = Field(ge=-1, le=1)
    snippet: str = ""


class ScenarioCardSource(BaseModel):
    id: str
    title: str
    source: str
    url: str


class ScenarioCard(BaseModel):
    """A short read of one driver. Does not redraw the calibrated cone."""

    title: str
    bucket: CatalystBucket
    tilt: CatalystTilt
    summary: str
    sources: list[ScenarioCardSource] = Field(min_length=1)


class ScenarioResponse(BaseModel):
    as_of: Date
    regime: RegimeLabel
    narrative: str
    source: ScenarioSource
    catalysts: list[ScenarioCatalyst] | None = Field(
        default=None,
        description=(
            "Top filtered catalysts. Context for the note; they are not "
            "forecast inputs and do not move the 30-day interval."
        ),
    )
    cards: list[ScenarioCard] | None = Field(
        default=None,
        description=(
            "Structured catalyst cards. A missing key or invalid model "
            "payload falls back to deterministic cards when catalysts exist."
        ),
    )
    catalysts_as_of: Date | None = None
    catalysts_generated_at: str | None = None
    feed_status: dict[str, str] | None = Field(
        default=None,
        description="optional per-feed status from the latest catalyst pull",
    )


class ModelCardResponse(BaseModel):
    model: str
    horizon_days: int
    target: str
    features: list[str] = Field(min_length=1)
    evaluation: Evaluation
    data_sources: list[str] = Field(min_length=1)
    framing: str
    feature_groups: list[FeatureGroup] | None = Field(
        default=None,
        description="optional grouped served features with publication-lag badges",
    )
    interval_lift: IntervalLift | None = Field(
        default=None,
        description=(
            "optional walk-forward interval lift versus the 8-feature baseline. "
            "Describes the calibrated band; the point forecast stays the random walk."
        ),
    )
