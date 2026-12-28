"""Local ONNX embeddings. Imported only by the catalyst job, never by the API."""

from __future__ import annotations

import os

from pipeline.catalysts.models import EMBED_MODEL

_model = None


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed with quantized BAAI/bge-small-en-v1.5 via fastembed (no torch)."""
    global _model
    if _model is None:
        from fastembed import TextEmbedding

        cache_dir = os.environ.get("FASTEMBED_CACHE_PATH")
        kwargs: dict = {"model_name": EMBED_MODEL}
        if cache_dir:
            kwargs["cache_dir"] = os.path.expanduser(cache_dir)
        _model = TextEmbedding(**kwargs)
    return [vector.tolist() for vector in _model.embed(texts)]
