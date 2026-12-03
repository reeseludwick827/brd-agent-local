"""Convert a signed BRD markdown document into polished DOCX and PDF formats.

Called only after HITL sign-off completes. Markdown remains the canonical
format and the input to both exporters; DOCX and PDF are derived views for
stakeholder delivery.

The markdown parser is intentionally narrow: it supports the subset actually
emitted by BRDAgent (headings #/##/###, pipe tables, `-` / `*` bullet lists,
horizontal rules `---`, inline bold `**x**` and italic `*x*`, inline code).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable


# ── Markdown parsing (minimal, tailored to BRD output) ─────────────

_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
_ITALIC_RE = re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")
_CODE_RE = re.compile(r"`([^`]+)`")


def _strip_inline(text: str) -> str:
    """Flatten inline markdown to plain text for renderers that can't style inline."""
    text = _BOLD_RE.sub(r"\1", text)
    text = _ITALIC_RE.sub(r"\1", text)
    text = _CODE_RE.sub(r"\1", text)
    return text


def _parse_blocks(md: str) -> list[dict]:
    """Return a list of block dicts.

    Each dict has `type` in {heading, paragraph, bullet_list, table, hr}
    and type-specific fields.
    """
    md = md.replace("\r\n", "\n").replace("\r", "\n")
    lines = md.split("\n")
    i = 0
    blocks: list[dict] = []

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Horizontal rule
        if re.match(r"^-{3,}$", stripped):
            blocks.append({"type": "hr"})
            i += 1
            continue

        # Heading
        m = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            level = len(m.group(1))
            blocks.append({"type": "heading", "level": level, "text": m.group(2).strip()})
            i += 1
            continue

        # Table — a line starting with `|` immediately followed by a separator row
        if stripped.startswith("|") and i + 1 < len(lines):
            sep = lines[i + 1].strip()
            if re.match(r"^\|[\s:|\-]+\|$", sep):
                rows: list[list[str]] = []
                header = [c.strip() for c in stripped.strip("|").split("|")]
                rows.append(header)
                j = i + 2
                while j < len(lines) and lines[j].strip().startswith("|"):
                    row = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                    rows.append(row)
                    j += 1
                blocks.append({"type": "table", "rows": rows})
                i = j
                continue

        # Bullet list
        if re.match(r"^\s*[-*]\s+", line):
            items: list[str] = []
            while i < len(lines) and re.match(r"^\s*[-*]\s+", lines[i]):
                items.append(re.sub(r"^\s*[-*]\s+", "", lines[i]).rstrip())
                i += 1
            blocks.append({"type": "bullet_list", "items": items})
            continue

        # Paragraph — merge consecutive non-empty non-special lines
        buf: list[str] = [line]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(
            r"^(#{1,6}\s|---|\s*[-*]\s|\|)", lines[i].strip()
        ):
            buf.append(lines[i])
            i += 1
        blocks.append({"type": "paragraph", "text": " ".join(b.strip() for b in buf)})

    return blocks


# ── DOCX export ────────────────────────────────────────────────────


def export_docx(md: str, output_path: str) -> str:
    """Write the BRD markdown as a styled DOCX. Returns the output path."""
    from docx import Document
    from docx.shared import Pt

    blocks = _parse_blocks(md)
    doc = Document()

    # Base body font
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)

    for block in blocks:
        btype = block["type"]
        if btype == "heading":
            level = min(block["level"], 4)
            doc.add_heading(_strip_inline(block["text"]), level=level)
        elif btype == "paragraph":
            # Apply bold/italic inline where possible
            para = doc.add_paragraph()
            _render_inline_runs(para, block["text"])
        elif btype == "bullet_list":
            for item in block["items"]:
                para = doc.add_paragraph(style="List Bullet")
                _render_inline_runs(para, item)
        elif btype == "table":
            rows = block["rows"]
            if not rows:
                continue
            cols = max(len(r) for r in rows)
            table = doc.add_table(rows=len(rows), cols=cols)
            table.style = "Light Grid Accent 1"
            for r_idx, row in enumerate(rows):
                for c_idx in range(cols):
                    text = row[c_idx] if c_idx < len(row) else ""
                    cell = table.cell(r_idx, c_idx)
                    cell.text = _strip_inline(text)
                    if r_idx == 0:
                        for run in cell.paragraphs[0].runs:
                            run.bold = True
            doc.add_paragraph("")  # spacer after table
        elif btype == "hr":
            doc.add_paragraph("─" * 40)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out))
    return str(out)


def _render_inline_runs(paragraph, text: str):
    """Add runs to a docx paragraph, preserving simple bold/italic/code styling."""
    # Tokenise by **bold** / *italic* / `code` — simple left-to-right scan
    pattern = re.compile(r"(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)")
    pos = 0
    for match in pattern.finditer(text):
        if match.start() > pos:
            paragraph.add_run(text[pos : match.start()])
        token = match.group(0)
        if token.startswith("**"):
            run = paragraph.add_run(token[2:-2])
            run.bold = True
        elif token.startswith("`"):
            run = paragraph.add_run(token[1:-1])
            run.font.name = "Consolas"
        elif token.startswith("*"):
            run = paragraph.add_run(token[1:-1])
            run.italic = True
        pos = match.end()
    if pos < len(text):
        paragraph.add_run(text[pos:])


# ── PDF export ─────────────────────────────────────────────────────


def export_pdf(md: str, output_path: str) -> str:
    """Write the BRD markdown as a PDF using reportlab. Returns the output path."""
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.lib import colors
    from reportlab.platypus import (
        SimpleDocTemplate,
        Paragraph,
        Spacer,
        Table,
        TableStyle,
        HRFlowable,
        PageBreak,
    )

    blocks = _parse_blocks(md)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(out),
        pagesize=LETTER,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
        leftMargin=0.9 * inch,
        rightMargin=0.9 * inch,
    )

    styles = getSampleStyleSheet()
    body = ParagraphStyle("Body", parent=styles["BodyText"], fontSize=10, leading=14, spaceAfter=6)
    h1 = ParagraphStyle("H1", parent=styles["Heading1"], fontSize=20, leading=24, spaceAfter=10)
    h2 = ParagraphStyle("H2", parent=styles["Heading2"], fontSize=14, leading=18, spaceAfter=8)
    h3 = ParagraphStyle("H3", parent=styles["Heading3"], fontSize=12, leading=16, spaceAfter=6)
    bullet = ParagraphStyle("Bullet", parent=body, leftIndent=18, bulletIndent=6)

    story: list = []

    for block in blocks:
        btype = block["type"]
        if btype == "heading":
            level = block["level"]
            style = h1 if level == 1 else (h2 if level == 2 else h3)
            story.append(Paragraph(_inline_to_html(block["text"]), style))
        elif btype == "paragraph":
            story.append(Paragraph(_inline_to_html(block["text"]), body))
        elif btype == "bullet_list":
            for item in block["items"]:
                story.append(Paragraph(f"• {_inline_to_html(item)}", bullet))
            story.append(Spacer(1, 4))
        elif btype == "table":
            rows = block["rows"]
            if not rows:
                continue
            # Pad rows to equal width
            cols = max(len(r) for r in rows)
            data = [
                [Paragraph(_inline_to_html(r[c]) if c < len(r) else "", body) for c in range(cols)]
                for r in rows
            ]
            t = Table(data, hAlign="LEFT")
            t.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF7")),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 6),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ]
                )
            )
            story.append(t)
            story.append(Spacer(1, 8))
        elif btype == "hr":
            story.append(HRFlowable(width="100%", thickness=0.5, color=colors.grey))
            story.append(Spacer(1, 6))

    def _page_chrome(canvas, page_document):
        canvas.saveState()
        width, height = page_document.pagesize
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#666666"))
        canvas.drawString(doc.leftMargin, height - 0.35 * inch, "Business Requirements Document")
        canvas.drawRightString(width - doc.rightMargin, 0.35 * inch, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    doc.build(story, onFirstPage=_page_chrome, onLaterPages=_page_chrome)
    return str(out)


def _inline_to_html(text: str) -> str:
    """Convert inline markdown into the mini-HTML subset reportlab's Paragraph understands."""
    # Escape < > & before injecting tags
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = _BOLD_RE.sub(r"<b>\1</b>", text)
    text = _ITALIC_RE.sub(r"<i>\1</i>", text)
    text = _CODE_RE.sub(r'<font face="Courier">\1</font>', text)
    return text


# ── Orchestration ──────────────────────────────────────────────────


def export_signed_brd(
    md_content: str,
    output_dir: str,
    base_filename: str,
    formats: Iterable[str] = ("docx", "pdf"),
) -> dict:
    """Produce DOCX and/or PDF siblings for a signed BRD markdown file.

    `base_filename` is the stem (no extension), e.g. `BRD_Demo_signed`.
    Returns {format: output_path} for every format actually produced.
    """
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    produced: dict = {}

    if "docx" in formats:
        produced["docx"] = export_docx(md_content, str(out_dir / f"{base_filename}.docx"))
    if "pdf" in formats:
        produced["pdf"] = export_pdf(md_content, str(out_dir / f"{base_filename}.pdf"))

    return produced
