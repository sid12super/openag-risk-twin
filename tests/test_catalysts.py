"""Catalyst feeds, similarity floor, and artifact assembly. No network, no fastembed."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from pipeline.catalysts import feeds
from pipeline.catalysts.feeds import (
    federal_register_items,
    rss_items,
    summarize_drought,
)
from pipeline.catalysts.generate import build_artifact
from pipeline.catalysts.models import BUCKET_PROTOTYPES, RawItem
from pipeline.catalysts.rank import SIMILARITY_FLOOR, assign_bucket, select_items
from pipeline.catalysts.weather import items_from_payload, signals_for_location


def _prototypes() -> dict[str, list[list[float]]]:
    return {
        "us_brazil_weather": [[1.0, 0.0, 0.0, 0.0, 0.0]],
        "tariffs_trade": [[0.0, 1.0, 0.0, 0.0, 0.0]],
        "ag_biofuel_policy": [[0.0, 0.0, 1.0, 0.0, 0.0]],
        "exports_wasde": [[0.0, 0.0, 0.0, 1.0, 0.0]],
        "macro_geopolitics": [[0.0, 0.0, 0.0, 0.0, 1.0]],
    }


def _item(title: str, **overrides) -> RawItem:
    payload = dict(
        id=title.lower().replace(" ", "-")[:12],
        title=title,
        source="Fixture",
        url=f"https://example.com/{title.lower().replace(' ', '-')}",
        published_at="2026-12-20",
        snippet=title,
        verified=False,
        bucket=None,
    )
    payload.update(overrides)
    return RawItem(**payload)


def test_similarity_floor_drops_unrelated_and_keeps_a_driver():
    prototypes = _prototypes()
    sports = [1.0, 1.0, 1.0, 1.0, 1.0]
    weather = [1.0, 0.0, 0.0, 0.0, 0.0]
    assert assign_bucket(sports, prototypes, floor=SIMILARITY_FLOOR) is None
    assigned = assign_bucket(weather, prototypes, floor=SIMILARITY_FLOOR)
    assert assigned is not None
    assert assigned[0] == "us_brazil_weather"
    assert assigned[1] == pytest.approx(1.0)


def test_equal_similarity_to_every_bucket_is_dropped():
    prototypes = _prototypes()
    # Same cosine to every axis-aligned prototype, so there is no winning driver.
    flat = [1.0, 1.0, 1.0, 1.0, 1.0]
    assert assign_bucket(flat, prototypes, floor=0.0, margin=0.02) is None


def test_select_items_dedups_and_reserves_verified_observations():
    prototypes = _prototypes()
    sports = _item("Lakers beat Celtics in overtime")
    corn = _item("Brazil safrinha rainfall deficit", id="corn")
    duplicate = _item("Brazil safrinha rainfall deficit copy", id="copy")
    drought = _item(
        "Corn Belt drought status",
        id="drought",
        verified=True,
        bucket="us_brazil_weather",
        url="https://droughtmonitor.unl.edu/CurrentMap.aspx",
    )
    vectors = [
        [1.0, 1.0, 1.0, 1.0, 1.0],  # sports, below the floor
        [1.0, 0.0, 0.0, 0.0, 0.0],
        [0.99, 0.05, 0.0, 0.0, 0.0],  # near-duplicate of the corn item
        [0.0, 1.0, 0.0, 0.0, 0.0],  # verified observation, scored on its own bucket
    ]
    chosen = select_items([sports, corn, duplicate, drought], vectors, prototypes)
    ids = [item["id"] for item in chosen]
    assert "lakers-beat" not in ids
    assert sports.title not in [item["title"] for item in chosen]
    assert "corn" in ids
    assert "copy" not in ids
    assert "drought" in ids
    drought_row = next(item for item in chosen if item["id"] == "drought")
    assert drought_row["bucket"] == "us_brazil_weather"
    assert drought_row["similarity"] == pytest.approx(0.0)


def _day_rows(today: date, *, recent_precip: float, prior_precip: float, tmin: float):
    rows = []
    start = today - timedelta(days=30)
    for offset in range(30):
        day = start + timedelta(days=offset)
        precip = recent_precip if offset >= 23 else prior_precip
        low = tmin if offset >= 23 else 0.0
        rows.append((day, precip, 10.0, low))
    for offset in range(7):
        rows.append((today + timedelta(days=offset), prior_precip, 10.0, 0.0))
    return rows


def _daily(rows):
    return {
        "time": [day.isoformat() for day, *_ in rows],
        "precipitation_sum": [precip for _, precip, _, _ in rows],
        "temperature_2m_max": [tmax for _, _, tmax, _ in rows],
        "temperature_2m_min": [tmin for _, _, _, tmin in rows],
    }


def test_weather_flags_a_dry_week_and_a_hard_freeze():
    spec = {
        "name": "Des Moines",
        "admin": "Iowa",
        "region": "us",
        "latitude": 41.6,
        "longitude": -93.6,
    }
    today = date(2026, 12, 28)
    rows = _day_rows(today, recent_precip=0.0, prior_precip=4.0, tmin=-12.0)
    clauses = signals_for_location(spec, _daily(rows), today=today)
    text = " ".join(clauses)
    assert "Des Moines, Iowa received 0.00 in" in text
    assert "10°F" in text


def test_weather_stays_quiet_when_the_week_is_ordinary():
    spec = {
        "name": "Omaha",
        "admin": "Nebraska",
        "region": "us",
        "latitude": 41.2,
        "longitude": -95.9,
    }
    today = date(2026, 12, 28)
    rows = _day_rows(today, recent_precip=3.0, prior_precip=3.0, tmin=0.0)
    assert signals_for_location(spec, _daily(rows), today=today) == []


def test_open_meteo_payload_emits_verified_weather_items():
    today = date(2026, 12, 28)
    calm = _daily(_day_rows(today, recent_precip=3.0, prior_precip=3.0, tmin=0.0))
    dry = _daily(_day_rows(today, recent_precip=0.0, prior_precip=4.0, tmin=-12.0))
    payload = []
    for index, spec in enumerate(
        (
            (41.59, -93.62),
            (40.12, -88.24),
            (41.26, -95.93),
            (-12.55, -55.72),
            (-24.99, -53.48),
        )
    ):
        daily = dry if index == 0 else calm
        payload.append(
            {
                "latitude": spec[0],
                "longitude": spec[1],
                "utc_offset_seconds": 0,
                "daily": daily,
            }
        )
    items = items_from_payload(payload, today=today)
    assert items
    assert all(item.verified and item.bucket == "us_brazil_weather" for item in items)
    assert any("Des Moines" in item.snippet for item in items)


def test_drought_summary_uses_the_latest_map():
    rows = [
        {"mapDate": "2026-12-01T00:00:00", "none": 90, "d0": 5, "d1": 5, "d2": 0, "d3": 0, "d4": 0},
        {"mapDate": "2026-12-22T00:00:00", "none": 100, "d0": 0, "d1": 0, "d2": 0, "d3": 0, "d4": 0},
    ]
    items = summarize_drought(
        [("Iowa", "IA", rows), ("Illinois", "IL", rows), ("Nebraska", "NE", rows)]
    )
    assert len(items) == 1
    assert items[0].published_at == "2026-12-22"
    assert "mostly clear" in items[0].title
    assert items[0].verified


def test_federal_register_keeps_recent_corn_rules_only():
    now = datetime(2026, 12, 28, tzinfo=timezone.utc)
    documents = [
        {
            "document_number": "2026-1",
            "title": "Renewable Fuel Standard volumes",
            "html_url": "https://www.federalregister.gov/documents/2026/10/16/2026-1/rfs",
            "publication_date": "2026-10-16",
            "type": "Rule",
            "abstract": "RFS blending volumes for corn ethanol.",
            "agencies": [{"name": "Environmental Protection Agency"}],
        },
        {
            "document_number": "2024-1",
            "title": "Old corn rule",
            "html_url": "https://www.federalregister.gov/documents/2024/01/01/2024-1/old",
            "publication_date": "2024-01-01",
            "type": "Rule",
            "abstract": "stale",
            "agencies": [{"name": "Agriculture Department"}],
        },
        {
            "document_number": "2026-1",
            "title": "duplicate",
            "html_url": "https://www.federalregister.gov/documents/2026/10/16/2026-1/rfs",
            "publication_date": "2026-10-16",
            "agencies": [],
        },
    ]
    items = federal_register_items(documents, now=now)
    assert [item.id for item in items] == [items[0].id]
    assert len(items) == 1
    assert items[0].source == "Environmental Protection Agency"
    assert "ethanol" in items[0].snippet


def test_rss_unwraps_bing_links_and_drops_old_items():
    now = datetime(2026, 12, 28, tzinfo=timezone.utc)
    xml = b"""<?xml version="1.0"?>
    <rss version="2.0"><channel>
      <item>
        <title>Corn futures slip into the holiday</title>
        <link>http://www.bing.com/news/apiclick.aspx?url=https%3A%2F%2Ffinance.yahoo.com%2Fcorn</link>
        <description>March corn eased a cent.</description>
        <pubDate>Wed, 24 Dec 2026 13:04:00 GMT</pubDate>
        <Source>Yahoo Finance</Source>
      </item>
      <item>
        <title>Ancient corn note</title>
        <link>https://example.com/old</link>
        <description>stale</description>
        <pubDate>Mon, 01 Jan 2024 00:00:00 GMT</pubDate>
      </item>
    </channel></rss>
    """
    items = rss_items(xml, source="Bing News", feed="bing", now=now)
    assert len(items) == 1
    assert items[0].url == "https://finance.yahoo.com/corn"
    assert items[0].source == "Yahoo Finance"
    assert items[0].published_at == "2026-12-24"


def test_collect_continues_when_one_feed_fails(monkeypatch):
    def boom():
        raise TimeoutError("open-meteo timed out")

    def bing_down():
        raise RuntimeError("bing down")

    drought = _item("drought", id="dry", verified=True, bucket="us_brazil_weather")
    monkeypatch.setattr(
        feeds,
        "FEEDS",
        (
            ("open_meteo", boom),
            ("drought", lambda: [drought]),
            ("federal_register", lambda: []),
            ("farm_progress", lambda: []),
            ("bing_news", bing_down),
        ),
    )
    items, status = feeds.collect()
    assert status["open_meteo"].startswith("error")
    assert status["bing_news"].startswith("error")
    assert status["drought"] == "ok"
    assert status["federal_register"] == "empty"
    assert [item.id for item in items] == ["dry"]


def test_build_artifact_applies_the_floor_with_a_stand_in_embedder():
    def embed(texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            lowered = text.lower()
            if "lakers" in lowered:
                vectors.append([1.0, 1.0, 1.0, 1.0, 1.0])
            elif (
                "corn belt weather" in lowered
                or "brazil corn weather" in lowered
                or "safrinha" in lowered
            ):
                vectors.append([1.0, 0.0, 0.0, 0.0, 0.0])
            elif "section 301" in lowered or "trade representative" in lowered:
                vectors.append([0.0, 1.0, 0.0, 0.0, 0.0])
            elif "renewable fuel" in lowered or "farm bill" in lowered:
                vectors.append([0.0, 0.0, 1.0, 0.0, 0.0])
            elif "wasde" in lowered or "export sales" in lowered:
                vectors.append([0.0, 0.0, 0.0, 1.0, 0.0])
            elif "crude oil" in lowered or "geopolitical risk" in lowered:
                vectors.append([0.0, 0.0, 0.0, 0.0, 1.0])
            else:
                vectors.append([1.0, 1.0, 1.0, 1.0, 1.0])
        return vectors

    # Touch the real prototype table so a rename fails this wiring test.
    assert "us_brazil_weather" in BUCKET_PROTOTYPES
    sports = _item("Lakers beat Celtics in overtime", id="sports")
    corn = _item(
        "Brazil safrinha rainfall deficit stresses the corn crop",
        id="corn",
        snippet="Mato Grosso safrinha rainfall deficit",
    )
    moment = datetime(2026, 12, 28, 15, 0, tzinfo=timezone.utc)
    payload = build_artifact(
        [sports, corn],
        {"open_meteo": "ok", "drought": "empty"},
        embed,
        now=moment,
    )
    ids = [item["id"] for item in payload["items"]]
    assert "sports" not in ids
    assert "corn" in ids
    assert payload["items"][0]["bucket"] == "us_brazil_weather"
    assert payload["similarity_floor"] == SIMILARITY_FLOOR
    assert payload["as_of"] == "2026-12-28"
    assert payload["status"] == "ok"
    assert payload["model"]
    assert payload["feed_status"]["open_meteo"] == "ok"
