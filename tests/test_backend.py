from fastapi.testclient import TestClient

from backend.main import app
from backend.stubs import ArtifactError


client = TestClient(app)


def test_root():
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["status"] == "/status"


def test_cors_allows_local_dashboard_origins():
    for origin in ("http://localhost:3000", "http://127.0.0.1:3000"):
        response = client.get("/status", headers={"Origin": origin})
        assert response.status_code == 200
        assert response.headers.get("access-control-allow-origin") == origin


def test_health():
    response = client.get("/status")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_forecast():
    response = client.get("/forecast")
    assert response.status_code == 200
    data = response.json()
    assert "as_of" in data
    assert "horizon_days" in data
    assert data["horizon_days"] == 30
    assert "last_price" in data
    assert "point" in data
    assert data["point"] == data["last_price"]
    assert "interval_80" in data
    assert "low" in data["interval_80"]
    assert "high" in data["interval_80"]
    assert data["interval_80"]["low"] <= data["point"] <= data["interval_80"]["high"]
    assert "regime" in data
    assert "label" in data["regime"]
    assert "vol_pct" in data["regime"]
    assert 0 <= data["regime"]["vol_pct"] <= 100
    assert "history" in data
    assert isinstance(data["history"], list)
    assert len(data["history"]) > 0
    assert "date" in data["history"][0]
    assert "close" in data["history"][0]
    assert data["history"][-1]["date"] == data["as_of"]
    # Optional context layers are backwards compatible: present or omitted.
    if data.get("term_structure"):
        assert data["term_structure"]["status"] in {"ok", "partial", "unavailable"}
        assert isinstance(data["term_structure"]["points"], list)
    if data.get("fundamentals"):
        assert data["fundamentals"]["status"] in {"ok", "partial", "unavailable"}
    if data.get("catalyst_pulse"):
        pulse = data["catalyst_pulse"]
        assert pulse["item_count"] >= 0
        assert isinstance(pulse["buckets"], list)
        for bucket in pulse["buckets"]:
            assert bucket["tilt"] in {"bullish", "bearish", "neutral"}


def test_scenario(monkeypatch):
    monkeypatch.delenv("MOONSHOT_API_KEY", raising=False)
    response = client.get("/scenario")
    assert response.status_code == 200
    data = response.json()
    assert "as_of" in data
    assert "regime" in data
    assert "narrative" in data
    assert "source" in data
    assert data["source"] == "stub"
    forecast = client.get("/forecast").json()
    assert data["as_of"] == forecast["as_of"]
    assert data["regime"] == forecast["regime"]["label"]
    if data.get("cards") is not None:
        assert isinstance(data["cards"], list)
        for card in data["cards"]:
            assert card["tilt"] in {"bullish", "bearish", "neutral"}
            assert card["sources"]
    if data.get("catalysts") is not None:
        assert isinstance(data["catalysts"], list)
    if data.get("feed_status") is not None:
        assert isinstance(data["feed_status"], dict)


def test_model_card():
    response = client.get("/model-card")
    assert response.status_code == 200
    data = response.json()
    assert "model" in data
    assert "horizon_days" in data
    assert data["horizon_days"] == 30
    assert "target" in data
    assert "features" in data
    assert isinstance(data["features"], list)
    assert "evaluation" in data
    assert "oos_period" in data["evaluation"]
    assert "rmse" in data["evaluation"]
    assert "skill_vs_rw" in data["evaluation"]
    assert "per_year_rmse" in data["evaluation"]
    assert "data_sources" in data
    assert "framing" in data
    assert "risk" in data["framing"].lower()
    assert len(data["features"]) == 17
    if data.get("interval_lift"):
        lift = data["interval_lift"]
        assert lift["served_feature_count"] == 17
        assert lift["served"]["coverage"] >= lift["coverage_band"][0]
    if data.get("feature_groups"):
        assert sum(group["count"] for group in data["feature_groups"]) == 17


def test_forecast_missing_artifact_returns_503(monkeypatch, tmp_path):
    missing = tmp_path / "forecast.json"
    monkeypatch.setattr(
        "backend.main.get_forecast",
        lambda: (_ for _ in ()).throw(
            ArtifactError(f"forecast.json not found at {missing}")
        ),
    )
    response = client.get("/forecast")
    assert response.status_code == 503
    assert "forecast.json not found" in response.json()["detail"]


def test_model_card_invalid_artifact_returns_503(monkeypatch):
    monkeypatch.setattr(
        "backend.main.get_model_card",
        lambda: (_ for _ in ()).throw(
            ArtifactError("model_card.json failed contract validation")
        ),
    )
    response = client.get("/model-card")
    assert response.status_code == 503
    assert "contract validation" in response.json()["detail"]
