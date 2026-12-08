"""PDFdan sahifama-sahifa matn ajratib olish (PyMuPDF)."""
from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass

import pymupdf

from .text import clean_page_text, find_boilerplate

log = logging.getLogger(__name__)

# Sahifada shundan kam belgi bo'lsa, u "matnsiz" (skanerlangan) hisoblanadi
MIN_TEXT_CHARS = 25


@dataclass
class PageText:
    number: int  # 1 dan boshlanadi
    text: str
    ocr: bool = False


def page_count(path: str) -> int:
    with pymupdf.open(path) as doc:
        return doc.page_count


def is_valid_pdf(path: str) -> tuple[bool, str]:
    try:
        with pymupdf.open(path) as doc:
            if not doc.is_pdf:
                return False, "Fayl PDF formatida emas"
            if doc.needs_pass:
                return False, "PDF parol bilan himoyalangan"
            if doc.page_count == 0:
                return False, "PDFda sahifa yo'q"
        return True, ""
    except Exception as exc:  # buzilgan fayl
        return False, f"PDFni ochib bo'lmadi: {exc}"


_ocr_available = True  # Tesseract topilmasa birinchi urinishdan keyin o'chadi


def _ocr_text(page: pymupdf.Page, languages: str) -> str:
    """Tesseract orqali sahifani tanish. Tesseract o'rnatilmagan bo'lsa
    bo'sh qator qaytaradi."""
    global _ocr_available
    if not _ocr_available:
        return ""
    try:
        tp = page.get_textpage_ocr(language=languages, dpi=200, full=True)
        return page.get_text(textpage=tp)
    except Exception as exc:
        msg = str(exc)
        if "tessdata" in msg.lower() or "not installed" in msg.lower():
            _ocr_available = False
            log.warning("Tesseract topilmadi, OCR o'chirildi: %s", msg)
        else:
            log.warning("OCR ishlamadi (sahifa %s): %s", page.number + 1, msg)
        return ""


def iter_pages(path: str, *, ocr: bool = False, ocr_languages: str = "uzb") -> Iterator[PageText]:
    """Har bir sahifa uchun tozalangan matnni qaytaradi.

    Matn qatlami bo'lmagan (skanerlangan) sahifalar uchun, ruxsat berilgan
    bo'lsa, OCR qilinadi.
    """
    with pymupdf.open(path) as doc:
        # 1-o'tish: xom matn (tez). Kolontitullarni aniqlash uchun barcha
        # sahifalar kerak bo'ladi.
        raws = [page.get_text("text", sort=True) for page in doc]
        boilerplate = find_boilerplate(raws)
        if boilerplate:
            log.info("%s: %d ta takrorlanuvchi satr (kolontitul) olib tashlanadi", path, len(boilerplate))
        # 2-o'tish: OCR (kerak bo'lsa) va tozalash
        for page, raw in zip(doc, raws):
            used_ocr = False
            if ocr and len(raw.strip()) < MIN_TEXT_CHARS and page.get_images():
                ocr_raw = _ocr_text(page, ocr_languages)
                if len(ocr_raw.strip()) > len(raw.strip()):
                    raw, used_ocr = ocr_raw, True
            yield PageText(page.number + 1, clean_page_text(raw, boilerplate), used_ocr)
