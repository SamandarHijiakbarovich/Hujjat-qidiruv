"""Fon rejimida PDFlarni indekslash.

Alohida navbat serveri (Celery/Redis) talab qilmaslik uchun oddiy
`threading` + `queue` ishlatiladi: bitta ishchi oqim hujjatlarni navbat
bilan qayta ishlaydi. Server qayta ishga tushsa, tugallanmagan hujjatlar
avtomatik qayta navbatga qo'yiladi (resume_unfinished).
"""
from __future__ import annotations

import logging
import queue
import threading

from django.conf import settings
from django.db import close_old_connections, transaction
from django.utils import timezone

from . import embeddings, pdf
from .models import Chunk, Document
from .text import chunk_page, normalize

log = logging.getLogger(__name__)

_queue: "queue.Queue[int]" = queue.Queue()
_thread: threading.Thread | None = None
_thread_lock = threading.Lock()

EMBED_BATCH_CHUNKS = 48  # shuncha bo'lak yig'ilganda vektorlanadi va saqlanadi


class _Deleted(Exception):
    """Hujjat indekslanayotgan paytda foydalanuvchi uni o'chirib yubordi."""


def start() -> None:
    global _thread
    with _thread_lock:
        if _thread and _thread.is_alive():
            return
        _thread = threading.Thread(target=_run, name="indexer", daemon=True)
        _thread.start()
        log.info("Indekslash oqimi ishga tushdi")


def enqueue(document_id: int) -> None:
    start()
    _queue.put(document_id)


def resume_unfinished() -> None:
    ids = list(
        Document.objects.filter(status__in=[Document.Status.PENDING, Document.Status.PROCESSING])
        .order_by("uploaded_at")
        .values_list("id", flat=True)
    )
    Document.objects.filter(id__in=ids).update(status=Document.Status.PENDING, pages_done=0)
    for doc_id in ids:
        enqueue(doc_id)
    if ids:
        log.info("Tugallanmagan %d ta hujjat qayta navbatga qo'yildi", len(ids))


def _run() -> None:
    try:
        resume_unfinished()
    except Exception:  # baza hali migratsiya qilinmagan bo'lishi mumkin
        log.exception("Tugallanmagan hujjatlarni tiklab bo'lmadi")
    finally:
        close_old_connections()
    # Modelni oldindan yuklab qo'yamiz — birinchi qidiruv tez bo'lsin
    try:
        embeddings.get_model()
    except Exception:
        log.exception("Modelni yuklab bo'lmadi")
    while True:
        doc_id = _queue.get()
        try:
            process_document(doc_id)
        except Exception:
            log.exception("Hujjat #%s ni qayta ishlashda kutilmagan xato", doc_id)
        finally:
            close_old_connections()
            _queue.task_done()


def _update(doc_id: int, **fields) -> None:
    if not Document.objects.filter(pk=doc_id).update(**fields):
        raise _Deleted


def process_document(doc_id: int) -> None:
    """PDF -> sahifalar -> bo'laklar -> vektorlar -> bazaga yozish."""
    try:
        doc = Document.objects.get(pk=doc_id)
    except Document.DoesNotExist:
        return
    cfg = settings.SEARCH
    log.info("Indekslash boshlandi: %s", doc.name)
    try:
        total = pdf.page_count(doc.file.path)
        Chunk.objects.filter(document_id=doc_id).delete()
        _update(doc_id, status=Document.Status.PROCESSING, page_count=total,
                pages_done=0, chunk_count=0, ocr_pages=0, error="")

        pending: list = []
        n_chunks = 0
        ocr_pages = 0

        def flush(pages_done: int) -> None:
            nonlocal pending, n_chunks
            if pending:
                norms = [normalize(c.text) for c in pending]
                vecs = embeddings.embed_passages(norms)
                objs = [
                    Chunk(document_id=doc_id, page=c.page, order=c.order, text=c.text,
                          norm_text=n, embedding=v.tobytes())
                    for c, n, v in zip(pending, norms, vecs)
                ]
                with transaction.atomic():
                    _update(doc_id, pages_done=pages_done, chunk_count=n_chunks + len(objs))
                    Chunk.objects.bulk_create(objs, batch_size=500)
                n_chunks += len(objs)
                pending = []
            else:
                _update(doc_id, pages_done=pages_done)

        for page in pdf.iter_pages(doc.file.path, ocr=cfg["OCR_ENABLED"],
                                   ocr_languages=cfg["OCR_LANGUAGES"]):
            ocr_pages += page.ocr
            if page.text:
                pending.extend(chunk_page(page.text, page.number,
                                          max_words=cfg["CHUNK_WORDS"],
                                          overlap_words=cfg["CHUNK_OVERLAP"]))
            if len(pending) >= EMBED_BATCH_CHUNKS:
                flush(page.number)
        flush(total)

        if n_chunks == 0:
            _update(doc_id, status=Document.Status.ERROR, ocr_pages=ocr_pages,
                    error="PDFdan matn topilmadi. Ehtimol, bu skanerlangan hujjat "
                          "va OCR mavjud emas.")
            return
        _update(doc_id, status=Document.Status.READY, ocr_pages=ocr_pages,
                indexed_at=timezone.now())
        log.info("Tayyor: %s (%d sahifa, %d bo'lak)", doc.name, total, n_chunks)
    except _Deleted:
        log.info("Hujjat #%s indekslash vaqtida o'chirildi", doc_id)
        Chunk.objects.filter(document_id=doc_id).delete()
    except Exception as exc:
        log.exception("Indekslashda xato: %s", doc.name)
        Document.objects.filter(pk=doc_id).update(status=Document.Status.ERROR, error=str(exc)[:500])
