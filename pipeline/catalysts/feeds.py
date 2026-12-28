"""Keyless catalyst feeds. Each feed fails on its own; the rest still run.

Skipped on purpose, because they block or stall CI: Google News RSS, USDA/FAS
RSS, AgWeb, Brownfield, DTN, GovTrack, and the Congress.gov API.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import parse_qs, urlparse
from xml.etree import ElementTree

import requests

from pipeline.catalysts.models import RawItem, stable_id
from pipeline.catalysts.weather import LOCATIONS, items_from_payload

logger = logging.getLogger("openag.catalysts")

USER_AGENT = (
    "openag-risk-twin/1.0 (public research; +https://github.com/sid12super/openag-risk-twin)"
)
TIMEOUT = (5, 20)
NEWS_MAX_AGE_DAYS = 21
FR_LOOKBACK_DAYS = 120

OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
FEDERAL_REGISTER = "https://www.federalregister.gov/api/v1/documents.json"
FARM_PROGRESS = "https://www.farmprogress.com/rss.xml"
BING_NEWS = "https://www.bing.com/news/search"

DROUGHT_STATES = (
    ("19", "Iowa", "IA"),
    ("17", "Illinois", "IL"),
    ("31", "Nebraska", "NE"),
)

FR_QUERIES = (
    {
        "term": "corn",
        "agencies": [
            "agriculture-department",
            "trade-representative-office-of-united-states",
            "environmental-protection-agency",
        ],
    },
    {
        # Ag commodities only. A bare "section 301" query also returns
        # manufacturing investigations that are not corn drivers.
        "term": "corn OR ethanol OR soybean OR agricultural OR agriculture OR sugar OR beef OR biofuel",
        "agencies": ["trade-representative-office-of-united-states"],
    },
    {
        "term": 'ethanol OR biofuel OR "renewable fuel" OR RFS',
        "agencies": ["environmental-protection-agency", "agriculture-department"],
    },
    {
        "term": '"farm bill" OR "commodity credit" OR "agriculture risk coverage" OR "price loss coverage"',
        "agencies": ["agriculture-department"],
    },
)

BING_QUERIES = (
    "corn futures",
    "corn tariffs",
    "Brazil corn weather safrinha",
    "ethanol RFS corn",
    "farm bill corn",
)


def _err(exc: Exception) -> str:
    text = f"error: {type(exc).__name__}: {exc}"
    return text[:180]


def _get(url: str, *, params: dict | None = None, accept: str = "*/*") -> requests.Response:
    response = requests.get(
        url,
        params=params,
        headers={"User-Agent": USER_AGENT, "Accept": accept},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    return response


def _clip(text: str, limit: int) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= limit:
        return collapsed
    cut = collapsed[: limit + 1].rsplit(" ", 1)[0].rstrip(".,;:—-")
    if len(cut) < int(limit * 0.6):
        return collapsed[:limit].rstrip()
    return cut


def _plain(value: str | None, limit: int = 320) -> str:
    text = unescape(value or "")
    stripped = []
    in_tag = False
    for char in text:
        if char == "<":
            in_tag = True
            continue
        if char == ">":
            in_tag = False
            stripped.append(" ")
            continue
        if not in_tag:
            stripped.append(char)
    return _clip("".join(stripped), limit)


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        parsed = None
    if parsed is None:
        try:
            parsed = parsedate_to_datetime(text)
        except (TypeError, ValueError, IndexError):
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _recent(when: datetime | None, *, now: datetime, max_age_days: int) -> bool:
    if when is None:
        return False
    return when >= now - timedelta(days=max_age_days)


def fetch_open_meteo(*, today: date | None = None) -> list[RawItem]:
    params = {
        "latitude": ",".join(str(loc["latitude"]) for loc in LOCATIONS),
        "longitude": ",".join(str(loc["longitude"]) for loc in LOCATIONS),
        "daily": "precipitation_sum,temperature_2m_max,temperature_2m_min",
        "past_days": 30,
        "forecast_days": 14,
        "timezone": "auto",
    }
    payload = _get(OPEN_METEO, params=params, accept="application/json").json()
    return items_from_payload(payload, today=today)


def summarize_drought(rows_by_state: list[tuple[str, str, list[dict]]]) -> list[RawItem]:
    """One Corn Belt drought sentence from the latest USDM map in each state.

    USDM area stats are cumulative: D0 is the share in D0–D4, D1 is D1–D4.
    """
    bits: list[str] = []
    latest: date | None = None
    stressed: list[str] = []
    for name, abbr, rows in rows_by_state:
        parsed: list[tuple[date, dict]] = []
        for row in rows:
            if not isinstance(row, dict) or "mapDate" not in row:
                continue
            try:
                map_day = date.fromisoformat(str(row["mapDate"])[:10])
            except ValueError:
                continue
            parsed.append((map_day, row))
        if not parsed:
            continue
        map_day, row = max(parsed, key=lambda pair: pair[0])
        latest = map_day if latest is None else max(latest, map_day)
        d0 = float(row.get("d0") or 0)
        d1 = float(row.get("d1") or 0)
        d2 = float(row.get("d2") or 0)
        if d1 >= 10.0 or d0 >= 25.0:
            stressed.append(name)
        bits.append(
            f"{name} ({abbr}, map {map_day.isoformat()}): "
            f"{d0:.0f}% in D0–D4, {d1:.0f}% in moderate drought or worse (D1–D4), "
            f"{d2:.0f}% in severe drought or worse (D2–D4)"
        )
    if not bits or latest is None:
        return []
    snippet = "; ".join(bits) + "."
    if len(stressed) == 0:
        where = "Iowa, Illinois, and Nebraska mostly clear"
    elif len(stressed) == 1:
        where = f"{stressed[0]} shows dryness on the latest map"
    elif len(stressed) == 2:
        where = f"{stressed[0]} and {stressed[1]} show dryness on the latest map"
    else:
        where = ", ".join(stressed[:-1]) + f", and {stressed[-1]} show dryness on the latest map"
    title = f"US Corn Belt drought: {where}"
    return [
        RawItem(
            id=stable_id("usdm", latest.isoformat(), snippet[:80]),
            title=title,
            source="US Drought Monitor",
            url="https://droughtmonitor.unl.edu/CurrentMap.aspx",
            published_at=latest.isoformat(),
            snippet=snippet[:500],
            verified=True,
            bucket="us_brazil_weather",
        )
    ]


def fetch_drought() -> list[RawItem]:
    from pipeline.sources.drought import fetch

    end = date.today()
    start = end - timedelta(days=120)
    collected: list[tuple[str, str, list[dict]]] = []
    errors: list[str] = []
    for aoi, name, abbr in DROUGHT_STATES:
        try:
            frame = fetch(
                aoi=aoi,
                start=start.strftime("%m/%d/%Y"),
                end=end.strftime("%m/%d/%Y"),
            )
            collected.append((name, abbr, frame.to_dict(orient="records")))
        except Exception as exc:
            logger.warning("drought %s failed: %s", abbr, exc)
            errors.append(abbr)
    if not collected:
        raise RuntimeError("USDM failed for " + ", ".join(errors or ["all states"]))
    return summarize_drought(collected)


def federal_register_items(
    documents: list[dict], *, now: datetime | None = None
) -> list[RawItem]:
    moment = now or datetime.now(timezone.utc)
    items: list[RawItem] = []
    seen: set[str] = set()
    for doc in documents:
        if not isinstance(doc, dict):
            continue
        doc_id = str(doc.get("document_number") or doc.get("html_url") or "")
        if not doc_id or doc_id in seen:
            continue
        published = _parse_date(str(doc.get("publication_date") or ""))
        if not _recent(published, now=moment, max_age_days=FR_LOOKBACK_DAYS):
            continue
        title = _plain(str(doc.get("title") or ""), limit=180)
        url = str(doc.get("html_url") or "")
        if not title or not url.startswith("http"):
            continue
        seen.add(doc_id)
        agencies = doc.get("agencies") or []
        names = []
        for agency in agencies:
            if isinstance(agency, dict) and agency.get("name"):
                names.append(str(agency["name"]))
        source = names[0] if names else "Federal Register"
        snippet = _plain(doc.get("abstract") if isinstance(doc.get("abstract"), str) else "")
        if not snippet:
            excerpt = doc.get("excerpts")
            if isinstance(excerpt, str):
                snippet = _plain(excerpt)
        kind = str(doc.get("type") or "Document")
        when = published.date().isoformat() if published else None
        items.append(
            RawItem(
                id=stable_id("fr", doc_id),
                title=title,
                source=source,
                url=url,
                published_at=when,
                snippet=snippet or f"{kind} published {when}.",
                verified=False,
            )
        )
    items.sort(key=lambda item: item.published_at or "", reverse=True)
    return items[:40]


def fetch_federal_register() -> list[RawItem]:
    since = (date.today() - timedelta(days=FR_LOOKBACK_DAYS)).isoformat()
    documents: list[dict] = []
    errors: list[str] = []
    for query in FR_QUERIES:
        params: dict = {
            "per_page": 20,
            "order": "newest",
            "conditions[term]": query["term"],
            "conditions[publication_date][gte]": since,
            "conditions[agencies][]": query["agencies"],
        }
        try:
            payload = _get(FEDERAL_REGISTER, params=params, accept="application/json").json()
        except Exception as exc:
            logger.warning("federal register query failed: %s", exc)
            errors.append(str(exc))
            continue
        results = payload.get("results") if isinstance(payload, dict) else None
        if isinstance(results, list):
            documents.extend(results)
    if not documents and errors:
        raise RuntimeError(errors[0])
    return federal_register_items(documents)


def _xml_text(node: ElementTree.Element, name: str) -> str:
    for child in list(node):
        local = child.tag.split("}")[-1]
        if local == name and child.text:
            return child.text.strip()
    return ""


def _article_url(link: str) -> str:
    parsed = urlparse(link)
    if "bing.com" in parsed.netloc and parsed.path.startswith("/news/apiclick"):
        target = parse_qs(parsed.query).get("url", [""])[0]
        if target.startswith("http"):
            return target
    return link


def rss_items(
    xml_bytes: bytes,
    *,
    source: str,
    feed: str,
    now: datetime | None = None,
    limit: int = 25,
) -> list[RawItem]:
    moment = now or datetime.now(timezone.utc)
    root = ElementTree.fromstring(xml_bytes)
    items: list[RawItem] = []
    for node in root.findall(".//item"):
        title = _plain(_xml_text(node, "title"), limit=180)
        link = _article_url(_xml_text(node, "link"))
        published = _parse_date(_xml_text(node, "pubDate") or _xml_text(node, "published"))
        if not title or not link.startswith("http"):
            continue
        if not _recent(published, now=moment, max_age_days=NEWS_MAX_AGE_DAYS):
            continue
        publisher = _plain(_xml_text(node, "Source"), limit=80) or source
        snippet = _plain(_xml_text(node, "description"))
        when = published.date().isoformat() if published else None
        items.append(
            RawItem(
                id=stable_id(feed, link),
                title=title,
                source=publisher,
                url=link,
                published_at=when,
                snippet=snippet,
                verified=False,
            )
        )
        if len(items) >= limit:
            break
    return items


def fetch_farm_progress() -> list[RawItem]:
    response = _get(FARM_PROGRESS, accept="application/rss+xml, application/xml, text/xml")
    return rss_items(response.content, source="Farm Progress", feed="farm_progress")


def fetch_bing_news() -> list[RawItem]:
    items: list[RawItem] = []
    errors: list[str] = []
    seen: set[str] = set()
    for query in BING_QUERIES:
        try:
            response = _get(
                BING_NEWS,
                params={"q": query, "format": "rss"},
                accept="application/rss+xml, application/xml, text/xml",
            )
        except Exception as exc:
            logger.warning("bing news %r failed: %s", query, exc)
            errors.append(str(exc))
            continue
        for item in rss_items(response.content, source="Bing News", feed="bing_news", limit=8):
            if item.url in seen:
                continue
            seen.add(item.url)
            items.append(item)
    if not items and errors and len(errors) == len(BING_QUERIES):
        raise RuntimeError(errors[0])
    return items


FEEDS = (
    ("open_meteo", fetch_open_meteo),
    ("drought", fetch_drought),
    ("federal_register", fetch_federal_register),
    ("farm_progress", fetch_farm_progress),
    ("bing_news", fetch_bing_news),
)


def collect() -> tuple[list[RawItem], dict[str, str]]:
    """Run every feed. A timeout or HTTP error is recorded and does not stop the others."""
    status: dict[str, str] = {}
    items: list[RawItem] = []
    with ThreadPoolExecutor(max_workers=len(FEEDS)) as pool:
        futures = {pool.submit(fn): name for name, fn in FEEDS}
        for future, name in futures.items():
            try:
                got = future.result()
            except Exception as exc:
                logger.warning("feed %s failed: %s", name, exc)
                status[name] = _err(exc)
                continue
            items.extend(got)
            status[name] = "ok" if got else "empty"
    items.sort(key=lambda item: (item.published_at or "", item.id), reverse=True)
    return items, status
