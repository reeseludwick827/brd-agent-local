# agents/brd_agent.py

import json
import os
from datetime import datetime
from pathlib import Path
from rich.console import Console
from rich.prompt import Prompt

from prompts import BRD_SYSTEM, BRD_SECTION_USER, render
from utils.brd_renderer import render_markdown, build_metadata

console = Console()


# Sections whose content is populated deterministically rather than via LLM.
AUTO_POPULATE_SECTIONS = {"assumptions", "references", "approval_signoff"}


class BRDAgent:
    """
    BRD generation, versioning, and sign-off management.

    Canonical output is structured JSON (BRD_v{n}.json) produced section-by-section
    using call_structured() and the schema in config/brd_schema.json. Markdown,
    DOCX and PDF are all derived from that JSON by utils.brd_renderer and
    utils.brd_exporter.

    Entry: locked_scope.json + assumption_registry.json + context_summary.json
    Exit:  BRD_v{n}.json (canonical) + BRD_v{n}.md
           On sign-off: BRD_{prefix}_signed.json, .md, .docx, .pdf
    """

    AGENT_ID = "brd_agent"

    def __init__(self, config, kb, logger, state, llm, feature_folder, rag=None, orchestrator=None):
        self.config = config
        self.kb = kb
        self.logger = logger
        self.state = state
        self.llm = llm
        self.feature_folder = feature_folder
        self.rag = rag if (rag is not None and getattr(rag, "enabled", False)) else None
        self.orchestrator = orchestrator

    def run(self) -> bool:
        self.logger.agent_start(self.AGENT_ID, "Generating BRD from locked scope and context")

        if not self.state.get("scope_locked"):
            self.logger.error(self.AGENT_ID, "scope_locked not set. Run clarification first.")
            return False

        locked_scope = self._load_json("BRD/locked_scope.json")
        assumption_registry = self._load_json("BRD/assumption_registry.json")
        context_summary = self._load_json("context_summary.json")
        requirement_object = self.state.get("requirement_object", {})
        schema = self._load_schema()

        brd_dir = os.path.join(self.feature_folder, "BRD")
        brd_base = f"BRD_{self.config.artifact_prefix}"
        json_path = self.kb.get_next_version(brd_dir, brd_base, ".json")
        version_num = self._version_from_path(json_path)
        md_path = os.path.join(brd_dir, f"{brd_base}_v{version_num}.md")

        self.logger.info(
            self.AGENT_ID,
            f"Generating {len(schema['sections'])} BRD sections as structured JSON...",
        )

        brd_json = self._build_brd_json(
            schema, locked_scope, assumption_registry, context_summary,
            requirement_object, version=f"v{version_num}",
        )

        md_content = render_markdown(brd_json, schema)

        missing_sections = self._structural_check(brd_json, schema)
        self.state.set("brd_structural_gaps", missing_sections)
        if missing_sections:
            self.logger.warn(
                self.AGENT_ID,
                f"Structural gaps surfaced to HITL: missing sections {missing_sections}",
            )

        validation_issues = self._validate_markdown(md_content)
        for issue in validation_issues:
            self.logger.warn(self.AGENT_ID, f"  - {issue}")

        self.kb.write(json_path, json.dumps(brd_json, indent=2, default=str), backup=False)
        self.kb.write(md_path, md_content, backup=False)
        self.logger.info(self.AGENT_ID, f"BRD JSON: {json_path}")
        self.logger.info(self.AGENT_ID, f"BRD MD:   {md_path}")

        self.kb.graph_upsert_node(
            self.config.epic_name,
            self.config.feature_name,
            self.config.release_id,
            "brd_json",
            json_path,
            confidence="MEDIUM",
        )
        self.kb.graph_upsert_node(
            self.config.epic_name,
            self.config.feature_name,
            self.config.release_id,
            "brd",
            md_path,
            confidence="MEDIUM",
        )

        signed = self._sign_off_gate(md_path, json_path)
        if not signed:
            self.logger.info(self.AGENT_ID, "Changes requested — re-running BRD generation")
            return self.run()

        signed_base = f"BRD_{self.config.artifact_prefix}_signed"
        signed_json_path = os.path.join(brd_dir, f"{signed_base}.json")
        signed_md_path = os.path.join(brd_dir, f"{signed_base}.md")

        brd_json["_metadata"]["status"] = "SIGNED"
        brd_json["sections"]["approval_signoff"] = self._build_signoff_block(approved=True)
        signed_md = render_markdown(brd_json, schema)

        self.kb.write(signed_json_path, json.dumps(brd_json, indent=2, default=str), backup=False)
        self.kb.write(signed_md_path, signed_md, backup=False)

        state_updates = {
            "brd_json_path": json_path,
            "brd_path": md_path,
            "brd_signed_json_path": signed_json_path,
            "brd_signed_path": signed_md_path,
            "brd_signed_flag": True,
        }
        self.kb.graph_upsert_node(
            self.config.epic_name, self.config.feature_name, self.config.release_id,
            "brd_signed_json", signed_json_path, confidence="HIGH",
        )
        self.kb.graph_upsert_node(
            self.config.epic_name, self.config.feature_name, self.config.release_id,
            "brd_signed", signed_md_path, confidence="HIGH",
        )

        exports = self._export_signed(signed_md, signed_md_path)
        if "docx" in exports:
            state_updates["brd_signed_docx_path"] = exports["docx"]
        if "pdf" in exports:
            state_updates["brd_signed_pdf_path"] = exports["pdf"]

        self.state.update(state_updates)
        self.state.set("brd_change_feedback", "")
        self.logger.success(self.AGENT_ID, f"BRD signed: {signed_md_path}")
        self.logger.agent_complete(self.AGENT_ID)
        return True

    # ── Section generation ─────────────────────────────────────────

    def _build_brd_json(
        self, schema, locked_scope, assumption_registry,
        context_summary, requirement_object, version,
    ) -> dict:
        metadata = build_metadata(
            self.config,
            version=version,
            scope_confidence=locked_scope.get("scope_confidence", "MEDIUM"),
        )
        sections_out: dict = {}
        for section in schema["sections"]:
            sec_id = section["id"]
            if sec_id in AUTO_POPULATE_SECTIONS:
                sections_out[sec_id] = self._auto_populate(sec_id, assumption_registry, context_summary)
                continue
            sections_out[sec_id] = self._generate_section_json(
                section, locked_scope, context_summary, requirement_object,
            )
        return {"_metadata": metadata, "sections": sections_out}

    def _generate_section_json(
        self, section, locked_scope, context_summary, requirement_object,
    ):
        rag_block = ""
        if self.rag is not None:
            try:
                topic = requirement_object.get("summary", "")
                hits = self.rag.retrieve_examples(section["id"], topic)
                if hits:
                    rag_block = (
                        "STRUCTURAL GUIDANCE (tone and layout only — "
                        "DO NOT borrow any facts, product names, or numbers from these snippets):\n"
                        + "\n\n".join(h.as_prompt_block() for h in hits)
                        + "\n\n"
                    )
            except Exception as e:
                self.logger.warn(
                    self.AGENT_ID,
                    f"RAG examples retrieval failed for '{section['id']}' (non-blocking): {e}",
                )

        authoritative_source = self.state.get("intake_source_text") or ""
        source_block = ""
        if authoritative_source:
            max_source_chars = 8000
            trimmed = authoritative_source[:max_source_chars]
            if len(authoritative_source) > max_source_chars:
                trimmed += "\n\n[...source truncated at 8000 chars...]"
            source_block = (
                "AUTHORITATIVE SOURCE (the original requirement brief — "
                "USE THESE FACTS VERBATIM; do not invent numbers, timelines, or policies "
                "not stated here):\n"
                f"{trimmed}\n\n"
            )

        feedback = self.state.get("brd_change_feedback") or ""
        feedback_block = ""
        if feedback:
            feedback_block = (
                "ARCHITECT FEEDBACK FROM PRIOR BRD VERSION "
                "(apply these corrections in this regeneration):\n"
                f"{feedback}\n\n"
            )

        output_spec = section.get("output", {"type": "paragraph"})
        user_prompt = render(
            BRD_SECTION_USER,
            section_title=section["title"],
            section_prompt=section["prompt"],
            output_schema_json=json.dumps(output_spec, indent=2),
            source_block=source_block,
            rag_block=rag_block,
            epic_name=self.config.epic_name,
            feature_name=self.config.feature_name,
            in_scope_json=json.dumps(locked_scope.get("in_scope", [])),
            out_of_scope_json=json.dumps(locked_scope.get("out_of_scope", [])),
            actors_json=json.dumps(locked_scope.get("confirmed_actors", [])),
            dependencies_json=json.dumps(locked_scope.get("confirmed_dependencies", [])),
            channels_json=json.dumps(locked_scope.get("confirmed_channels", [])),
            context_summary=context_summary.get("summary", "No prior context"),
            feedback_block=feedback_block,
        )

        shape = output_spec.get("type", "paragraph")
        try:
            if shape == "paragraph":
                # call_structured expects a JSON object. For a paragraph, wrap it.
                result = self.llm.call(BRD_SYSTEM, user_prompt, max_tokens=1500)
                return _strip_quotes(result)
            raw = self.llm.call_structured(BRD_SYSTEM, user_prompt, max_tokens=2000)
            return raw
        except Exception as e:
            self.logger.warn(
                self.AGENT_ID,
                f"Section '{section['id']}' generation failed: {e}. Returning empty.",
            )
            return _empty_for_shape(shape)

    # ── Auto-populated sections ────────────────────────────────────

    def _auto_populate(self, sec_id: str, assumption_registry: dict, context_summary: dict):
        if sec_id == "assumptions":
            return [
                {
                    "id": a.get("id", ""),
                    "statement": a.get("statement", ""),
                    "risk_if_wrong": a.get("risk_if_wrong", "MEDIUM"),
                    "owner": a.get("owner", "Architect"),
                    "status": a.get("status", "OPEN"),
                }
                for a in assumption_registry.get("assumptions", [])
            ]
        if sec_id == "references":
            return [
                {
                    "path": a.get("path", ""),
                    "description": a.get("key_content", "") or a.get("relevance", ""),
                }
                for a in context_summary.get("related_artifacts", [])
            ]
        if sec_id == "approval_signoff":
            return self._build_signoff_block(approved=False)
        return None

    def _build_signoff_block(self, approved: bool):
        today = datetime.now().strftime("%Y-%m-%d")
        decision = "APPROVED" if approved else "PENDING"
        date = today if approved else "PENDING"
        return [
            {"role": "Business Analyst", "name": "BRD Agent", "date": today, "decision": "SUBMITTED"},
            {"role": "Architect", "name": "", "date": date, "decision": decision},
            {"role": "Product Manager", "name": "", "date": date, "decision": decision},
            {"role": "Business Owner", "name": "", "date": "PENDING", "decision": "PENDING"},
        ]

    # ── IO helpers ─────────────────────────────────────────────────

    def _load_json(self, relative_path: str) -> dict:
        full_path = os.path.join(self.feature_folder, relative_path)
        if os.path.exists(full_path):
            return self.kb.read_json(full_path)
        return {}

    def _load_schema(self) -> dict:
        schema_path = os.path.join("config", "brd_schema.json")
        if os.path.exists(schema_path):
            with open(schema_path, "r", encoding="utf-8") as f:
                return json.load(f)
        raise FileNotFoundError("Canonical BRD schema not found at config/brd_schema.json")

    def _version_from_path(self, path: str) -> int:
        stem = Path(path).stem
        if "_v" in stem:
            try:
                return int(stem.rsplit("_v", 1)[1])
            except ValueError:
                pass
        return 1

    # ── Validation ─────────────────────────────────────────────────

    def _structural_check(self, brd_json: dict, schema: dict) -> list:
        missing = []
        sections = brd_json.get("sections", {})
        for section in schema.get("sections", []):
            if not section.get("required"):
                continue
            payload = sections.get(section["id"])
            if payload is None or (isinstance(payload, (list, str)) and len(payload) == 0):
                missing.append(section["title"])
                continue
            minimum = section.get("min_items", 0)
            if isinstance(payload, list) and minimum and len(payload) < minimum:
                missing.append(f"{section['title']} (minimum {minimum})")
        return missing

    def _validate_markdown(self, md_content: str) -> list:
        import re
        issues = []
        weasel = re.compile(r"\b(should|usually|typically|might|maybe|probably|sometimes)\b", re.I)
        for match in weasel.finditer(md_content):
            start = max(0, match.start() - 30)
            end = min(len(md_content), match.end() + 30)
            issues.append(f"Weasel word '{match.group()}': ...{md_content[start:end]}...")
        return issues[:10]

    # ── Export ─────────────────────────────────────────────────────

    def _export_signed(self, md_content: str, signed_md_path: str) -> dict:
        export_cfg = getattr(self.config, "brd_export", {}) or {}
        formats = [f for f in (export_cfg.get("formats") or []) if f in ("docx", "pdf")]
        if not formats:
            return {}
        base_filename = Path(signed_md_path).stem
        output_dir = str(Path(signed_md_path).parent)
        try:
            from utils.brd_exporter import export_signed_brd
            produced = export_signed_brd(md_content, output_dir, base_filename, formats)
        except Exception as e:
            self.logger.warn(self.AGENT_ID, f"BRD export failed (non-blocking): {e}")
            return {}
        for fmt, path in produced.items():
            self.logger.success(self.AGENT_ID, f"BRD exported ({fmt}): {path}")
            try:
                self.kb.graph_upsert_node(
                    self.config.epic_name, self.config.feature_name, self.config.release_id,
                    f"brd_signed_{fmt}", path, confidence="HIGH",
                )
            except Exception as e:
                self.logger.warn(self.AGENT_ID, f"graph_upsert for {fmt} failed: {e}")
        return produced

    # ── HITL ───────────────────────────────────────────────────────

    def _sign_off_gate(self, brd_md_path: str, brd_json_path: str) -> bool:
        """HITL gate for BRD sign-off.

        Returns True if the architect approved (BRD becomes signed). Returns
        False if any route was taken that invalidates this BRD and triggers a
        re-run — the caller re-invokes `run()`.

        When wired to an orchestrator, routes through hitl_gate_with_routes;
        otherwise falls back to inline CLI prompt (for unit tests).
        """
        if self.config.hitl_mode == "auto_approve":
            self.logger.info(self.AGENT_ID, "BRD auto-approved (auto_approve mode)")
            self.state.log_hitl_decision("brd_signoff", "auto_approved", "")
            return True

        gaps = self.state.get("brd_structural_gaps") or []

        if self.orchestrator is not None:
            allowed = [
                "approve", "pm_bypass", "request_changes", "rerun_clarification",
                "reingest_kb", "edit_scope", "edit_assumptions",
            ]
            response = self.orchestrator.hitl_gate_with_routes(
                gate_name="brd_signoff",
                allowed_routes=allowed,
                artifact_paths={"brd_markdown": brd_md_path, "brd_json": brd_json_path},
                context={"structural_gaps": gaps},
            )
            if response.route in ("approve", "pm_bypass"):
                self.logger.success(self.AGENT_ID, f"BRD signed off ({response.route})")
                return True
            # Any other route invalidated BRD and the pipeline loop will re-run
            # this agent fresh — or this run() will call itself depending on route.
            if response.route == "request_changes":
                return False
            # rerun_clarification / reingest_kb / edit_scope / edit_assumptions
            # need upstream work to complete before BRD retries. Signal re-run.
            return False

        # Fallback: inline prompt (orchestrator-less call path)
        console.print("\n[bold yellow]⏸  BRD Review Required[/bold yellow]")
        console.print(f"BRD markdown: [cyan]{brd_md_path}[/cyan]")
        console.print(f"BRD canonical JSON: [cyan]{brd_json_path}[/cyan]")
        if gaps:
            console.print(f"[bold red]⚠ Structural gaps:[/bold red] {', '.join(gaps)}")
        console.print(
            "\nOptions: [green]approve[/green] | "
            "[yellow]changes: <feedback>[/yellow] | [red]pm-bypass[/red]"
        )
        response = Prompt.ask("[cyan]Your decision[/cyan]")
        if response.lower() in ("approve", "approved", "y", "yes", "lgtm"):
            self.state.log_hitl_decision("brd_signoff", "approved", "")
            return True
        if response.lower().startswith("pm-bypass"):
            self.state.log_hitl_decision("brd_signoff", "pm_bypass", "PM was unavailable")
            return True
        feedback = response[len("changes:"):].strip() if response.lower().startswith("changes:") else response
        self.state.log_hitl_decision("brd_signoff", "changes_requested", feedback)
        self.state.set("brd_change_feedback", feedback)
        return False


def _empty_for_shape(shape: str):
    if shape == "paragraph":
        return ""
    if shape == "list_of_strings":
        return []
    if shape == "list_of_objects":
        return []
    if shape == "object":
        return {}
    return None


def _strip_quotes(s: str) -> str:
    s = (s or "").strip()
    # Some models wrap a paragraph response in quotes or a JSON string literal.
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("\"", "'"):
        try:
            return json.loads(s) if s[0] == "\"" else s[1:-1]
        except Exception:
            return s[1:-1]
    return s
