# SDLC Agent — Stage 1: Requirement Gathering

**Version 1.0 | Phase 1 — Local POC**
*Entry: Raw requirement from Architect → Exit: Signed BRD stored in KB*

---

## Table of Contents

1. [Stage Overview](#1-stage-overview)
2. [Orchestrator](#2-orchestrator)
3. [Intake Agent](#3-intake-agent)
4. [Context Agent](#4-context-agent)
5. [Clarification Agent](#5-clarification-agent)
6. [BRD Agent](#6-brd-agent)
7. [Stage 1 Validation](#7-stage-1-validation)

---

## 1. Stage Overview

**Entry condition:** Stage 0 complete. `python main.py init` passes all checks.

**Exit condition:**
- `BRD_{epic}_{feature}_v1.md` written to `KB/{epic}/{feature}/BRD/`
- `BRD_{epic}_{feature}_signed.md` written after Architect + PM sign-off
- `knowledge_graph.json` updated with BRD node
- Context Graph SVG #1 generated at `ContextGraphs/context_graph_pre_brd.svg`
- `run_state.json` has `brd_signed_flag: true`

**Agents in this stage:**
```
Orchestrator
  └── Intake Agent          ← normalises requirement input
  └── Context Agent         ← KB lookup + SVG #1
  └── Clarification Agent   ← scope locking Q&A
  └── BRD Agent             ← generates + versions BRD
```

**New files created in this stage:**
```
agents/
  ├── orchestrator.py
  ├── intake_agent.py
  ├── context_agent.py
  ├── clarification_agent.py
  └── brd_agent.py
```

---

## 2. Orchestrator

**File:** `agents/orchestrator.py`

Sequences all agents, manages HITL gates, injects shared utilities into every agent. The Orchestrator does not do domain work — it coordinates.

```python
# agents/orchestrator.py

import sys
from typing import Optional
from rich.console import Console
from rich.prompt import Prompt, Confirm

console = Console()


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

    def __init__(self, config, kb, logger, state, llm, feature_folder, run_id):
        self.config = config
        self.kb = kb
        self.logger = logger
        self.state = state
        self.llm = llm
        self.feature_folder = feature_folder
        self.run_id = run_id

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
            return ContextAgent(**shared)
        elif step_name == "clarification":
            from agents.clarification_agent import ClarificationAgent
            return ClarificationAgent(**shared)
        elif step_name == "brd":
            from agents.brd_agent import BRDAgent
            return BRDAgent(**shared)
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
            "context_agent": ("context_graph_pre_brd.svg",     "Pre-BRD"),
            "plan_agent":    ("context_graph_pre_plan.svg",     "Pre-Plan"),
            "release_agent": ("context_graph_post_release.svg", "Post-Release"),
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
        """
        Pause pipeline for human input at a HITL gate.
        Returns the human's response string.
        In auto_approve mode — returns 'approve' immediately.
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

    def run_full_pipeline(self):
        """Run all pipeline steps in sequence."""
        self.logger.section("SDLC Agent — Full Pipeline Run")
        self.logger.info("orchestrator", f"Run ID: {self.run_id}")

        from utils.state_manager import StateManager
        for step in StateManager.PIPELINE_STEPS:
            success = self._run_step_internal(step)
            if not success:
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
```

---

## 3. Intake Agent

**File:** `agents/intake_agent.py`

Ingests the requirement in any format, normalises it to a structured object, and flags ambiguities. Thinks like a Senior BA reading a brief.

```python
# agents/intake_agent.py

import os
import re
import json
from pathlib import Path
from typing import Optional
from rich.console import Console
from rich.prompt import Prompt

console = Console()

# Static weasel word patterns — no LLM needed for this check
WEASEL_PATTERNS = [
    r"\bshould\b", r"\busually\b", r"\btypically\b", r"\bmight\b",
    r"\bmaybe\b", r"\bprobably\b", r"\bsometimes\b", r"\bgenerally\b",
    r"\bapproximately\b", r"\baround\b", r"\bbasically\b", r"\bsomehow\b",
]

WEASEL_RE = re.compile("|".join(WEASEL_PATTERNS), re.IGNORECASE)


class IntakeAgent:
    """
    Requirement ingestion and normalisation.
    Entry: raw input (text, file path)
    Exit: structured requirement_object in run_state.json
    """

    AGENT_ID = "intake_agent"

    SYSTEM_PROMPT = """You are a Senior Business Analyst conducting requirements intake.
Your job is to read a raw requirement and extract a structured understanding of it.
Think carefully about what is stated, what is implied, and what is missing.
Never invent information. If something is unclear, flag it — do not assume.
Respond ONLY with valid JSON. No preamble."""

    def __init__(self, config, kb, logger, state, llm, feature_folder):
        self.config = config
        self.kb = kb
        self.logger = logger
        self.state = state
        self.llm = llm
        self.feature_folder = feature_folder

    def run(self) -> bool:
        self.logger.agent_start(self.AGENT_ID, "Ingesting and normalising requirement input")

        # Step 1: Get raw input
        raw_input = self._get_raw_input()
        if not raw_input:
            self.logger.error(self.AGENT_ID, "No requirement input provided")
            return False

        self.logger.info(self.AGENT_ID, f"Input received ({len(raw_input)} chars)")

        # Step 2: Detect greenfield
        greenfield = self._detect_greenfield(raw_input)
        self.state.set("greenfield_flag", greenfield)
        self.logger.info(self.AGENT_ID, f"Greenfield: {greenfield}")

        # Step 3: Weasel word check (static — no LLM)
        weasel_flags = self._check_weasel_words(raw_input)
        if weasel_flags:
            self.logger.warn(self.AGENT_ID, f"Weasel words found: {weasel_flags}")

        # Step 4: LLM normalisation
        requirement_object = self._normalise_requirement(raw_input)

        # Step 5: Build ambiguity flags
        ambiguity_flags = self._build_ambiguity_flags(raw_input, requirement_object, weasel_flags)

        # Step 6: Write to state
        self.state.update({
            "requirement_object": requirement_object,
            "ambiguity_flags": ambiguity_flags,
            "raw_input_length": len(raw_input),
        })

        self.logger.info(
            self.AGENT_ID,
            f"Normalised. Actors: {len(requirement_object.get('actors', []))}, "
            f"Ambiguity flags: {len(ambiguity_flags)}"
        )
        self.logger.agent_complete(self.AGENT_ID)
        return True

    def _get_raw_input(self) -> str:
        """
        Get requirement input from user.
        Supports: direct text, file path (.txt .md .xlsx .docx).
        """
        console.print("\n[bold cyan]Intake Agent — Requirement Input[/bold cyan]")
        console.print(
            "Provide the requirement. Options:\n"
            "  1. Type or paste text directly, press Enter twice when done\n"
            "  2. Enter a file path (.txt, .md, .xlsx, .docx)\n"
        )

        response = Prompt.ask("[cyan]Requirement or file path[/cyan]")

        # Check if it's a file path
        if response.strip() and Path(response.strip()).exists():
            return self._read_file(response.strip())

        # Multi-line text input — collect until double Enter
        lines = [response]
        console.print("[dim]Continue typing. Press Enter on empty line to finish.[/dim]")
        while True:
            line = input()
            if line == "":
                break
            lines.append(line)

        return "\n".join(lines).strip()

    def _read_file(self, file_path: str) -> str:
        """Read requirement from a file. Supports txt, md, xlsx, docx."""
        path = Path(file_path)
        suffix = path.suffix.lower()

        if suffix in (".txt", ".md"):
            with open(path, "r", encoding="utf-8") as f:
                return f.read()

        elif suffix == ".xlsx":
            import openpyxl
            wb = openpyxl.load_workbook(path)
            ws = wb.active
            lines = []
            for row in ws.iter_rows(values_only=True):
                row_text = " | ".join(str(c) for c in row if c is not None)
                if row_text.strip():
                    lines.append(row_text)
            return "\n".join(lines)

        elif suffix == ".docx":
            from docx import Document
            doc = Document(path)
            return "\n".join(p.text for p in doc.paragraphs if p.text.strip())

        else:
            # Try reading as plain text anyway
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                return f.read()

    def _detect_greenfield(self, raw_input: str) -> bool:
        """
        Heuristic greenfield detection.
        If repo_path is empty OR if input contains greenfield signals — True.
        """
        if not self.config.repo_path:
            return True

        greenfield_signals = [
            "new service", "new system", "from scratch", "greenfield",
            "brand new", "no existing", "build from", "create new",
        ]
        lower = raw_input.lower()
        return any(sig in lower for sig in greenfield_signals)

    def _check_weasel_words(self, text: str) -> list:
        """
        Static weasel word scan. Returns list of (word, position) tuples.
        No LLM call — pure regex.
        """
        matches = []
        for match in WEASEL_RE.finditer(text):
            # Get surrounding context
            start = max(0, match.start() - 20)
            end = min(len(text), match.end() + 20)
            context = text[start:end].replace("\n", " ")
            matches.append({
                "word": match.group(),
                "context": f"...{context}...",
            })
        return matches

    def _normalise_requirement(self, raw_input: str) -> dict:
        """
        Use LLM to normalise raw input into a structured requirement object.
        """
        user_prompt = f"""Analyse this requirement and extract a structured understanding.

RAW REQUIREMENT:
{raw_input}

EPIC (service context): {self.config.epic_name}
FEATURE (specific work): {self.config.feature_name}

Return a JSON object with this exact structure:
{{
  "summary": "One sentence summary of what is being built",
  "what": "Detailed description of the feature",
  "why": "Business justification — why does this need to exist",
  "who": "Who are the primary users or beneficiaries",
  "actors": ["list", "of", "actors", "mentioned"],
  "constraints": ["list of constraints, limitations, or non-negotiables mentioned"],
  "known_dependencies": ["list of systems, services, or teams mentioned"],
  "channels": ["web", "mobile", "api", "batch — only those mentioned"],
  "stated_scope": ["items explicitly in scope"],
  "implied_scope": ["items implied but not explicitly stated"],
  "confidence": "HIGH if requirement is detailed, MEDIUM if partial, LOW if very sparse"
}}"""

        result = self.llm.call_structured(self.SYSTEM_PROMPT, user_prompt)
        return result

    def _build_ambiguity_flags(
        self, raw_input: str, requirement_object: dict, weasel_flags: list
    ) -> list:
        """
        Build the ambiguity flag list from:
        1. Weasel words found (static)
        2. LLM analysis of gaps in the requirement
        """
        flags = []

        # Add weasel word flags
        for w in weasel_flags:
            flags.append({
                "type": "weasel_word",
                "word": w["word"],
                "context": w["context"],
                "suggested_question": f"What exactly is meant by '{w['word']}' here? Please be specific.",
            })

        # LLM gap analysis
        user_prompt = f"""A requirement has been normalised into this structured object:

{json.dumps(requirement_object, indent=2)}

ORIGINAL TEXT:
{raw_input[:2000]}

Identify gaps, ambiguities, or missing information that a Senior Architect would
want to clarify before starting development. Be specific.

Return a JSON array of flag objects:
[
  {{
    "type": "missing_info | ambiguous_scope | unclear_actor | undefined_behavior | missing_constraint",
    "description": "What is unclear or missing",
    "suggested_question": "The exact question to ask the architect to resolve this"
  }}
]

Return empty array [] if requirement is complete and unambiguous."""

        try:
            llm_flags = self.llm.call_structured(self.SYSTEM_PROMPT, user_prompt)
            if isinstance(llm_flags, list):
                flags.extend(llm_flags)
        except Exception as e:
            self.logger.warn(self.AGENT_ID, f"LLM ambiguity analysis failed: {e}")

        return flags
```

---

## 4. Context Agent

**File:** `agents/context_agent.py`

Queries the local KB for all related artifacts. Builds a context summary that all downstream agents read before starting work. Generates Context Graph SVG #1.

```python
# agents/context_agent.py

import json
import os
from pathlib import Path


class ContextAgent:
    """
    KB lookup and context graph construction.
    Entry: requirement_object in run_state.json
    Exit: context_summary.json, SVG #1, dependency_flags in run_state.json
    """

    AGENT_ID = "context_agent"

    SYSTEM_PROMPT = """You are a Senior Architect conducting a knowledge audit before
starting a new feature. You have been given a set of existing artifacts from a
knowledge base. Your job is to synthesise these into a useful context summary
for the agents that will work on this feature. Be factual. Do not invent.
Highlight what is most relevant. Flag anything that could cause conflicts.
Respond ONLY with valid JSON."""

    def __init__(self, config, kb, logger, state, llm, feature_folder):
        self.config = config
        self.kb = kb
        self.logger = logger
        self.state = state
        self.llm = llm
        self.feature_folder = feature_folder

    def run(self) -> bool:
        self.logger.agent_start(
            self.AGENT_ID,
            "Searching KB for related artifacts and building context graph"
        )

        # Step 1: Check prerequisite
        if not self.state.get("requirement_object"):
            self.logger.error(self.AGENT_ID, "requirement_object not found. Run intake first.")
            return False

        # Step 2: Search KB for related artifacts
        related_artifacts = self._search_kb()
        self.logger.info(
            self.AGENT_ID,
            f"Found {len(related_artifacts)} related artifacts in KB"
        )

        # Step 3: Read and summarise found artifacts
        artifact_summaries = self._read_artifacts(related_artifacts)

        # Step 4: Detect dependency flags
        dependency_flags = self._detect_dependencies(artifact_summaries)

        # Step 5: Build context summary
        context_summary = self._build_context_summary(artifact_summaries, dependency_flags)

        # Step 6: Write context_summary.json
        context_path = os.path.join(self.feature_folder, "context_summary.json")
        self.kb.write_json(context_path, context_summary, backup=False)

        # Step 7: Update state
        self.state.update({
            "context_findings": context_path,
            "dependency_flags": dependency_flags,
            "prior_artifacts_found": len(related_artifacts),
        })

        self.logger.info(
            self.AGENT_ID,
            f"Context summary written: {len(artifact_summaries)} artifacts summarised"
        )
        self.logger.agent_complete(self.AGENT_ID)
        return True

    def _search_kb(self) -> list:
        """
        Search KB for artifacts related to this EPIC and feature.
        Also searches other features under same EPIC for cross-feature context.
        Returns list of file paths.
        """
        results = []

        # Same feature (prior run artifacts)
        feature_artifacts = self.kb.find_artifacts(
            self.config.epic_name,
            self.config.feature_name
        )
        results.extend(feature_artifacts)

        # Same EPIC, different features (cross-feature context)
        epic_artifacts = self.kb.find_artifacts(self.config.epic_name)
        for path in epic_artifacts:
            if path not in results:
                # Exclude current feature's own folder to avoid duplicates
                if self.config.feature_name not in path:
                    results.append(path)

        # Filter to meaningful artifact types only
        meaningful_extensions = {".md", ".json"}
        meaningful_names = {"BRD", "sprint_plan", "STORY", "EPIC", "context_summary"}

        filtered = []
        for path in results:
            p = Path(path)
            if p.suffix in meaningful_extensions:
                # Exclude run_state, run_log, clarification.txt
                skip_names = {"run_state.json", "run_log.json", "clarification.txt",
                             "assumption_registry.json", "knowledge_graph.json"}
                if p.name not in skip_names:
                    filtered.append(path)

        return filtered

    def _read_artifacts(self, artifact_paths: list) -> list:
        """
        Read and produce a summary entry for each artifact.
        Reads full content for small files, truncates large files.
        """
        summaries = []
        MAX_CHARS = 3000  # Truncate individual artifacts at this length

        for path in artifact_paths:
            try:
                content = self.kb.read(path)
                truncated = len(content) > MAX_CHARS
                summaries.append({
                    "path": path,
                    "filename": Path(path).name,
                    "content_preview": content[:MAX_CHARS] + ("...[truncated]" if truncated else ""),
                    "size_chars": len(content),
                    "truncated": truncated,
                })
            except Exception as e:
                self.logger.warn(self.AGENT_ID, f"Could not read {path}: {e}")

        return summaries

    def _detect_dependencies(self, artifact_summaries: list) -> list:
        """
        Static dependency detection from artifact content.
        Looks for service names, API references, team mentions.
        """
        requirement_object = self.state.get("requirement_object", {})
        known_deps = requirement_object.get("known_dependencies", [])

        flags = []

        # Flag known dependencies from requirement
        for dep in known_deps:
            flags.append({
                "type": "known_dependency",
                "description": dep,
                "source": "requirement_object",
                "needs_confirmation": True,
            })

        # Scan prior artifacts for dependency patterns
        dep_patterns = ["depends on", "calls", "integrates with", "requires", "uses service"]
        for summary in artifact_summaries:
            content_lower = summary["content_preview"].lower()
            for pattern in dep_patterns:
                if pattern in content_lower:
                    flags.append({
                        "type": "artifact_dependency_signal",
                        "description": f"Dependency signal '{pattern}' found in {summary['filename']}",
                        "source": summary["path"],
                        "needs_confirmation": True,
                    })
                    break  # One flag per artifact is enough

        return flags

    def _build_context_summary(self, artifact_summaries: list, dependency_flags: list) -> dict:
        """
        Use LLM to synthesise all artifact summaries into a useful context object.
        If no artifacts found — return minimal greenfield context.
        """
        requirement_object = self.state.get("requirement_object", {})

        if not artifact_summaries:
            return {
                "greenfield": True,
                "summary": "No prior artifacts found in KB. This is a greenfield feature.",
                "related_artifacts": [],
                "key_findings": [],
                "potential_conflicts": [],
                "suggested_focus_areas": [
                    "Define all actors from scratch",
                    "No prior business rules to reference",
                    "No existing journeys to build on",
                ],
                "dependency_flags": dependency_flags,
                "confidence": "LOW",
            }

        # Build artifact text for LLM
        artifact_text = "\n\n---\n\n".join([
            f"FILE: {s['filename']}\n{s['content_preview']}"
            for s in artifact_summaries[:10]  # Limit to 10 artifacts
        ])

        user_prompt = f"""You are reviewing existing KB artifacts before starting work on a new feature.

NEW FEATURE:
Epic: {self.config.epic_name}
Feature: {self.config.feature_name}
Requirement summary: {requirement_object.get('summary', 'Not available')}

EXISTING KB ARTIFACTS FOUND:
{artifact_text}

Synthesise a context summary. Return JSON:
{{
  "greenfield": false,
  "summary": "2-3 sentence summary of what already exists and how relevant it is",
  "related_artifacts": [
    {{"path": "filename", "relevance": "HIGH/MEDIUM/LOW", "key_content": "1 sentence"}}
  ],
  "key_findings": ["finding 1", "finding 2"],
  "potential_conflicts": ["any conflicting information or overlapping scope"],
  "suggested_focus_areas": ["areas the Clarification Agent should probe"],
  "dependency_flags": {json.dumps(dependency_flags)},
  "confidence": "HIGH/MEDIUM/LOW"
}}"""

        try:
            return self.llm.call_structured(self.SYSTEM_PROMPT, user_prompt)
        except Exception as e:
            self.logger.warn(self.AGENT_ID, f"LLM context synthesis failed: {e}")
            return {
                "greenfield": False,
                "summary": f"Found {len(artifact_summaries)} related artifacts. LLM synthesis failed — raw artifacts available.",
                "related_artifacts": [{"path": s["path"], "relevance": "UNKNOWN", "key_content": ""} for s in artifact_summaries],
                "key_findings": [],
                "potential_conflicts": [],
                "suggested_focus_areas": [],
                "dependency_flags": dependency_flags,
                "confidence": "LOW",
            }
```

---

## 5. Clarification Agent

**File:** `agents/clarification_agent.py`

Presents existing context to Architect, asks targeted questions, locks scope, and registers assumptions. Supports both interactive and file-based modes. Thinks like a Senior Architect assisting — never interrogating.

```python
# agents/clarification_agent.py

import json
import os
import time
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt

console = Console()


class ClarificationAgent:
    """
    Scope locking through targeted Q&A.
    Entry: context_summary.json + ambiguity_flags
    Exit: locked_scope.json + assumption_registry.json
    """

    AGENT_ID = "clarification_agent"

    SYSTEM_PROMPT = """You are a Senior Architect helping a colleague think through
a new feature before development begins. You are experienced, collaborative, and
thorough. You ask clear, helpful questions — one at a time. You never ask for
information that is already clear. You are not interrogating — you are assisting.
Respond ONLY with valid JSON."""

    def __init__(self, config, kb, logger, state, llm, feature_folder):
        self.config = config
        self.kb = kb
        self.logger = logger
        self.state = state
        self.llm = llm
        self.feature_folder = feature_folder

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

        user_prompt = f"""You are preparing questions for a requirement clarification session
with a Senior Architect. Build a focused, non-redundant question list.

REQUIREMENT:
{json.dumps(requirement_object, indent=2)}

AMBIGUITY FLAGS:
{json.dumps(ambiguity_flags, indent=2)}

DEPENDENCY FLAGS:
{json.dumps(dependency_flags, indent=2)}

CONTEXT FINDINGS:
{json.dumps(context_summary.get('suggested_focus_areas', []), indent=2)}

Rules:
- Maximum 8 questions total
- Each question must be specific and answerable
- Group related questions
- Most important questions first
- Do not ask what is already clearly stated in the requirement
- Think like a Senior Architect who wants to prevent surprises during development

Return JSON array:
[
  {{
    "id": "Q1",
    "category": "scope | dependency | business_rule | actor | technical | priority",
    "question": "The exact question to ask",
    "why_important": "Why this matters for development",
    "default_assumption": "What we will assume if architect says skip",
    "risk_if_wrong": "HIGH/MEDIUM/LOW"
  }}
]"""

        try:
            questions = self.llm.call_structured(self.SYSTEM_PROMPT, user_prompt)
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

        user_prompt = f"""Build a locked scope document from the following inputs.

REQUIREMENT:
{json.dumps(requirement_object, indent=2)}

CLARIFICATION Q&A:
{json.dumps([
    {
        "question": q["question"],
        "answer": answers.get(q["id"], "SKIPPED — " + q.get("default_assumption", "no default"))
    }
    for q in questions
], indent=2)}

Return a locked scope JSON:
{{
  "in_scope": ["specific item 1", "specific item 2"],
  "out_of_scope": ["item explicitly excluded 1"],
  "deferred": ["item deferred to later sprint"],
  "confirmed_actors": ["actor 1", "actor 2"],
  "confirmed_dependencies": ["service or team 1"],
  "confirmed_channels": ["web", "mobile"],
  "boundary_notes": "Any important notes about scope boundaries",
  "scope_confidence": "HIGH/MEDIUM/LOW"
}}"""

        try:
            return self.llm.call_structured(self.SYSTEM_PROMPT, user_prompt)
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
        """HITL gate — architect confirms scope is final."""
        console.print("\n[bold]Scope Summary:[/bold]")
        console.print(f"  In scope:    {len(locked_scope.get('in_scope', []))} items")
        console.print(f"  Out of scope:{len(locked_scope.get('out_of_scope', []))} items")
        console.print(f"  Deferred:    {len(locked_scope.get('deferred', []))} items")
        console.print(f"  Confidence:  {locked_scope.get('scope_confidence', 'MEDIUM')}")
        console.print(f"\n  Full scope: {scope_path}")

        if self.config.hitl_mode == "auto_approve":
            self.logger.info(self.AGENT_ID, "Scope auto-confirmed (auto_approve mode)")
            return

        response = Prompt.ask(
            "\n[bold yellow]Confirm scope is locked and ready for BRD generation?[/bold yellow]\n"
            "  [approve] to confirm | [changes] to go back | [bypass] to proceed without confirming"
        )

        if response.lower() in ("approve", "y", "yes"):
            self.logger.success(self.AGENT_ID, "Scope confirmed by Architect")
        elif response.lower() == "bypass":
            self.logger.warn(self.AGENT_ID, "Scope confirmation bypassed by Architect")
            self.state.log_hitl_decision("scope_lock", "bypassed", "architect chose to bypass")
        else:
            # Re-run clarification
            console.print("[yellow]Restarting clarification...[/yellow]")
            self.run()
```

---

## 6. BRD Agent

**File:** `agents/brd_agent.py`

Generates the full BRD using the standard template, locked scope, assumption registry, and context summary. Handles versioning. Manages the sign-off HITL gate.

```python
# agents/brd_agent.py

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from rich.console import Console
from rich.prompt import Prompt

console = Console()


class BRDAgent:
    """
    BRD generation, versioning, and sign-off management.
    Entry: locked_scope.json + assumption_registry.json + context_summary.json
    Exit: BRD_v1.md + BRD_signed.md (after approval)
    """

    AGENT_ID = "brd_agent"

    SYSTEM_PROMPT = """You are a Senior Business Analyst writing a formal Business
Requirements Document. You think in systems. You are precise, thorough, and clear.
You write in plain English with no weasel words. Every actor is named. Every outcome
is stated. You never inflate confidence — if something is uncertain, you say so.
When writing requirements, you always ask yourself: is this testable? Is this
unambiguous? Could a developer implement this without asking a question?"""

    def __init__(self, config, kb, logger, state, llm, feature_folder):
        self.config = config
        self.kb = kb
        self.logger = logger
        self.state = state
        self.llm = llm
        self.feature_folder = feature_folder

    def run(self) -> bool:
        self.logger.agent_start(self.AGENT_ID, "Generating BRD from locked scope and context")

        # Step 1: Check prerequisites
        if not self.state.get("scope_locked"):
            self.logger.error(self.AGENT_ID, "scope_locked not set. Run clarification first.")
            return False

        # Step 2: Load inputs
        locked_scope = self._load_json("BRD/locked_scope.json")
        assumption_registry = self._load_json("BRD/assumption_registry.json")
        context_summary = self._load_json("context_summary.json")
        requirement_object = self.state.get("requirement_object", {})
        template = self._load_template()

        # Step 3: Determine BRD file path (versioned)
        brd_base = f"BRD_{self.config.artifact_prefix}"
        brd_path = self.kb.get_next_version(
            os.path.join(self.feature_folder, "BRD"),
            brd_base,
            ".md"
        )

        # Step 4: Generate BRD sections
        self.logger.info(self.AGENT_ID, f"Generating {len(template['sections'])} BRD sections...")
        brd_content = self._generate_brd(
            template, locked_scope, assumption_registry,
            context_summary, requirement_object
        )

        # Step 5: Validate BRD
        validation_issues = self._validate_brd(brd_content)
        if validation_issues:
            self.logger.warn(
                self.AGENT_ID,
                f"BRD validation issues: {len(validation_issues)}"
            )
            for issue in validation_issues:
                self.logger.warn(self.AGENT_ID, f"  - {issue}")

        # Step 6: Write BRD file
        self.kb.write(brd_path, brd_content, backup=False)
        self.logger.info(self.AGENT_ID, f"BRD written: {brd_path}")

        # Step 7: Update KB graph
        self.kb.graph_upsert_node(
            self.config.epic_name,
            self.config.feature_name,
            self.config.release_id,
            "brd",
            brd_path,
            confidence="MEDIUM",
        )

        # Step 8: HITL sign-off gate
        signed = self._sign_off_gate(brd_path)

        if signed:
            # Write signed copy
            signed_path = os.path.join(
                self.feature_folder, "BRD",
                f"BRD_{self.config.artifact_prefix}_signed.md"
            )
            self.kb.write(signed_path, brd_content, backup=False)
            self.kb.graph_upsert_node(
                self.config.epic_name,
                self.config.feature_name,
                self.config.release_id,
                "brd_signed",
                signed_path,
                confidence="HIGH",
            )
            self.state.update({
                "brd_path": brd_path,
                "brd_signed_path": signed_path,
                "brd_signed_flag": True,
            })
            self.logger.success(self.AGENT_ID, f"BRD signed: {signed_path}")
        else:
            # Changes requested — re-run
            self.logger.info(self.AGENT_ID, "Changes requested — re-running BRD generation")
            return self.run()

        self.logger.agent_complete(self.AGENT_ID)
        return True

    def _load_json(self, relative_path: str) -> dict:
        full_path = os.path.join(self.feature_folder, relative_path)
        if os.path.exists(full_path):
            return self.kb.read_json(full_path)
        return {}

    def _load_template(self) -> dict:
        template_path = os.path.join("config", "brd_template.json")
        if os.path.exists(template_path):
            with open(template_path, "r") as f:
                return json.load(f)
        # Minimal fallback template
        return {"sections": [
            {"id": "goals", "title": "Goals", "required": True, "prompt": "List goals."},
            {"id": "scope", "title": "Scope", "required": True, "prompt": "Define scope."},
            {"id": "acceptance_criteria", "title": "Acceptance Criteria", "required": True,
             "prompt": "Write AC in Given/When/Then."},
        ]}

    def _generate_brd(
        self,
        template: dict,
        locked_scope: dict,
        assumption_registry: dict,
        context_summary: dict,
        requirement_object: dict,
    ) -> str:
        """
        Generate the full BRD markdown document section by section.
        """
        sections = []

        # BRD header
        version_num = "1"
        date_str = datetime.now().strftime("%Y-%m-%d")
        header = f"""# Business Requirements Document
## {self.config.epic_name} — {self.config.feature_name}

| Field | Value |
|-------|-------|
| Epic | {self.config.epic_name} |
| Feature | {self.config.feature_name} |
| Release | {self.config.release_id} |
| Version | v{version_num} |
| Date | {date_str} |
| Status | DRAFT — Pending Sign-off |
| Confidence | {locked_scope.get('scope_confidence', 'MEDIUM')} |

---
"""
        sections.append(header)

        # Generate each section
        for section in template["sections"]:
            section_content = self._generate_section(
                section, locked_scope, assumption_registry,
                context_summary, requirement_object
            )
            sections.append(section_content)

        return "\n".join(sections)

    def _generate_section(
        self,
        section: dict,
        locked_scope: dict,
        assumption_registry: dict,
        context_summary: dict,
        requirement_object: dict,
    ) -> str:
        """Generate one BRD section using LLM."""

        # Assumptions section — populate from registry, not LLM
        if section["id"] == "assumptions":
            return self._write_assumptions_section(assumption_registry)

        # References section — populate from context, not LLM
        if section["id"] == "references":
            return self._write_references_section(context_summary)

        user_prompt = f"""Write the '{section['title']}' section of a BRD.

SECTION INSTRUCTION: {section['prompt']}

AVAILABLE CONTEXT:
Feature: {self.config.epic_name} / {self.config.feature_name}
Requirement summary: {requirement_object.get('summary', '')}
In scope: {json.dumps(locked_scope.get('in_scope', []))}
Out of scope: {json.dumps(locked_scope.get('out_of_scope', []))}
Actors confirmed: {json.dumps(locked_scope.get('confirmed_actors', []))}
Dependencies confirmed: {json.dumps(locked_scope.get('confirmed_dependencies', []))}
Channels: {json.dumps(locked_scope.get('confirmed_channels', []))}
Prior context: {context_summary.get('summary', 'No prior context')}

RULES:
- No weasel words (should, usually, typically, might, maybe)
- Every actor must be named specifically — never 'the system' or 'the user'
- Every outcome must be stated clearly
- Write in plain English — a business stakeholder must understand it
- Be specific about what triggers each behavior and what the outcome is
- If something is uncertain, say confidence is LOW and note what needs confirmation

Write the section content in markdown format starting with ## {section['title']}"""

        try:
            content = self.llm.call(self.SYSTEM_PROMPT, user_prompt, max_tokens=2000)
            # Ensure section starts with correct heading
            if not content.strip().startswith(f"## {section['title']}"):
                content = f"## {section['title']}\n\n{content}"
            return content + "\n\n---\n"
        except Exception as e:
            self.logger.warn(self.AGENT_ID, f"Section '{section['title']}' generation failed: {e}")
            return f"## {section['title']}\n\n*Section generation failed: {e}*\n\n---\n"

    def _write_assumptions_section(self, assumption_registry: dict) -> str:
        assumptions = assumption_registry.get("assumptions", [])
        if not assumptions:
            return "## Assumptions\n\nNo unresolved assumptions at time of BRD generation.\n\n---\n"

        lines = ["## Assumptions\n"]
        for a in assumptions:
            lines.append(
                f"| **{a['id']}** | {a['statement']} | "
                f"Risk: {a.get('risk_if_wrong','MEDIUM')} | "
                f"Owner: {a.get('owner','Architect')} | "
                f"Status: {a.get('status','OPEN')} |"
            )
        return "\n".join(lines) + "\n\n---\n"

    def _write_references_section(self, context_summary: dict) -> str:
        artifacts = context_summary.get("related_artifacts", [])
        if not artifacts:
            return "## References\n\nNo prior artifacts referenced.\n\n---\n"
        lines = ["## References\n"]
        for a in artifacts:
            lines.append(f"- `{a.get('path', '')}` — {a.get('key_content', '')}")
        return "\n".join(lines) + "\n\n---\n"

    def _validate_brd(self, brd_content: str) -> list:
        """
        Static validation of BRD content.
        Checks for weasel words, empty sections, actor-less statements.
        No LLM needed.
        """
        import re
        issues = []
        weasel = re.compile(r'\b(should|usually|typically|might|maybe|probably|sometimes)\b', re.I)

        for match in weasel.finditer(brd_content):
            start = max(0, match.start() - 30)
            end = min(len(brd_content), match.end() + 30)
            issues.append(f"Weasel word '{match.group()}': ...{brd_content[start:end]}...")

        # Check required sections exist
        required_headings = ["Goals", "Scope", "Acceptance Criteria"]
        for heading in required_headings:
            if f"## {heading}" not in brd_content:
                issues.append(f"Required section missing: ## {heading}")

        return issues[:10]  # Return max 10 issues

    def _sign_off_gate(self, brd_path: str) -> bool:
        """
        HITL gate for BRD sign-off.
        Returns True if approved, False if changes requested.
        """
        if self.config.hitl_mode == "auto_approve":
            self.logger.info(self.AGENT_ID, "BRD auto-approved (auto_approve mode)")
            self.state.log_hitl_decision("brd_signoff", "auto_approved", "")
            return True

        console.print(f"\n[bold yellow]⏸  BRD Review Required[/bold yellow]")
        console.print(f"BRD written to: [cyan]{brd_path}[/cyan]")
        console.print("Open the file, review it, then respond here.\n")

        console.print(
            "Options:\n"
            "  [bold green]approve[/bold green]     — BRD is good, proceed to stories\n"
            "  [bold yellow]changes: {feedback}[/bold yellow] — Request changes (BRD regenerated)\n"
            "  [bold red]pm-bypass[/bold red]  — Proceed with Architect sign-off only (PM unavailable)\n"
        )

        response = Prompt.ask("[cyan]Your decision[/cyan]")

        if response.lower() in ("approve", "approved", "y", "yes", "lgtm"):
            self.logger.success(self.AGENT_ID, "BRD approved by Architect")
            self.state.log_hitl_decision("brd_signoff", "approved", "")
            return True

        elif response.lower().startswith("pm-bypass"):
            self.logger.warn(
                self.AGENT_ID,
                "BRD approved by Architect only — PM bypass logged as risk assumption"
            )
            self.state.log_hitl_decision("brd_signoff", "pm_bypass", "PM was unavailable")
            return True

        elif response.lower().startswith("changes:"):
            feedback = response[len("changes:"):].strip()
            self.logger.info(self.AGENT_ID, f"Changes requested: {feedback}")
            self.state.log_hitl_decision("brd_signoff", "changes_requested", feedback)
            # Store feedback for re-generation
            self.state.set("brd_change_feedback", feedback)
            return False

        else:
            # Treat any other response as requesting changes
            self.logger.info(self.AGENT_ID, f"Treating response as change request: {response}")
            self.state.set("brd_change_feedback", response)
            return False
```

---

## 7. Stage 1 Validation

Run these in order after building all Stage 1 files.

### Check 1 — All imports resolve

```bash
python -c "
from agents.orchestrator import Orchestrator
from agents.intake_agent import IntakeAgent
from agents.context_agent import ContextAgent
from agents.clarification_agent import ClarificationAgent
from agents.brd_agent import BRDAgent
print('All Stage 1 imports OK')
"
```

### Check 2 — Run Stage 1 only (auto_approve mode for testing)

Set `hitl_mode: auto_approve` in config temporarily. Then:

```bash
python main.py step intake
python main.py step context
python main.py step clarification
python main.py step brd
```

Or run all of Stage 1 in one go:

```bash
python main.py from intake
```

Pipeline will stop naturally after BRD step since story agent does not exist yet.

### Check 3 — Verify outputs exist

```bash
python -c "
import os
from utils.config_loader import load_config
config = load_config()
base = os.path.join(config.kb_root_path, config.epic_name, config.feature_name)
checks = [
    os.path.join(base, 'context_summary.json'),
    os.path.join(base, 'BRD', 'locked_scope.json'),
    os.path.join(base, 'BRD', 'assumption_registry.json'),
    os.path.join(base, 'ContextGraphs', 'context_graph_pre_brd.svg'),
]
for c in checks:
    status = '✓' if os.path.exists(c) else '✗ MISSING'
    print(f'{status}  {c}')

# BRD file (versioned)
brd_dir = os.path.join(base, 'BRD')
brd_files = [f for f in os.listdir(brd_dir) if f.startswith('BRD_') and f.endswith('.md')]
print(f'BRD files found: {brd_files}')
"
```

### Check 4 — Check run_state

```bash
python -c "
import json, os
from utils.config_loader import load_config
config = load_config()
state_path = os.path.join(config.kb_root_path, config.epic_name, config.feature_name, 'run_state.json')
with open(state_path) as f:
    state = json.load(f)
print('Completed steps:', state['completed_steps'])
print('BRD signed:', state.get('brd_signed_flag'))
print('Scope locked:', state.get('scope_locked'))
"
```

**Expected output:**
```
Completed steps: ['intake', 'context', 'clarification', 'brd']
BRD signed: True
Scope locked: True
```

### Check 5 — Check SVG renders

Open `KB/{epic}/{feature}/ContextGraphs/context_graph_pre_brd.svg` in a browser.
Should show a graph with node(s) and legend.

---

**All 5 checks pass → Stage 1 complete. Proceed to Stage 2.**

---

*SDLC Agent — Stage 1: Requirement Gathering | Version 1.0*
