"""HITL gate panel — shows pending gates and lets the reviewer pick a route.

The orchestrator writes `hitl_pending.json` into the feature folder when it
pauses at a gate. This panel polls for that file and renders a structured
form matching the gate's allowed routes. On submit it writes
`hitl_response.json`, which the orchestrator reads to resume.
"""
from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from utils.hitl_bridge import (
    HITLResponse, read_pending, read_response, write_response,
)


ROUTE_LABELS = {
    "approve":              "Approve",
    "request_changes":      "Request changes",
    "rerun_clarification":  "Re-run clarification on specific gaps",
    "reingest_kb":          "Re-ingest KB",
    "edit_scope":           "Edit locked_scope.json",
    "edit_assumptions":     "Edit assumption_registry.json",
    "pm_bypass":            "Sign off (PM unavailable)",
}


def render(feature_folder: Path):
    st.subheader("HITL Gate")

    pending = read_pending(str(feature_folder))
    if pending is None:
        st.success("No gate pending — pipeline is running or idle.")
        return

    submitted = read_response(str(feature_folder))
    if submitted is not None:
        if not submitted.request_id or submitted.request_id == pending.request_id:
            st.info(f"Route '{submitted.route}' submitted. Waiting for the pipeline to resume…")
            return

    st.warning(f"Gate open: **{pending.gate}**")

    with st.expander("Context", expanded=True):
        for label, path in (pending.artifact_paths or {}).items():
            st.markdown(f"**{label}:** `{path}`")
        if pending.context:
            st.json(pending.context)

    st.markdown("**Choose a route:**")
    route = st.radio(
        "Route",
        pending.allowed_routes,
        format_func=lambda r: ROUTE_LABELS.get(r, r),
        key=f"hitl_route_{pending.gate}",
    )

    payload = None
    notes = ""
    if route == "request_changes":
        notes = st.text_area("What should change?", key=f"hitl_changes_{pending.gate}")
        payload = notes
    elif route == "rerun_clarification":
        raw = st.text_area(
            "Gap topics to re-explore (one per line)",
            key=f"hitl_gaps_{pending.gate}",
        )
        payload = [g.strip() for g in raw.splitlines() if g.strip()]
    elif route == "reingest_kb":
        raw = st.text_input(
            "Optional additional paths to copy into SDLC_Folder (comma-separated)",
            key=f"hitl_reingest_{pending.gate}",
        )
        payload = [p.strip() for p in raw.split(",") if p.strip()]
    elif route in ("edit_scope", "edit_assumptions"):
        raw = st.text_area(
            "JSON patch to merge (keys will overwrite)",
            value="{}",
            height=150,
            key=f"hitl_patch_{pending.gate}",
        )
        try:
            payload = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError as e:
            st.error(f"Invalid JSON: {e}")
            payload = None

    disabled = (route in ("edit_scope", "edit_assumptions") and payload is None)
    if st.button("Submit", disabled=disabled, type="primary"):
        response = HITLResponse(route=route, payload=payload, notes=notes, request_id=pending.request_id)
        try:
            write_response(str(feature_folder), response)
        except RuntimeError as e:
            st.warning(str(e))
            st.stop()
        st.success(f"Submitted route: {route}")
        st.rerun()
