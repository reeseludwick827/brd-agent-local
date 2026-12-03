"""Retrieval-Augmented Generation store backed by ChromaDB.

Ingests `.md` and `.extracted.txt` files from a source folder (typically
`SDLC_Folder/`), chunks them with markdown-aware splitting, and persists
embeddings to a local ChromaDB collection. Agents use `retrieve()`,
`retrieve_template()`, and `retrieve_examples()` to pull relevant snippets.

Ingestion is idempotent: each file's content hash is stored alongside the
chunks, and subsequent ingests skip unchanged files unless `force=True`.
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional


INCLUDE_EXTENSIONS = {".md", ".txt"}
# Only .txt files that are actual text extractions (produced by SDLC_Folder/_extract_binaries.py)
# are useful. We accept `.extracted.txt` or plain `.txt`.


@dataclass
class Chunk:
    text: str
    source_path: str
    heading_path: str
    doc_kind: str
    score: float = 0.0

    def as_prompt_block(self) -> str:
        src = Path(self.source_path).name
        head = f" — {self.heading_path}" if self.heading_path else ""
        return f"[{src}{head}]\n{self.text}"


@dataclass
class IngestReport:
    files_scanned: int = 0
    files_indexed: int = 0
    files_skipped_unchanged: int = 0
    files_skipped_excluded: int = 0
    chunks_written: int = 0
    errors: list = field(default_factory=list)

    def summary(self) -> str:
        return (
            f"RAG ingest: {self.files_indexed} files indexed, "
            f"{self.chunks_written} chunks, "
            f"{self.files_skipped_unchanged} unchanged, "
            f"{self.files_skipped_excluded} excluded"
        )


def _classify_doc_kind(path: Path) -> str:
    """Rule-based classification. Deterministic so test fixtures are predictable."""
    name = path.name.lower()
    parent = path.parent.name.lower()

    if name.startswith("sdlc_agent_") and name.endswith(".md"):
        return "sdlc_stage_guide"
    if name.startswith("brd_") or "brd_" in name:
        return "example_brd"
    if "kb_architecture" in name or "framework_architecture" in name:
        return "architecture_ref"
    if "specification" in name or name.endswith("-specification.md"):
        return "spec"
    if name.endswith(".pdf") or "research" in parent:
        return "research_paper"
    if "flow-diagrams" in name or "workstream" in name:
        return "architecture_ref"
    if name.endswith(".extracted.txt"):
        return "architecture_ref"
    return "misc"


def _file_hash(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def _split_markdown(text: str, chunk_size: int, overlap: int) -> list[tuple[str, str]]:
    """Return list of (heading_path, chunk_text).

    Splits on `##` / `###` headings first; then packs paragraphs under each
    heading into size-bounded chunks with a small overlap.
    """
    # Normalise line endings
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # Find top-level ## section boundaries. Keep level-1 (#) title as a prefix.
    lines = text.split("\n")
    sections: list[tuple[str, list[str]]] = []
    current_heading = ""
    current_buf: list[str] = []

    for line in lines:
        m = re.match(r"^(#{1,3})\s+(.*)$", line)
        if m and len(m.group(1)) <= 3:
            if current_buf:
                sections.append((current_heading, current_buf))
            current_heading = m.group(2).strip()
            current_buf = []
        else:
            current_buf.append(line)
    if current_buf:
        sections.append((current_heading, current_buf))

    chunks: list[tuple[str, str]] = []
    for heading, buf in sections:
        body = "\n".join(buf).strip()
        if not body:
            continue
        # Pack paragraphs into size-bounded chunks
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
        current = ""
        for p in paragraphs:
            if len(current) + len(p) + 2 <= chunk_size:
                current = (current + "\n\n" + p).strip()
            else:
                if current:
                    chunks.append((heading, current))
                # If a single paragraph exceeds chunk_size, hard-split it
                if len(p) > chunk_size:
                    for i in range(0, len(p), chunk_size - overlap):
                        chunks.append((heading, p[i : i + chunk_size]))
                    current = ""
                else:
                    current = p
        if current:
            chunks.append((heading, current))

    # If no headings produced chunks (e.g. plain .txt with no markdown), fall back to raw splits
    if not chunks and text.strip():
        plain = text.strip()
        for i in range(0, len(plain), chunk_size - overlap):
            chunks.append(("", plain[i : i + chunk_size]))

    return chunks


class RAGStore:
    """ChromaDB-backed vector store for the SDLC knowledge base."""

    def __init__(self, config, logger=None):
        self.config = config
        self.logger = logger
        rag_cfg = getattr(config, "rag", {}) or {}
        self.enabled: bool = bool(rag_cfg.get("enabled", True))
        self.index_path: str = rag_cfg.get("index_path", "./KB/_rag/chroma")
        self.collection_name: str = rag_cfg.get("collection_name", "sdlc_kb")
        self.embedding_provider: str = rag_cfg.get("embedding_provider", "openai")
        self.embedding_model: str = rag_cfg.get("embedding_model", "text-embedding-3-small")
        self.top_k: int = int(rag_cfg.get("top_k", 5))
        self.chunk_size: int = int(rag_cfg.get("chunk_size", 1200))
        self.chunk_overlap: int = int(rag_cfg.get("chunk_overlap", 200))

        self._client = None
        self._collection = None
        self._embedder = None

    # ── Lifecycle ─────────────────────────────────────────────────

    def _ensure_client(self):
        if self._client is not None:
            return
        import chromadb

        Path(self.index_path).mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(path=self.index_path)
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def _get_embedder(self):
        if self._embedder is not None:
            return self._embedder

        if self.embedding_provider == "openai":
            from openai import OpenAI
            from utils.config_loader import get_api_key

            api_key = get_api_key("openai")
            client = OpenAI(api_key=api_key)
            model = self.embedding_model

            def embed(texts: list[str]) -> list[list[float]]:
                resp = client.embeddings.create(model=model, input=texts)
                return [d.embedding for d in resp.data]

            self._embedder = embed

        elif self.embedding_provider == "sentence_transformers":
            from sentence_transformers import SentenceTransformer

            model = SentenceTransformer(self.embedding_model or "all-MiniLM-L6-v2")

            def embed(texts: list[str]) -> list[list[float]]:
                return [list(v) for v in model.encode(texts, convert_to_numpy=True)]

            self._embedder = embed
        else:
            raise ValueError(f"Unknown embedding provider: {self.embedding_provider}")

        return self._embedder

    def _log(self, level: str, msg: str, data: Optional[dict] = None):
        if self.logger is None:
            return
        fn = getattr(self.logger, level, self.logger.info)
        if data is not None:
            fn("rag_store", msg, data)
        else:
            fn("rag_store", msg)

    # ── Status ────────────────────────────────────────────────────

    def is_indexed(self) -> bool:
        """True if the collection has at least one chunk."""
        if not self.enabled:
            return False
        try:
            self._ensure_client()
            return self._collection.count() > 0
        except Exception:
            return False

    def status(self) -> dict:
        """Return a diagnostic dict about the RAG store state.

        Keys: enabled, index_path, exists_on_disk, count, error (if any).
        Unlike `is_indexed()` this surfaces the underlying exception so callers
        can tell "chromadb not installed" apart from "no chunks yet".
        """
        import os
        info = {
            "enabled": self.enabled,
            "index_path": self.index_path,
            "exists_on_disk": os.path.isdir(self.index_path),
            "count": 0,
            "error": None,
        }
        if not self.enabled:
            return info
        try:
            self._ensure_client()
            info["count"] = self._collection.count()
        except Exception as e:
            info["error"] = f"{type(e).__name__}: {e}"
        return info

    # ── Ingestion ─────────────────────────────────────────────────

    def ingest(self, source_dir: str, force: bool = False) -> IngestReport:
        """Walk source_dir, chunk eligible files, embed, upsert to Chroma.

        Returns an IngestReport. Idempotent: files whose sha256 matches the
        stored hash are skipped unless `force=True`.
        """
        report = IngestReport()
        if not self.enabled:
            return report

        src = Path(source_dir)
        if not src.exists():
            report.errors.append(f"source_dir not found: {source_dir}")
            return report

        self._ensure_client()
        embedder = self._get_embedder()

        # Load existing file hashes so we can skip unchanged files
        existing_hashes = self._load_file_hashes()

        for path in sorted(src.rglob("*")):
            if not path.is_file():
                continue
            report.files_scanned += 1

            if path.suffix.lower() not in INCLUDE_EXTENSIONS:
                report.files_skipped_excluded += 1
                continue

            # Skip the extractor helper script itself (not .py in INCLUDE, but belt-and-braces)
            if path.name == "_extract_binaries.py":
                report.files_skipped_excluded += 1
                continue

            try:
                h = _file_hash(path)
            except Exception as e:
                report.errors.append(f"hash failed for {path}: {e}")
                continue

            rel_path = str(path.relative_to(src))
            if not force and existing_hashes.get(rel_path) == h:
                report.files_skipped_unchanged += 1
                continue

            # Remove any previous chunks for this file so re-ingest is clean
            try:
                self._collection.delete(where={"source_rel": rel_path})
            except Exception:
                pass

            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except Exception as e:
                report.errors.append(f"read failed for {path}: {e}")
                continue

            chunks = _split_markdown(text, self.chunk_size, self.chunk_overlap)
            if not chunks:
                continue

            doc_kind = _classify_doc_kind(path)
            texts = [c[1] for c in chunks]
            headings = [c[0] for c in chunks]

            try:
                embeddings = embedder(texts)
            except Exception as e:
                report.errors.append(f"embed failed for {path}: {e}")
                continue

            ids = [f"{rel_path}#{i}" for i in range(len(texts))]
            metadatas = [
                {
                    "source_path": str(path),
                    "source_rel": rel_path,
                    "heading_path": headings[i],
                    "doc_kind": doc_kind,
                    "chunk_index": i,
                    "file_hash": h,
                }
                for i in range(len(texts))
            ]

            self._collection.upsert(
                ids=ids, embeddings=embeddings, documents=texts, metadatas=metadatas
            )

            report.files_indexed += 1
            report.chunks_written += len(texts)
            self._log("info", f"indexed {rel_path} ({len(texts)} chunks, kind={doc_kind})")

        self._log("info", report.summary())
        return report

    def _load_file_hashes(self) -> dict:
        """Return {source_rel: file_hash} from all current chunks."""
        try:
            result = self._collection.get(include=["metadatas"])
        except Exception:
            return {}
        hashes: dict = {}
        for md in result.get("metadatas", []) or []:
            if not md:
                continue
            rel = md.get("source_rel")
            fh = md.get("file_hash")
            if rel and fh:
                hashes[rel] = fh
        return hashes

    # ── Retrieval ─────────────────────────────────────────────────

    def retrieve(
        self,
        query: str,
        k: Optional[int] = None,
        filters: Optional[dict] = None,
    ) -> list[Chunk]:
        """Return top-k chunks for the query. `filters` is passed to Chroma as a `where` clause."""
        if not self.enabled:
            return []
        if not query or not query.strip():
            return []

        try:
            self._ensure_client()
            embedder = self._get_embedder()
        except Exception as e:
            self._log("warn", f"retrieve setup failed: {e}")
            return []

        k = int(k or self.top_k)

        try:
            q_emb = embedder([query])[0]
            where = filters if filters else None
            result = self._collection.query(
                query_embeddings=[q_emb],
                n_results=k,
                where=where,
            )
        except Exception as e:
            self._log("warn", f"retrieve query failed: {e}")
            return []

        chunks: list[Chunk] = []
        docs = (result.get("documents") or [[]])[0]
        metas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]

        for i, text in enumerate(docs):
            md = metas[i] if i < len(metas) else {}
            dist = distances[i] if i < len(distances) else 1.0
            chunks.append(
                Chunk(
                    text=text,
                    source_path=md.get("source_path", ""),
                    heading_path=md.get("heading_path", ""),
                    doc_kind=md.get("doc_kind", "misc"),
                    score=float(1.0 - dist) if dist is not None else 0.0,
                )
            )

        # Log retrieval for UI visibility — summary only (no full text).
        self._log(
            "info",
            "rag_retrieve",
            data={
                "query": query[:200],
                "k": k,
                "filters": filters,
                "hits": [
                    {
                        "source": c.source_path,
                        "heading": c.heading_path,
                        "doc_kind": c.doc_kind,
                        "score": round(c.score, 4),
                        "snippet": c.text[:200],
                    }
                    for c in chunks
                ],
            },
        )
        return chunks

    def retrieve_template(self, hint: str = "brd structure") -> list[Chunk]:
        """Retrieve chunks that describe BRD structure (SDLC Stage 1 guide + example BRDs)."""
        query = f"BRD required sections headings {hint}"
        # Chroma `where` supports $in operator
        filters = {"doc_kind": {"$in": ["sdlc_stage_guide", "example_brd"]}}
        return self.retrieve(query, k=self.top_k, filters=filters)

    def retrieve_examples(self, section_id: str, topic: str = "") -> list[Chunk]:
        """Retrieve STRUCTURAL guidance for a specific BRD section.

        Returns SDLC stage guides only — not example BRDs. Example BRDs in
        SDLC_Folder describe how to build the BRD agent itself (meta), so
        their factual content pollutes feature BRDs about unrelated domains.
        We keep them indexed for `retrieve_template` (section-list extraction)
        but do not inject them into per-section prompts.
        """
        query = f"BRD {section_id.replace('_', ' ')} section structure guidance"
        filters = {"doc_kind": "sdlc_stage_guide"}
        return self.retrieve(query, k=min(3, self.top_k), filters=filters)
