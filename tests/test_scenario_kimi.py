"""kimi-k2.6 scenario JSON, and the deterministic fallback when it is unavailable."""

from __future__ import annotations

import json
from datetime import date

import pytest

from backend.schemas import ScenarioCatalyst
from backend.stubs import _SYSTEM, _SYSTEM_JSON, _kimi, get_forecast, get_scenario, parse_kimi_cards

pytestmark = pytest.mark.usefixtures("clear_scenario_cache")


@pytest.fixture
def clear_scenario_cache(monkeypatch):
    monkeypatch.setattr("backend.stubs._scenario_cache", {})


def _item() -> ScenarioCatalyst:
    return ScenarioCatalyst(
        id="wx1",
        title="Brazil corn belt rainfall anomaly",
        source="Open-Meteo",
        url="https://api.open-meteo.com/v1/forecast?latitude=-12.5",
        published_at="2026-12-28",
        bucket="us_brazil_weather",
        similarity=0.74,
        snippet="Sorriso received 0.36 in after a much wetter prior month.",
    )


def _load(monkeypatch, items: list[ScenarioCatalyst] | None):
    loaded = items or []
    as_of = date(2026, 12, 28) if items else None
    generated = "2026-12-28T15:00:00+00:00" if items else None
    monkeypatch.setattr(
        "backend.stubs._load_catalysts",
        lambda: (loaded, as_of, generated, {}, None),
    )


class _Response:
    def __init__(self, content: str):
        self._content = content

    def raise_for_status(self):
        return None

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}


def test_missing_key_skips_the_network_and_builds_stub_cards(monkeypatch):
    monkeypatch.delenv("MOONSHOT_API_KEY", raising=False)
    _load(monkeypatch, [_item()])
    monkeypatch.setattr(
        "backend.stubs.httpx.post",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("network")),
    )
    scenario = get_scenario()
    assert scenario.source == "stub"
    assert "plan marketing and hedging" in scenario.narrative
    assert scenario.catalysts is not None
    assert scenario.cards is not None
    assert scenario.cards[0].sources[0].url.startswith("https://api.open-meteo.com/")
    assert scenario.cards[0].bucket == "us_brazil_weather"
    assert scenario.catalysts_as_of == date(2026, 12, 28)


def test_missing_catalyst_file_keeps_the_prose_scenario(monkeypatch):
    monkeypatch.delenv("MOONSHOT_API_KEY", raising=False)
    _load(monkeypatch, None)
    scenario = get_scenario()
    assert scenario.source == "stub"
    assert scenario.catalysts is None
    assert scenario.cards is None
    assert scenario.catalysts_generated_at is None


def test_kimi_json_cards_resolve_source_links(monkeypatch):
    monkeypatch.setenv("MOONSHOT_API_KEY", "test-key")
    _load(monkeypatch, [_item()])
    captured: dict = {}
    body = {
        "narrative": (
            "Nearby corn still has room to move inside the published range. "
            "A drier safrinha window is a supply risk, so hold some unsold bushels "
            "rather than chasing a price target. The range itself is unchanged."
        ),
        "cards": [
            {
                "title": "Safrinha dryness",
                "bucket": "us_brazil_weather",
                "tilt": "bullish",
                "summary": "Less rain in Mato Grosso is a supply risk, not a new price band.",
                "source_ids": ["wx1", "missing"],
            }
        ],
    }

    def fake_post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["json"] = json
        return _Response("```json\n" + json_dumps(body) + "\n```")

    monkeypatch.setattr("backend.stubs.httpx.post", fake_post)
    scenario = get_scenario()
    assert scenario.source == "kimi-k2.6"
    assert scenario.narrative.startswith("Nearby corn")
    assert scenario.cards is not None
    assert scenario.cards[0].tilt == "bullish"
    assert [source.id for source in scenario.cards[0].sources] == ["wx1"]
    assert scenario.cards[0].sources[0].url.startswith("https://api.open-meteo.com/")
    message = captured["json"]["messages"]
    assert message[0]["content"] == _SYSTEM_JSON
    assert "id=wx1" in message[1]["content"]
    assert "do not change the 30-day price range" in message[1]["content"]
    assert captured["json"]["model"] == "kimi-k2.6"
    assert captured["json"]["thinking"] == {"type": "disabled"}


def test_invalid_kimi_json_uses_the_stub(monkeypatch):
    monkeypatch.setenv("MOONSHOT_API_KEY", "test-key")
    _load(monkeypatch, [_item()])
    monkeypatch.setattr(
        "backend.stubs.httpx.post",
        lambda *args, **kwargs: _Response("I cannot produce JSON today."),
    )
    scenario = get_scenario()
    assert scenario.source == "stub"
    assert "plan marketing and hedging" in scenario.narrative
    assert scenario.cards is not None
    assert scenario.cards[0].sources[0].id == "wx1"


def test_unusable_cards_keep_the_kimi_narrative(monkeypatch):
    monkeypatch.setenv("MOONSHOT_API_KEY", "test-key")
    _load(monkeypatch, [_item()])
    payload = {
        "narrative": "Hold off new sales until the basis firms inside the same range.",
        "cards": [
            {
                "title": "Not a bucket",
                "bucket": "sports",
                "tilt": "up",
                "summary": "nope",
                "source_ids": ["missing"],
            }
        ],
    }
    monkeypatch.setattr(
        "backend.stubs.httpx.post",
        lambda *args, **kwargs: _Response(json.dumps(payload)),
    )
    scenario = get_scenario()
    assert scenario.source == "kimi-k2.6"
    assert scenario.narrative.startswith("Hold off")
    assert scenario.cards is not None
    assert scenario.cards[0].sources[0].id == "wx1"


def test_without_catalysts_kimi_stays_on_the_prose_prompt(monkeypatch):
    monkeypatch.setenv("MOONSHOT_API_KEY", "test-key")
    _load(monkeypatch, None)
    captured: dict = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured["json"] = json
        return _Response("A short commercial paragraph about the published range.")

    monkeypatch.setattr("backend.stubs.httpx.post", fake_post)
    scenario = get_scenario()
    assert scenario.source == "kimi-k2.6"
    assert scenario.cards is None
    assert scenario.catalysts is None
    assert captured["json"]["messages"][0]["content"] == _SYSTEM
    assert captured["json"]["max_tokens"] == 400


def test_kimi_sends_temperature_0_6_with_and_without_catalysts(monkeypatch):
    captured: list[dict] = []

    def fake_post(url, headers=None, json=None, timeout=None):
        captured.append(json)
        return _Response("ok")

    monkeypatch.setattr("backend.stubs.httpx.post", fake_post)
    forecast = get_forecast()
    _kimi(forecast, [], "test-key")
    _kimi(forecast, [_item()], "test-key")
    assert [payload["temperature"] for payload in captured] == [0.6, 0.6]
    assert all(payload["thinking"] == {"type": "disabled"} for payload in captured)


def test_parse_rejects_a_payload_with_no_narrative():
    assert parse_kimi_cards({"cards": []}, [_item()]) is None


def json_dumps(payload: dict) -> str:
    return json.dumps(payload)
