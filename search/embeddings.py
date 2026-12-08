"""Embedding modeli: matnni ma'no vektoriga aylantiradi.

Model jarayon (process) ichida bir marta yuklanadi va barcha
so'rovlar/indekslash uchun qayta ishlatiladi.
"""
from __future__ import annotations

import logging
import os
import threading

import numpy as np
from django.conf import settings

log = logging.getLogger(__name__)

_model = None
_lock = threading.Lock()


def get_model():
    global _model
    if _model is None:
        with _lock:
            if _model is None:
                import torch
                from sentence_transformers import SentenceTransformer

                torch.set_num_threads(max(1, os.cpu_count() or 1))
                name = settings.SEARCH["MODEL_NAME"]
                log.info("Embedding modeli yuklanmoqda: %s", name)
                _model = SentenceTransformer(name, device="cpu")
    return _model


def _encode(texts: list[str], batch_size: int) -> np.ndarray:
    vecs = get_model().encode(
        texts,
        batch_size=batch_size,
        normalize_embeddings=True,  # kosinus o'xshashlik = skalyar ko'paytma
        convert_to_numpy=True,
        show_progress_bar=False,
    )
    return vecs.astype(np.float32)


def embed_passages(texts: list[str]) -> np.ndarray:
    prefix = settings.SEARCH["PASSAGE_PREFIX"]
    return _encode([prefix + t for t in texts], settings.SEARCH["BATCH_SIZE"])


def embed_query(text: str) -> np.ndarray:
    prefix = settings.SEARCH["QUERY_PREFIX"]
    return _encode([prefix + text], 1)[0]
