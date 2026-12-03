"""Live-tailing activity log view for the Streamlit UI.

Reads run_log.json (written by utils.logger.SDLCLogger) and renders the
entries as a scrolling timeline. Streamlit's auto-rerun handles the "live"
part — the surrounding app reruns every second while the pipeline is running.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import streamlit as st


LEVEL_COLORS = {
    "DEBUG": "#8899aa",
    "INFO":  "#2b8ce8",
    "WARN":  "#d68a0b",
    "ERROR": "#d93b3b",
}


def render(run_log_path: Optional[Path]):
    st.subheader("Agent Activity")

    if not run_log_path or not run_log_path.exists():
        st.info("No activity yet. Start the pipeline from the sidebar.")
        return

    try:
        entries = json.loads(run_log_path.read_text(encoding="utf-8"))
    except Exception as e:
        st.error(f"Could not read activity log: {e}")
        return

    if not entries:
        st.info("Waiting for the first agent to start…")
        return

    show_debug = st.checkbox("Show debug", value=False, key="activity_show_debug")
    filter_agent = st.text_input("Filter by agent id (contains)", value="", key="activity_filter_agent")

    filtered = []
    for e in entries:
        if not show_debug and e.get("level") == "DEBUG":
            continue
        if filter_agent and filter_agent.lower() not in (e.get("agent_id") or "").lower():
            continue
        filtered.append(e)

    st.caption(f"{len(filtered)} entries ({len(entries)} total)")

    # Render newest first
    for e in reversed(filtered[-200:]):
        ts = (e.get("timestamp") or "").split("T")[-1][:8]
        level = e.get("level", "INFO")
        color = LEVEL_COLORS.get(level, "#555")
        agent = e.get("agent_id", "")
        msg = e.get("message", "")
        st.markdown(
            f"<div style='font-family:monospace;font-size:12px;'>"
            f"<span style='color:#888'>{ts}</span> "
            f"<span style='color:{color};font-weight:bold'>{level:<5}</span> "
            f"<span style='color:#444'>[{agent}]</span> {msg}"
            f"</div>",
            unsafe_allow_html=True,
        )
        if e.get("data") and show_debug:
            with st.expander("data", expanded=False):
                st.json(e["data"])
