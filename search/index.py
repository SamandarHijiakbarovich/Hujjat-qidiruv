"""Xotiradagi qidiruv indeksi va gibrid (semantik + leksik) qidiruv.

Hujjatlar soni kichik (6-7 ta, har biri <=100 sahifa => bir necha ming
bo'lak), shuning uchun barcha vektorlarni bitta numpy matritsaga yuklab,
"brute-force" kosinus o'xshashlik hisoblash eng sodda va aniq yo'l:
5000 x 768 matritsa uchun bu ~1-2 ms.
"""
from __future__ import annotations

import logging
import math
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
from django.conf import settings
from django.db.models import Count, Max, Sum

from . import embeddings
from .models import Chunk, Document
from .text import highlight, normalize, tokenize

log = logging.getLogger(__name__)


@dataclass
class _Snapshot:
    """Indeksning o'zgarmas nusxasi: qurilgandan keyin faqat o'qiladi,
    shuning uchun bir vaqtda bir nechta so'rov xavfsiz ishlatadi."""

    signature: tuple
    matrix: np.ndarray  # (N, D) float32, qatorlar L2-normallashtirilgan
    chunk_doc: np.ndarray  # (N,) hujjat id
    chunk_page: np.ndarray  # (N,) sahifa raqami
    texts: list[str]
    doc_names: dict[int, str]
    postings: dict[str, np.ndarray] = field(default_factory=dict)  # stem -> bo'lak indekslari
    idf: dict[str, float] = field(default_factory=dict)

    @property
    def size(self) -> int:
        return len(self.texts)


@dataclass
class SearchResult:
    document_id: int
    document_name: str
    page: int
    text: str
    snippet_html: str
    score: float  # 0..1
    semantic: float  # 0..1
    lexical: float  # 0..1
    cosine: float  # xom kosinus

    @property
    def percent(self) -> float:
        return round(self.score * 100, 1)

    def to_dict(self) -> dict:
        return {
            "document_id": self.document_id,
            "document_name": self.document_name,
            "page": self.page,
            "text": self.text,
            "snippet_html": self.snippet_html,
            "percent": self.percent,
            "semantic": round(self.semantic * 100, 1),
            "lexical": round(self.lexical * 100, 1),
            "cosine": round(self.cosine, 4),
        }


class SearchIndex:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._snapshot: _Snapshot | None = None

    # -- qurish ------------------------------------------------------------
    @staticmethod
    def _signature() -> tuple:
        """Tayyor hujjatlar to'plami o'zgarganini arzon aniqlash uchun belgi.
        Hujjat qo'shilsa/o'chirilsa/qayta indekslansa — belgi o'zgaradi."""
        agg = Document.objects.filter(status=Document.Status.READY).aggregate(
            n=Count("id"), last=Max("indexed_at"), chunks=Sum("chunk_count"), max_id=Max("id")
        )
        return (agg["n"], agg["last"], agg["chunks"], agg["max_id"])

    def _build(self, signature: tuple) -> _Snapshot:
        t0 = time.perf_counter()
        docs = dict(Document.objects.filter(status=Document.Status.READY).values_list("id", "name"))
        rows = list(
            Chunk.objects.filter(document_id__in=docs.keys())
            .order_by("document_id", "page", "order")
            .values_list("document_id", "page", "text", "norm_text", "embedding")
        )
        if rows:
            matrix = np.vstack([np.frombuffer(r[4], dtype=np.float32) for r in rows])
        else:
            matrix = np.zeros((0, 1), dtype=np.float32)

        # Teskari indeks: har bir so'z asosi qaysi bo'laklarda uchraydi
        post: dict[str, list[int]] = defaultdict(list)
        for i, r in enumerate(rows):
            for term in set(tokenize(r[3], normalized=True)):
                post[term].append(i)
        n = max(1, len(rows))
        postings = {t: np.asarray(ix, dtype=np.int32) for t, ix in post.items()}
        idf = {t: math.log(1 + (n - len(ix) + 0.5) / (len(ix) + 0.5)) for t, ix in post.items()}

        snap = _Snapshot(
            signature=signature,
            matrix=matrix,
            chunk_doc=np.asarray([r[0] for r in rows], dtype=np.int64),
            chunk_page=np.asarray([r[1] for r in rows], dtype=np.int32),
            texts=[r[2] for r in rows],
            doc_names=docs,
            postings=postings,
            idf=idf,
        )
        log.info("Indeks qurildi: %d hujjat, %d bo'lak, %.0f ms",
                 len(docs), snap.size, (time.perf_counter() - t0) * 1000)
        return snap

    def snapshot(self) -> _Snapshot:
        sig = self._signature()
        snap = self._snapshot
        if snap is None or snap.signature != sig:
            with self._lock:
                if self._snapshot is None or self._snapshot.signature != sig:
                    self._snapshot = self._build(sig)
                snap = self._snapshot
        return snap

    def invalidate(self) -> None:
        with self._lock:
            self._snapshot = None

    # -- qidiruv -----------------------------------------------------------
    def search(self, query: str, *, document_ids: list[int] | None = None,
               top_k: int | None = None) -> list[SearchResult]:
        cfg = settings.SEARCH
        top_k = top_k or cfg["TOP_K"]
        norm_query = normalize(query)
        if not norm_query:
            return []
        snap = self.snapshot()
        if snap.size == 0:
            return []

        # 1) Semantik o'xshashlik: kosinus (vektorlar normallashtirilgan)
        qvec = embeddings.embed_query(norm_query)
        cosine = snap.matrix @ qvec
        floor, ceil = cfg["COS_FLOOR"], cfg["COS_CEIL"]
        semantic = np.clip((cosine - floor) / (ceil - floor), 0.0, 1.0)

        # 2) Leksik moslik: so'rovdagi so'z asoslarining IDF bilan
        #    tortilgan qamrovi (0..1). Kam uchraydigan so'zlar og'irroq.
        q_terms = set(tokenize(norm_query, normalized=True))
        lexical = np.zeros(snap.size, dtype=np.float32)
        if q_terms:
            unseen_idf = math.log(1 + snap.size + 0.5)
            total = sum(snap.idf.get(t, unseen_idf) for t in q_terms)
            for t in q_terms:
                ix = snap.postings.get(t)
                if ix is not None:
                    lexical[ix] += snap.idf[t]
            lexical /= total

        # 3) Gibrid ball
        w = cfg["SEMANTIC_WEIGHT"]
        score = w * semantic + (1 - w) * lexical

        if document_ids:
            mask = np.isin(snap.chunk_doc, np.asarray(document_ids))
            score = np.where(mask, score, -1.0)

        # 4) Har bir (hujjat, sahifa) uchun faqat eng yaxshi bo'lak —
        #    natijalar bir sahifaning takrorlaridan iborat bo'lib qolmasin.
        order = np.argsort(-score, kind="stable")
        seen: set[tuple[int, int]] = set()
        results: list[SearchResult] = []
        for i in order:
            if score[i] < 0:
                break
            key = (int(snap.chunk_doc[i]), int(snap.chunk_page[i]))
            if key in seen:
                continue
            seen.add(key)
            text = snap.texts[i]
            results.append(SearchResult(
                document_id=key[0],
                document_name=snap.doc_names.get(key[0], "?"),
                page=key[1],
                text=text,
                snippet_html=highlight(text, q_terms),
                score=float(score[i]),
                semantic=float(semantic[i]),
                lexical=float(lexical[i]),
                cosine=float(cosine[i]),
            ))
            if len(results) >= top_k:
                break
        return results


index = SearchIndex()
