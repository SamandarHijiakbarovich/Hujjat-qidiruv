"""Testlar. Haqiqiy model o'rniga tez va deterministik "soxta" embedding
ishlatiladi — shuning uchun testlar internet va GPU/CPU yuklamasiz ishlaydi."""
import hashlib
import shutil
import tempfile
from unittest import mock

import numpy as np
import pymupdf
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from . import text as T
from .index import index as search_index
from .models import Chunk, Document
from .worker import process_document


# --------------------------------------------------------------------------- matn
class TextTests(TestCase):
    def test_cyrillic_to_latin(self):
        self.assertEqual(T.cyr_to_lat("Ходимга иш ҳақи тўланади"), "Xodimga ish haqi to'lanadi")
        self.assertEqual(T.cyr_to_lat("ер ва ёшлар"), "yer va yoshlar")
        self.assertEqual(T.cyr_to_lat("Ғалла ва қишлоқ"), "G'alla va qishloq")

    def test_normalize_apostrophes(self):
        for variant in ["o‘quv", "o’quv", "oʻquv", "o`quv", "o'quv"]:
            self.assertEqual(T.normalize(variant), "o'quv")

    def test_stem(self):
        self.assertEqual(T.stem("maoshlarning"), "maosh")
        self.assertEqual(T.stem("hujjatlardan"), "hujjat")
        self.assertEqual(T.stem("ishga"), "ish")  # asos kamida 3 harf
        self.assertEqual(T.stem("da"), "da")

    def test_tokenize_drops_stopwords(self):
        self.assertEqual(T.tokenize("Ish haqi qanday hisoblanadi va kim to'laydi"),
                         ["ish", "haq", "hisoblan", "to'l"])

    def test_cyrillic_ts(self):
        self.assertEqual(T.cyr_to_lat("компенсация ва цемент"), "kompensatsiya va sement")

    def test_boilerplate_removed(self):
        pages = [f"QMMB: 02/22/798/0972-son 29.10.2022-y.\nUshbu sahifada {i}-modda bayon qilingan.\n{i}-bet"
                 for i in range(10)]
        bp = T.find_boilerplate(pages)
        self.assertEqual(T.clean_page_text(pages[3], bp), "Ushbu sahifada 3-modda bayon qilingan.")

    def test_clean_page_joins_hyphenation(self):
        self.assertEqual(T.clean_page_text("hisob-\nlanadi\n12\n"), "hisoblanadi")
        self.assertEqual(T.clean_page_text("a  b"), "a b")

    def test_chunk_page_respects_limits(self):
        sentence = "Bu sinov gapi bo'lib unda roppa-rosa o'nta so'z bor."
        text = " ".join([sentence] * 40)  # ~400 so'z
        chunks = T.chunk_page(text, page=7, max_words=100, overlap_words=20)
        self.assertGreater(len(chunks), 3)
        self.assertTrue(all(c.page == 7 for c in chunks))
        self.assertTrue(all(len(c.text.split()) <= 100 for c in chunks))
        # oxirgi so'zlar yo'qolmasligi kerak
        self.assertTrue(chunks[-1].text.endswith("bor."))

    def test_chunk_short_page(self):
        chunks = T.chunk_page("Qisqa sahifa.", page=1)
        self.assertEqual([c.text for c in chunks], ["Qisqa sahifa."])

    def test_highlight_escapes_html(self):
        out = T.highlight("Maoshlar <b>oshdi</b>", {"maosh"})
        self.assertIn("<mark>Maoshlar</mark>", out)
        self.assertIn("&lt;b&gt;", out)


# --------------------------------------------------------------------------- integratsiya
def fake_encode(texts, batch_size):
    """So'zlar xeshidan qurilgan vektor: umumiy so'zlari ko'p matnlar
    yaqin bo'ladi. Haqiqiy modelga o'xshash, lekin tez."""
    dim = 64
    out = np.zeros((len(texts), dim), dtype=np.float32)
    for i, t in enumerate(texts):
        for tok in T.tokenize(t.split(": ", 1)[-1]):
            h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
            out[i, h % dim] += 1.0
        out[i] += 0.01
        out[i] /= np.linalg.norm(out[i])
    return out


def make_pdf(pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for body in pages:
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(50, 50, 550, 800), body, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


PAGES = [
    "Ta'til tartibi. Xodim har yili kamida yigirma bir kalendar kunlik yillik ta'tilga haqli.",
    "Mehnat haqi. Xodimning oylik maoshi tarif stavkasi va ishlagan vaqtiga qarab hisoblanadi.",
    "Mehnatni muhofaza qilish. Ish beruvchi xavfsiz mehnat sharoitlarini ta'minlashi shart.",
]


@override_settings(SEARCH={
    "MODEL_NAME": "fake", "QUERY_PREFIX": "query: ", "PASSAGE_PREFIX": "passage: ",
    "BATCH_SIZE": 8, "CHUNK_WORDS": 110, "CHUNK_OVERLAP": 30, "SEMANTIC_WEIGHT": 0.85,
    "COS_FLOOR": 0.0, "COS_CEIL": 1.0, "LOW_CONFIDENCE": 0.4, "TOP_K": 10, "OCR_ENABLED": False, "OCR_LANGUAGES": "uzb",
})
class EndToEndTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.overrides = override_settings(MEDIA_ROOT=self.media)
        self.overrides.enable()
        patches = [
            mock.patch("search.embeddings._encode", side_effect=fake_encode),
            # Fon oqimi o'rniga sinxron qayta ishlash
            mock.patch("search.views.worker.enqueue", side_effect=process_document),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        search_index.invalidate()

    def tearDown(self):
        self.overrides.disable()
        shutil.rmtree(self.media, ignore_errors=True)

    def upload(self, name="mehnat.pdf", data=None):
        f = SimpleUploadedFile(name, data or make_pdf(PAGES), content_type="application/pdf")
        return self.client.post(reverse("document_upload"), {"files": [f]})

    def test_upload_index_and_search(self):
        resp = self.upload()
        self.assertEqual(resp.status_code, 201)
        doc = Document.objects.get()
        self.assertEqual(doc.status, Document.Status.READY)
        self.assertEqual(doc.page_count, 3)
        self.assertEqual(Chunk.objects.count(), 3)

        resp = self.client.get(reverse("search"), {"q": "maosh qanday hisoblanadi"})
        data = resp.json()
        self.assertEqual(resp.status_code, 200)
        top = data["results"][0]
        self.assertEqual(top["document_name"], "mehnat.pdf")
        self.assertEqual(top["page"], 2)
        percents = [r["percent"] for r in data["results"]]
        self.assertEqual(percents, sorted(percents, reverse=True))
        self.assertTrue(all(0 <= p <= 100 for p in percents))

    def test_cyrillic_query_matches_latin_text(self):
        self.upload()
        data = self.client.get(reverse("search"), {"q": "йиллик таътил"}).json()
        self.assertEqual(data["results"][0]["page"], 1)

    def test_document_filter(self):
        self.upload("a.pdf")
        self.upload("b.pdf", make_pdf(["Statistik kuzatish va tanlanma usuli haqida."]))
        b = Document.objects.get(name="b.pdf")
        data = self.client.get(reverse("search"), {"q": "maosh", "doc": b.id}).json()
        self.assertTrue(data["results"])
        self.assertTrue(all(r["document_id"] == b.id for r in data["results"]))

    def test_duplicate_and_invalid_uploads(self):
        data = make_pdf(PAGES)
        self.upload(data=data)
        resp = self.upload("nusxa.pdf", data)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("allaqachon", resp.json()["errors"][0])
        resp = self.upload("rasm.pdf", b"not a pdf at all")
        self.assertEqual(resp.status_code, 400)
        resp = self.upload("matn.txt", b"%PDF-1.4")
        self.assertIn("faqat PDF", resp.json()["errors"][0])
        self.assertEqual(Document.objects.count(), 1)

    def test_delete_removes_from_search(self):
        self.upload()
        doc = Document.objects.get()
        self.assertTrue(self.client.get(reverse("search"), {"q": "ta'til"}).json()["results"])
        resp = self.client.post(reverse("document_delete", args=[doc.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Chunk.objects.count(), 0)
        self.assertEqual(self.client.get(reverse("search"), {"q": "ta'til"}).json()["results"], [])

    def test_pdf_without_text_is_error(self):
        blank = pymupdf.open()
        blank.new_page()
        self.upload("bosh.pdf", blank.tobytes())
        doc = Document.objects.get()
        self.assertEqual(doc.status, Document.Status.ERROR)
        self.assertIn("matn topilmadi", doc.error)

    def test_search_validation(self):
        self.assertEqual(self.client.get(reverse("search")).status_code, 400)
        self.assertEqual(self.client.get(reverse("search"), {"q": "x" * 501}).status_code, 400)

    def test_home_page(self):
        resp = self.client.get(reverse("home"))
        self.assertContains(resp, "Qidirish")
