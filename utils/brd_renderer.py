"""Deterministic BRD JSON → markdown renderer.

The BRD agent emits a structured JSON document as the canonical BRD. This
module renders that JSON into markdown for human review and as the source
for DOCX/PDF export. No LLM calls — rendering is purely deterministic.

The schema (config/brd_schema.json) tells the renderer how each section's
payload is shaped. The renderer handles four output types:

    paragraph         — section value is a string, rendered as prose
    list_of_strings   — rendered as a bulleted list
    list_of_objects   — rendered as a markdown table (fields → columns)
    object            — rendered as a labeled block

Unknown shapes fall back to a JSON code fence so authors get something
to review instead of a silent gap.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any


def render_markdown(brd_json: dict, schema: dict) -> str:
    """Render a BRD JSON document to markdown using the schema for ordering and shape."""
    lines: list[str] = []
    meta = brd_json.get("_metadata", {})

    lines.append("# Business Requirements Document")
    title_bits = [meta.get("epic_name", ""), meta.get("feature_name", "")]
    subtitle = " — ".join(b for b in title_bits if b)
    if subtitle:
        lines.append(f"## {subtitle}")
    lines.append("")
    lines.append("| Field | Value |")
    lines.append("|-------|-------|")
    for key, label in [
        ("epic_name", "Epic"),
        ("feature_name", "Feature"),
        ("release_id", "Release"),
        ("version", "Version"),
        ("date", "Date"),
        ("status", "Status"),
        ("confidence", "Confidence"),
    ]:
        if key in meta:
            lines.append(f"| {label} | {meta[key]} |")
    lines.append("")
    lines.append("---")
    lines.append("")

    for section in schema.get("sections", []):
        sec_id = section["id"]
        title = section["title"]
        payload = brd_json.get("sections", {}).get(sec_id)
        lines.append(f"## {title}")
        lines.append("")
        lines.append(_render_section(section, payload))
        lines.append("")
        lines.append("---")
        lines.append("")

    return "\n".join(lines)


def _render_section(section: dict, payload: Any) -> str:
    output_spec = section.get("output", {})
    shape = output_spec.get("type", "paragraph")

    if payload is None or (isinstance(payload, (list, str)) and len(payload) == 0):
        return "_No content for this section — information not available from locked scope or source brief._"

    if shape == "paragraph":
        return _render_paragraph(payload)
    if shape == "list_of_strings":
        return _render_list_of_strings(payload)
    if shape == "list_of_objects":
        return _render_list_of_objects(payload, section)
    if shape == "object":
        return _render_object(payload, output_spec.get("schema", {}))
    return _render_fallback(payload)


def _render_paragraph(payload: Any) -> str:
    if isinstance(payload, str):
        return payload.strip()
    if isinstance(payload, dict) and "text" in payload:
        return str(payload["text"]).strip()
    return _render_fallback(payload)


def _render_list_of_strings(payload: Any) -> str:
    if not isinstance(payload, list):
        return _render_fallback(payload)
    return "\n".join(f"- {item}" for item in payload)


def _render_list_of_objects(payload: Any, section: dict) -> str:
    if not isinstance(payload, list) or not payload:
        return _render_fallback(payload)

    # Sections with free-form nested content (e.g. user_journeys with steps/error_paths)
    # render better as labeled blocks than as a fixed-column table.
    if section["id"] in {"user_journeys"}:
        return _render_journeys(payload)

    schema_fields = list((section.get("output", {}).get("schema") or {}).keys())
    if not schema_fields:
        # Union of keys seen across rows
        seen: list[str] = []
        for row in payload:
            if isinstance(row, dict):
                for k in row.keys():
                    if k not in seen:
                        seen.append(k)
        schema_fields = seen

    header = "| " + " | ".join(_titleize(f) for f in schema_fields) + " |"
    sep = "|" + "|".join(["---"] * len(schema_fields)) + "|"
    rows = [header, sep]
    for row in payload:
        if not isinstance(row, dict):
            continue
        cells = [_cell(row.get(f, "")) for f in schema_fields]
        rows.append("| " + " | ".join(cells) + " |")
    return "\n".join(rows)


def _render_journeys(payload: list) -> str:
    blocks: list[str] = []
    for i, j in enumerate(payload, 1):
        if not isinstance(j, dict):
            continue
        name = j.get("name", f"Journey {i}")
        parts = [f"### {i}. {name}"]
        if j.get("actor"):
            parts.append(f"**Actor:** {j['actor']}")
        if j.get("trigger"):
            parts.append(f"**Trigger:** {j['trigger']}")
        steps = j.get("steps") or []
        if steps:
            parts.append("**Steps:**")
            for n, step in enumerate(steps, 1):
                parts.append(f"{n}. {step}")
        if j.get("outcome"):
            parts.append(f"**Outcome:** {j['outcome']}")
        errs = j.get("error_paths") or []
        if errs:
            parts.append("**Error paths:**")
            parts.extend(f"- {e}" for e in errs)
        blocks.append("\n".join(parts))
    return "\n\n".join(blocks)


def _render_object(payload: Any, schema_fields: dict) -> str:
    if not isinstance(payload, dict):
        return _render_fallback(payload)
    lines: list[str] = []
    fields = list(schema_fields.keys()) or list(payload.keys())
    for f in fields:
        if f not in payload:
            continue
        val = payload[f]
        label = _titleize(f)
        if isinstance(val, list):
            lines.append(f"**{label}:**")
            lines.extend(f"- {v}" for v in val)
        else:
            lines.append(f"**{label}:** {val}")
    return "\n".join(lines)


def _render_fallback(payload: Any) -> str:
    return "```json\n" + json.dumps(payload, indent=2, default=str) + "\n```"


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return "<br>".join(str(v) for v in value)
    s = str(value)
    return s.replace("|", "\\|").replace("\n", " ")


def _titleize(snake: str) -> str:
    return snake.replace("_", " ").title()


def build_metadata(config, version: str, scope_confidence: str, status: str = "DRAFT — Pending Sign-off") -> dict:
    return {
        "epic_name": config.epic_name,
        "feature_name": config.feature_name,
        "release_id": config.release_id,
        "document_type": "Business Requirements Document",
        "document_owner": "Business Analyst",
        "review_status": status,
        "version": version,
        "date": datetime.now().strftime("%Y-%m-%d"),
        "status": status,
        "confidence": scope_confidence,
        "source_of_truth": "json",
    }
