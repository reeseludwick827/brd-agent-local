"""Regression: lock the BRD generation contract before RAG integration lands.

These tests pin:
  - Output file path and extension (.md)
  - Signed copy convention (_signed.md)
  - Required sections in the generated BRD
  - State fields set after a successful run
  - KB graph entries for BRD and signed BRD

If any of these change silently after the RAG work, these tests will fail
and surface the regression explicitly.
"""

import json
import pytest
from pathlib import Path
from unittest.mock import MagicMock

from agents.brd_agent import BRDAgent
from utils.state_manager import StateManager


pytestmark = pytest.mark.regression


def _make_state(feature_folder: str, run_id: str = "test-run"):
    state = StateManager(feature_folder, run_id)
    state.update({
        "scope_locked": True,
        "requirement_object": {"summary": "Add OAuth login", "known_dependencies": []},
    })
    return state


def test_brd_is_markdown_file_with_correct_versioning(seeded_feature, stub_llm, stub_logger):
    feature_folder = seeded_feature["feature_folder"]
    state = _make_state(feature_folder)

    agent = BRDAgent(
        config=seeded_feature["config"],
        kb=seeded_feature["kb"],
        logger=stub_logger,
        state=state,
        llm=stub_llm,
        feature_folder=feature_folder,
    )

    assert agent.run() is True

    brd_path = Path(state.get("brd_path"))
    signed_path = Path(state.get("brd_signed_path"))

    assert brd_path.suffix == ".md", "BRD output must be markdown"
    assert brd_path.name.startswith("BRD_Test_Feature_v"), "Must use versioned name"
    assert brd_path.name.endswith("_v1.md"), "First run must be v1"
    assert brd_path.exists()

    assert signed_path.suffix == ".md", "Signed BRD must be markdown"
    assert signed_path.name == "BRD_Test_Feature_signed.md"
    assert signed_path.exists()

    assert state.get("brd_signed_flag") is True


def test_brd_contains_required_sections(seeded_feature, stub_llm, stub_logger):
    feature_folder = seeded_feature["feature_folder"]
    state = _make_state(feature_folder)

    agent = BRDAgent(
        config=seeded_feature["config"],
        kb=seeded_feature["kb"],
        logger=stub_logger,
        state=state,
        llm=stub_llm,
        feature_folder=feature_folder,
    )
    assert agent.run() is True

    brd_content = Path(state.get("brd_path")).read_text(encoding="utf-8")

    # Header
    assert "# Business Requirements Document" in brd_content
    assert "TestEpic" in brd_content and "TestFeature" in brd_content
    assert "DRAFT" in brd_content  # Status is DRAFT before signing

    # Required sections per config/brd_schema.json (canonical production schema)
    assert "## Goals" in brd_content
    assert "## In Scope" in brd_content
    assert "## Out of Scope" in brd_content
    assert "## Acceptance Criteria" in brd_content
    assert "## Assumptions" in brd_content
    assert "## References" in brd_content


def test_brd_graph_nodes_created(seeded_feature, stub_llm, stub_logger):
    feature_folder = seeded_feature["feature_folder"]
    state = _make_state(feature_folder)

    agent = BRDAgent(
        config=seeded_feature["config"],
        kb=seeded_feature["kb"],
        logger=stub_logger,
        state=state,
        llm=stub_llm,
        feature_folder=feature_folder,
    )
    assert agent.run() is True

    graph = seeded_feature["kb"].graph_read()
    node_id = "node_TestEpic_TestFeature"
    assert node_id in graph["nodes"]
    artifacts = graph["nodes"][node_id]["artifacts"]
    assert "brd" in artifacts
    assert "brd_signed" in artifacts


def test_brd_fails_fast_when_scope_not_locked(seeded_feature, stub_llm, stub_logger):
    feature_folder = seeded_feature["feature_folder"]
    state = StateManager(feature_folder, "test-run-2")  # scope_locked defaults to False

    agent = BRDAgent(
        config=seeded_feature["config"],
        kb=seeded_feature["kb"],
        logger=stub_logger,
        state=state,
        llm=stub_llm,
        feature_folder=feature_folder,
    )
    assert agent.run() is False, "Must fail when scope not locked"


def test_assumptions_section_pulled_from_registry_not_llm(seeded_feature, stub_llm, stub_logger):
    """The assumptions section is deterministic — populated from the registry file, not the LLM.
    This is important for regression: if someone makes it LLM-driven in the RAG work, we'd lose
    an audit guarantee. Catch it here."""
    feature_folder = seeded_feature["feature_folder"]
    state = _make_state(feature_folder)

    agent = BRDAgent(
        config=seeded_feature["config"],
        kb=seeded_feature["kb"],
        logger=stub_logger,
        state=state,
        llm=stub_llm,
        feature_folder=feature_folder,
    )
    assert agent.run() is True

    brd_content = Path(state.get("brd_path")).read_text(encoding="utf-8")
    assert "## Assumptions" in brd_content
    assert "ASM-001" in brd_content
    assert "SSO is available" in brd_content

    # The LLM must not have been called for the assumptions section specifically
    for call_args in stub_llm.call.call_args_list:
        _, kwargs = call_args
        # kwargs is empty since positional — inspect the user prompt
        user_prompt = call_args.args[1] if len(call_args.args) >= 2 else kwargs.get("user_prompt", "")
        assert "'Assumptions' section" not in user_prompt, (
            "Assumptions section must come from registry, not LLM"
        )
