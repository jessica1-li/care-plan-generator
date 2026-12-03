import textwrap

from django.core.management.base import BaseCommand

from careplan.rag.store import search


class Command(BaseCommand):
    help = 'Search the knowledge base: python manage.py search_chunks "metformin eGFR" -k 5'

    def add_arguments(self, parser):
        parser.add_argument("query")
        parser.add_argument("-k", type=int, default=None)
        parser.add_argument("--source", default=None, help="limit to one source_id, e.g. S01")

    def handle(self, *args, **opts):
        for i, r in enumerate(search(opts["query"], opts["k"], opts["source"]), 1):
            self.stdout.write(f"\n#{i}  score {r['score']}  {r['chunk_id']}  [{r['source_id']}] {r['title'][:70]}")
            self.stdout.write(f"    section: {r['section'][:100]}")
            self.stdout.write(textwrap.indent(textwrap.shorten(r["text"], 300), "    "))
