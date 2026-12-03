"""KB + RAG visibility panel: source tree, ingestion status, recent retrievals."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import streamlit as st


def _file_tree(source_dir: Path, max_entries: int = 200) -> list[str]:
    if not source_dir.exists():
        return []
    rows: list[str] = []
    for p in sorted(source_dir.rglob("*")):
        if p.is_dir():
            continue
        if any(part.startswith(".") for part in p.parts):
            continue
        try:
            rel = p.relative_to(source_dir)
        except ValueError:
            continue
        rows.append(f"{rel}  ({p.stat().st_size:,} B)")
        if len(rows) >= max_entries:
            rows.append(f"... (truncated at {max_entries})")
            break
    return rows


def _recent_retrievals(run_log_path: Optional[Path], limit: int = 5) -> list[dict]:
    if not run_log_path or not run_log_path.exists():
        return []
    try:
        entries = json.loads(run_log_path.read_text(encoding="utf-8"))
    except Exception:
        return []
    hits = [
        e for e in entries
        if e.get("agent_id") == "rag_store" and (e.get("data") or {}).get("hits")
    ]
    return hits[-limit:]


def render(config, feature_folder: Path, run_log_path: Optional[Path]):
    st.subheader("KB & RAG")

    rag_cfg = getattr(config, "rag", {}) or {}
    source_dir = Path(rag_cfg.get("source_dir", "./SDLC_Folder"))
    index_path = Path(rag_cfg.get("index_path", "./KB/_rag/chroma"))

    cols = st.columns(3)
    cols[0].metric("RAG enabled", "yes" if rag_cfg.get("enabled") else "no")
    cols[1].metric("Source files", len(_file_tree(source_dir, 10_000)))
    cols[2].metric("Index present", "yes" if index_path.exists() else "no")

    with st.expander("KB source tree", expanded=False):
        rows = _file_tree(source_dir)
        if rows:
            st.code("\n".join(rows))
        else:
            st.info(f"source_dir does not exist: {source_dir}")

    st.markdown("**Add files to the KB source**")
    uploaded = st.file_uploader(
        "Drop .md / .txt / .docx here to add to SDLC_Folder (re-ingest needed to take effect)",
        accept_multiple_files=True,
        key="kb_uploader",
    )
    if uploaded:
        source_dir.mkdir(parents=True, exist_ok=True)
        for f in uploaded:
            dest = source_dir / f.name
            dest.write_bytes(f.getbuffer())
            st.success(f"Added {dest}")
        st.caption("Click 'Re-ingest KB' from the HITL panel or use `python main.py rag-rebuild`.")

    st.markdown("**Recent RAG retrievals**")
    recent = _recent_retrievals(run_log_path)
    if not recent:
        st.caption("No retrievals logged yet.")
    for entry in reversed(recent):
        data = entry.get("data", {})
        with st.expander(f"query: {data.get('query', '')[:80]}", expanded=False):
            st.caption(f"k={data.get('k')}  filters={data.get('filters')}")
            for h in data.get("hits", []):
                st.markdown(
                    f"- **{h.get('score')}** · `{h.get('source')}` → "
                    f"{h.get('heading') or '(no heading)'}  "
                    f"_[{h.get('doc_kind')}]_"
                )
                st.caption(h.get("snippet", ""))
