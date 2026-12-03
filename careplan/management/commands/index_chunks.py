import time

from django.core.management.base import BaseCommand

from careplan.rag.store import index_chunks


class Command(BaseCommand):
    help = "Embed data/chunks.jsonl and (re)build the Chroma collection."

    def handle(self, *args, **opts):
        t = time.time()
        n = index_chunks(log=self.stdout.write)
        self.stdout.write(f"Indexed {n} chunks in {time.time() - t:.0f}s")
