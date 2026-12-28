"""Bucket, drop, and deduplicate catalyst candidates.

The similarity floor is the gate that removes headlines with no corn driver
(sports, celebrity, unrelated farm copy). Verified weather and drought
observations skip that gate and keep their assigned bucket. They are still
scored so the artifact records a cosine.
"""

from __future__ import annotations

from collections.abc import Sequence

from pipeline.catalysts.models import BUCKETS, RawItem

# Tuned on live BAAI/bge-small-en-v1.5 passage embeddings (Dec 2026 pull).
# Sports, celebrity, and Friday-night football headlines topped out at 0.41–0.50.
# Corn, ethanol, farm-bill, and Brazil-weather headlines cleared the mid-0.60s.
# A bucket margin was tried and dropped real multi-driver corn headlines whose
# top two scores differed by ~0.01, so the gate is the floor alone.
SIMILARITY_FLOOR = 0.55
BUCKET_MARGIN = 0.0
DEDUP_THRESHOLD = 0.88
MAX_ITEMS = 12
MAX_VERIFIED = 6


def cosine(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    dot = 0.0
    left_norm = 0.0
    right_norm = 0.0
    for x_val, y_val in zip(left, right, strict=True):
        dot += x_val * y_val
        left_norm += x_val * x_val
        right_norm += y_val * y_val
    if left_norm <= 0.0 or right_norm <= 0.0:
        return 0.0
    return dot / ((left_norm**0.5) * (right_norm**0.5))


def bucket_scores(
    vector: Sequence[float], prototypes: dict[str, Sequence[Sequence[float]]]
) -> dict[str, float]:
    scores: dict[str, float] = {}
    for bucket in BUCKETS:
        vectors = prototypes.get(bucket) or []
        if not vectors:
            scores[bucket] = -1.0
            continue
        scores[bucket] = max(cosine(vector, prototype) for prototype in vectors)
    return scores


def assign_bucket(
    vector: Sequence[float],
    prototypes: dict[str, Sequence[Sequence[float]]],
    *,
    floor: float = SIMILARITY_FLOOR,
    margin: float = BUCKET_MARGIN,
) -> tuple[str, float] | None:
    """Return the winning bucket, or None when the item fails the floor."""
    scores = bucket_scores(vector, prototypes)
    ordered = sorted(scores.items(), key=lambda pair: pair[1], reverse=True)
    bucket, best = ordered[0]
    runner_up = ordered[1][1] if len(ordered) > 1 else -1.0
    if best < floor or best < runner_up + margin:
        return None
    return bucket, best


def _similarity_to(
    vector: Sequence[float],
    prototypes: dict[str, Sequence[Sequence[float]]],
    bucket: str,
) -> float:
    vectors = prototypes.get(bucket) or []
    if not vectors:
        return 0.0
    return max(cosine(vector, prototype) for prototype in vectors)


def dedup(
    ranked: list[tuple[RawItem, str, float, Sequence[float]]],
    *,
    threshold: float = DEDUP_THRESHOLD,
) -> list[tuple[RawItem, str, float, Sequence[float]]]:
    """Greedy near-duplicate drop. Higher similarity wins the tie."""
    ordered = sorted(ranked, key=lambda row: (-row[2], row[0].published_at or "", row[0].id))
    kept: list[tuple[RawItem, str, float, Sequence[float]]] = []
    for row in ordered:
        vector = row[3]
        if any(cosine(vector, previous[3]) >= threshold for previous in kept):
            continue
        kept.append(row)
    return kept


def select_items(
    items: Sequence[RawItem],
    vectors: Sequence[Sequence[float]],
    prototypes: dict[str, Sequence[Sequence[float]]],
    *,
    floor: float = SIMILARITY_FLOOR,
    margin: float = BUCKET_MARGIN,
    dedup_threshold: float = DEDUP_THRESHOLD,
    limit: int = MAX_ITEMS,
    verified_limit: int = MAX_VERIFIED,
) -> list[dict]:
    """Score, drop unrelated headlines, dedup, and keep a compact top list."""
    if len(items) != len(vectors):
        raise ValueError(f"item/vector length mismatch: {len(items)} vs {len(vectors)}")

    scored: list[tuple[RawItem, str, float, Sequence[float]]] = []
    for item, vector in zip(items, vectors, strict=True):
        if item.verified:
            bucket = item.bucket or "us_brazil_weather"
            similarity = _similarity_to(vector, prototypes, bucket)
            scored.append((item, bucket, similarity, vector))
            continue
        assigned = assign_bucket(vector, prototypes, floor=floor, margin=margin)
        if assigned is None:
            continue
        bucket, similarity = assigned
        scored.append((item, bucket, similarity, vector))

    unique = dedup(scored, threshold=dedup_threshold)
    verified = [row for row in unique if row[0].verified]
    rest = [row for row in unique if not row[0].verified]
    verified.sort(key=lambda row: (-row[2], row[0].published_at or "", row[0].id))
    rest.sort(key=lambda row: (-row[2], row[0].published_at or "", row[0].id))
    chosen = verified[:verified_limit] + rest
    chosen = chosen[:limit]
    chosen.sort(key=lambda row: (-row[2], row[0].published_at or "", row[0].id))
    return [item.as_record(bucket, similarity) for item, bucket, similarity, _ in chosen]
