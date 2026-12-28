"""Shared catalyst records and the fixed corn-driver buckets."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

BUCKETS = (
    "us_brazil_weather",
    "tariffs_trade",
    "ag_biofuel_policy",
    "exports_wasde",
    "macro_geopolitics",
)

# Passage-style prototypes for BAAI/bge-small-en-v1.5. Headlines and these
# strings are embedded the same way (no query prefix) and compared by cosine.
BUCKET_PROTOTYPES: dict[str, tuple[str, ...]] = {
    "us_brazil_weather": (
        "US Corn Belt weather in Iowa, Illinois, and Nebraska: rainfall deficit, "
        "drought stress, soaking rain, a hard freeze, or a heat wave on the corn crop.",
        "Brazil corn weather in Mato Grosso and Parana, including safrinha rainfall, "
        "dryness, and temperature stress during the second-crop season.",
    ),
    "tariffs_trade": (
        "US tariffs, Section 301 duties, safeguards, and retaliatory tariffs that "
        "change corn, ethanol, or soybean export access.",
        "US Trade Representative action on agricultural tariffs, trade barriers, "
        "or export access for corn and other grains.",
    ),
    "ag_biofuel_policy": (
        "USDA farm bill, commodity programs, ARC, PLC, and federal rules that "
        "change the corn safety net or farm payments.",
        "EPA Renewable Fuel Standard, RFS blending mandates, ethanol, renewable "
        "diesel, and biofuel volumes that change corn demand.",
    ),
    "exports_wasde": (
        "USDA WASDE corn balance sheet: production, exports, ending stocks, "
        "stocks-to-use, and demand revisions.",
        "US corn export sales and shipments, and competition from Brazil or "
        "Argentina in the world corn market.",
    ),
    "macro_geopolitics": (
        "US dollar, crude oil, interest rates, ocean freight, and geopolitical "
        "shocks that move corn through currency, energy, or trade routes.",
        "Macro and geopolitical risk for grain markets, including sanctions, "
        "conflict, and energy prices tied to ethanol.",
    ),
}

EMBED_MODEL = "BAAI/bge-small-en-v1.5"


def stable_id(*parts: str) -> str:
    raw = "\n".join(part.strip() for part in parts)
    return hashlib.sha1(raw.encode()).hexdigest()[:12]


@dataclass(frozen=True)
class RawItem:
    """One candidate before the local similarity filter."""

    id: str
    title: str
    source: str
    url: str
    published_at: str | None
    snippet: str
    verified: bool = False
    bucket: str | None = None

    @property
    def text(self) -> str:
        snippet = self.snippet.strip()
        if snippet:
            return f"{self.title}. {snippet}"
        return self.title

    def as_record(self, bucket: str, similarity: float) -> dict:
        clipped = max(-1.0, min(1.0, round(float(similarity), 4)))
        return {
            "id": self.id,
            "title": self.title,
            "source": self.source,
            "url": self.url,
            "published_at": self.published_at,
            "bucket": bucket,
            "similarity": clipped,
            "snippet": self.snippet,
        }
