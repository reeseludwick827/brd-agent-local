"""Unit tests for utils.hitl_bridge — file-based IPC between orchestrator and UI."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from utils.hitl_bridge import (
    HITLRequest, HITLResponse,
    write_pending, read_pending,
    write_response, read_response,
    clear, wait_for_response,
)


def test_pending_roundtrip(tmp_path):
    req = HITLRequest(
        gate="scope_lock",
        allowed_routes=["approve", "request_changes", "rerun_clarification"],
        artifact_paths={"locked_scope": "path/to/locked_scope.json"},
        context={"in_scope_count": 4, "scope_confidence": "HIGH"},
    )
    write_pending(str(tmp_path), req)

    pending_file = tmp_path / "hitl_pending.json"
    assert pending_file.exists()

    on_disk = json.loads(pending_file.read_text(encoding="utf-8"))
    assert on_disk["gate"] == "scope_lock"
    assert "approve" in on_disk["allowed_routes"]
    assert on_disk["artifact_paths"]["locked_scope"].endswith("locked_scope.json")

    got = read_pending(str(tmp_path))
    assert got.gate == "scope_lock"
    assert got.allowed_routes == req.allowed_routes
    assert got.context["in_scope_count"] == 4


def test_response_roundtrip(tmp_path):
    resp = HITLResponse(route="rerun_clarification", payload=["billing", "SLA"], notes="")
    write_response(str(tmp_path), resp)

    resp_file = tmp_path / "hitl_response.json"
    assert resp_file.exists()

    got = read_response(str(tmp_path))
    assert got.route == "rerun_clarification"
    assert got.payload == ["billing", "SLA"]


def test_read_returns_none_when_absent(tmp_path):
    assert read_pending(str(tmp_path)) is None
    assert read_response(str(tmp_path)) is None


def test_clear_removes_both_files(tmp_path):
    write_pending(str(tmp_path), HITLRequest(gate="g", allowed_routes=["approve"],
                                             artifact_paths={}, context={}))
    write_response(str(tmp_path), HITLResponse(route="approve", payload=None, notes=""))
    assert (tmp_path / "hitl_pending.json").exists()
    assert (tmp_path / "hitl_response.json").exists()

    clear(str(tmp_path))

    assert not (tmp_path / "hitl_pending.json").exists()
    assert not (tmp_path / "hitl_response.json").exists()


def test_payload_carries_dict_for_edit_routes(tmp_path):
    resp = HITLResponse(
        route="edit_scope",
        payload={"in_scope": ["new item"], "scope_confidence": "MEDIUM"},
        notes="",
    )
    write_response(str(tmp_path), resp)
    got = read_response(str(tmp_path))
    assert got.payload["scope_confidence"] == "MEDIUM"
    assert "new item" in got.payload["in_scope"]


def test_pending_and_response_can_be_correlated(tmp_path):
    req = HITLRequest(gate="g", allowed_routes=["approve"], artifact_paths={})
    write_pending(str(tmp_path), req)
    pending = read_pending(str(tmp_path))
    assert pending.request_id

    write_response(str(tmp_path), HITLResponse(route="approve", request_id=pending.request_id))
    response = read_response(str(tmp_path))
    assert response.request_id == pending.request_id


def test_write_response_rejects_duplicate_submission(tmp_path):
    req = HITLRequest(gate="g", allowed_routes=["approve", "request_changes"], artifact_paths={})
    write_pending(str(tmp_path), req)
    pending = read_pending(str(tmp_path))
    write_response(str(tmp_path), HITLResponse(route="approve", request_id=pending.request_id))

    try:
        write_response(str(tmp_path), HITLResponse(route="request_changes", request_id=pending.request_id))
        assert False, "second submission should be rejected"
    except RuntimeError:
        pass


def test_wait_rejects_stale_response_and_accepts_matching(tmp_path):
    req = HITLRequest(gate="g", allowed_routes=["approve"], artifact_paths={})
    write_pending(str(tmp_path), req)
    pending = read_pending(str(tmp_path))

    result = {}

    def waiter():
        result["response"] = wait_for_response(str(tmp_path), poll_seconds=0.01, request_id=pending.request_id)

    thread = threading.Thread(target=waiter)
    thread.start()
    time.sleep(0.03)
    write_response(str(tmp_path), HITLResponse(route="approve", request_id="stale-request"))
    time.sleep(0.03)
    write_response(str(tmp_path), HITLResponse(route="approve", request_id=pending.request_id))
    thread.join(timeout=1)

    assert not thread.is_alive()
    assert result["response"].request_id == pending.request_id
