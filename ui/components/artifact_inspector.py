"""Browse and inspect artifacts produced in the feature folder."""
from __future__ import annotations

import json
from pathlib import Path

import streamlit as st


# Priority order — well-known artifacts shown first in the dropdown.
KNOWN_ARTIFACTS = [
    "run_state.json",
    "context_summary.json",
    "BRD/locked_scope.json",
    "BRD/assumption_registry.json",
]


def _discover(feature_folder: Path) -> list[Path]:
    """List artifacts in the feature folder worth inspecting."""
    results: list[Path] = []

    for rel in KNOWN_ARTIFACTS:
        p = feature_folder / rel
        if p.exists():
            results.append(p)

    brd_dir = feature_folder / "BRD"
    if brd_dir.exists():
        for pattern in ("BRD_*.json", "BRD_*.md", "BRD_*.docx", "BRD_*.pdf"):
            for p in sorted(brd_dir.glob(pattern)):
                if p not in results:
                    results.append(p)

    return results


def render(feature_folder: Path):
    st.subheader("Artifacts")
    if not feature_folder.exists():
        st.info(f"Feature folder does not exist yet: {feature_folder}")
        return

    artifacts = _discover(feature_folder)
    if not artifacts:
        st.info("No artifacts yet — run the pipeline to produce them.")
        return

    labels = [str(p.relative_to(feature_folder)) for p in artifacts]
    pick = st.selectbox("Select artifact", labels, key="artifact_picker")
    picked = feature_folder / pick

    size = picked.stat().st_size
    st.caption(f"{picked.name} — {size:,} bytes")

    if picked.suffix == ".json":
        try:
            data = json.loads(picked.read_text(encoding="utf-8"))
            st.json(data, expanded=False)
        except Exception as e:
            st.error(f"Invalid JSON: {e}")
            st.code(picked.read_text(encoding="utf-8"))
    elif picked.suffix == ".md":
        st.markdown(picked.read_text(encoding="utf-8"))
    else:
        st.code(picked.read_text(encoding="utf-8"))

    st.download_button(
        "Download artifact",
        data=picked.read_bytes(),
        file_name=picked.name,
        mime="application/json" if picked.suffix == ".json" else "text/markdown" if picked.suffix == ".md" else "application/pdf" if picked.suffix == ".pdf" else "application/octet-stream",
        key=f"download_{pick}",
    )
