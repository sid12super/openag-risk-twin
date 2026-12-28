"""Build backend/data/catalysts.json. No API key. Does not touch the forecast."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from pathlib import Path

from pipeline.catalysts.feeds import collect
from pipeline.catalysts.models import BUCKET_PROTOTYPES, EMBED_MODEL, RawItem
from pipeline.catalysts.rank import SIMILARITY_FLOOR, select_items

logger = logging.getLogger("openag.catalysts")

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "backend" / "data" / "catalysts.json"


def _prototype_pairs() -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for bucket, texts in BUCKET_PROTOTYPES.items():
        for text in texts:
            pairs.append((bucket, text))
    return pairs


def _group_prototypes(
    pairs: Sequence[tuple[str, str]], vectors: Sequence[Sequence[float]]
) -> dict[str, list[list[float]]]:
    grouped: dict[str, list[list[float]]] = {}
    for (bucket, _), vector in zip(pairs, vectors, strict=True):
        grouped.setdefault(bucket, []).append(list(vector))
    return grouped


def overall_status(feed_status: dict[str, str], *, embedder_ok: bool, n_items: int) -> str:
    errors = [name for name, value in feed_status.items() if str(value).startswith("error")]
    if not embedder_ok:
        return "partial" if n_items else "unavailable"
    if errors and len(errors) == len(feed_status):
        return "unavailable"
    if errors:
        return "partial"
    return "ok"


def build_artifact(
    raw_items: Sequence[RawItem],
    feed_status: dict[str, str],
    embedder: Callable[[list[str]], list[list[float]]],
    *,
    now: datetime | None = None,
) -> dict:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    pairs = _prototype_pairs()
    texts = [text for _, text in pairs] + [item.text for item in raw_items]
    embedder_ok = True
    model_name = EMBED_MODEL
    try:
        vectors = embedder(texts)
        if len(vectors) != len(texts):
            raise RuntimeError(
                f"embedder returned {len(vectors)} vectors for {len(texts)} texts"
            )
    except Exception as exc:
        logger.warning("local embedder failed: %s", exc)
        embedder_ok = False
        model_name = "unavailable"
        feed_status = dict(feed_status)
        feed_status["embedder"] = f"error: {type(exc).__name__}: {exc}"[:180]
        verified = [item for item in raw_items if item.verified][:6]
        # Neutral score: the observation was kept because it is measured data,
        # not because a model ranked it.
        items = [item.as_record(item.bucket or "us_brazil_weather", 0.0) for item in verified]
    else:
        proto_count = len(pairs)
        prototypes = _group_prototypes(pairs, vectors[:proto_count])
        item_vectors = vectors[proto_count:]
        items = select_items(raw_items, item_vectors, prototypes)

    return {
        "as_of": moment.date().isoformat(),
        "generated_at": moment.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "status": overall_status(feed_status, embedder_ok=embedder_ok, n_items=len(items)),
        "model": model_name,
        "similarity_floor": SIMILARITY_FLOOR,
        "feed_status": feed_status,
        "items": items,
    }


def write_artifact(payload: dict, path: Path = OUTPUT) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n")
    return path


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    raw_items, feed_status = collect()
    logger.info("collected %s candidates %s", len(raw_items), feed_status)
    from pipeline.catalysts.embed import embed_texts

    payload = build_artifact(raw_items, feed_status, embed_texts)
    path = write_artifact(payload)
    logger.info(
        "wrote %s status=%s items=%s", path, payload["status"], len(payload["items"])
    )


if __name__ == "__main__":
    main()
