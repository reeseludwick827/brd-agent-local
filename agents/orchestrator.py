# agents/orchestrator.py

import json
import sys
from pathlib import Path
from typing import Any, Optional

from rich.console import Console
from rich.prompt import Prompt, Confirm

from utils.hitl_bridge import (
    HITLRequest, HITLResponse,
    write_pending, write_response, wait_for_response, clear as hitl_clear,
)

console = Console()


ALL_ROUTES = (
    "approve",
    "request_changes",
    "rerun_clarification",
    "reingest_kb",
    "edit_scope",
    "edit_assumptions",
    "pm_bypass",
)


# Which pipeline steps are invalidated when a given route fires at a gate.
# Example: rerun_clarification invalidates clarification + brd so both re-run.
ROUTE_INVALIDATES = {
    "request_changes": ["brd"],
    "rerun_clarification": ["clarification", "brd"],
    "reingest_kb":         ["context", "clarification", "brd"],
    "edit_scope":          ["brd"],
    "edit_assumptions":    ["brd"],
}


_ROUTE_DESCRIPTIONS = {
    "approve":              "Accept the artifact as-is, proceed to the next step",
    "request_changes":      "Re-generate with free-text feedback",
    "rerun_clarification":  "Re-run clarification, targeted at specific gap topics",
    "reingest_kb":          "Add new KB files and/or re-ingest the RAG index, then resume",
    "edit_scope":           "Patch locked_scope.json directly (JSON merge), then re-run BRD",
    "edit_assumptions":     "Patch assumption_registry.json directly, then re-run BRD",
    "pm_bypass":            "Sign off with Architect only; PM is unavailable",
}


def _safe_json_parse(raw: str) -> dict:
    if not raw or not raw.strip():
        return {}
    try:
        return json.loads(raw)
    except Exception:
        return {}


class Orchestrator:
    """
    Pipeline manager. Sequences agents, manages HITL gates,
    handles --step, --from, and full pipeline run modes.
    """

    STAGE_MAP = {
        "intake":         "Stage 1 — Requirement Gathering",
        "context":        "Stage 1 — Requirement Gathering",
        "clarification":  "Stage 1 — Requirement Gathering",
        "brd":            "Stage 1 — Requirement Gathering",
        "story":          "Stage 2 — Planning",
        "plan":           "Stage 2 — Planning",
        "code":           "Stage 3 — Development",
        "git_post_code":  "Stage 3 — Development",
        "review":         "Stage 3 — Development",
        "git_post_review":"Stage 3 — Development",
        "sanity":         "Stage 4 — Sanity & Release",
        "release":        "Stage 4 — Sanity & Release",
    }

    def __init__(self, config, kb, logger, state, llm, feature_folder, run_id, rag=None):
        self.config = config
        self.kb = kb
        self.logger = logger
        self.state = state
        self.llm = llm
        self.feature_folder = feature_folder
        self.run_id = run_id
        self.rag = rag

    def _get_agent(self, step_name: str):
        """Lazy import and instantiate the agent for a given step."""
        shared = dict(
            config=self.config,
            kb=self.kb,
            logger=self.logger,
            state=self.state,
            llm=self.llm,
            feature_folder=self.feature_folder,
        )

        if step_name == "intake":
            from agents.intake_agent import IntakeAgent
            return IntakeAgent(**shared)
        elif step_name == "context":
            from agents.context_agent import ContextAgent
            return ContextAgent(**shared, rag=self.rag)
        elif step_name == "clarification":
            from agents.clarification_agent import ClarificationAgent
            return ClarificationAgent(**shared, orchestrator=self)
        elif step_name == "brd":
            from agents.brd_agent import BRDAgent
            return BRDAgent(**shared, rag=self.rag, orchestrator=self)
        elif step_name == "story":
            from agents.story_agent import StoryAgent
            return StoryAgent(**shared)
        elif step_name == "plan":
            from agents.plan_agent import PlanAgent
            return PlanAgent(**shared)
        elif step_name == "code":
            from agents.code_agent import CodeAgent
            return CodeAgent(**shared)
        elif step_name in ("git_post_code", "git_post_review"):
            from agents.git_agent import GitAgent
            return GitAgent(**shared, git_phase=step_name)
        elif step_name == "review":
            from agents.review_agent import ReviewAgent
            return ReviewAgent(**shared)
        elif step_name == "sanity":
            from agents.sanity_agent import SanityAgent
            return SanityAgent(**shared)
        elif step_name == "release":
            from agents.release_agent import ReleaseAgent
            return ReleaseAgent(**shared)
        else:
            raise ValueError(f"Unknown step: {step_name}")

    def _run_step_internal(self, step_name: str) -> bool:
        """
        Execute one pipeline step.
        Returns True if step completed successfully, False if it failed.
        """
        if self.state.is_step_complete(step_name):
            self.logger.info("orchestrator", f"Step '{step_name}' already complete — skipping")
            return True

        stage = self.STAGE_MAP.get(step_name, "")
        self.logger.section(f"{stage} — {step_name.upper().replace('_', ' ')}")
        self.state.set("current_step", step_name)

        agent = self._get_agent(step_name)

        try:
            success = agent.run()
            if success:
                self.state.mark_step_complete(step_name)
                self.logger.success("orchestrator", f"Step '{step_name}' complete")
                # Trigger context graph SVG if this step is a milestone
                if step_name in self.config.context_graph_milestones:
                    self._trigger_svg(step_name)
            return success
        except KeyboardInterrupt:
            self.logger.warn("orchestrator", "Run interrupted by user")
            sys.exit(0)
        except Exception as e:
            self.logger.error("orchestrator", f"Step '{step_name}' failed: {e}")
            self.state.mark_step_failed(step_name, str(e))
            return False

    def _trigger_svg(self, milestone: str):
        """Generate context graph SVG snapshot at a milestone."""
        from utils.svg_generator import generate_context_graph_svg
        import os
        svg_names = {
            "context": ("context_graph_pre_brd.svg",     "Pre-BRD"),
            "plan":    ("context_graph_pre_plan.svg",     "Pre-Plan"),
            "release": ("context_graph_post_release.svg", "Post-Release"),
        }
        filename, label = svg_names.get(milestone, (f"context_graph_{milestone}.svg", milestone))
        out_path = os.path.join(self.feature_folder, "ContextGraphs", filename)
        try:
            generate_context_graph_svg(
                graph_json_path=str(self.kb.graph_path),
                output_path=out_path,
                snapshot_name=label,
                title=f"{self.config.epic_name} / {self.config.feature_name} — {label}",
            )
            self.logger.info("orchestrator", f"Context graph SVG saved: {out_path}")
        except Exception as e:
            self.logger.warn("orchestrator", f"SVG generation failed (non-blocking): {e}")

    def hitl_gate(self, gate_name: str, prompt_message: str, artifact_path: str = "") -> str:
        """Legacy single-string HITL gate — kept for backward compatibility.

        New agents should use `hitl_gate_with_routes()` instead to get
        structured routing (approve / request_changes / rerun_clarification /
        reingest_kb / edit_scope / edit_assumptions).
        """
        if self.config.hitl_mode == "auto_approve":
            self.logger.info("orchestrator", f"HITL gate '{gate_name}' auto-approved")
            self.state.log_hitl_decision(gate_name, "auto_approved", "hitl_mode=auto_approve")
            return "approve"

        self.logger.hitl("orchestrator", prompt_message)
        if artifact_path:
            console.print(f"[dim]Artifact: {artifact_path}[/dim]")

        response = Prompt.ask("\n  Your response")
        self.state.log_hitl_decision(gate_name, response[:200], "")
        return response.strip()

    def hitl_gate_with_routes(
        self,
        gate_name: str,
        allowed_routes: list,
        artifact_paths: dict,
        context: Optional[dict] = None,
    ) -> HITLResponse:
        """Pause pipeline for structured human input at a HITL gate.

        Writes `hitl_pending.json` in the feature folder describing the gate,
        then blocks until `hitl_response.json` appears. The CLI frontend writes
        the response inline via `_cli_prompt_for_routed_response`; the Streamlit
        UI writes it via a button click. In auto_approve mode the gate resolves
        to {route: "approve"} immediately.
        """
        # Validate allowed_routes early so misuse is caught at the gate, not later.
        for r in allowed_routes:
            if r not in ALL_ROUTES:
                raise ValueError(f"Unknown HITL route '{r}' at gate '{gate_name}'")

        if self.config.hitl_mode == "auto_approve":
            self.logger.info("orchestrator", f"HITL gate '{gate_name}' auto-approved")
            self.state.log_hitl_decision(gate_name, "auto_approved", "hitl_mode=auto_approve")
            return HITLResponse(route="approve", payload=None, notes="auto_approve")

        request = HITLRequest(
            gate=gate_name,
            allowed_routes=list(allowed_routes),
            artifact_paths=dict(artifact_paths or {}),
            context=dict(context or {}),
        )
        write_pending(self.feature_folder, request)
        self.state.set("current_step", f"hitl:{gate_name}")

        if self.config.ui_mode == "streamlit":
            self.logger.hitl("orchestrator", f"Gate '{gate_name}' — waiting for Streamlit response")
            response = wait_for_response(self.feature_folder, request_id=request.request_id)
        else:
            response = self._cli_prompt_for_routed_response(request)
            hitl_clear(self.feature_folder)

        self._dispatch_route(gate_name, response)
        return response

    def _cli_prompt_for_routed_response(self, request: HITLRequest) -> HITLResponse:
        """Interactive CLI implementation of the routed gate.

        Presents the allowed routes, reads a route choice, and collects a
        payload where needed (feedback text, gap list, scope edits, etc.).
        """
        console.print(f"\n[bold yellow]⏸  HITL gate: {request.gate}[/bold yellow]")
        for label, path in request.artifact_paths.items():
            console.print(f"  [dim]{label}:[/dim] {path}")
        if request.context:
            for k, v in request.context.items():
                console.print(f"  [dim]{k}:[/dim] {v}")

        console.print("\n[bold]Options:[/bold]")
        for r in request.allowed_routes:
            console.print(f"  [cyan]{r}[/cyan] — {_ROUTE_DESCRIPTIONS.get(r, '')}")
        choice = Prompt.ask("\nRoute", choices=list(request.allowed_routes), default=request.allowed_routes[0])

        payload: Any = None
        notes = ""
        if choice == "request_changes":
            notes = Prompt.ask("Describe the changes you want")
            payload = notes
        elif choice == "rerun_clarification":
            raw = Prompt.ask("List the gap topics (comma-separated) you want re-explored")
            payload = [g.strip() for g in raw.split(",") if g.strip()]
        elif choice == "reingest_kb":
            raw = Prompt.ask(
                "Optional: paths to new KB files/folders to add (comma-separated, blank to just re-ingest existing)",
                default="",
            )
            payload = [p.strip() for p in raw.split(",") if p.strip()]
        elif choice == "edit_scope":
            console.print("[dim]Paste a JSON patch to merge into locked_scope.json (empty to cancel):[/dim]")
            raw = input()
            payload = _safe_json_parse(raw)
        elif choice == "edit_assumptions":
            console.print("[dim]Paste a JSON patch to merge into assumption_registry.json (empty to cancel):[/dim]")
            raw = input()
            payload = _safe_json_parse(raw)

        return HITLResponse(route=choice, payload=payload, notes=notes, request_id=request.request_id)

    def _dispatch_route(self, gate_name: str, response: HITLResponse):
        """Apply side-effects of a routed HITL response.

        - Log the decision (with payload) to run_state.
        - Mutate state / files as the route demands.
        - Invalidate downstream completed steps so they re-run.
        """
        route = response.route
        self.state.log_hitl_decision(gate_name, route, response.notes, payload=response.payload)

        if route in ("approve", "pm_bypass"):
            return
        if route == "request_changes":
            # Agent re-runs with feedback already baked into state by the caller.
            self.state.set("brd_change_feedback", response.payload or response.notes or "")
        elif route == "rerun_clarification":
            self.state.set("reopen_gaps", response.payload or [])
            self.state.set("scope_locked", False)
        elif route == "reingest_kb":
            self._reingest_kb(response.payload or [])
        elif route == "edit_scope":
            self._apply_json_patch("BRD/locked_scope.json", response.payload or {})
        elif route == "edit_assumptions":
            self._apply_json_patch("BRD/assumption_registry.json", response.payload or {})

        invalidate = ROUTE_INVALIDATES.get(route, [])
        if gate_name == "scope_lock" and route == "request_changes":
            invalidate = ["clarification", "brd"]
        if invalidate:
            self.state.clear_steps(invalidate)
            self.state.set("pending_reroute", {"route": route, "invalidates": invalidate})
            self.logger.info("orchestrator", f"Route '{route}' invalidated steps: {invalidate}")

    def _reingest_kb(self, extra_paths: list):
        """Add any supplied files/folders into the RAG source dir, then re-ingest."""
        if self.rag is None:
            self.logger.warn("orchestrator", "reingest_kb requested but RAG is disabled — no-op")
            return
        rag_cfg = getattr(self.config, "rag", {}) or {}
        source_dir = Path(rag_cfg.get("source_dir", "./SDLC_Folder"))
        source_dir.mkdir(parents=True, exist_ok=True)

        import shutil
        for raw in extra_paths or []:
            src = Path(raw)
            if not src.exists():
                self.logger.warn("orchestrator", f"reingest_kb: path not found — {src}")
                continue
            dest = source_dir / src.name
            try:
                if src.is_dir():
                    shutil.copytree(src, dest, dirs_exist_ok=True)
                else:
                    shutil.copy2(src, dest)
                self.logger.info("orchestrator", f"Added to KB source: {dest}")
            except Exception as e:
                self.logger.warn("orchestrator", f"Failed to copy {src}: {e}")

        try:
            report = self.rag.ingest(str(source_dir), force=True)
            self.logger.success("orchestrator", f"RAG re-ingest: {report.summary()}")
        except Exception as e:
            self.logger.warn("orchestrator", f"RAG re-ingest failed: {e}")

    def _apply_json_patch(self, relative_path: str, patch: dict):
        """Shallow merge `patch` into the JSON file at feature_folder/relative_path."""
        if not isinstance(patch, dict) or not patch:
            self.logger.warn("orchestrator", f"edit payload for {relative_path} empty — skipping")
            return
        full_path = Path(self.feature_folder) / relative_path
        try:
            current = json.loads(full_path.read_text(encoding="utf-8")) if full_path.exists() else {}
        except Exception as e:
            self.logger.warn("orchestrator", f"Could not read {full_path}: {e}")
            return
        current.update(patch)
        full_path.write_text(json.dumps(current, indent=2), encoding="utf-8")
        self.logger.info("orchestrator", f"Patched {relative_path}: {list(patch.keys())}")

    def run_full_pipeline(self):
        """Run all pipeline steps in sequence."""
        self.logger.section("SDLC Agent — Full Pipeline Run")
        self.logger.info("orchestrator", f"Run ID: {self.run_id}")

        from utils.state_manager import StateManager
        for step in StateManager.PIPELINE_STEPS:
            try:
                self._get_agent(step)
            except ModuleNotFoundError:
                self.logger.info(
                    "orchestrator",
                    f"Step '{step}' not implemented in this build — ending pipeline cleanly"
                )
                break

            success = self._run_step_internal(step)
            if not success:
                reroute = self.state.get("pending_reroute")
                if reroute:
                    invalidates = reroute.get("invalidates") or []
                    self.state.set("pending_reroute", None)
                    self.logger.info(
                        "orchestrator",
                        f"Resuming conditional route '{reroute.get('route')}' from: {invalidates}",
                    )
                    rerun_ok = True
                    for rerun_step in invalidates:
                        if rerun_step not in StateManager.PIPELINE_STEPS:
                            continue
                        try:
                            self._get_agent(rerun_step)
                        except ModuleNotFoundError:
                            continue
                        if not self._run_step_internal(rerun_step):
                            rerun_ok = False
                            break
                    if rerun_ok:
                        continue
                console.print(
                    f"\n[bold red]Pipeline stopped at step: {step}[/bold red]\n"
                    f"Check the error above. Fix the issue and run:\n"
                    f"  python main.py from {step}"
                )
                return

        self.state.close()
        self.logger.section("Pipeline Complete")
        self._print_summary()

    def run_step(self, step_name: str):
        """Run a single named step."""
        self._run_step_internal(step_name)

    def run_from_step(self, step_name: str):
        """Run from a named step through to the end."""
        from utils.state_manager import StateManager
        steps = StateManager.PIPELINE_STEPS
        if step_name not in steps:
            console.print(f"[red]Unknown step: {step_name}[/red]")
            return
        start_idx = steps.index(step_name)
        for step in steps[start_idx:]:
            success = self._run_step_internal(step)
            if not success:
                console.print(f"[red]Stopped at: {step}[/red]")
                return
        self.state.close()
        self._print_summary()

    # ── HITL helpers ───────────────────────────────────────────────

    def _print_summary(self):
        from rich.table import Table as RTable
        summary = self.state.get_status_summary()
        t = RTable(title="Run Summary", show_header=True)
        t.add_column("Field", style="cyan")
        t.add_column("Value", style="white")
        t.add_row("Run ID", summary["run_id"])
        t.add_row("Status", f"[green]{summary['status']}[/green]")
        t.add_row("Completed", ", ".join(summary["completed"]) or "none")
        t.add_row("Bypassed", ", ".join(summary["bypassed"]) or "none")
        t.add_row("Failed", ", ".join(summary["failed"]) or "none")
        t.add_row("Feature Folder", self.feature_folder)
        console.print(t)
