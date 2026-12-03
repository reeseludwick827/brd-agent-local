"""Conditional HITL routing tests for the orchestrator."""
from pathlib import Path
from unittest.mock import MagicMock

from agents.orchestrator import Orchestrator
from utils.hitl_bridge import HITLResponse
from utils.state_manager import StateManager


def _orchestrator(seeded_feature, stub_logger):
    state = StateManager(seeded_feature["feature_folder"], "routing-run")
    state.update({"scope_locked": True, "completed_steps": ["intake", "context", "clarification", "brd"]})
    config = seeded_feature["config"]
    config.hitl_mode = "wait_for_input"
    orch = Orchestrator(
        config=config,
        kb=seeded_feature["kb"],
        logger=stub_logger,
        state=state,
        llm=MagicMock(),
        feature_folder=seeded_feature["feature_folder"],
        run_id="routing-run",
    )
    return orch, state


def test_request_changes_from_brd_invalidates_brd(seeded_feature, stub_logger):
    orch, state = _orchestrator(seeded_feature, stub_logger)
    orch._dispatch_route("brd_signoff", HITLResponse(route="request_changes", payload="add security", notes="add security"))

    assert "brd" not in state.get("completed_steps")
    assert state.get("brd_change_feedback") == "add security"
    assert state.get("pending_reroute") == {"route": "request_changes", "invalidates": ["brd"]}


def test_request_changes_from_scope_reopens_clarification(seeded_feature, stub_logger):
    orch, state = _orchestrator(seeded_feature, stub_logger)
    orch._dispatch_route("scope_lock", HITLResponse(route="request_changes", payload="clarify scope", notes="clarify scope"))

    assert "clarification" not in state.get("completed_steps")
    assert "brd" not in state.get("completed_steps")
    assert state.get("pending_reroute") == {
        "route": "request_changes",
        "invalidates": ["clarification", "brd"],
    }


def test_rerun_clarification_invalidates_clarification_and_brd(seeded_feature, stub_logger):
    orch, state = _orchestrator(seeded_feature, stub_logger)
    orch._dispatch_route(
        "brd_signoff",
        HITLResponse(route="rerun_clarification", payload=["SLA", "billing"]),
    )

    assert state.get("reopen_gaps") == ["SLA", "billing"]
    assert state.get("scope_locked") is False
    assert "clarification" not in state.get("completed_steps")
    assert "brd" not in state.get("completed_steps")


def test_edit_scope_patches_locked_scope_and_invalidates_brd(seeded_feature, stub_logger):
    orch, state = _orchestrator(seeded_feature, stub_logger)
    orch._dispatch_route(
        "brd_signoff",
        HITLResponse(route="edit_scope", payload={"scope_confidence": "LOW", "in_scope": ["patched item"]}),
    )

    import json
    scope_path = Path(seeded_feature["feature_folder"]) / "BRD" / "locked_scope.json"
    scope = json.loads(scope_path.read_text(encoding="utf-8"))
    assert scope["scope_confidence"] == "LOW"
    assert "patched item" in scope["in_scope"]
    assert "brd" not in state.get("completed_steps")


def test_edit_assumptions_patches_registry_and_invalidates_brd(seeded_feature, stub_logger):
    orch, state = _orchestrator(seeded_feature, stub_logger)
    orch._dispatch_route(
        "brd_signoff",
        HITLResponse(route="edit_assumptions", payload={"high_risk_count": 3}),
    )

    import json
    registry_path = Path(seeded_feature["feature_folder"]) / "BRD" / "assumption_registry.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    assert registry["high_risk_count"] == 3
    assert "brd" not in state.get("completed_steps")


def test_approve_and_pm_bypass_do_not_invalidate_steps(seeded_feature, stub_logger):
    orch, state = _orchestrator(seeded_feature, stub_logger)
    completed_before = list(state.get("completed_steps") or [])

    orch._dispatch_route("brd_signoff", HITLResponse(route="approve"))
    orch._dispatch_route("brd_signoff", HITLResponse(route="pm_bypass"))

    assert state.get("completed_steps") == completed_before
    assert state.get("pending_reroute") is None
