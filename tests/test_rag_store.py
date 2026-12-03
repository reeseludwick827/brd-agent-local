"""Unit + integration tests for utils/rag_store.py.

Embedding calls are stubbed so no network is required. The real ingest /
retrieve plumbing (chunking, metadata, Chroma upsert/query) runs end-to-end
against a temp Chroma collection.
"""

import types
from pathlib import Path
from unittest.mock import patch

import pytest

from utils.rag_store import (
    RAGStore,
    Chunk,
    _split_markdown,
    _classify_doc_kind,
    _file_hash,
)


FIXTURES = Path(__file__).parent / "fixtures" / "mini_sdlc"


def _rag_config(tmp_path, provider="sentence_transformers"):
    """Build a stub config with a RAG block pointing at tmp_path."""
    cfg = types.SimpleNamespace()
    cfg.rag = {
        "enabled": True,
        "source_dir": str(FIXTURES),
        "index_path": str(tmp_path / "chroma"),
        "collection_name": "test_sdlc_kb",
        "embedding_provider": provider,
        "embedding_model": "test-model",
        "top_k": 3,
        "chunk_size": 400,
        "chunk_overlap": 50,
    }
    return cfg


def _fake_embed(dim=8):
    """Build a deterministic fake embedder: hash each text into `dim` floats."""
    import hashlib

    def embed(texts):
        out = []
        for t in texts:
            h = hashlib.sha256(t.encode("utf-8")).digest()
            vec = [b / 255.0 for b in h[:dim]]
            out.append(vec)
        return out

    return embed


# ── Pure helpers ──────────────────────────────────────────────────


def test_classify_doc_kind_sdlc_stage_guide():
    assert _classify_doc_kind(Path("SDLC_Agent_Stage1_Requirements.md")) == "sdlc_stage_guide"


def test_classify_doc_kind_example_brd():
    assert _classify_doc_kind(Path("BRD_SampleFeature_signed.md")) == "example_brd"


def test_classify_doc_kind_architecture_ref():
    assert _classify_doc_kind(Path("KB_Architecture_Design.extracted.txt")) == "architecture_ref"


def test_classify_doc_kind_misc():
    assert _classify_doc_kind(Path("random.md")) == "misc"


def test_split_markdown_respects_headings():
    md = """# Title

## Section A
Paragraph one.

Paragraph two.

## Section B
Content B here.
"""
    chunks = _split_markdown(md, chunk_size=200, overlap=20)
    headings = {h for h, _ in chunks}
    assert "Section A" in headings
    assert "Section B" in headings
    # Section B chunk contains its content
    section_b = [c for h, c in chunks if h == "Section B"][0]
    assert "Content B here" in section_b


def test_split_markdown_falls_back_on_plain_text():
    chunks = _split_markdown("Just some plain text with no headings.", chunk_size=100, overlap=10)
    assert len(chunks) >= 1
    assert chunks[0][0] == ""


def test_file_hash_is_deterministic(tmp_path):
    f = tmp_path / "x.txt"
    f.write_text("hello world")
    h1 = _file_hash(f)
    h2 = _file_hash(f)
    assert h1 == h2 == _file_hash(f)


# ── RAGStore lifecycle ─────────────────────────────────────────────


def test_ingest_indexes_fixture_files(tmp_path):
    config = _rag_config(tmp_path)
    store = RAGStore(config, logger=None)

    with patch.object(store, "_get_embedder", return_value=_fake_embed()):
        report = store.ingest(str(FIXTURES))

    assert report.files_indexed == 3, f"Expected 3 files indexed, got {report.files_indexed}: {report.errors}"
    assert report.chunks_written > 0
    assert report.files_skipped_excluded == 0


def test_ingest_is_idempotent(tmp_path):
    config = _rag_config(tmp_path)
    store = RAGStore(config, logger=None)

    with patch.object(store, "_get_embedder", return_value=_fake_embed()):
        first = store.ingest(str(FIXTURES))
        second = store.ingest(str(FIXTURES))  # No force

    assert first.files_indexed == 3
    # Second pass: all files unchanged
    assert second.files_indexed == 0
    assert second.files_skipped_unchanged == 3


def test_ingest_force_reindexes(tmp_path):
    config = _rag_config(tmp_path)
    store = RAGStore(config, logger=None)

    with patch.object(store, "_get_embedder", return_value=_fake_embed()):
        store.ingest(str(FIXTURES))
        second = store.ingest(str(FIXTURES), force=True)

    assert second.files_indexed == 3
    assert second.files_skipped_unchanged == 0


def test_is_indexed_true_after_ingest(tmp_path):
    config = _rag_config(tmp_path)
    store = RAGStore(config, logger=None)
    assert store.is_indexed() is False

    with patch.object(store, "_get_embedder", return_value=_fake_embed()):
        store.ingest(str(FIXTURES))

    assert store.is_indexed() is True


def test_retrieve_returns_chunks(tmp_path):
    config = _rag_config(tmp_path)
    store = RAGStore(config, logger=None)

    with patch.object(store, "_get_embedder", return_value=_fake_embed()):
        store.ingest(str(FIXTURES))
        results = store.retrieve("BRD structure", k=2)

    assert len(results) >= 1
    for c in results:
        assert isinstance(c, Chunk)
        assert c.text
        assert c.doc_kind in {"sdlc_stage_guide", "example_brd", "architecture_ref", "misc"}


def test_retrieve_filter_restricts_doc_kind(tmp_path):
    config = _rag_config(tmp_path)
    store = RAGStore(config, logger=None)

    with patch.object(store, "_get_embedder", return_value=_fake_embed()):
        store.ingest(str(FIXTURES))
        results = store.retrieve("anything", k=5, filters={"doc_kind": "example_brd"})

    assert all(c.doc_kind == "example_brd" for c in results)
    assert len(results) >= 1


def test_retrieve_template_queries_appropriate_kinds(tmp_path):
    config = _rag_config(tmp_path)
    store = RAGStore(config, logger=None)

    with patch.object(store, "_get_embedder", return_value=_fake_embed()):
        store.ingest(str(FIXTURES))
        results = store.retrieve_template("brd")

    kinds = {c.doc_kind for c in results}
    # Only stage guides and example BRDs should appear
    assert kinds.issubset({"sdlc_stage_guide", "example_brd"})


def test_disabled_rag_returns_empty(tmp_path):
    config = _rag_config(tmp_path)
    config.rag["enabled"] = False
    store = RAGStore(config, logger=None)
    assert store.is_indexed() is False
    assert store.retrieve("anything") == []


def test_ingest_missing_source_dir_records_error(tmp_path):
    config = _rag_config(tmp_path)
    store = RAGStore(config, logger=None)
    report = store.ingest(str(tmp_path / "does-not-exist"))
    assert report.files_indexed == 0
    assert any("not found" in e for e in report.errors)
