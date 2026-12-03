"""Unit tests for utils/brd_exporter.py.

Verifies DOCX and PDF produced from a representative BRD markdown are
well-formed, non-empty, and preserve the heading hierarchy + tables + bullets.
"""

from pathlib import Path

import pytest

from utils.brd_exporter import (
    _parse_blocks,
    _inline_to_html,
    _strip_inline,
    export_docx,
    export_pdf,
    export_signed_brd,
)


SAMPLE_BRD = """# Business Requirements Document
## TestEpic — TestFeature

| Field | Value |
|-------|-------|
| Epic | TestEpic |
| Feature | TestFeature |
| Status | SIGNED |

---

## Goals

The feature must deliver **fast** authentication using `OAuth2`.

- Goal 1: reduce login time
- Goal 2: improve security

## Acceptance Criteria

Given a registered user, when they submit valid credentials, then they receive a session token.
"""


# ── Parser tests ───────────────────────────────────────────────────


def test_parse_blocks_identifies_headings():
    blocks = _parse_blocks(SAMPLE_BRD)
    headings = [(b["level"], b["text"]) for b in blocks if b["type"] == "heading"]
    assert (1, "Business Requirements Document") in headings
    assert any(level == 2 and "Goals" in text for level, text in headings)
    assert any(level == 2 and "Acceptance Criteria" in text for level, text in headings)


def test_parse_blocks_identifies_table():
    blocks = _parse_blocks(SAMPLE_BRD)
    tables = [b for b in blocks if b["type"] == "table"]
    assert len(tables) == 1
    assert tables[0]["rows"][0] == ["Field", "Value"]


def test_parse_blocks_identifies_bullet_list():
    blocks = _parse_blocks(SAMPLE_BRD)
    bullets = [b for b in blocks if b["type"] == "bullet_list"]
    assert len(bullets) == 1
    assert len(bullets[0]["items"]) == 2


def test_strip_inline_removes_bold_italic_code():
    assert _strip_inline("**bold** and *italic* and `code`") == "bold and italic and code"


def test_inline_to_html_escapes_then_tags():
    assert _inline_to_html("**x & y**") == "<b>x &amp; y</b>"


# ── DOCX export ────────────────────────────────────────────────────


def test_export_docx_produces_openable_document(tmp_path):
    from docx import Document

    out = tmp_path / "BRD_signed.docx"
    export_docx(SAMPLE_BRD, str(out))
    assert out.exists()
    assert out.stat().st_size > 2000  # non-trivial content

    doc = Document(str(out))
    headings = [p.text for p in doc.paragraphs if p.style.name.startswith("Heading")]
    assert any("Goals" in h for h in headings)
    assert any("Acceptance Criteria" in h for h in headings)

    # Table present with the expected header
    assert len(doc.tables) >= 1
    assert doc.tables[0].cell(0, 0).text == "Field"


# ── PDF export ─────────────────────────────────────────────────────


def test_export_pdf_produces_pdf_file(tmp_path):
    out = tmp_path / "BRD_signed.pdf"
    export_pdf(SAMPLE_BRD, str(out))
    assert out.exists()
    assert out.stat().st_size > 1000
    # Reportlab PDFs start with %PDF-
    with open(out, "rb") as f:
        header = f.read(5)
    assert header == b"%PDF-"


# ── Orchestration ─────────────────────────────────────────────────


def test_export_signed_brd_produces_requested_formats(tmp_path):
    produced = export_signed_brd(SAMPLE_BRD, str(tmp_path), "BRD_Demo_signed", ["docx", "pdf"])
    assert set(produced.keys()) == {"docx", "pdf"}
    for path in produced.values():
        assert Path(path).exists()
        assert Path(path).stat().st_size > 500


def test_export_signed_brd_skips_unlisted_formats(tmp_path):
    produced = export_signed_brd(SAMPLE_BRD, str(tmp_path), "BRD_Demo_signed", ["docx"])
    assert set(produced.keys()) == {"docx"}
    assert not (tmp_path / "BRD_Demo_signed.pdf").exists()
