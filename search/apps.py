import logging
import os
import sys

from django.apps import AppConfig
from django.conf import settings

log = logging.getLogger(__name__)


def _is_server_process() -> bool:
    """Worker faqat haqiqiy web-server jarayonida ishga tushsin
    (migrate, test, shell kabi buyruqlarda emas)."""
    argv0 = os.path.basename(sys.argv[0]) if sys.argv else ""
    if "gunicorn" in argv0:
        return True
    if len(sys.argv) > 1 and sys.argv[1] == "runserver":
        # autoreloader ikki jarayon ochadi — faqat ichki (RUN_MAIN) jarayonda
        return os.environ.get("RUN_MAIN") == "true" or "--noreload" in sys.argv
    return False


class SearchConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "search"
    verbose_name = "Hujjatlar ichidan qidiruv"

    def ready(self):
        if not (settings.START_WORKER and _is_server_process()):
            return
        from . import worker

        # Oqim o'zi ishga tushgach tugallanmagan hujjatlarni navbatga qo'yadi
        worker.start()
