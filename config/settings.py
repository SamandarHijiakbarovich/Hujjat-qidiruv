"""Django sozlamalari.

Barcha muhim parametrlar muhit o'zgaruvchilari (env) orqali o'zgartiriladi,
standart qiymatlar esa hech narsa sozlamasdan ishga tushirish uchun yetarli.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).lower() in {"1", "true", "yes", "on"}


SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-change-me-in-production")
DEBUG = env_bool("DJANGO_DEBUG", False)
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "*").split(",")
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o]

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.staticfiles",
    "search.apps.SearchConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    }
]

# Ma'lumotlar (baza + yuklangan PDFlar) bitta papkada: Docker volume uchun qulay.
DATA_DIR = Path(os.environ.get("DATA_DIR", BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATA_DIR / "db.sqlite3",
        "OPTIONS": {
            # WAL: fon indekslash yozayotganda ham qidiruv so'rovlari o'qiy oladi
            "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;",
            "transaction_mode": "IMMEDIATE",
            "timeout": 30,
        },
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LANGUAGE_CODE = "uz"
TIME_ZONE = "Asia/Tashkent"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_ROOT = DATA_DIR / "media"
MEDIA_URL = "/media/"

# Yuklash cheklovlari
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "100"))
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

# ---------------------------------------------------------------------------
# Qidiruv sozlamalari
# ---------------------------------------------------------------------------
SEARCH = {
    # Ochiq manbali ko'p tilli embedding modeli (HuggingFace)
    "MODEL_NAME": os.environ.get("EMBEDDING_MODEL", "intfloat/multilingual-e5-base"),
    "QUERY_PREFIX": os.environ.get("EMBEDDING_QUERY_PREFIX", "query: "),
    "PASSAGE_PREFIX": os.environ.get("EMBEDDING_PASSAGE_PREFIX", "passage: "),
    "BATCH_SIZE": int(os.environ.get("EMBEDDING_BATCH_SIZE", "16")),
    # Bo'lak (chunk) o'lchami, so'zlarda
    "CHUNK_WORDS": int(os.environ.get("CHUNK_WORDS", "110")),
    "CHUNK_OVERLAP": int(os.environ.get("CHUNK_OVERLAP", "30")),
    # Gibrid ball: semantik va leksik (BM25) ulushlari
    "SEMANTIC_WEIGHT": float(os.environ.get("SEMANTIC_WEIGHT", "0.85")),
    # Kosinus o'xshashlikni 0..100% ga o'tkazish chegaralari (README'ga qarang)
    "COS_FLOOR": float(os.environ.get("COS_FLOOR", "0.78")),
    "COS_CEIL": float(os.environ.get("COS_CEIL", "0.88")),
    # Eng yaxshi natija bundan past bo'lsa, UI "ishonchli moslik topilmadi" deb ogohlantiradi
    "LOW_CONFIDENCE": float(os.environ.get("LOW_CONFIDENCE", "0.40")),
    "TOP_K": 10,
    # Skanerlangan sahifalar uchun OCR (Tesseract o'rnatilgan bo'lsa)
    "OCR_ENABLED": env_bool("OCR_ENABLED", True),
    "OCR_LANGUAGES": os.environ.get("OCR_LANGUAGES", "uzb+uzb_cyrl"),
}

# Fon worker: testlarda va manage.py buyruqlarida o'chiriladi (apps.py)
START_WORKER = env_bool("START_WORKER", True)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "simple"}},
    "root": {"handlers": ["console"], "level": os.environ.get("LOG_LEVEL", "INFO")},
}
