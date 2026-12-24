from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from pipeline import fetch_wasde
from pipeline.sources import wasde

CENTRAL = ZoneInfo("America/Chicago")


class _Resp:
    def __init__(self, status_code: int, text: str):
        self.status_code = status_code
        self.text = text
        self.content = text.encode()

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def _csv(report="December 2026"):
    return (
        '"WasdeNumber","ReportDate","ReportTitle","Attribute","Commodity",'
        '"Region","MarketYear","Value"\n'
        f'"678","{report}","U.S. Feed Grain and Corn Supply and Use",'
        '"Ending Stocks","Corn","United States","2026/27","1858"\n'
    )


def test_skip_if_month_already_cached(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(wasde, "RAW_DIR", tmp_path)
    cached = tmp_path / "oce-wasde-report-data-2026-12.csv"
    cached.write_text(_csv())

    def boom(*_args, **_kwargs):
        raise AssertionError("network should not be used when the month is cached")

    monkeypatch.setattr(wasde.requests, "get", boom)
    result = fetch_wasde.fetch_current_month(today=date(2026, 12, 24))
    assert result["skipped"] is True
    assert result["downloaded"] is False
    assert result["path"].endswith("oce-wasde-report-data-2026-12.csv")


def test_version_fallback_downloads_v2(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(wasde, "RAW_DIR", tmp_path)
    calls = []

    def fake_get(url, impersonate=None, timeout=None):
        calls.append(url)
        if url.endswith("-V2.csv"):
            return _Resp(200, _csv("June 2026"))
        return _Resp(404, "missing")

    monkeypatch.setattr(wasde.requests, "get", fake_get)
    path = wasde.download_month(2026, 6)
    assert path is not None
    assert path.name == "oce-wasde-report-data-2026-06-V2.csv"
    assert calls[0].endswith("oce-wasde-report-data-2026-06.csv")
    assert any(url.endswith("-V2.csv") for url in calls)


def test_html_block_page_is_not_cached(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(wasde, "RAW_DIR", tmp_path)

    def fake_get(url, impersonate=None, timeout=None):
        return _Resp(200, "<html>blocked</html>")

    monkeypatch.setattr(wasde.requests, "get", fake_get)
    assert wasde.download_month(2026, 12) is None
    assert list(tmp_path.glob("*.csv")) == []


def test_staleness_detection(tmp_path: Path):
    fresh = tmp_path / "oce-wasde-report-data-2026-12.csv"
    fresh.write_text(
        '"WasdeNumber","ReportDate","ReleaseDate"\n"678","December 2026","2026-12-10"\n'
    )
    assert wasde.cache_age_days(today=date(2026, 12, 24), raw_dir=tmp_path) == 14
    assert wasde.cache_is_stale(today=date(2026, 12, 24), raw_dir=tmp_path) is False
    assert wasde.cache_is_stale(today=date(2027, 1, 25), raw_dir=tmp_path) is True


def test_publish_window_covers_central_release_hour():
    inside = datetime(2026, 12, 10, 11, 45, tzinfo=CENTRAL)
    too_early = datetime(2026, 12, 10, 11, 0, tzinfo=CENTRAL)
    wrong_day = datetime(2026, 12, 20, 12, 0, tzinfo=CENTRAL)
    assert fetch_wasde.in_publish_window(inside) is True
    assert fetch_wasde.in_publish_window(too_early) is False
    assert fetch_wasde.in_publish_window(wrong_day) is False


def test_failed_download_falls_back_without_raising(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(wasde, "RAW_DIR", tmp_path)
    prior = tmp_path / "oce-wasde-report-data-2026-11.csv"
    prior.write_text(_csv("November 2026"))

    def fake_get(url, impersonate=None, timeout=None):
        return _Resp(403, "blocked")

    monkeypatch.setattr(wasde.requests, "get", fake_get)
    result = fetch_wasde.fetch_current_month(today=date(2026, 12, 11), retries=2)
    assert result["downloaded"] is False
    assert result["attempts"] == 2
    latest = wasde.latest_cached_report(tmp_path)
    assert latest is not None
    assert latest[1].name == "oce-wasde-report-data-2026-11.csv"


def test_check_stale_cli_does_not_download(monkeypatch):
    called = {"fetch": False}

    def fake_fetch(**_kwargs):
        called["fetch"] = True
        return {}

    monkeypatch.setattr(fetch_wasde, "fetch_current_month", fake_fetch)
    monkeypatch.setattr(fetch_wasde, "report_staleness", lambda today=None: 10)
    assert fetch_wasde.main(["--check-stale"]) == 0
    assert called["fetch"] is False


def test_cached_csv_still_readable_after_skip(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(wasde, "RAW_DIR", tmp_path)
    path = tmp_path / "oce-wasde-report-data-2026-12.csv"
    path.write_text(_csv())
    df = wasde._read_or_download(2026, 12, download=False)
    assert isinstance(df, pd.DataFrame)
    assert not df.empty
