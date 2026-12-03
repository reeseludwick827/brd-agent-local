"""File-based IPC between the orchestrator and a human reviewer.

The orchestrator blocks at a HITL gate; the reviewer (via CLI prompt or
Streamlit UI) writes a structured response to resume. Keeping the channel
file-based means the same mechanism drives both front-ends without the
orchestrator needing to know which one is attached.

Protocol:
  - Orchestrator writes `hitl_pending.json` with {gate, allowed_routes, artifact_paths, context}.
  - Reviewer writes `hitl_response.json` with {route, payload, notes}.
  - Orchestrator reads the response, deletes both files, and dispatches.

The CLI frontend writes the response inline before `wait_for_response()` returns.
The Streamlit UI polls `hitl_pending.json` and writes a response on button-click.
"""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Optional


PENDING_FILENAME = "hitl_pending.json"
RESPONSE_FILENAME = "hitl_response.json"


@dataclass
class HITLRequest:
    gate: str
    allowed_routes: list
    artifact_paths: dict
    context: dict = field(default_factory=dict)
    request_id: str = field(default="")


@dataclass
class HITLResponse:
    route: str
    payload: Any = None
    notes: str = ""
    request_id: str = field(default="")


def pending_path(feature_folder: str) -> Path:
    return Path(feature_folder) / PENDING_FILENAME


def response_path(feature_folder: str) -> Path:
    return Path(feature_folder) / RESPONSE_FILENAME


def _atomic_write_json(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    temp_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    temp_path.replace(path)


def write_pending(feature_folder: str, request: HITLRequest) -> Path:
    path = pending_path(feature_folder)
    if not request.request_id:
        request.request_id = uuid.uuid4().hex
    stale = response_path(feature_folder)
    if stale.exists():
        stale.unlink()
    _atomic_write_json(path, asdict(request))
    return path


def read_pending(feature_folder: str) -> Optional[HITLRequest]:
    path = pending_path(feature_folder)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return HITLRequest(**data)
    except (json.JSONDecodeError, TypeError, OSError):
        return None


def write_response(feature_folder: str, response: HITLResponse) -> Path:
    path = response_path(feature_folder)
    if path.exists():
        raise RuntimeError("A response is already pending for this HITL gate")
    if not response.request_id:
        pending = read_pending(feature_folder)
        if pending is not None:
            response.request_id = pending.request_id
    _atomic_write_json(path, asdict(response))
    return path


def read_response(feature_folder: str) -> Optional[HITLResponse]:
    path = response_path(feature_folder)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return HITLResponse(**data)
    except (json.JSONDecodeError, TypeError, OSError):
        path.unlink(missing_ok=True)
        return None


def clear(feature_folder: str):
    for p in (pending_path(feature_folder), response_path(feature_folder)):
        if p.exists():
            p.unlink()


def wait_for_response(feature_folder: str, poll_seconds: float = 1.0, request_id: str = "") -> HITLResponse:
    """Block until a response for the exact active request appears."""
    resp_path = response_path(feature_folder)
    while True:
        if resp_path.exists():
            resp = read_response(feature_folder)
            if resp is not None:
                if not request_id or not resp.request_id or resp.request_id == request_id:
                    clear(feature_folder)
                    return resp
                resp_path.unlink(missing_ok=True)
        time.sleep(poll_seconds)
