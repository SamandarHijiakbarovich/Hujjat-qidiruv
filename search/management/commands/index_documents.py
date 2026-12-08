from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand, CommandError

from search import worker
from search.models import Document
from search.views import _sha256


class Command(BaseCommand):
    help = (
        "Papkadagi PDFlarni yuklab, sinxron indekslaydi (web-interfeyssiz). "
        "Argumentsiz chaqirilsa, mavjud barcha hujjatlarni qayta indekslaydi."
    )

    def add_arguments(self, parser):
        parser.add_argument("paths", nargs="*", help="PDF fayllar yoki papkalar")

    def handle(self, *args, paths, **options):
        files: list[Path] = []
        for p in map(Path, paths):
            if p.is_dir():
                files.extend(sorted(p.glob("*.pdf")))
            elif p.suffix.lower() == ".pdf" and p.exists():
                files.append(p)
            else:
                raise CommandError(f"PDF topilmadi: {p}")

        ids = []
        for path in files:
            with path.open("rb") as fh:
                django_file = File(fh, name=path.name)
                digest = _sha256(django_file)
                doc = Document.objects.filter(sha256=digest).first()
                if doc is None:
                    doc = Document.objects.create(name=path.name, file=django_file,
                                                  sha256=digest, size=path.stat().st_size)
                    self.stdout.write(f"Qo'shildi: {path.name}")
            ids.append(doc.id)
        if not paths:
            ids = list(Document.objects.values_list("id", flat=True))

        for doc_id in ids:
            worker.process_document(doc_id)
            doc = Document.objects.get(pk=doc_id)
            self.stdout.write(f"{doc.name}: {doc.get_status_display()} "
                              f"({doc.page_count} sahifa, {doc.chunk_count} bo'lak) {doc.error}")
