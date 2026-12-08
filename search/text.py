"""O'zbek tili matnini qayta ishlash: normallashtirish, kirill->lotin,
tokenlash, yengil stemming va matnni bo'laklarga (chunk) ajratish.

Bu modul tashqi kutubxonalarga bog'liq emas, shuning uchun alohida
test qilish oson.
"""
from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Normallashtirish
# ---------------------------------------------------------------------------

# o‘, g‘ va tutuq belgisi turli klaviaturalarda turlicha yoziladi:
# ‘ ’ ʻ ʼ ` ´ ′ — barchasini oddiy apostrofga keltiramiz.
_APOSTROPHES = "‘’ʻʼ`´′ʹ՚"
_APOS_TABLE = str.maketrans({ch: "'" for ch in _APOSTROPHES})

_CYR2LAT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ё": "yo", "ж": "j",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n",
    "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f",
    "х": "x", "ц": "s", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "'", "ы": "i",
    "ь": "", "э": "e", "ю": "yu", "я": "ya", "ў": "o'", "қ": "q", "ғ": "g'",
    "ҳ": "h",
}
_CYR_VOWELS = set("аеёиоуэюяў")
_CYR_RE = re.compile(r"[Ѐ-ӿ]")


def has_cyrillic(text: str) -> bool:
    return bool(_CYR_RE.search(text))


def cyr_to_lat(text: str) -> str:
    """O'zbek kirill yozuvini lotin yozuviga o'giradi.

    "е" so'z boshida va unlidan keyin "ye" bo'ladi (ёшлар -> yoshlar,
    иш ҳақи -> ish haqi, ер -> yer).
    """
    if not has_cyrillic(text):
        return text
    out: list[str] = []
    prev = ""
    for ch in text:
        low = ch.lower()
        if low == "е":
            lat = "ye" if (not prev.isalpha() or prev in _CYR_VOWELS or prev == "ъ") else "e"
        elif low == "ц":
            # so'z boshida "s" (цемент -> sement), ichida "ts" (компенсация -> kompensatsiya)
            lat = "ts" if prev.isalpha() else "s"
        else:
            lat = _CYR2LAT.get(low)
        if lat is None:
            out.append(ch)
        else:
            out.append(lat.capitalize() if ch.isupper() and lat else lat)
        prev = low
    return "".join(out)


def normalize(text: str) -> str:
    """Qidiruv uchun yagona ko'rinish: NFC, lotin yozuvi, yagona apostrof,
    ortiqcha bo'shliqlarsiz."""
    text = unicodedata.normalize("NFC", text)
    text = text.translate(_APOS_TABLE)
    text = cyr_to_lat(text)
    # PDFdagi ligaturalar va yumshoq tire
    text = text.replace("­", "").replace("ﬁ", "fi").replace("ﬂ", "fl")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


# ---------------------------------------------------------------------------
# PDF sahifasini tozalash
# ---------------------------------------------------------------------------

_HYPHEN_BREAK = re.compile(r"(\w)-\n(\w)")
# Symbol/Wingdings shriftli formulalar PDFdan "Private Use Area" belgilari
# (U+E000–U+F8FF) bo'lib chiqadi — ular ma'nosiz shovqin
_PRIVATE_USE = re.compile(r"[-]+")
_PAGE_NUMBER_LINE = re.compile(r"^\s*\d{1,4}\s*$", re.MULTILINE)


def line_signature(line: str) -> str:
    """Kolontitulni aniqlash uchun satr "imzosi". Qisqa satrlarda raqamlar
    farqi hisobga olinmaydi ("12-bet" va "13-bet" bir xil imzo), uzun
    satrlar esa aynan takrorlansagina kolontitul hisoblanadi."""
    sig = re.sub(r"\s+", " ", line.strip().lower())
    return re.sub(r"\d+", "#", sig) if len(sig) <= 20 else sig


def find_boilerplate(pages: list[str], min_ratio: float = 0.4, min_pages: int = 5) -> set[str]:
    """Ko'p sahifalarda takrorlanadigan satrlarni (kolontitul, sarlavha,
    "QMMB: ..." kabi) topadi. Ular har bir bo'lakka qo'shilib, qidiruvga
    shovqin qo'shadi."""
    if len(pages) < min_pages:
        return set()
    counts: dict[str, int] = {}
    for page in pages:
        for sig in {line_signature(ln) for ln in page.splitlines() if len(ln.strip()) > 3}:
            counts[sig] = counts.get(sig, 0) + 1
    limit = max(3, int(len(pages) * min_ratio))
    return {sig for sig, n in counts.items() if n >= limit}


def clean_page_text(raw: str, boilerplate: set[str] | None = None) -> str:
    """PDFdan olingan sahifa matnini tozalaydi: kolontitullarni, satr oxiridagi
    bo'g'in ko'chirishlarini va yolg'iz sahifa raqamlarini olib tashlaydi."""
    text = unicodedata.normalize("NFC", raw)
    if boilerplate:
        text = "\n".join(ln for ln in text.splitlines() if line_signature(ln) not in boilerplate)
    text = text.replace("­\n", "").replace("­", "")
    text = _PRIVATE_USE.sub(" ", text)
    text = _HYPHEN_BREAK.sub(r"\1\2", text)
    text = _PAGE_NUMBER_LINE.sub("", text)
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"\s*\n\s*", "\n", text)
    return text.strip()


# ---------------------------------------------------------------------------
# Tokenlash va stemming (BM25 hamda ajratib ko'rsatish uchun)
# ---------------------------------------------------------------------------

_TOKEN_RE = re.compile(r"[a-z0-9']+")

STOPWORDS = frozenset(
    """
    va bilan uchun bu u ular ham esa yoki lekin ammo biroq agar chunki
    shu ushbu bo'yicha kabi qadar sari orqali haqida tomonidan uning
    ularning bizning men sen biz siz o'z hamda yana faqat har bir hech
    qanday qanaqa nima nimalar qaysi qachon qayerda qayer qancha nechta
    necha kim kimlar nega nima uchun qilib edi ekan emas bor yo'q mi
    da dan ga ni ning the of
    """.split()
)

# Qo'shimchalar: uzunroqlari avval tekshiriladi. Ro'yxat ataylab qisqa —
# maqsad aniq morfologik tahlil emas, "maoshi/maoshni/maoshga" kabi
# shakllarni bitta asosga keltirish.
_SUFFIXES = sorted(
    """
    larning laridan larida lariga larini lardan larda larga larni lari lar
    ning dagi dan tan ga ka qa da ta ni
    imiz ingiz miz ngiz im ing si i
    lik liq chilik chi siz li gan kan qan yotgan moqda moq ish uv v
    adi aydi ydi di ib b ar
    """.split(),
    key=len,
    reverse=True,
)
_MIN_STEM = 3


def stem(token: str) -> str:
    """Juda yengil o'zbekcha stemmer: so'z oxiridan bir nechta qo'shimchani
    kesadi, asos kamida 3 harf qolishi shart."""
    word = token.strip("'")
    for _ in range(3):  # ketma-ket qo'shimchalar: ish+chi+lar+ning
        for suf in _SUFFIXES:
            if word.endswith(suf) and len(word) - len(suf) >= _MIN_STEM:
                word = word[: -len(suf)]
                break
        else:
            break
    return word


def tokenize(text: str, *, normalized: bool = False) -> list[str]:
    """Matnni BM25 uchun stem qilingan tokenlarga ajratadi."""
    if not normalized:
        text = normalize(text)
    tokens = _TOKEN_RE.findall(text.lower())
    return [stem(t) for t in tokens if t.strip("'") and t not in STOPWORDS and len(t) > 1]


# ---------------------------------------------------------------------------
# Bo'laklarga ajratish
# ---------------------------------------------------------------------------

_SENT_SPLIT = re.compile(r"(?<=[.!?;:])\s+(?=[A-ZА-ЯЎҚҒҲ0-9«\"(])|\n(?=[A-ZА-ЯЎҚҒҲ0-9•\-–])")


@dataclass(frozen=True)
class Chunk:
    page: int
    order: int
    text: str


def split_sentences(text: str) -> list[str]:
    parts = _SENT_SPLIT.split(text)
    return [re.sub(r"\s+", " ", p).strip() for p in parts if p and p.strip()]


def chunk_page(text: str, page: int, *, max_words: int = 110,
               overlap_words: int = 30, min_words: int = 8) -> list[Chunk]:
    """Bitta sahifa matnini gaplar chegarasida ~max_words so'zli,
    bir-birini qisman qoplaydigan bo'laklarga ajratadi.

    Bo'laklar sahifa chegarasidan o'tmaydi — natijada sahifa raqami
    har doim aniq bo'ladi.
    """
    sentences = split_sentences(text)
    # Juda uzun "gap"larni (jadval, ro'yxat) so'z bo'yicha bo'lamiz
    pieces: list[list[str]] = []
    for s in sentences:
        words = s.split()
        for i in range(0, len(words), max_words):
            pieces.append(words[i : i + max_words])

    texts: list[str] = []
    current: list[str] = []
    fresh = 0  # joriy bo'lakdagi qoplama bo'lmagan (yangi) so'zlar soni
    for words in pieces:
        if fresh and len(current) + len(words) > max_words:
            texts.append(" ".join(current))
            current = current[-overlap_words:] if overlap_words else []
            fresh = 0
        current = current + words
        fresh += len(words)
    if fresh:
        if texts and fresh < min_words:
            # Oxirgi juda qisqa qoldiqni oldingi bo'lakka qo'shib yuboramiz
            texts[-1] = texts[-1] + " " + " ".join(current[-fresh:])
        else:
            texts.append(" ".join(current))
    return [Chunk(page, i, t) for i, t in enumerate(texts)]


# ---------------------------------------------------------------------------
# Natija parchasida so'rov so'zlarini ajratib ko'rsatish
# ---------------------------------------------------------------------------

_WORD_RE = re.compile(r"[\wЀ-ӿ'‘’ʻʼ`]+|[^\wЀ-ӿ'‘’ʻʼ`]+")


def highlight(text: str, query_stems: set[str]) -> str:
    """Parchani HTML-xavfsiz qilib, so'rovdagi so'zlar bilan bir xil
    asosga ega so'zlarni <mark> bilan o'raydi."""
    if not query_stems:
        return html.escape(text)
    out: list[str] = []
    for part in _WORD_RE.findall(text):
        esc = html.escape(part)
        if part[:1].isalnum():
            norm = normalize(part).lower()
            toks = _TOKEN_RE.findall(norm)
            if toks and any(stem(t) in query_stems for t in toks if t not in STOPWORDS):
                out.append(f"<mark>{esc}</mark>")
                continue
        out.append(esc)
    return "".join(out)
