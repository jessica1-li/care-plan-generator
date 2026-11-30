"""Split the course documents (documents/*.md) into retrieval chunks.

The documents share one format, and the chunker relies on it:

    # Title
    Source ID: E10342566            <- metadata lines, up to the first "## " or "[ID:p"
    DOI: ... / Original: ... / First publication: ...
    ## Section / Subsection         <- breadcrumb of the current section
    [E10342566:p0001] Paragraph...  <- one block = one paragraph (blank-line separated)
    [E10342566:p0018] Table 1       <- tables are blocks too: caption + "| a | b |" rows
    | Domain | Round 1 |

Strategy (structure-aware, not fixed-width):
  1. Never cut a paragraph unless it alone is larger than max_tokens.
  2. Pack whole paragraphs until target_tokens; never cross a section boundary.
  3. Overlap: the next chunk starts with the last ~overlap_tokens of the previous
     one (whole sentences), only within the same section.
  4. Oversized paragraphs are split by sentence; oversized tables by row, with the
     caption + header row repeated in every piece so each piece stands alone.
  5. Back-matter sections (references, funding, author lists...) are skipped.
  6. Paragraph IDs stay in the text, so the LLM can cite [S01:p0004] and you can
     check whether a cited ID was actually retrieved.

Token counts are approximated as len(text) / 4, which is close enough for English
prose and avoids a tokenizer dependency.
"""

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

PARA_RE = re.compile(r"^\[([A-Za-z0-9]+):(p\d+)\]\s*")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\[(“\"])")
META_KEYS = {"Source ID": "source_id", "DOI": "doi", "Original": "url", "First publication": "published"}


def approx_tokens(text):
    return max(1, len(text) // 4)


@dataclass
class Chunk:
    chunk_id: str        # "<source_id>-c0007"
    source_id: str
    title: str
    section: str         # breadcrumb, e.g. "3. Results / 3.5 Management / Statins"
    paragraph_ids: list  # e.g. ["E10342566:p0031", "E10342566:p0032"]
    text: str            # what the LLM will read (paragraph IDs included)
    embed_text: str      # text + title/section header: what gets embedded
    tokens: int
    doi: str = ""
    url: str = ""
    published: str = ""
    file: str = ""


@dataclass
class Block:
    para_id: str  # "" if the block has no [ID:pNNNN] marker
    text: str


@dataclass
class Section:
    path: str
    blocks: list = field(default_factory=list)


# ---------- parsing ----------

def parse_document(path):
    """-> (metadata dict, list[Section]) for one markdown file."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    meta = {"title": "", "source_id": Path(path).stem.split("-")[0], "doi": "", "url": "", "published": ""}
    sections = [Section(path="(front)")]
    buf = []

    def flush():
        if buf:
            text = "\n".join(buf).strip()
            m = PARA_RE.match(text)
            sections[-1].blocks.append(Block(para_id=f"{m.group(1)}:{m.group(2)}" if m else "", text=text))
            buf.clear()

    for line in lines:
        if line.startswith("# ") and not meta["title"]:
            meta["title"] = line[2:].strip()
            continue
        if line.startswith("## "):
            flush()
            sections.append(Section(path=line[3:].strip()))
            continue
        key = line.split(":", 1)[0]
        if key in META_KEYS and not PARA_RE.match(line) and len(sections) == 1 and not sections[0].blocks:
            meta[META_KEYS[key]] = line.split(":", 1)[1].strip()
            continue
        if line.startswith(("Authors:", "License:", "Text transformation:", "Downloaded snapshot:")) and len(sections) == 1:
            continue
        if not line.strip():
            flush()
        else:
            buf.append(line)
    flush()
    return meta, [s for s in sections if s.blocks]


# ---------- splitting oversized blocks ----------

def _pack(units, budget, joiner):
    """Greedy-pack string units into pieces of <= budget tokens."""
    pieces, cur = [], []
    for u in units:
        if cur and approx_tokens(joiner.join(cur + [u])) > budget:
            pieces.append(joiner.join(cur))
            cur = []
        cur.append(u)
    if cur:
        pieces.append(joiner.join(cur))
    return pieces


def _hard_split(text, budget):
    """Last resort for a single huge 'sentence' (e.g. a list of 300 investigators)."""
    return _pack(text.split(" "), budget, " ")


def split_block(block, max_tokens):
    """Return a list of Blocks, each <= max_tokens."""
    if approx_tokens(block.text) <= max_tokens:
        return [block]
    lines = block.text.split("\n")
    is_table = any(l.startswith("|") for l in lines)
    marker = f"[{block.para_id}] (cont.) " if block.para_id else ""

    if is_table:
        first_row = next(i for i, l in enumerate(lines) if l.startswith("|"))
        prefix = lines[: first_row + 1]          # caption + header row, repeated in each piece
        body = lines[first_row + 1:]
        if approx_tokens("\n".join(prefix)) > max_tokens // 4:   # huge header: repeat caption only
            prefix, body = lines[:first_row], lines[first_row:]
        if approx_tokens("\n".join(prefix)) > max_tokens // 4:   # huge caption too: repeat nothing
            prefix, body = [], lines
        budget = max_tokens - approx_tokens("\n".join(prefix))
        units = [u for l in body for u in (_hard_split(l, budget) if approx_tokens(l) > budget else [l])]
        pieces = _pack(units, budget, "\n")
        out = ["\n".join(prefix + [p]) for p in pieces]
        out = [out[0]] + [marker + o[len(PARA_RE.match(o).group(0)):] if PARA_RE.match(o) else marker + o for o in out[1:]]
    else:
        body = PARA_RE.sub("", block.text, count=1)
        budget = max_tokens - approx_tokens(marker)
        sentences = SENTENCE_RE.split(body)
        units = [u for s in sentences for u in (_hard_split(s, budget) if approx_tokens(s) > budget else [s])]
        pieces = _pack(units, budget, " ")
        head = f"[{block.para_id}] " if block.para_id else ""
        out = [head + pieces[0]] + [marker + p for p in pieces[1:]]
    return [Block(para_id=block.para_id, text=t) for t in out]


def _tail(text, overlap_tokens):
    """Last whole sentences of text, up to overlap_tokens (may be empty)."""
    if overlap_tokens <= 0 or "\n|" in text:  # don't overlap with table fragments
        return ""
    sentences = SENTENCE_RE.split(PARA_RE.sub("", text.split("\n\n")[-1]))
    tail = []
    for s in reversed(sentences):
        if approx_tokens(" ".join([s] + tail)) > overlap_tokens:
            break
        tail.insert(0, s)
    return " ".join(tail)


# ---------- chunking ----------

def chunk_document(path, cfg):
    meta, sections = parse_document(path)
    target, max_t, overlap, min_t = cfg["target_tokens"], cfg["max_tokens"], cfg["overlap_tokens"], cfg["min_tokens"]
    skip = re.compile(cfg["skip_sections"], re.IGNORECASE)
    chunks, dropped = [], 0

    for sec in sections:
        if sec.path == "(front)" or any(skip.search(part) for part in sec.path.split(" / ")):
            continue
        blocks = [b for blk in sec.blocks for b in split_block(blk, max_t)]
        groups, cur = [], []
        for b in blocks:
            if cur and approx_tokens("\n\n".join(x.text for x in cur + [b])) > target:
                groups.append(cur)
                cur = []
            cur.append(b)
        if cur:
            groups.append(cur)

        prev_text = ""
        for g in groups:
            body = "\n\n".join(b.text for b in g)
            carry = _tail(prev_text, overlap)
            text = f"[...] {carry}\n\n{body}" if carry and approx_tokens(carry + body) <= max_t else body
            prev_text = body
            if approx_tokens(text) < min_t:
                dropped += 1
                continue
            header = f"Document: {meta['title']}\nSection: {sec.path}\n\n"
            chunks.append(Chunk(
                chunk_id=f"{meta['source_id']}-c{len(chunks) + 1:04d}",
                source_id=meta["source_id"],
                title=meta["title"],
                section=sec.path,
                paragraph_ids=sorted({b.para_id for b in g if b.para_id}),
                text=text,
                embed_text=header + text,
                tokens=approx_tokens(text),
                doi=meta["doi"], url=meta["url"], published=meta["published"],
                file=Path(path).name,
            ))
    return chunks, dropped


def build_chunks(docs_dir, out_path, cfg):
    """Chunk every *.md in docs_dir, write JSONL + a manifest. Returns stats dict."""
    files = sorted(Path(docs_dir).glob("*.md"))
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    all_chunks, dropped, digest = [], 0, hashlib.sha256()
    for f in files:
        digest.update(f.read_bytes())
        c, d = chunk_document(f, cfg)
        all_chunks += c
        dropped += d

    with out_path.open("w", encoding="utf-8") as fh:
        for c in all_chunks:
            fh.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")

    sizes = sorted(c.tokens for c in all_chunks)
    pct = lambda p: sizes[min(len(sizes) - 1, int(len(sizes) * p))] if sizes else 0
    stats = {
        "documents": len(files),
        "chunks": len(all_chunks),
        "dropped_tiny_chunks": dropped,
        "tokens_p10_p50_p90_max": [pct(0.1), pct(0.5), pct(0.9), sizes[-1] if sizes else 0],
        "total_tokens": sum(sizes),
        "config": cfg,
        "documents_sha256": digest.hexdigest(),  # rebuild if the corpus changes
    }
    out_path.with_suffix(".manifest.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    return stats
