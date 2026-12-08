# Hujjatlar ichidan ma'no bo'yicha qidiruv

O'zbek tilidagi PDF kitob va qo'llanmalardan **ma'no jihatidan** eng yaqin joylarni
topadigan Django veb-ilovasi. Foydalanuvchi "ish haqi qanday hisoblanadi" deb yozsa,
matnda aynan shu so'zlar bo'lmasa ham, maoshni hisoblash tartibi yozilgan sahifa topiladi.
Kirill yozuvidagi hujjat lotin yozuvidagi so'rov bilan ham topiladi (va aksincha).

![Qidiruv natijalari](docs/screenshots/02_ish_haqi.png)

## Imkoniyatlar

- Bir vaqtda bir nechta PDF yuklash (drag & drop), yuklash foizi ko'rsatiladi
- Har bir hujjat holati: **Navbatda → Indekslanmoqda (progress %) → Qidiruvga tayyor / Xatolik**
- Hujjatni o'chirish, qayta indekslash; bir xil faylni qayta yuklash bloklanadi (SHA-256)
- Markazdagi qidiruv maydoni → **10 ta eng yaqin natija**: fayl nomi, sahifa raqami,
  matn parchasi (so'rovdagi so'zlar ajratib ko'rsatiladi), o'xshashlik foizi
- Natijani bosganda PDF **aynan o'sha sahifada** ochiladi
- Qo'shimcha:
  - kirill ↔ lotin: so'rov va hujjat qaysi yozuvda bo'lishidan qat'i nazar topiladi
  - `o‘ / o' / oʻ / o’` kabi apostrof turlari bir xil hisoblanadi
  - takrorlanuvchi kolontitullar (har sahifadagi sarlavha/raqam) avtomatik olib tashlanadi
  - skanerlangan sahifalar uchun OCR (Tesseract, `uzb` + `uzb_cyrl`)
  - faqat tanlangan hujjatlar ichida qidirish (filtr)
  - mos joy topilmasa ogohlantirish ("ishonchli moslik topilmadi")
  - oxirgi so'rovlar tarixi, `?q=` orqali natijani havola bilan ulashish
  - JSON API, server qayta ishga tushsa chala indekslash avtomatik davom etadi
- Internet va pullik API kalit **kerak emas**: ochiq manbali model image ichida

---

## 1. Ishga tushirish

Faqat **Docker** (Docker Compose bilan) kerak. Python, kutubxonalar, baza qo'lda o'rnatilmaydi.

```bash
git clone https://github.com/SamandarHijiakbarovich/Hujjat-qidiruv.git hujjat-qidiruv
cd hujjat-qidiruv
docker compose up -d --build
```

Brauzerda: **http://SERVER_IP:8000**

- Birinchi build ~5-10 daqiqa (PyTorch CPU + model ~1.1 GB yuklanadi). Keyingi ishga
  tushirishlar bir zumda. Tayyor konteyner **internetsiz** ishlaydi.
- Ma'lumotlar (SQLite baza + PDFlar) `appdata` Docker volume'da saqlanadi —
  konteyner qayta yaratilsa ham yo'qolmaydi.
- Talab: ~2 GB RAM, ~4 GB disk. GPU shart emas.

Sozlamalar (ixtiyoriy, `.env` fayl yoki muhit o'zgaruvchisi orqali):

| O'zgaruvchi | Standart | Izoh |
|---|---|---|
| `PORT` | `8000` | Tashqi port |
| `DJANGO_SECRET_KEY` | — | Productionda albatta o'zgartiring |
| `DJANGO_ALLOWED_HOSTS` | `*` | Masalan: `qidiruv.example.uz` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | — | HTTPS/reverse proxy ortida: `https://qidiruv.example.uz` |
| `EMBEDDING_MODEL` | `intfloat/multilingual-e5-base` | Build vaqtida beriladi |
| `SEMANTIC_WEIGHT` | `0.85` | Semantik ball ulushi (qolgani — so'z mosligi) |

```bash
docker compose logs -f      # loglar (indekslash jarayoni ko'rinadi)
docker compose down         # to'xtatish (ma'lumotlar saqlanadi)
docker compose down -v      # to'xtatish va barcha ma'lumotlarni o'chirish
```

<details>
<summary>Docker'siz (dasturchi rejimi)</summary>

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver          # http://127.0.0.1:8000
python manage.py test search        # testlar (modelsiz, ~1 soniya)
python manage.py index_documents /path/to/pdfs/   # interfeyssiz indekslash
```
</details>

---

## 2. Tanlangan yondashuv va sabablari

### Umumiy sxema

```
PDF ──PyMuPDF──► sahifalar ──tozalash──► bo'laklar (~110 so'z, 30 so'z qoplama)
                                             │
                              normallashtirish (kirill→lotin, apostrof)
                                             │
                          multilingual-e5-base ──► 768 o'lchamli vektor ──► SQLite
                                                                             │
So'rov ──normallashtirish──► vektor ──┐                    xotirada matritsa ◄┘
                                      ├─► kosinus o'xshashlik (semantik, 85%)
         so'z asoslari (stemming) ────┴─► IDF-vaznli so'z mosligi (leksik, 15%)
                                                   │
                         har sahifadan eng yaxshi bo'lak ──► top-10, kamayish tartibida
```

### Nega shunday?

**Embedding modeli — `intfloat/multilingual-e5-base`.** Masalaning mohiyati — so'zlar
emas, ma'no bo'yicha qidirish, buni faqat matnni vektorga aylantiruvchi neyron model
hal qiladi. Ochiq (MIT litsenziya) ko'p tilli modellarni o'zbekcha savol–paragraf
juftliklarida sinab ko'rdim (10 ta savol, har biriga 10 ta paragrafdan to'g'risini topish):

| Model | To'g'ri 1-o'rinda | MRR | Tezlik (CPU, ms/bo'lak) |
|---|---|---|---|
| paraphrase-multilingual-MiniLM-L12-v2 | 1/10 | 0.36 | 23 |
| multilingual-e5-small | 5/10 | 0.73 | 3 |
| **multilingual-e5-base** | **9/10** | **0.93** | **8** |
| multilingual-e5-large | 9/10 | 0.93 | 48 |
| BAAI/bge-m3 | 9/10 | 0.95 | 147 |

e5-base sifat bo'yicha large va bge-m3 bilan deyarli teng, lekin 6–18 baravar tez
va bir necha baravar kichik (1.1 GB vs 2.2 GB).
100 sahifalik kitob oddiy CPU da ~1 daqiqada indekslanadi.

**Gibrid qidiruv (semantik + leksik).** Neyron model sinonimlarni yaxshi tushunadi
("maosh" ≈ "ish haqi" ≈ "mehnat haqi"), lekin aniq atama, raqam yoki kam uchraydigan
so'z ("QQS", "217-modda") bo'yicha ba'zan adashadi. Shuning uchun ballga so'zlar
mosligi ham qo'shilgan, ammo kichik ulush bilan (15%) — asosiy mezon ma'no.

**O'zbek tiliga moslashtirish.** Hujjatlar ham, so'rov ham bir xil normallashtirishdan
o'tadi: kirill → lotin (Mehnat kodeksi lex.uz da kirillda), barcha apostrof turlari →
`'`. So'z mosligi uchun yengil stemmer qo'shimchalarni kesadi (`maoshlarning` → `maosh`).

**Bo'laklash (chunking).** Sahifa gaplar chegarasida ~110 so'zlik bo'laklarga bo'linadi
(e5 modeli 512 tokengacha qabul qiladi, o'zbek so'zi o'rtacha 2-3 token), qo'shni
bo'laklar 30 so'z qoplanadi — fikr chegarada qolib ketmasligi uchun. Bo'lak **sahifa
chegarasidan o'tmaydi** — natijadagi sahifa raqami doim aniq. Natijalarda har bir
sahifadan faqat eng yaxshi bo'lak ko'rsatiladi, aks holda bir sahifa 3 ta natija
bo'lib top-10 ni egallab olardi.

**Saqlash va qidiruv — SQLite + numpy.** 6-7 hujjat × 100 sahifa ≈ 3-5 ming bo'lak.
Bu hajm uchun alohida vektor baza (FAISS, Qdrant, pgvector) ortiqcha servis bo'lardi.
Vektorlar SQLite'da saqlanadi, qidiruvda bitta matritsaga yuklanadi va barcha bo'laklar
bilan kosinus hisoblanadi (aniq, taxminiy emas). Bu ~5 ms; so'rovning qolgan vaqti
(~50 ms) — so'rovni vektorga aylantirish.

**Fon rejimida indekslash — oddiy thread.** Celery + Redis qo'shimcha 2 servis
talab qiladi; topshiriq sharti — ishga tushirish oddiy bo'lsin. Bitta fon oqimi
hujjatlarni navbat bilan qayta ishlaydi, progressni bazaga yozadi, server qayta ishga
tushsa chala hujjatlarni davom ettiradi.

---

## 3. O'xshashlik foizi qanday hisoblanadi

```
ball = 0.85 × semantik + 0.15 × leksik          foiz = ball × 100
```

**Semantik (0..1).** So'rov va bo'lak vektorlari orasidagi kosinus o'xshashlik
`cos = q · p` (vektorlar uzunligi 1 ga normallashtirilgan). e5 modelida kosinus
amalda tor oraliqda bo'ladi: aloqasiz matnlar ham ~0.78-0.80, juda mos matnlar
~0.86-0.90 oladi. Xom kosinusni foiz qilib ko'rsatish chalg'itadi (aloqasiz matn
"80% o'xshash" bo'lib qoladi). Shuning uchun u chiziqli shkalaga o'tkaziladi:

```
semantik = clip( (cos − 0.78) / (0.88 − 0.78), 0, 1 )
```

0.78 va 0.88 chegaralari test hujjatlarida o'lchangan: mavzuga aloqasiz so'rovlar
("kosmik kemalar qanday uchadi") uchun eng yaxshi natija ≈0.80-0.81, mos natijalar
≈0.84-0.87. Bu o'zgartirish monoton — natijalar tartibini o'zgartirmaydi, faqat
foizni tushunarli qiladi.

**Leksik (0..1).** So'rovdagi so'z asoslaridan qanchasi bo'lakda uchrashi, har bir
so'z **IDF** (kam uchraydigan so'z — muhimroq) bilan tortilgan:

```
leksik = Σ idf(t), t ∈ so'rov ∩ bo'lak  /  Σ idf(t), t ∈ so'rov
```

Stop-so'zlar ("va", "qanday", "uchun"...) hisobga olinmaydi. Natijada har bir
kartochkada ikkala tarkibiy qism ham ko'rsatiladi ("ma'no bo'yicha: X% · so'zlar
mosligi: Y%"), shuning uchun foiz "qora quti" emas.

Agar eng yaxshi natija ham 40% dan past bo'lsa, interfeys "yaqin ma'noli joy
topilmadi" deb ogohlantiradi.

---

## 4. Sinov natijalari

**Sinov hujjatlari** (5 ta PDF, jami ~1 330 sahifa, ~4 000 bo'lak — topshiriqdagi
hajmdan 2 baravar katta):

| Fayl | Manba | Sahifa | Yozuv |
|---|---|---|---|
| mehnat.pdf | O'zR Mehnat kodeksi, [lex.uz](https://lex.uz/docs/6257288) | 298 | **kirill** |
| buxgalteriya_nazariyasi.pdf | Buxgalteriya hisobi nazariyasi, NamDU | 346 | lotin (+ kirill qismlar) |
| moliyaviy_boshqaruv_hisobi.pdf | Moliyaviy va boshqaruv hisobi, TDIU | 286 | lotin |
| statistik_tahlil.pdf | Statistik tahlil, Umarova M.A., TDIU | 122 | lotin |
| statistika_praktikum.pdf | Statistika bo'yicha praktikum, NamDU | 279 | lotin |

Indekslash: 5 ta hujjat oddiy noutbuk CPU sida ~5 daqiqa. Qidiruv javobi: **25–45 ms**.

### So'rov 1 — "ish haqi qanday hisoblanadi"

Topshiriqdagi misol. Matnda "ish haqi" bilan birga "mehnatga haq to'lash", "иш ҳақи"
(kirill) shakllari ham topildi.

| # | Fayl | Sahifa | Foiz | Parcha |
|---|---|---|---|---|
| 1 | moliyaviy_boshqaruv_hisobi.pdf | 150 | 75.5% | Mehnatga haq to'lashning qanday shakl va tizimlarini bilasiz?… |
| 2 | moliyaviy_boshqaruv_hisobi.pdf | 130 | 69.5% | …Mehnatga haq to'lashning shakllari, tizimlarini va miqdorini… |
| 3 | mehnat.pdf (kirill) | 136 | 69.4% | иш берувчининг ўз молиявий аҳволидан қатъи назар… меҳнатга ҳақ тўлаш… |

![ish haqi](docs/screenshots/02_ish_haqi.png)

### So'rov 2 — "ishdan bo'shatilganda qanday kompensatsiya to'lanadi"

Lotin yozuvidagi so'rov — **kirill yozuvidagi** Mehnat kodeksidan topildi (top-10 ning
hammasi `mehnat.pdf`; 140, 160-sahifalarda "компенсация" so'zi kirill shaklida uchraydi).

| # | Fayl | Sahifa | Foiz |
|---|---|---|---|
| 1 | mehnat.pdf | 162 | 64.4% |
| 2 | mehnat.pdf | 140 | 60.7% |
| 3 | mehnat.pdf | 160 | 60.1% |

![kompensatsiya](docs/screenshots/03_kompensatsiya_kirill_hujjat.png)

### So'rov 3 — "ikki ko'rsatkich orasidagi bog'liqlik qanchalik kuchli ekanini aniqlash"

So'rovda "korrelyatsiya" so'zi **yo'q**, lekin 1-natija — Pirson korrelyatsiya
koeffitsientini tushuntiruvchi sahifa (statistik_tahlil.pdf, 65-sahifa, 54.3%).
4-5-o'rinlarda statistika_praktikum.pdf ning 75 va 78-sahifalari (regressiya tenglamasi
va "o'zaro bog'lanishlar kuchini aniqlash usullari" jadvali).

![bog'liqlik](docs/screenshots/04_bogliqlik_korrelyatsiya.png)

### So'rov 4 — "asosiy vositalar eskirishini hisoblash usullari"

Amortizatsiya hisoblash usullari yozilgan sahifalar ikki xil kitobdan topildi:
moliyaviy_boshqaruv_hisobi.pdf 113-sahifa (68.2%), 129-sahifa (67.3%),
buxgalteriya_nazariyasi.pdf 299-sahifa (65.4%).

![asosiy vositalar](docs/screenshots/05_asosiy_vositalar.png)

### So'rov 5 — "homilador ayollarga qanday imtiyozlar berilgan"

Mehnat kodeksining oilaviy majburiyatli shaxslarga kafolatlar bo'limi (kirill):
213-sahifa (66.0%), 216 (60.0%), 212 (51.5%).

![homilador](docs/screenshots/06_homilador_ayollar.png)

### So'rov 6 — kirill yozuvidagi so'rov: "таътил неча кун берилади"

So'rov ham, hujjat ham kirillda — normallashtirishdan keyin bir xil ko'rinishga
keladi. Natijalar — mehnat ta'tillari moddalari (213, 256, 129, 124-sahifalar, 64–67%).

![kirill](docs/screenshots/07_kirill_sorov.png)

### So'rov 7 — mavzuga aloqasiz: "kosmik kemalar qanday uchadi"

Eng yaxshi natija 26.1%, so'z mosligi 0%. Interfeys "yaqin ma'noli joy topilmadi"
deb ogohlantiradi — foiz shkalasi to'g'ri ishlayotganini ko'rsatadi.

![aloqasiz](docs/screenshots/08_aloqasiz_sorov.png)

### So'rov 8 — muvaffaqiyatsiz holat: "mol-mulk qiymatining yil sayin kamayishini hisobga olish"

Bu — amortizatsiyaning boshqacha ifodasi, lekin tizim **topa olmadi** (eng yaxshisi
32.3%, statistika masalalari). So'rovdagi so'zlar ("mol-mulk", "kamayish") hujjatlardagi
atamalar ("asosiy vositalar", "eskirish", "amortizatsiya") bilan umuman kesishmaydi va
model bu bog'lanishni o'zbek tilida ushlay olmadi. Tahlil quyidagi bo'limda.

![muvaffaqiyatsiz](docs/screenshots/09_muvaffaqiyatsiz.png)

### Yuklash va indekslash jarayoni

![yuklash](docs/screenshots/01_yuklash_indekslash.png)

---

## 5. Tizim qaysi holatlarda yaxshi ishlamaydi va qanday yaxshilash mumkin

| Muammo | Sabab | Yechim |
|---|---|---|
| **Umumiy so'zsiz, mavhum qayta ifodalash** (8-so'rov: "mol-mulk qiymatining kamayishi" ≠ "amortizatsiya") | e5 o'zbek tilida kam o'qitilgan; leksik qism ham yordam bera olmaydi | Cross-encoder reranker; soha atamalari sinonim lug'ati ("eskirish = amortizatsiya = qiymat kamayishi"); o'zbekcha savol-javob juftlarida fine-tuning |
| **"Nazorat savollari" sahifalari** yuqoriga chiqadi (1-so'rov, 1-natija) | Savol shaklidagi so'rov savollar ro'yxatiga uslub jihatdan o'xshaydi | Savollar/adabiyotlar ro'yxatini aniqlab, ballini kamaytirish; reranker |
| **Jadval, formula, sxemalar** yomon topiladi | PDFdan matn sifatida ustunlar aralashib chiqadi, formula belgilarining ma'nosi yo'q | `pymupdf4llm` bilan jadvallarni Markdown ko'rinishida ajratish; formulalar uchun alohida izoh |
| **Skanerlangan / sifatsiz PDF** | OCR xatolari (ayniqsa `o'`, `g'` harflari) | Tesseract'ning `uzb` modelini o'qitish yoki zamonaviy OCR (Surya, PaddleOCR) |
| **Juda qisqa so'rov** (1 so'z, masalan "soliq") | Kontekst yo'q, ko'p bo'laklar bir xil darajada mos | Bunday holda leksik ulushini avtomatik oshirish; so'rovni kengaytirish |
| **Aniq iqtibos / raqam** ("217-modda") | Semantik model raqamlarni yaxshi farqlamaydi | Raqam/modda so'rovlari uchun leksik qidiruvni ustun qo'yish yoki BM25 alohida ro'yxat + RRF |
| **Sheva so'zlari, rus tilidan kirgan atamalar**, imlo xatolari | Model o'zbek tilida nisbatan kam o'qitilgan | Sinonimlar lug'ati; o'zbekcha ma'lumotlarda modelni dooqitish (fine-tuning) |
| **Fikr ikki sahifaga bo'linganda** | Bo'lak sahifa chegarasidan o'tmaydi | Sahifa oxiri + keyingi sahifa boshidan qo'shimcha "ko'prik" bo'lak |
| **Foiz absolyut emas** | Kosinus chegaralari (0.78/0.88) shu model va hujjatlarda o'lchangan | Cross-encoder reranker (masalan `bge-reranker-v2-m3`) top-30 ni qayta baholasa, aniqroq tartib va ehtimollikka yaqin foiz beradi — lekin CPU da 1-3 soniya |
| **Katta hajm** (yuzlab hujjat) | Brute-force kosinus va bitta indekslash oqimi | FAISS/HNSW yoki pgvector, Celery bilan parallel indekslash, PostgreSQL |
| **Gunicorn faqat 1 jarayon** | Model va indeks jarayon xotirasida | Alohida embedding servis yoki vektor baza — shunda web jarayonlar ko'paytiriladi |

---

## Loyiha tuzilmasi

```
config/                 Django sozlamalari (barchasi env orqali)
search/
  text.py               normallashtirish, kirill→lotin, stemmer, bo'laklash, highlight
  pdf.py                PDF → sahifa matni, kolontitul tozalash, OCR
  embeddings.py         e5 modeli (bir marta yuklanadi, thread-safe)
  index.py              xotiradagi indeks va gibrid qidiruv, foiz hisoblash
  worker.py             fon rejimida indekslash navbati
  views.py, urls.py     sahifa va JSON API
  models.py             Document, Chunk
  templates/, static/   interfeys (Django template + vanilla JS)
  tests.py              18 ta test (soxta embedding bilan, internetsiz)
  management/commands/  index_documents, preload_model
Dockerfile, docker-compose.yml, docker/entrypoint.sh
```

### API

| So'rov | Javob |
|---|---|
| `GET /api/qidiruv/?q=ish+haqi&doc=1&doc=3` | `{results: [{document_name, page, text, snippet_html, percent, semantic, lexical}], took_ms, low_confidence}` |
| `GET /api/hujjatlar/` | hujjatlar ro'yxati va holati |
| `POST /api/hujjatlar/yuklash/` (multipart `files`) | yaratilganlar va xatolar |
| `POST /api/hujjatlar/<id>/ochirish/` | o'chirish |
| `POST /api/hujjatlar/<id>/qayta-indekslash/` | qayta indekslash |
| `GET /hujjatlar/<id>/fayl/#page=N` | PDFni N-sahifada ochish |
