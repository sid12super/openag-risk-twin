import json
import os
from pathlib import Path

import httpx
from pydantic import ValidationError

from backend.schemas import ForecastResponse, ModelCardResponse, ScenarioResponse


class ArtifactError(RuntimeError):
    """Committed forecast/model-card artifact is missing or fails the frozen contract."""


def _project_root() -> Path:
    try:
        return next(
            p
            for p in [Path.cwd(), *Path.cwd().parents]
            if (p / "pyproject.toml").exists()
        )
    except StopIteration as exc:
        raise ArtifactError(
            "Could not locate project root (pyproject.toml). "
            "Start the API from the repository root."
        ) from exc


def get_forecast_data_path() -> Path:
    """Locate forecast.json in the backend/data directory."""
    return _project_root() / "backend" / "data" / "forecast.json"


def get_model_card_data_path() -> Path:
    """Locate model_card.json in the backend/data directory."""
    return _project_root() / "backend" / "data" / "model_card.json"


def _load_json(path: Path, label: str) -> dict:
    if not path.exists():
        raise ArtifactError(
            f"{label} not found at {path}. "
            "Run `uv run python -m pipeline.generate_forecast` to create it."
        )
    try:
        payload = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        raise ArtifactError(f"{label} is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise ArtifactError(f"{label} must be a JSON object")
    return payload


def get_forecast() -> ForecastResponse:
    """Load the committed forecast.json and validate against the frozen contract."""
    data = _load_json(get_forecast_data_path(), "forecast.json")
    try:
        return ForecastResponse(**data)
    except ValidationError as exc:
        raise ArtifactError(f"forecast.json failed contract validation: {exc}") from exc


MOONSHOT_URL = "https://api.moonshot.ai/v1/chat/completions"

_SYSTEM = (
    "You are a grain-market analyst writing a short scenario note for a corn "
    "producer or grain elevator. Use plain commercial language — cash and futures, "
    "price risk, hedging and marketing decisions. Never mention models, statistics, "
    "percentiles, intervals, or confidence levels. Write exactly one paragraph "
    "(3-5 sentences), concrete about what the next 30 days means for a marketing "
    "or hedging decision. "
    "Refer to nearby corn futures generally. You may name the live curve structure "
    "(carry/contango, inversion/backwardation, or flat), the old-crop vs new-crop "
    "spread, USDA stocks-to-use, and export share of use when those figures are "
    "supplied. Reason only from the numbers provided — do not invent specific "
    "support or resistance levels, price targets, contract settlements, WASDE "
    "figures, or order instructions."
)

_REGIME_PLAIN = {
    "calm_16_21": "a long, calm, range-bound stretch",
    "breakout_21": "an upside breakout",
    "burst_spr21": "a sharp volatility burst",
    "high_21_22": "a sustained high-price, high-volatility regime",
    "cooling_22_23": "a cooling-off from the highs",
    "burst_spr23": "a sharp volatility burst",
    "low_23_26": "a lower-priced, range-bound regime after the 2021-23 highs",
}

_scenario_cache: dict[str, ScenarioResponse] = {}


def _curve_clause(f) -> str:
    ts = getattr(f, "term_structure", None)
    if ts is None or ts.status == "unavailable" or not ts.points:
        return ""
    bits = []
    if ts.structure and ts.front_to_12m_spread_cents is not None:
        bits.append(
            f"the live 1-year futures curve is in {ts.structure} "
            f"({ts.front_to_12m_spread_cents:+.1f} cents from the front month to the deferred contract)"
        )
    if ts.old_new_spread_cents is not None:
        bits.append(
            f"the old-crop vs new-crop spread is {ts.old_new_spread_cents:+.1f} cents"
        )
    if not bits:
        return ""
    return " On the board, " + "; ".join(bits) + "."


def _fundamentals_clause(f) -> str:
    fund = getattr(f, "fundamentals", None)
    if fund is None or fund.status == "unavailable":
        return ""
    sheet = fund.new_crop or fund.old_crop
    if sheet is None:
        return ""
    bits = []
    year = sheet.market_year
    crop_word = "new-crop" if sheet.crop == "new_crop" else "current-crop"
    if sheet.stocks_to_use_pct is not None:
        bits.append(f"{crop_word} {year} stocks-to-use is {sheet.stocks_to_use_pct:.1f}%")
    if sheet.export_share_pct is not None:
        bits.append(f"exports are {sheet.export_share_pct:.1f}% of total use")
    if sheet.exports is not None:
        bits.append(f"the export projection is {sheet.exports:.0f} million bushels")
    if not bits:
        return ""
    label = fund.report_label or "the latest WASDE"
    return f" USDA's {label} balance sheet shows " + "; ".join(bits) + "."


def _build_prompt(f) -> str:
    last, low, high = f.last_price, f.interval_80.low, f.interval_80.high
    down, up = (low / last - 1) * 100, (high / last - 1) * 100
    skew = (
        "to the downside"
        if abs(down) > up
        else "to the upside"
        if up > abs(down)
        else "roughly balanced"
    )
    regime_txt = _REGIME_PLAIN.get(f.regime.label, "the current regime")
    return (
        f"Corn (CME ZC=F) is trading near {last:.0f} cents and the market is in {regime_txt}. "
        f"Over the next 30 days the plausible price range is about {low:.0f} to {high:.0f} cents, "
        f"with the balance of risk leaning {skew}."
        f"{_curve_clause(f)}{_fundamentals_clause(f)} Write the scenario note."
    )


def _fallback(f) -> ScenarioResponse:
    note = (
        f"Corn is near {f.last_price:.0f} cents in {_REGIME_PLAIN.get(f.regime.label, 'the current regime')}. "
        f"The 30-day range looks like roughly {f.interval_80.low:.0f} to {f.interval_80.high:.0f} cents — "
        f"plan marketing and hedging coverage around that span."
        f"{_curve_clause(f)}{_fundamentals_clause(f)}"
    )
    return ScenarioResponse(
        as_of=f.as_of, regime=f.regime.label, narrative=note, source="stub"
    )


def get_scenario() -> ScenarioResponse:
    f = get_forecast()  # live context, so the note matches the chart
    cache_key = str(f.as_of)
    if cache_key in _scenario_cache:
        return _scenario_cache[cache_key]

    api_key = os.getenv("MOONSHOT_API_KEY")
    if not api_key:
        return _fallback(f)  # no key (e.g. CI) -> deterministic note, no network

    try:
        resp = httpx.post(
            MOONSHOT_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": "kimi-k2.6",
                "messages": [
                    {"role": "system", "content": _SYSTEM},
                    {"role": "user", "content": _build_prompt(f)},
                ],
                "temperature": 0.6,
                "top_p": 0.95,
                "max_tokens": 400,
                "thinking": {"type": "disabled"},
            },
            timeout=30.0,
        )
        resp.raise_for_status()
        narrative = resp.json()["choices"][0]["message"]["content"].strip()
        if not narrative:
            return _fallback(f)
        result = ScenarioResponse(
            as_of=f.as_of,
            regime=f.regime.label,
            narrative=narrative,
            source="kimi-k2.6",
        )
        _scenario_cache[cache_key] = result  # cache only successful calls
        return result
    except Exception:
        return _fallback(f)  # transient Kimi failure -> stub, not a 500


def get_model_card() -> ModelCardResponse:
    """Load the committed model_card.json and validate against the frozen contract."""
    data = _load_json(get_model_card_data_path(), "model_card.json")
    try:
        return ModelCardResponse(**data)
    except ValidationError as exc:
        raise ArtifactError(
            f"model_card.json failed contract validation: {exc}"
        ) from exc
