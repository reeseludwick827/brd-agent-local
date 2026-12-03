# agents/context_agent.py

import json
import os
from pathlib import Path

from prompts import CONTEXT_SYSTEM, CONTEXT_SYNTHESIZE_USER, render


class ContextAgent:
    """
    KB lookup and context graph construction.
    Entry: requirement_object in run_state.json
    Exit: context_summary.json, SVG #1, dependency_flags in run_state.json
    """

    AGENT_ID = "context_agent"

    def __init__(self, config, kb, logger, state, llm, feature_folder, rag=None):
        self.config = config
        self.kb = kb
        self.logger = logger
        self.state = state
        self.llm = llm
        self.feature_folder = feature_folder
        # RAG is optional — None means RAG disabled, preserves pre-RAG behavior
        self.rag = rag if (rag is not None and getattr(rag, "enabled", False)) else None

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

        # Step 5b: Attach RAG hits from the SDLC knowledge base for auditability
        context_summary["rag_hits"] = self._retrieve_rag_context()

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

    def _retrieve_rag_context(self) -> list:
        """Query the SDLC RAG store for guidance relevant to this feature.

        Returns a list of {source, heading, snippet, score, doc_kind} dicts.
        Filtered to SDLC stage guides and architecture references so BRD
        examples don't crowd out process guidance at the context stage.
        """
        if self.rag is None:
            return []

        requirement_object = self.state.get("requirement_object", {})
        query = (
            f"{self.config.epic_name} {self.config.feature_name} "
            f"{requirement_object.get('summary', '')}".strip()
        )
        if not query:
            return []

        try:
            filters = {"doc_kind": {"$in": ["sdlc_stage_guide", "architecture_ref", "spec"]}}
            hits = self.rag.retrieve(query, filters=filters)
        except Exception as e:
            self.logger.warn(self.AGENT_ID, f"RAG retrieval failed (non-blocking): {e}")
            return []

        return [
            {
                "source": h.source_path,
                "heading": h.heading_path,
                "doc_kind": h.doc_kind,
                "snippet": h.text[:500],
                "score": round(h.score, 4),
            }
            for h in hits
        ]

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

        user_prompt = render(
            CONTEXT_SYNTHESIZE_USER,
            epic_name=self.config.epic_name,
            feature_name=self.config.feature_name,
            requirement_summary=requirement_object.get("summary", "Not available"),
            artifact_text=artifact_text,
            dependency_flags_json=json.dumps(dependency_flags),
        )

        try:
            return self.llm.call_structured(CONTEXT_SYSTEM, user_prompt)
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
