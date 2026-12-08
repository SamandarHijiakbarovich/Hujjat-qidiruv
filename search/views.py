import hashlib
import logging
import time
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET, require_POST

from . import worker
from .index import index as search_index
from .models import Document
from .pdf import is_valid_pdf

log = logging.getLogger(__name__)

MAX_QUERY_CHARS = 500


@require_GET
def home(request):
    return render(request, "search/index.html", {
        "documents": Document.objects.all(),
        "max_upload_mb": settings.MAX_UPLOAD_MB,
        "model_name": settings.SEARCH["MODEL_NAME"],
    })


@require_GET
def document_list(request):
    docs = [d.to_dict() for d in Document.objects.all()]
    return JsonResponse({"documents": docs})


def _sha256(uploaded) -> str:
    h = hashlib.sha256()
    for part in uploaded.chunks():
        h.update(part)
    uploaded.seek(0)
    return h.hexdigest()


@require_POST
def document_upload(request):
    files = request.FILES.getlist("files")
    if not files:
        return JsonResponse({"created": [], "errors": ["Fayl tanlanmagan"]}, status=400)

    created, errors = [], []
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    for f in files:
        name = Path(f.name).name
        if not name.lower().endswith(".pdf"):
            errors.append(f"{name}: faqat PDF fayllar qabul qilinadi")
            continue
        if f.size > max_bytes:
            errors.append(f"{name}: hajmi {settings.MAX_UPLOAD_MB} MB dan katta")
            continue
        if f.read(5) != b"%PDF-":
            errors.append(f"{name}: fayl PDF emas")
            continue
        f.seek(0)
        digest = _sha256(f)
        existing = Document.objects.filter(sha256=digest).first()
        if existing:
            errors.append(f"{name}: bu fayl allaqachon yuklangan ({existing.name})")
            continue

        doc = Document.objects.create(name=name, file=f, sha256=digest, size=f.size)
        ok, reason = is_valid_pdf(doc.file.path)
        if not ok:
            doc.file.delete(save=False)
            doc.delete()
            errors.append(f"{name}: {reason}")
            continue
        worker.enqueue(doc.id)
        created.append(doc.to_dict())
        log.info("Yuklandi: %s (%d bayt)", name, f.size)

    status = 201 if created else 400
    return JsonResponse({"created": created, "errors": errors}, status=status)


@require_POST
def document_delete(request, pk: int):
    doc = get_object_or_404(Document, pk=pk)
    doc.file.delete(save=False)
    doc.delete()  # bo'laklar CASCADE bilan o'chadi
    search_index.invalidate()
    return JsonResponse({"deleted": pk})


@require_POST
def document_reindex(request, pk: int):
    doc = get_object_or_404(Document, pk=pk)
    Document.objects.filter(pk=pk).update(status=Document.Status.PENDING, pages_done=0, error="")
    worker.enqueue(doc.id)
    return JsonResponse({"queued": pk})


@require_GET
def document_file(request, pk: int):
    doc = get_object_or_404(Document, pk=pk)
    try:
        fh = doc.file.open("rb")
    except FileNotFoundError:
        raise Http404("Fayl topilmadi")
    # inline: brauzer PDFni o'zida ochadi, #page=N bilan kerakli sahifaga o'tadi
    return FileResponse(fh, content_type="application/pdf", filename=doc.name, as_attachment=False)


@require_GET
def search_api(request):
    query = (request.GET.get("q") or "").strip()
    if not query:
        return JsonResponse({"error": "Qidiruv matnini kiriting"}, status=400)
    if len(query) > MAX_QUERY_CHARS:
        return JsonResponse({"error": f"So'rov {MAX_QUERY_CHARS} belgidan oshmasligi kerak"}, status=400)
    try:
        doc_ids = [int(x) for x in request.GET.getlist("doc") if x]
    except ValueError:
        return JsonResponse({"error": "Noto'g'ri hujjat identifikatori"}, status=400)

    t0 = time.perf_counter()
    results = search_index.search(query, document_ids=doc_ids or None)
    took = (time.perf_counter() - t0) * 1000
    ready = Document.objects.filter(status=Document.Status.READY).count()
    low_conf = bool(results) and results[0].score < settings.SEARCH["LOW_CONFIDENCE"]
    return JsonResponse({
        "query": query,
        "took_ms": round(took, 1),
        "ready_documents": ready,
        "low_confidence": low_conf,
        "results": [r.to_dict() for r in results],
    })
