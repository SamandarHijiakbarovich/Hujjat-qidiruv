import numpy as np
from django.db import models


class Document(models.Model):
    """Yuklangan PDF hujjat va uning indekslash holati."""

    class Status(models.TextChoices):
        PENDING = "pending", "Navbatda"
        PROCESSING = "processing", "Indekslanmoqda"
        READY = "ready", "Qidiruvga tayyor"
        ERROR = "error", "Xatolik"

    name = models.CharField("Fayl nomi", max_length=255)
    file = models.FileField(upload_to="pdfs/")
    sha256 = models.CharField(max_length=64, unique=True)
    size = models.PositiveBigIntegerField(default=0)
    page_count = models.PositiveIntegerField(default=0)
    pages_done = models.PositiveIntegerField(default=0)
    chunk_count = models.PositiveIntegerField(default=0)
    ocr_pages = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True)
    error = models.TextField(blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    indexed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self) -> str:
        return self.name

    @property
    def progress(self) -> int:
        """Indekslash jarayoni foizda (UI dagi progress bar uchun)."""
        if self.status == self.Status.READY:
            return 100
        if not self.page_count:
            return 0
        return min(99, int(100 * self.pages_done / self.page_count))

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "size": self.size,
            "page_count": self.page_count,
            "chunk_count": self.chunk_count,
            "ocr_pages": self.ocr_pages,
            "status": self.status,
            "status_label": self.get_status_display(),
            "progress": self.progress,
            "error": self.error,
            "uploaded_at": self.uploaded_at.isoformat(),
        }


class Chunk(models.Model):
    """Hujjatning bitta sahifasidan olingan matn bo'lagi va uning vektori."""

    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="chunks")
    page = models.PositiveIntegerField("Sahifa (1 dan boshlab)")
    order = models.PositiveIntegerField(default=0)
    text = models.TextField()  # asl matn (natijada ko'rsatiladi)
    norm_text = models.TextField()  # lotinlashtirilgan, normallashtirilgan matn
    embedding = models.BinaryField()  # float32 vektor (L2-normallashtirilgan)

    class Meta:
        ordering = ["document_id", "page", "order"]
        indexes = [models.Index(fields=["document", "page"])]

    def vector(self) -> np.ndarray:
        return np.frombuffer(self.embedding, dtype=np.float32)
