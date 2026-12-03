# utils/state_manager.py

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


class StateManager:
    """
    Manages run_state.json for one pipeline run.
    Provides get/set/update operations with automatic persistence.
    All agents share one StateManager instance via the Orchestrator.
    """

    # Pipeline steps in execution order
    PIPELINE_STEPS = [
        "intake",
        "context",
        "clarification",
        "brd",
        "story",
        "plan",
        "code",
        "git_post_code",
        "review",
        "git_post_review",
        "sanity",
        "release",
    ]

    def __init__(self, feature_folder: str, run_id: str):
        self.state_path = Path(feature_folder) / "run_state.json"
        self.run_id = run_id

        if self.state_path.exists():
            self._load()
        else:
            self._initialise(run_id)

    def _initialise(self, run_id: str):
        """Create a fresh run_state.json for a new run."""
        self._state = {
            "run_id": run_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "status": "running",
            "current_step": None,
            "pending_reroute": None,
            "completed_steps": [],
            "bypassed_steps": [],
            "failed_steps": [],
            # Agent outputs written here as steps complete
            "requirement_object": None,
            "ambiguity_flags": [],
            "greenfield_flag": False,
            "context_findings": None,
            "dependency_flags": [],
            "scope_locked": False,
            "brd_path": None,
            "brd_signed_flag": False,
            "stories_complete": False,
            "plan_approved_flag": False,
            "code_plan_path": None,
            "code_gen_complete": False,
            "review_approved_flag": False,
            "sanity_result": None,
            "run_complete": False,
            # HITL decision log
            "hitl_decisions": [],
            # Assumption registry path
            "assumption_registry_path": None,
        }
        self._save()

    def _load(self):
        with open(self.state_path, "r", encoding="utf-8") as f:
            self._state = json.load(f)

    def _save(self):
        self._state["updated_at"] = datetime.now(timezone.utc).isoformat()
        with open(self.state_path, "w", encoding="utf-8") as f:
            json.dump(self._state, f, indent=2)

    def get(self, key: str, default: Any = None) -> Any:
        return self._state.get(key, default)

    def set(self, key: str, value: Any):
        self._state[key] = value
        self._save()

    def update(self, updates: dict):
        """Update multiple fields at once."""
        self._state.update(updates)
        self._save()

    def mark_step_complete(self, step: str):
        if step not in self._state["completed_steps"]:
            self._state["completed_steps"].append(step)
        self._state["current_step"] = step
        self._save()

    def mark_step_bypassed(self, step: str, reason: str):
        if step not in self._state["bypassed_steps"]:
            self._state["bypassed_steps"].append(step)
        self.log_hitl_decision(step, "bypassed", reason)
        self._save()

    def mark_step_failed(self, step: str, error: str):
        if step not in self._state["failed_steps"]:
            self._state["failed_steps"].append({"step": step, "error": error})
        self._save()

    def is_step_complete(self, step: str) -> bool:
        return (
            step in self._state["completed_steps"] or
            step in self._state["bypassed_steps"]
        )

    def get_next_step(self) -> Optional[str]:
        """Return the next incomplete step in pipeline order."""
        for step in self.PIPELINE_STEPS:
            if not self.is_step_complete(step):
                return step
        return None

    def log_hitl_decision(self, gate: str, decision: str, notes: str = "", payload: Any = None):
        entry = {
            "gate": gate,
            "decision": decision,
            "notes": notes,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        if payload is not None:
            entry["payload"] = payload
        self._state["hitl_decisions"].append(entry)
        self._save()

    def clear_steps(self, step_names: list):
        """Remove the given steps from completed + failed lists so they will re-run.

        Used by the HITL routing layer when the architect asks for a re-run of an
        upstream agent (e.g. 'rerun_clarification' from the BRD sign-off gate).
        """
        if not step_names:
            return
        self._state["completed_steps"] = [
            s for s in self._state["completed_steps"] if s not in step_names
        ]
        self._state["failed_steps"] = [
            f for f in self._state["failed_steps"] if f.get("step") not in step_names
        ]
        self._save()

    def check_prerequisite(self, required_step: str) -> bool:
        """
        Check if a required prior step is complete.
        Agents call this at the start of their run.
        Returns True if ready, False if prerequisite missing.
        """
        return self.is_step_complete(required_step)

    def get_status_summary(self) -> dict:
        return {
            "run_id": self._state["run_id"],
            "status": self._state["status"],
            "completed": self._state["completed_steps"],
            "bypassed": self._state["bypassed_steps"],
            "failed": [s["step"] for s in self._state["failed_steps"]],
            "next": self.get_next_step(),
        }

    def close(self):
        self._state["status"] = "complete"
        self._state["run_complete"] = True
        self._save()

    def reset(self):
        """Archive current state and initialise fresh."""
        if self.state_path.exists():
            archive_path = self.state_path.parent / f"run_state_archive_{self.run_id}.json"
            self.state_path.rename(archive_path)
        self._initialise(self.run_id)
