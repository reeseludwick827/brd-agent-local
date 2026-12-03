"""Render context-graph SVGs produced by utils.svg_generator."""
from __future__ import annotations

from pathlib import Path

import streamlit as st


def render(feature_folder: Path):
    st.subheader("Context Graph")
    graph_dir = feature_folder / "ContextGraphs"
    if not graph_dir.exists():
        st.info("No context graph snapshots yet — produced at pipeline milestones.")
        return

    svgs = sorted(graph_dir.glob("*.svg"))
    if not svgs:
        st.info("ContextGraphs/ exists but holds no SVG snapshots yet.")
        return

    labels = [p.name for p in svgs]
    pick = st.selectbox("Snapshot", labels, key="ctx_graph_pick")
    svg_path = graph_dir / pick
    svg = svg_path.read_text(encoding="utf-8")
    st.markdown(svg, unsafe_allow_html=True)
    with st.expander("Raw SVG path", expanded=False):
        st.code(str(svg_path))
