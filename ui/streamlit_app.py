"""Streamlit frontend for the BRD agent pipeline.

Launch:
    streamlit run ui/streamlit_app.py -- --config config/config.yaml

This app wraps the same orchestrator that `main.py run` uses, surfaced in a
browser instead of a terminal. It is a POC — the goal is reviewer ergonomics
(live visibility + structured HITL routing), not polish.

Layout:
    Sidebar: run config, pipeline stepper, start/reset, requirement input
    Tabs:    Activity | Artifacts | KB & RAG | Context Graph | HITL
"""
from __future__ import annotations

import os
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

# Make the project root importable when running via `streamlit run`.
_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import streamlit as st

from utils.config_loader import load_config, resolve_config_path
from utils.kb_store import KBStore
from utils.logger import SDLCLogger
from utils.state_manager import StateManager
from utils.llm_client import LLMClient
from utils.rag_store import RAGStore
from ui.components import (
    activity_log,
    artifact_inspector,
    kb_panel,
    context_graph,
    hitl_panel,
)


st.set_page_config(page_title="BRD Agent", layout="wide")


def _parse_cli_config_arg() -> str | None:
    """Pull --config path from sys.argv (Streamlit forwards args after `--`)."""
    for i, arg in enumerate(sys.argv):
        if arg == "--config" and i + 1 < len(sys.argv):
            return sys.argv[i + 1]
        if arg.startswith("--config="):
            return arg.split("=", 1)[1]
    return None


@st.cache_resource(show_spinner=False)
def _load_cached_config(path_str: str):
    """Load the config once per Streamlit server session."""
    return load_config(path_str or None)


def _init_runtime(config):
    """Build the long-lived pipeline runtime objects for this session."""
    if "runtime" in st.session_state:
        return st.session_state["runtime"]

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    run_id = f"{config.epic_name}_{config.feature_name}_{ts}"
    kb = KBStore(config.kb_root_path)
    feature_folder = kb.init_feature_folder(config.epic_name, config.feature_name)
    logger = SDLCLogger(feature_folder, config.log_level, run_id)
    state = StateManager(feature_folder, run_id)
    llm = LLMClient(config)
    rag = RAGStore(config, logger) if (getattr(config, "rag", {}) or {}).get("enabled") else None

    runtime = {
        "config": config,
        "kb": kb,
        "logger": logger,
        "state": state,
        "llm": llm,
        "rag": rag,
        "feature_folder": Path(feature_folder),
        "run_id": run_id,
        "run_log_path": Path(feature_folder) / "run_log.json",
        "pipeline_thread": None,
        "pipeline_status": "idle",
    }
    st.session_state["runtime"] = runtime
    return runtime


def _start_pipeline(runtime, raw_requirement: str):
    """Launch the orchestrator in a background thread.

    Streamlit reruns on every interaction; the thread survives because it's
    owned by st.session_state, not the script execution.
    """
    existing = runtime.get("pipeline_thread")
    if existing and existing.is_alive():
        st.warning("Pipeline already running — wait or reset.")
        return

    runtime["state"].set("intake_initial_input", raw_requirement)
    runtime["pipeline_status"] = "running"

    def _run():
        try:
            from agents.orchestrator import Orchestrator
            orch = Orchestrator(
                config=runtime["config"],
                kb=runtime["kb"],
                logger=runtime["logger"],
                state=runtime["state"],
                llm=runtime["llm"],
                feature_folder=str(runtime["feature_folder"]),
                run_id=runtime["run_id"],
                rag=runtime["rag"],
            )
            orch.run_full_pipeline()
            runtime["pipeline_status"] = "complete"
        except Exception as e:
            runtime["pipeline_status"] = f"error: {e}"
            runtime["logger"].error("ui", f"Pipeline crashed: {e}")

    t = threading.Thread(target=_run, daemon=True, name="pipeline")
    t.start()
    runtime["pipeline_thread"] = t


def _sidebar(runtime):
    config = runtime["config"]
    with st.sidebar:
        st.markdown("### Run Config")
        st.caption(f"**Epic:** {config.epic_name}")
        st.caption(f"**Feature:** {config.feature_name}")
        st.caption(f"**Release:** {config.release_id}")
        st.caption(f"**LLM:** {config.llm_provider} / {config.llm_model}")
        st.caption(f"**HITL mode:** {config.hitl_mode}")
        st.caption(f"**Run ID:** `{runtime['run_id']}`")

        st.markdown("---")
        st.markdown("### Requirement")
        raw = st.text_area(
            "Paste the requirement brief (or a file path)",
            height=180,
            key="ui_requirement_input",
        )

        st.markdown("---")
        st.markdown("### Pipeline")

        thread = runtime.get("pipeline_thread")
        running = thread is not None and thread.is_alive()
        status = runtime.get("pipeline_status", "idle")
        st.caption(f"**Status:** {status}")

        c1, c2 = st.columns(2)
        if c1.button("Start", disabled=running, type="primary"):
            if not raw.strip():
                st.error("Enter a requirement first.")
            else:
                _start_pipeline(runtime, raw)
                st.rerun()

        if c2.button("Reset run", disabled=running):
            runtime["state"].reset()
            runtime["pipeline_status"] = "idle"
            st.success("Run state reset.")
            st.rerun()

        st.markdown("---")
        st.markdown("### Pipeline Stepper")
        completed = set(runtime["state"].get("completed_steps", []))
        current = runtime["state"].get("current_step")
        if current:
            st.caption(f"**Active:** `{current}`")
        pipeline_steps = ["intake", "context", "clarification", "brd"]
        for step in pipeline_steps:
            marker = "✅" if step in completed else "⏳"
            st.markdown(f"{marker}  {step}")


def _tabs(runtime):
    tab_log, tab_art, tab_kb, tab_graph, tab_hitl = st.tabs(
        ["Agent Activity", "Artifacts", "KB & RAG", "Context Graph", "HITL"]
    )
    with tab_log:
        activity_log.render(runtime["run_log_path"])
    with tab_art:
        artifact_inspector.render(runtime["feature_folder"])
    with tab_kb:
        kb_panel.render(runtime["config"], runtime["feature_folder"], runtime["run_log_path"])
    with tab_graph:
        context_graph.render(runtime["feature_folder"])
    with tab_hitl:
        hitl_panel.render(runtime["feature_folder"])


def _auto_refresh_if_active(runtime):
    """Light-touch auto-refresh while the pipeline is running or a gate is pending.

    Avoids the external streamlit-autorefresh dependency by sleeping briefly and
    calling st.rerun(). Only refreshes when there's a reason to.
    """
    thread = runtime.get("pipeline_thread")
    running = thread is not None and thread.is_alive()
    gate_pending = (runtime["feature_folder"] / "hitl_pending.json").exists()
    if running or gate_pending:
        time.sleep(1.5)
        st.rerun()


def main():
    st.title("BRD Agent")
    st.caption("Multi-agent BRD pipeline with live visibility and structured HITL routing")

    cfg_arg = _parse_cli_config_arg()
    try:
        resolved_path = resolve_config_path(cfg_arg)
        config = _load_cached_config(str(resolved_path))
    except Exception as e:
        st.error(f"Could not load config: {e}")
        st.stop()
    # Force Streamlit mode so the orchestrator routes HITL through the file bridge.
    config.ui_mode = "streamlit"

    runtime = _init_runtime(config)

    _sidebar(runtime)
    _tabs(runtime)
    _auto_refresh_if_active(runtime)


if __name__ == "__main__" or True:
    # `streamlit run` imports the module; the `or True` guarantees main() runs.
    main()
