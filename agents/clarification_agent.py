# agents/clarification_agent.py

import json
import os
import time
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt

from prompts import (
    CLARIFICATION_SYSTEM,
    CLARIFICATION_BUILD_QUESTIONS_USER,
    CLARIFICATION_BUILD_SCOPE_USER,
    render,
)

console = Console()


class ClarificationAgent:
    """
    Scope locking through targeted Q&A.
    Entry: context_summary.json + ambiguity_flags
    Exit: locked_scope.json + assumption_registry.json
    """

    AGENT_ID = "clarification_agent"

    def __init__(self, config, kb, logger, state, llm, feature_folder, orchestrator=None):
        self.config = config
        self.kb = kb
        self.logger = logger
        self.state = state
        self.llm = llm
        self.feature_folder = feature_folder
        # Orchestrator reference (optional) — gives the agent access to routed
        # HITL gates. When absent (e.g. unit tests calling the agent directly)
        # the agent falls back to the inline CLI confirmation flow.
        self.orchestrator = orchestrator

    def run(self) -> bool:
        self.logger.agent_start(
            self.AGENT_ID,
            "Presenting context, asking clarification questions, locking scope"
        )

        # Step 1: Load context and flags
        context_summary = self._load_context()
        ambiguity_flags = self.state.get("ambiguity_flags", [])
        dependency_flags = self.state.get("dependency_flags", [])

        # Step 2: Present context to architect
        self._present_context(context_summary)

        # Step 3: Build question list
        questions = self._build_questions(context_summary, ambiguity_flags, dependency_flags)
        self.logger.info(self.AGENT_ID, f"Built {len(questions)} clarification questions")

        # Step 4: Run Q&A in configured mode
        if self.config.clarification_mode == "file_based":
            answers = self._file_based_qa(questions)
        else:
            answers = self._interactive_qa(questions)

        # Step 5: Build locked scope from answers
        locked_scope = self._build_locked_scope(questions, answers, context_summary)

        # Step 6: Build assumption registry
        assumption_registry = self._build_assumption_registry(questions, answers)

        # Step 7: Write files
        scope_path = os.path.join(self.feature_folder, "BRD", "locked_scope.json")
        assumption_path = os.path.join(self.feature_folder, "BRD", "assumption_registry.json")

        self.kb.write_json(scope_path, locked_scope)
        self.kb.write_json(assumption_path, assumption_registry)

        # Step 8: HITL — architect confirms scope is final
        self._scope_confirmation_gate(scope_path, locked_scope)

        # Step 9: Update state
        self.state.update({
            "scope_locked": True,
            "assumption_registry_path": assumption_path,
        })

        self.logger.agent_complete(self.AGENT_ID)
        return True

    def _load_context(self) -> dict:
        context_path = os.path.join(self.feature_folder, "context_summary.json")
        if os.path.exists(context_path):
            return self.kb.read_json(context_path)
        return {"greenfield": True, "summary": "No prior context.", "key_findings": []}

    def _present_context(self, context_summary: dict):
        """Display context to architect before asking questions."""
        console.print("\n")
        console.print(Panel(
            f"[bold]Context Summary[/bold]\n\n{context_summary.get('summary', 'No prior context.')}\n\n"
            + ("[bold]Key Findings:[/bold]\n" + "\n".join(
                f"  • {f}" for f in context_summary.get("key_findings", [])
            ) if context_summary.get("key_findings") else "No prior artifacts found — greenfield run."),
            title="[cyan]What already exists in KB[/cyan]",
            border_style="cyan",
        ))

        if context_summary.get("potential_conflicts"):
            console.print("[yellow]⚠  Potential conflicts detected:[/yellow]")
            for c in context_summary["potential_conflicts"]:
                console.print(f"   • {c}")

    def _build_questions(
        self, context_summary: dict, ambiguity_flags: list, dependency_flags: list
    ) -> list:
        """
        Build prioritised question list from all input sources.
        Deduplicates and groups related questions.
        """
        requirement_object = self.state.get("requirement_object", {})
        reopen_gaps = self.state.get("reopen_gaps") or []
        reopen_gaps_block = ""
        if reopen_gaps:
            reopen_gaps_block = (
                "FOCUS GAPS (the architect has explicitly asked that this re-run "
                "target these gaps — generate questions covering ONLY these topics):\n"
                f"{json.dumps(reopen_gaps, indent=2)}\n\n"
            )

        user_prompt = render(
            CLARIFICATION_BUILD_QUESTIONS_USER,
            requirement_object_json=json.dumps(requirement_object, indent=2),
            ambiguity_flags_json=json.dumps(ambiguity_flags, indent=2),
            dependency_flags_json=json.dumps(dependency_flags, indent=2),
            focus_areas_json=json.dumps(context_summary.get("suggested_focus_areas", []), indent=2),
            reopen_gaps_block=reopen_gaps_block,
        )

        try:
            questions = self.llm.call_structured(CLARIFICATION_SYSTEM, user_prompt)
            return questions if isinstance(questions, list) else []
        except Exception as e:
            self.logger.warn(self.AGENT_ID, f"Question generation failed: {e}")
            return []

    def _interactive_qa(self, questions: list) -> dict:
        """
        Interactive Q&A — one question at a time in terminal.
        Returns dict mapping question ID to answer.
        """
        answers = {}

        if not questions:
            console.print("[green]No clarification questions needed — requirement is clear.[/green]")
            return answers

        total = len(questions)
        console.print(f"\n[bold cyan]Clarification — {total} questions[/bold cyan]")
        console.print("[dim]Type your answer, 'skip' to defer, or 'done' to stop early.[/dim]\n")

        for i, q in enumerate(questions, 1):
            risk_colour = {"HIGH": "red", "MEDIUM": "yellow", "LOW": "green"}.get(
                q.get("risk_if_wrong", "MEDIUM"), "yellow"
            )
            console.print(
                f"[bold]Question {i} of {total}[/bold] "
                f"[{risk_colour}][{q.get('risk_if_wrong', 'MEDIUM')} risk][/{risk_colour}]"
            )
            console.print(f"[cyan]{q['question']}[/cyan]")
            console.print(f"[dim]Why this matters: {q.get('why_important', '')}[/dim]")

            answer = Prompt.ask("Your answer")

            if answer.lower() == "done":
                self.logger.info(self.AGENT_ID, f"Architect ended Q&A early at question {i}")
                break

            answers[q["id"]] = answer
            console.print()

        return answers

    def _file_based_qa(self, questions: list) -> dict:
        """
        File-based Q&A — write questions to file, wait for architect to answer.
        """
        if not questions:
            return {}

        qa_path = os.path.join(self.feature_folder, "clarification.txt")

        # Write questions file
        lines = [
            "SDLC Agent — Clarification Questions",
            f"Feature: {self.config.epic_name} / {self.config.feature_name}",
            "=" * 60,
            "",
            "Instructions:",
            "  Add your answer after each question on the line marked ANSWER:",
            "  Type 'skip' to defer a question.",
            "  Save the file and return to the terminal when done.",
            "",
            "=" * 60,
            "",
        ]

        for q in questions:
            lines.extend([
                f"[{q['id']}] {q['category'].upper()} | Risk: {q.get('risk_if_wrong', 'MEDIUM')}",
                f"QUESTION: {q['question']}",
                f"WHY: {q.get('why_important', '')}",
                f"DEFAULT IF SKIPPED: {q.get('default_assumption', 'Will be logged as assumption')}",
                "ANSWER: ",
                "",
            ])

        self.kb.write(qa_path, "\n".join(lines), backup=False)

        console.print(f"\n[bold yellow]Questions written to:[/bold yellow] {qa_path}")
        console.print("Open the file, add your answers after ANSWER:, save, then press Enter.")
        input("  Press Enter when ready...")

        # Read back answers
        return self._parse_qa_file(qa_path, questions)

    def _parse_qa_file(self, qa_path: str, questions: list) -> dict:
        """Parse the answered clarification.txt file."""
        try:
            content = self.kb.read(qa_path)
        except Exception:
            return {}

        answers = {}
        lines = content.split("\n")

        for q in questions:
            qid = q["id"]
            # Find the ANSWER: line after this question's ID marker
            for i, line in enumerate(lines):
                if f"[{qid}]" in line:
                    # Look for ANSWER: within next 10 lines
                    for j in range(i, min(i + 10, len(lines))):
                        if lines[j].startswith("ANSWER:"):
                            answer_text = lines[j][len("ANSWER:"):].strip()
                            if answer_text:
                                answers[qid] = answer_text
                            break
                    break

        return answers

    def _build_locked_scope(self, questions: list, answers: dict, context_summary: dict) -> dict:
        """
        Build locked_scope.json from answers and requirement object.
        """
        requirement_object = self.state.get("requirement_object", {})
        qa_pairs = [
            {
                "question": q["question"],
                "answer": answers.get(q["id"], "SKIPPED — " + q.get("default_assumption", "no default")),
            }
            for q in questions
        ]

        user_prompt = render(
            CLARIFICATION_BUILD_SCOPE_USER,
            requirement_object_json=json.dumps(requirement_object, indent=2),
            qa_pairs_json=json.dumps(qa_pairs, indent=2),
        )

        try:
            return self.llm.call_structured(CLARIFICATION_SYSTEM, user_prompt)
        except Exception as e:
            self.logger.warn(self.AGENT_ID, f"Scope building failed: {e}")
            return {
                "in_scope": requirement_object.get("stated_scope", []),
                "out_of_scope": [],
                "deferred": [],
                "confirmed_actors": requirement_object.get("actors", []),
                "confirmed_dependencies": requirement_object.get("known_dependencies", []),
                "confirmed_channels": requirement_object.get("channels", []),
                "boundary_notes": "Scope built from requirement only — clarification failed",
                "scope_confidence": "LOW",
            }

    def _build_assumption_registry(self, questions: list, answers: dict) -> dict:
        """
        Build assumption_registry.json.
        Every skipped or unanswered question becomes a logged assumption.
        """
        assumptions = []

        for q in questions:
            answer = answers.get(q["id"], "")
            if not answer or answer.lower() == "skip":
                assumptions.append({
                    "id": f"ASM-{q['id']}",
                    "statement": q.get("default_assumption", f"Assuming default for: {q['question']}"),
                    "basis": "Unanswered clarification question",
                    "risk_if_wrong": q.get("risk_if_wrong", "MEDIUM"),
                    "question": q["question"],
                    "owner": "Architect",
                    "status": "OPEN",
                })
            elif len(answer) < 10:  # Very short answer — flag as potentially incomplete
                assumptions.append({
                    "id": f"ASM-{q['id']}-VERIFY",
                    "statement": f"Answer to '{q['question']}' was brief — verify: '{answer}'",
                    "basis": "Short answer may need elaboration",
                    "risk_if_wrong": "LOW",
                    "question": q["question"],
                    "owner": "Architect",
                    "status": "MONITOR",
                })

        return {
            "feature": f"{self.config.epic_name}/{self.config.feature_name}",
            "total_assumptions": len(assumptions),
            "high_risk_count": sum(1 for a in assumptions if a.get("risk_if_wrong") == "HIGH"),
            "assumptions": assumptions,
        }

    def _scope_confirmation_gate(self, scope_path: str, locked_scope: dict):
        """HITL gate — architect confirms scope is final.

        When wired to an orchestrator this routes through the structured
        `hitl_gate_with_routes`; otherwise it falls back to an inline prompt
        for backward compatibility with unit tests that instantiate the
        agent directly.
        """
        console.print("\n[bold]Scope Summary:[/bold]")
        console.print(f"  In scope:    {len(locked_scope.get('in_scope', []))} items")
        console.print(f"  Out of scope:{len(locked_scope.get('out_of_scope', []))} items")
        console.print(f"  Deferred:    {len(locked_scope.get('deferred', []))} items")
        console.print(f"  Confidence:  {locked_scope.get('scope_confidence', 'MEDIUM')}")
        console.print(f"\n  Full scope: {scope_path}")

        if self.config.hitl_mode == "auto_approve":
            self.logger.info(self.AGENT_ID, "Scope auto-confirmed (auto_approve mode)")
            return

        if self.orchestrator is not None:
            allowed = [
                "approve", "request_changes", "rerun_clarification",
                "reingest_kb", "edit_scope", "edit_assumptions",
            ]
            response = self.orchestrator.hitl_gate_with_routes(
                gate_name="scope_lock",
                allowed_routes=allowed,
                artifact_paths={"locked_scope": scope_path},
                context={
                    "in_scope_count": len(locked_scope.get("in_scope", [])),
                    "scope_confidence": locked_scope.get("scope_confidence", "MEDIUM"),
                },
            )
            if response.route == "approve":
                self.logger.success(self.AGENT_ID, "Scope confirmed by Architect")
                return
            if response.route == "request_changes":
                self.logger.info(self.AGENT_ID, f"Re-running clarification: {response.notes}")
                self.run()
                return
            # rerun_clarification / reingest_kb / edit_scope / edit_assumptions
            # all invalidate state through the orchestrator's _dispatch_route;
            # the pipeline loop re-enters clarification on the next iteration.
            return

        # Fallback: inline prompt (orchestrator-less call path)
        console.print(
            "\n[bold yellow]Confirm scope is locked?[/bold yellow]\n"
            "  [green]approve[/green] | [yellow]changes[/yellow] | [red]bypass[/red]"
        )
        response = Prompt.ask("  Your decision")
        if response.lower() in ("approve", "y", "yes"):
            self.logger.success(self.AGENT_ID, "Scope confirmed by Architect")
        elif response.lower() == "bypass":
            self.logger.warn(self.AGENT_ID, "Scope confirmation bypassed")
            self.state.log_hitl_decision("scope_lock", "bypassed", "architect chose to bypass")
        else:
            console.print("[yellow]Restarting clarification...[/yellow]")
            self.run()
