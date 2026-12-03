"""Embed chunks, store them in Chroma, and search them.

    index_chunks()          data/chunks.jsonl -> embeddings -> Chroma (data/chroma/)
    search(query, k=5)      query -> embedding -> k nearest chunks

Embedding model: BAAI/bge-small-en-v1.5 via fastembed (ONNX, runs on CPU,
no API key, no PyTorch). It reads up to 512 tokens, which matches the
chunker's max_tokens, so no chunk gets silently cut off. Passages and queries
are embedded differently (bge adds a "search query" instruction to queries);
fastembed's embed() / query_embed() handle that.

We compute embeddings ourselves and hand Chroma plain vectors (instead of
letting Chroma pick a default model), so the model is explicit, recorded on
the collection, and checked at search time: searching with a different model
than the one used for indexing returns confident-looking garbage.
"""

import json

from careplan.prompts import BASE_DIR, load_config


def _cfg():
    return load_config()["rag"]


_embedder = None


def get_embedder():
    """Load the model once per process (~130 MB, cached under data/models)."""
    global _embedder
    if _embedder is None:
        from fastembed import TextEmbedding

        cfg = _cfg()["embedding"]
        _embedder = TextEmbedding(cfg["model"], cache_dir=str(BASE_DIR / cfg["cache_dir"]))
    return _embedder


def get_client():
    import chromadb
    from chromadb.config import Settings

    path = BASE_DIR / _cfg()["vector_store"]["path"]
    return chromadb.PersistentClient(path=str(path), settings=Settings(anonymized_telemetry=False))


def index_chunks(batch_size=128, log=print):
    """(Re)build the collection from chunks.jsonl. Returns the number of chunks indexed."""
    cfg = _cfg()
    chunks_path = BASE_DIR / cfg["chunks_path"]
    chunks = [json.loads(line) for line in chunks_path.open(encoding="utf-8")]
    manifest = json.loads(chunks_path.with_suffix(".manifest.json").read_text(encoding="utf-8"))

    client = get_client()
    name = cfg["vector_store"]["collection"]
    if name in [c.name for c in client.list_collections()]:
        client.delete_collection(name)  # full rebuild: no stale chunks from an older chunking run
    collection = client.create_collection(
        name=name,
        configuration={"hnsw": {"space": "cosine"}},
        metadata={
            "embedding_model": cfg["embedding"]["model"],
            "chunks_sha256": manifest["documents_sha256"],
            "chunk_target_tokens": manifest["config"]["target_tokens"],
        },
    )

    embedder = get_embedder()
    for start in range(0, len(chunks), batch_size):
        batch = chunks[start:start + batch_size]
        vectors = list(embedder.embed([c["embed_text"] for c in batch], batch_size=32))
        collection.add(
            ids=[c["chunk_id"] for c in batch],
            embeddings=[v.tolist() for v in vectors],
            documents=[c["text"] for c in batch],  # what the LLM will read later
            metadatas=[{
                "source_id": c["source_id"],
                "title": c["title"],
                "section": c["section"],
                "paragraph_ids": ",".join(c["paragraph_ids"]),  # Chroma metadata must be scalar
                "url": c["url"],
                "tokens": c["tokens"],
            } for c in batch],
        )
        log(f"  {min(start + batch_size, len(chunks))}/{len(chunks)} chunks embedded")
    return len(chunks)


def search(query, k=None, source_id=None):
    """Top-k chunks for a query, most similar first.

    Returns a list of dicts: chunk_id, score (cosine similarity, 1 = identical),
    text, source_id, title, section, paragraph_ids (list), url.
    Optional source_id restricts the search to one document.
    """
    cfg = _cfg()
    k = k or cfg["vector_store"]["top_k"]
    collection = get_client().get_collection(cfg["vector_store"]["collection"])

    indexed_with = (collection.metadata or {}).get("embedding_model")
    if indexed_with != cfg["embedding"]["model"]:
        raise RuntimeError(
            f"Index was built with '{indexed_with}' but config.yaml says '{cfg['embedding']['model']}'. "
            "Re-run: python manage.py index_chunks"
        )

    query_vector = next(iter(get_embedder().query_embed([query]))).tolist()
    res = collection.query(
        query_embeddings=[query_vector],
        n_results=k,
        where={"source_id": source_id} if source_id else None,
        include=["documents", "metadatas", "distances"],
    )
    return [
        {
            "chunk_id": cid,
            "score": round(1 - dist, 4),
            "text": doc,
            "source_id": meta["source_id"],
            "title": meta["title"],
            "section": meta["section"],
            "paragraph_ids": meta["paragraph_ids"].split(",") if meta["paragraph_ids"] else [],
            "url": meta["url"],
        }
        for cid, doc, meta, dist in zip(
            res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]
        )
    ]
