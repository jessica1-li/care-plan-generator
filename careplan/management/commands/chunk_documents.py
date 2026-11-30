from pathlib import Path

from django.core.management.base import BaseCommand

from careplan.prompts import BASE_DIR, load_config
from careplan.rag.chunking import build_chunks


class Command(BaseCommand):
    help = "Split documents/*.md into retrieval chunks (data/chunks.jsonl)."

    def handle(self, *args, **opts):
        rag = load_config()["rag"]
        out = BASE_DIR / rag["chunks_path"]
        stats = build_chunks(BASE_DIR / rag["documents_dir"], out, rag["chunking"])
        self.stdout.write(
            f"{stats['documents']} documents -> {stats['chunks']} chunks "
            f"(dropped {stats['dropped_tiny_chunks']} tiny), "
            f"tokens p10/p50/p90/max = {stats['tokens_p10_p50_p90_max']}, "
            f"total ~{stats['total_tokens']:,} tokens\n"
            f"Wrote {out.relative_to(BASE_DIR)} and {out.with_suffix('.manifest.json').relative_to(BASE_DIR)}"
        )
