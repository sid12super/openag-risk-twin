"""Open-Meteo anomalies for the US Corn Belt and Brazil's safrinha belt.

Numbers are observations and the model's own forecast, summarized in place.
They are not fed to the price model.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from pipeline.catalysts.models import RawItem, stable_id

LOCATIONS = (
    {
        "name": "Des Moines",
        "admin": "Iowa",
        "region": "us",
        "latitude": 41.5868,
        "longitude": -93.6250,
    },
    {
        "name": "Champaign",
        "admin": "Illinois",
        "region": "us",
        "latitude": 40.1164,
        "longitude": -88.2434,
    },
    {
        "name": "Omaha",
        "admin": "Nebraska",
        "region": "us",
        "latitude": 41.2565,
        "longitude": -95.9345,
    },
    {
        "name": "Sorriso",
        "admin": "Mato Grosso",
        "region": "brazil",
        "latitude": -12.5458,
        "longitude": -55.7211,
    },
    {
        "name": "Cascavel",
        "admin": "Parana",
        "region": "brazil",
        "latitude": -24.9555,
        "longitude": -53.4552,
    },
)

# Recent week versus the earlier part of the 30-day window.
DRY_RATIO = 0.40
DRY_ABS_MM = 15.0
DRY_DROP_MM = 40.0
WET_RATIO = 2.2
WET_ABS_MM = 20.0
# Forecast week versus the trailing 30-day weekly pace.
FORECAST_DRY_MM = 2.0
FORECAST_DRY_BASE_MM = 8.0
TEMP_DELTA_C = 4.0
FREEZE_C = -10.0
HEAT_C = 35.0

REGION_LABEL = {"us": "US Corn Belt", "brazil": "Brazil corn belt"}
SOURCE = "Open-Meteo"


@dataclass(frozen=True)
class _Window:
    days: int
    precip_mm: float
    mean_tmax: float | None
    min_tmin: float | None
    max_tmax: float | None


def _f(celsius: float) -> str:
    return f"{celsius * 9.0 / 5.0 + 32.0:.0f}°F"


def _inches(mm: float) -> str:
    return f"{mm / 25.4:.2f} in"


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def _window(rows: list[tuple[date, float | None, float | None, float | None]]) -> _Window:
    precips = [precip for _, precip, _, _ in rows if precip is not None]
    tmax = [value for _, _, value, _ in rows if value is not None]
    tmin = [value for _, _, _, value in rows if value is not None]
    return _Window(
        days=len(rows),
        precip_mm=sum(precips),
        mean_tmax=_mean(tmax),
        min_tmin=min(tmin) if tmin else None,
        max_tmax=max(tmax) if tmax else None,
    )


def _weekly(precip_mm: float, days: int) -> float | None:
    if days <= 0:
        return None
    return precip_mm / days * 7.0


def _num(value: object) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _local_today(offset_seconds: int, today: date | None) -> date:
    if today is not None:
        return today
    moment = datetime.now(timezone.utc) + timedelta(seconds=offset_seconds)
    return moment.date()


def _rows_for(
    daily: dict, today: date
) -> list[tuple[date, float | None, float | None, float | None]]:
    times = daily.get("time") or []
    precip = daily.get("precipitation_sum") or []
    tmax = daily.get("temperature_2m_max") or []
    tmin = daily.get("temperature_2m_min") or []
    rows = []
    for index, raw_day in enumerate(times):
        try:
            day = date.fromisoformat(str(raw_day)[:10])
        except ValueError:
            continue
        rows.append(
            (
                day,
                _num(precip[index]) if index < len(precip) else None,
                _num(tmax[index]) if index < len(tmax) else None,
                _num(tmin[index]) if index < len(tmin) else None,
            )
        )
    rows.sort(key=lambda row: row[0])
    return [row for row in rows if row[0] <= today + timedelta(days=16)]


def _place(spec: dict) -> str:
    return f"{spec['name']}, {spec['admin']}"


def signals_for_location(
    spec: dict, daily: dict, *, today: date | None = None, utc_offset_seconds: int = 0
) -> list[str]:
    """Short anomaly clauses for one location. Empty when the week is ordinary."""
    local_today = _local_today(utc_offset_seconds, today)
    rows = _rows_for(daily, local_today)
    past = [row for row in rows if row[0] < local_today]
    future = [row for row in rows if row[0] >= local_today]
    if len(past) < 14 or len(future) < 7:
        return []

    prior = _window(past[:-7])
    recent = _window(past[-7:])
    ahead = _window(future[:7])
    prior_week = _weekly(prior.precip_mm, prior.days)
    clauses: list[str] = []

    if prior_week is not None and prior_week > 0:
        ratio = recent.precip_mm / prior_week
        drop = prior_week - recent.precip_mm
        dry = ratio < DRY_RATIO and (recent.precip_mm < DRY_ABS_MM or drop >= DRY_DROP_MM)
        wet = ratio > WET_RATIO and recent.precip_mm >= WET_ABS_MM
        if dry:
            clauses.append(
                f"{_place(spec)} received {_inches(recent.precip_mm)} over the last 7 days, "
                f"against a {_inches(prior_week)} weekly pace in the prior weeks"
            )
        elif wet:
            clauses.append(
                f"{_place(spec)} received {_inches(recent.precip_mm)} over the last 7 days, "
                f"about {ratio:.1f}× the prior weekly pace of {_inches(prior_week)}"
            )

    trailing_week = _weekly(_window(past).precip_mm, len(past))
    if (
        trailing_week is not None
        and trailing_week >= FORECAST_DRY_BASE_MM
        and ahead.precip_mm <= FORECAST_DRY_MM
    ):
        clauses.append(
            f"{_place(spec)} is forecast at {_inches(ahead.precip_mm)} over the next 7 days "
            f"after a {_inches(trailing_week)} weekly pace"
        )

    if recent.min_tmin is not None and recent.min_tmin <= FREEZE_C:
        clauses.append(
            f"{_place(spec)} reached {_f(recent.min_tmin)} overnight in the last week"
        )
    elif ahead.min_tmin is not None and ahead.min_tmin <= FREEZE_C:
        clauses.append(f"{_place(spec)} is forecast down to {_f(ahead.min_tmin)}")

    hot = None
    if recent.max_tmax is not None and recent.max_tmax >= HEAT_C:
        hot = recent.max_tmax
    elif ahead.max_tmax is not None and ahead.max_tmax >= HEAT_C:
        hot = ahead.max_tmax
    if hot is not None:
        clauses.append(f"{_place(spec)} hits {_f(hot)} on the warmest afternoon in this window")

    if (
        prior.mean_tmax is not None
        and recent.mean_tmax is not None
        and abs(recent.mean_tmax - prior.mean_tmax) >= TEMP_DELTA_C
    ):
        direction = "warmer" if recent.mean_tmax > prior.mean_tmax else "cooler"
        clauses.append(
            f"{_place(spec)} ran {direction} than the prior weeks "
            f"({_f(recent.mean_tmax)} vs {_f(prior.mean_tmax)} average high)"
        )
    return clauses


def _split_kind(clause: str) -> str:
    if "°F" in clause or "overnight" in clause or "warmer" in clause or "cooler" in clause:
        return "temperature"
    return "precip"


def items_from_payload(payload: object, *, today: date | None = None) -> list[RawItem]:
    """Turn an Open-Meteo multi-location payload into a few anomaly items."""
    locations = payload if isinstance(payload, list) else [payload]
    if len(locations) != len(LOCATIONS):
        raise ValueError(
            f"Open-Meteo returned {len(locations)} locations, expected {len(LOCATIONS)}"
        )

    grouped: dict[tuple[str, str], list[str]] = {}
    for spec, location in zip(LOCATIONS, locations, strict=True):
        if not isinstance(location, dict):
            raise ValueError("Open-Meteo location payload was not an object")
        lat = float(location.get("latitude"))
        lon = float(location.get("longitude"))
        if abs(lat - spec["latitude"]) > 1.5 or abs(lon - spec["longitude"]) > 1.5:
            raise ValueError(f"Open-Meteo location mismatch for {spec['name']}")
        daily = location.get("daily") or {}
        offset = int(location.get("utc_offset_seconds") or 0)
        for clause in signals_for_location(
            spec, daily, today=today, utc_offset_seconds=offset
        ):
            grouped.setdefault((spec["region"], _split_kind(clause)), []).append(clause)

    as_of = (today or datetime.now(timezone.utc).date()).isoformat()
    items: list[RawItem] = []
    for (region, kind), clauses in grouped.items():
        label = REGION_LABEL[region]
        title_kind = "temperature" if kind == "temperature" else "rainfall"
        title = f"{label} {title_kind} anomaly"
        snippet = "; ".join(clauses)
        if not snippet.endswith("."):
            snippet += "."
        query = (
            "https://api.open-meteo.com/v1/forecast?"
            + "&".join(
                f"{key}={value}"
                for key, value in (
                    ("latitude", ",".join(f"{loc['latitude']}" for loc in LOCATIONS)),
                    ("longitude", ",".join(f"{loc['longitude']}" for loc in LOCATIONS)),
                    (
                        "daily",
                        "precipitation_sum,temperature_2m_max,temperature_2m_min",
                    ),
                    ("past_days", "30"),
                    ("forecast_days", "14"),
                    ("timezone", "auto"),
                )
            )
        )
        items.append(
            RawItem(
                id=stable_id("open-meteo", region, kind, as_of, snippet[:80]),
                title=title[:140],
                source=SOURCE,
                url=query,
                published_at=as_of,
                snippet=snippet[:500],
                verified=True,
                bucket="us_brazil_weather",
            )
        )
    return items
