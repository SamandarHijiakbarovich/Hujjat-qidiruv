from django.core.management.base import BaseCommand

from search import embeddings


class Command(BaseCommand):
    help = "Embedding modelini oldindan yuklab, keshga saqlaydi (Docker build vaqtida ishlatiladi)."

    def handle(self, *args, **options):
        vec = embeddings.embed_query("sinov")
        self.stdout.write(self.style.SUCCESS(f"Model tayyor, vektor o'lchami: {vec.shape[0]}"))
