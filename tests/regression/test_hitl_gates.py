"""Regression: HITL gate semantics must not regress.

Locks:
  - Orchestrator.hitl_gate auto-approves under hitl_mode=auto_approve
  - brd_signoff gate handles approve / changes:... / pm-bypass correctly
  - All HITL decisions get logged to state
"""

import pytest
from unittest.mock import MagicMock, patch

from agents.brd_agent import BRDAgent
from agents.orchestrator import Orchestrator
from utils.state_manager import StateManager


pytestmark = pytest.mark.regression


def test_orchestrator_hitl_gate_auto_approves(stub_config_factory, stub_logger, tmp_path):
    config = stub_config_factory(hitl_mode="auto_approve", kb_root_path=str(tmp_path))

    from utils.kb_store import KBStore
    kb = KBStore(str(tmp_path))
    feature_folder = kb.init_feature_folder(config.epic_name, config.feature_name)
    state = StateManager(feature_folder, "r1")

    orch = Orchestrator(
        config=config, kb=kb, logger=stub_logger, state=state,
        llm=MagicMock(), feature_folder=feature_folder, run_id="r1",
    )

    response = orch.hitl_gate("test_gate", "Approve?")

    assert response == "approve"
    decisions = state.get("hitl_decisions")
    assert any(d["gate"] == "test_gate" and d["decision"] == "auto_approved" for d in decisions)


def test_orchestrator_hitl_gate_waits_in_interactive_mode(stub_config_factory, stub_logger, tmp_path):
    config = stub_config_factory(hitl_mode="wait_for_input", kb_root_path=str(tmp_path))

    from utils.kb_store import KBStore
    kb = KBStore(str(tmp_path))
    feature_folder = kb.init_feature_folder(config.epic_name, config.feature_name)
    state = StateManager(feature_folder, "r1")

    orch = Orchestrator(
        config=config, kb=kb, logger=stub_logger, state=state,
        llm=MagicMock(), feature_folder=feature_folder, run_id="r1",
    )

    with patch("agents.orchestrator.Prompt.ask", return_value="approve"):
        response = orch.hitl_gate("test_gate", "Approve?")

    assert response == "approve"
    decisions = state.get("hitl_decisions")
    assert any(d["gate"] == "test_gate" for d in decisions)


def test_brd_signoff_approve_path(seeded_feature, stub_llm, stub_logger):
    """When user responds 'approve', _sign_off_gate must return True (signed)."""
    config = seeded_feature["config"]
    config.hitl_mode = "wait_for_input"
    feature_folder = seeded_feature["feature_folder"]
    state = StateManager(feature_folder, "r1")
    state.update({"scope_locked": True, "requirement_object": {"summary": "x"}})

    agent = BRDAgent(
        config=config, kb=seeded_feature["kb"], logger=stub_logger,
        state=state, llm=stub_llm, feature_folder=feature_folder,
    )

    with patch("agents.brd_agent.Prompt.ask", return_value="approve"):
        assert agent.run() is True

    decisions = state.get("hitl_decisions")
    assert any(d["gate"] == "brd_signoff" and d["decision"] == "approved" for d in decisions)
    assert state.get("brd_signed_flag") is True


def test_brd_signoff_pm_bypass_path(seeded_feature, stub_llm, stub_logger):
    config = seeded_feature["config"]
    config.hitl_mode = "wait_for_input"
    feature_folder = seeded_feature["feature_folder"]
    state = StateManager(feature_folder, "r2")
    state.update({"scope_locked": True, "requirement_object": {"summary": "x"}})

    agent = BRDAgent(
        config=config, kb=seeded_feature["kb"], logger=stub_logger,
        state=state, llm=stub_llm, feature_folder=feature_folder,
    )

    with patch("agents.brd_agent.Prompt.ask", return_value="pm-bypass"):
        assert agent.run() is True

    decisions = state.get("hitl_decisions")
    assert any(d["gate"] == "brd_signoff" and d["decision"] == "pm_bypass" for d in decisions)


def test_brd_signoff_changes_triggers_regeneration(seeded_feature, stub_llm, stub_logger):
    """When user responds 'changes: ...', _sign_off_gate returns False and run() recurses."""
    config = seeded_feature["config"]
    config.hitl_mode = "wait_for_input"
    feature_folder = seeded_feature["feature_folder"]
    state = StateManager(feature_folder, "r3")
    state.update({"scope_locked": True, "requirement_object": {"summary": "x"}})

    agent = BRDAgent(
        config=config, kb=seeded_feature["kb"], logger=stub_logger,
        state=state, llm=stub_llm, feature_folder=feature_folder,
    )

    # First call -> changes. Second call -> approve. Recursion must handle this.
    responses = iter(["changes: add security section", "approve"])
    with patch("agents.brd_agent.Prompt.ask", side_effect=lambda *a, **kw: next(responses)):
        assert agent.run() is True

    decisions = state.get("hitl_decisions")
    gates = [d for d in decisions if d["gate"] == "brd_signoff"]
    assert any(d["decision"] == "changes_requested" for d in gates)
    assert any(d["decision"] == "approved" for d in gates)
    # Feedback is cleared on final sign-off to prevent stale carry-over, but was
    # captured in the HITL decision log for audit.
    changes_entry = next(d for d in gates if d["decision"] == "changes_requested")
    assert changes_entry["notes"] == "add security section"
    assert state.get("brd_change_feedback") == ""

    # Two BRD versions exist after the regeneration
    from pathlib import Path
    brd_dir = Path(feature_folder) / "BRD"
    md_files = sorted(brd_dir.glob("BRD_Test_Feature_v*.md"))
    assert len(md_files) >= 2
