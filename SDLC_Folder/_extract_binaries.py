"""One-shot extractor: dumps text content of every .pptx/.docx/.xlsx in SDLC_Folder
into .extracted.txt siblings so Claude can read them."""
from pathlib import Path
from pptx import Presentation
from docx import Document
import openpyxl

ROOT = Path(__file__).parent


def extract_pptx(path: Path) -> str:
    prs = Presentation(path)
    out = [f"=== PPTX: {path.name} ===", f"Slides: {len(prs.slides)}", ""]
    for i, slide in enumerate(prs.slides, 1):
        out.append(f"\n----- Slide {i} -----")
        for shape in slide.shapes:
            if shape.has_text_frame:
                for p in shape.text_frame.paragraphs:
                    txt = "".join(r.text for r in p.runs).strip()
                    if txt:
                        out.append(txt)
            if shape.has_table:
                for row in shape.table.rows:
                    cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                    out.append(" | ".join(cells))
            if shape.shape_type == 13 and hasattr(shape, "image"):
                out.append(f"[IMAGE embedded: {shape.name}]")
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                out.append(f"[NOTES] {notes}")
    return "\n".join(out)


def extract_docx(path: Path) -> str:
    doc = Document(path)
    out = [f"=== DOCX: {path.name} ===", ""]
    for p in doc.paragraphs:
        if p.text.strip():
            style = p.style.name if p.style else ""
            prefix = f"[{style}] " if style and "Head" in style else ""
            out.append(f"{prefix}{p.text}")
    for t_idx, table in enumerate(doc.tables, 1):
        out.append(f"\n--- Table {t_idx} ---")
        for row in table.rows:
            cells = [c.text.strip().replace("\n", " / ") for c in row.cells]
            out.append(" | ".join(cells))
    return "\n".join(out)


def extract_xlsx(path: Path) -> str:
    wb = openpyxl.load_workbook(path, data_only=True)
    out = [f"=== XLSX: {path.name} ===", f"Sheets: {wb.sheetnames}", ""]
    for name in wb.sheetnames:
        ws = wb[name]
        out.append(f"\n----- Sheet: {name} ({ws.max_row}x{ws.max_column}) -----")
        for row in ws.iter_rows(values_only=True):
            if any(c is not None and str(c).strip() for c in row):
                cells = [("" if c is None else str(c)).strip() for c in row]
                out.append(" | ".join(cells))
    return "\n".join(out)


HANDLERS = {".pptx": extract_pptx, ".docx": extract_docx, ".xlsx": extract_xlsx}

if __name__ == "__main__":
    for p in sorted(ROOT.rglob("*")):
        if p.suffix.lower() in HANDLERS and not p.name.startswith("~"):
            try:
                text = HANDLERS[p.suffix.lower()](p)
                out_path = p.with_suffix(p.suffix + ".extracted.txt")
                out_path.write_text(text, encoding="utf-8")
                print(f"OK  {p.relative_to(ROOT)}  ->  {out_path.name}  ({len(text)} chars)")
            except Exception as e:
                print(f"ERR {p.relative_to(ROOT)}: {e}")
