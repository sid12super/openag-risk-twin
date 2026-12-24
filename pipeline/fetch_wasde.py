#!/usr/bin/env python3
"""Fetch the current USDA WASDE CSV into data/raw/.

Used by the monthly publish-window job and as a non-fatal step on the daily
refresh. A miss falls back to the committed cache; the daily forecast refresh
must keep running even when usda.gov is blocked.
"""

from __future__ import annotations

import argparse
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

from pipeline.sources import wasde

CENTRAL = ZoneInfo("America/Chicago")
WINDOW_START_MIN = 11 * 60 + 30  # 11:30 America/Chicago
WINDOW_END_MIN = 12 * 60 + 30  # 12:30 America/Chicago
PUBLISH_DAYS = range(8, 15)  # USDA usually releases around the 9th-12th


def in_publish_window(now: datetime | None = None) -> bool:
    """True during 11:30-12:30 America/Chicago on the 8th-14th."""
    current = now or datetime.now(CENTRAL)
    if current.tzinfo is None:
        current = current.replace(tzinfo=CENTRAL)
    else:
        current = current.astimezone(CENTRAL)
    minutes = current.hour * 60 + current.minute
    return current.day in PUBLISH_DAYS and WINDOW_START_MIN <= minutes <= WINDOW_END_MIN


def _warn(title: str, message: str) -> None:
    print(f"::warning title={title}::{message}", flush=True)
    print(f"WARNING: {message}", flush=True)


def report_staleness(today: date | None = None) -> int | None:
    today = today or date.today()
    latest = wasde.latest_cached_report()
    age = wasde.cache_age_days(today=today)
    if latest is None:
        _warn("WASDE cache missing", "No WASDE CSVs are cached in data/raw/.")
        return None
    report_day, path = latest
    print(
        f"latest cached WASDE: {path.name} ({report_day.isoformat()}, {age} days old)",
        flush=True,
    )
    if wasde.cache_is_stale(today=today):
        _warn(
            "WASDE cache stale",
            f"Newest cached WASDE report is {age} days old "
            f"(threshold {wasde.STALE_AFTER_DAYS} days): {path.name}",
        )
    return age


def fetch_current_month(
    today: date | None = None,
    retries: int = 1,
    retry_seconds: int = 0,
) -> dict:
    """Download this month's WASDE if needed. Never raises on a network miss."""
    today = today or date.today()
    year, month = today.year, today.month
    result = {
        "year": year,
        "month": month,
        "skipped": False,
        "downloaded": False,
        "path": None,
        "attempts": 0,
    }
    if wasde.month_is_cached(year, month):
        path = wasde.cached_paths(year, month)[-1]
        print(f"WASDE {year}-{month:02d} already cached: {path.name}", flush=True)
        result["skipped"] = True
        result["path"] = str(path)
        return result

    retries = max(1, retries)
    for attempt in range(1, retries + 1):
        result["attempts"] = attempt
        print(
            f"WASDE {year}-{month:02d}: download attempt {attempt}/{retries}",
            flush=True,
        )
        try:
            path = wasde.download_month(year, month)
        except Exception as exc:
            print(f"WASDE download error: {type(exc).__name__}: {exc}", flush=True)
            path = None
        if path is not None:
            print(f"WASDE {year}-{month:02d}: saved {path.name}", flush=True)
            result["downloaded"] = True
            result["path"] = str(path)
            return result
        if attempt < retries and retry_seconds > 0:
            print(
                f"WASDE {year}-{month:02d} not available yet; "
                f"retrying in {retry_seconds}s",
                flush=True,
            )
            time.sleep(retry_seconds)

    _warn(
        "WASDE download failed",
        f"Could not download WASDE {year}-{month:02d} "
        "(tried base + -V2/-V3). Falling back to the latest cached report.",
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retries", type=int, default=1)
    parser.add_argument("--retry-seconds", type=int, default=0)
    parser.add_argument(
        "--check-stale",
        action="store_true",
        help="report cache age and emit a workflow warning if older than 40 days",
    )
    parser.add_argument(
        "--require-window",
        action="store_true",
        help="exit 0 without downloading when outside the Central publish window",
    )
    parser.add_argument(
        "--fail-if-stale",
        action="store_true",
        help="exit 1 when the newest cached report is more than 40 days old",
    )
    args = parser.parse_args(argv)

    if args.require_window and not in_publish_window():
        print(
            "outside the WASDE publish window "
            "(11:30-12:30 America/Chicago on the 8th-14th); skipping",
            flush=True,
        )
        return 0

    if args.check_stale and not args.fail_if_stale:
        report_staleness()
        return 0

    fetch_current_month(retries=args.retries, retry_seconds=args.retry_seconds)
    age = report_staleness()
    if args.fail_if_stale and (age is None or age > wasde.STALE_AFTER_DAYS):
        print(
            f"::error title=WASDE cache stale::"
            f"Newest cached WASDE is {age} days old; monthly fetch did not refresh it.",
            flush=True,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
