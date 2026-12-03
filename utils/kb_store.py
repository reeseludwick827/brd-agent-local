# utils/kb_store.py

import json
import os
import shutil
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, List, Dict, Any


class KBStore:
    """
    KB Store light utility.
    Handles all local KB folder reads, writes, graph index updates,
    and artifact versioning. Shared across all agents.
    """

    def __init__(self, kb_root_path: str, logger=None):
        self.kb_root = Path(kb_root_path)
        self.graph_path = self.kb_root / "graph" / "knowledge_graph.json"
        self.logger = logger
        self._ensure_graph_exists()

    # ── Folder initialisation ─────────────────────────────────────

    def init_feature_folder(self, epic_name: str, feature_name: str) -> str:
        """
        Create the full folder structure for a feature.
        Returns the feature folder path.
        Idempotent — safe to call multiple times.
        """
        feature_folder = self.kb_root / epic_name / feature_name
        for sub in ["BRD", "Process/stories", "Process/subtasks",
                    "Process/tickets/defects", "DevTasks/automation_scripts",
                    "ContextGraphs"]:
            (feature_folder / sub).mkdir(parents=True, exist_ok=True)

        self._log("kb_store", f"Feature folder initialised: {feature_folder}")
        return str(feature_folder)

    # ── Read / Write ──────────────────────────────────────────────

    def read(self, artifact_path: str) -> str:
        """Read any text artifact. Returns content as string."""
        path = Path(artifact_path)
        if not path.exists():
            raise FileNotFoundError(f"Artifact not found: {artifact_path}")
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
        self._log("kb_store", f"Read: {artifact_path}")
        return content

    def read_json(self, artifact_path: str) -> dict:
        """Read and parse a JSON artifact."""
        content = self.read(artifact_path)
        return json.loads(content)

    def write(self, artifact_path: str, content: str, backup: bool = True):
        """
        Write content to artifact_path.
        Creates parent directories if needed.
        Backs up existing file before overwriting if backup=True.
        """
        path = Path(artifact_path)
        path.parent.mkdir(parents=True, exist_ok=True)

        if backup and path.exists():
            backup_path = path.parent / f"{path.stem}_backup_{self._timestamp()}{path.suffix}"
            shutil.copy2(path, backup_path)

        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        self._log("kb_store", f"Written: {artifact_path}")

    def write_json(self, artifact_path: str, data: dict, backup: bool = True):
        """Write a dict as formatted JSON."""
        self.write(artifact_path, json.dumps(data, indent=2), backup=backup)

    # ── Artifact discovery ────────────────────────────────────────

    def find_artifacts(
        self,
        epic_name: str,
        feature_name: Optional[str] = None,
        artifact_type: Optional[str] = None,
    ) -> List[str]:
        """
        Find artifact files in KB matching the given criteria.
        artifact_type matches against filename (e.g. "BRD", "sprint_plan", "STORY").
        Returns list of absolute file paths.
        """
        search_root = self.kb_root / epic_name
        if feature_name:
            search_root = search_root / feature_name

        if not search_root.exists():
            return []

        results = []
        for path in search_root.rglob("*"):
            if path.is_file():
                if artifact_type is None or artifact_type.lower() in path.name.lower():
                    results.append(str(path))
        return sorted(results)

    def artifact_exists(self, artifact_path: str) -> bool:
        return Path(artifact_path).exists()

    # ── Versioning ────────────────────────────────────────────────

    def get_next_version(self, folder: str, base_name: str, ext: str) -> str:
        """
        Given a folder, base name, and extension, find the next version number.
        Example: base_name="BRD_OrderMgmt_ShopMore", ext=".md"
        If BRD_OrderMgmt_ShopMore_v1.md exists, returns path for _v2.md
        """
        folder_path = Path(folder)
        version = 1
        while True:
            candidate = folder_path / f"{base_name}_v{version}{ext}"
            if not candidate.exists():
                return str(candidate)
            version += 1

    def get_artifact_name(self, config, artifact_type: str, ext: str, version: int = 1) -> str:
        """
        Generate a canonical artifact filename from config.
        Format: {artifact_prefix}_{artifact_type}_v{version}{ext}
        """
        return f"{config.artifact_prefix}_{artifact_type}_v{version}{ext}"

    # ── Knowledge Graph ───────────────────────────────────────────

    def _ensure_graph_exists(self):
        """Create empty graph index if it doesn't exist."""
        if not self.graph_path.exists():
            self.graph_path.parent.mkdir(parents=True, exist_ok=True)
            empty_graph = {
                "graph_version": "1.0",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "last_updated": datetime.now(timezone.utc).isoformat(),
                "release_index": {},
                "nodes": {},
                "edges": [],
                "alias_index": {},
            }
            with open(self.graph_path, "w", encoding="utf-8") as f:
                json.dump(empty_graph, f, indent=2)

    def graph_read(self) -> dict:
        """Read the full knowledge graph. Returns dict."""
        with open(self.graph_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def graph_write(self, graph: dict):
        """Write updated graph. Auto-backs up before write."""
        backup_path = self.graph_path.parent / f"knowledge_graph_backup_{self._timestamp()}.json"
        if self.graph_path.exists():
            shutil.copy2(self.graph_path, backup_path)
        with open(self.graph_path, "w", encoding="utf-8") as f:
            json.dump(graph, f, indent=2)

    def graph_upsert_node(
        self,
        epic_name: str,
        feature_name: str,
        release_id: str,
        artifact_type: str,
        artifact_path: str,
        confidence: str = "MEDIUM",
    ):
        """
        Add or update a node in the knowledge graph.
        Creates the node if it doesn't exist.
        Appends the artifact to the node's artifact list.
        """
        graph = self.graph_read()
        node_id = f"node_{epic_name}_{feature_name}"

        if node_id not in graph["nodes"]:
            graph["nodes"][node_id] = {
                "node_id": node_id,
                "epic": epic_name,
                "feature": feature_name,
                "release_id": release_id,
                "status": "in_progress",
                "artifacts": {},
                "confidence": confidence,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }

        node = graph["nodes"][node_id]
        if artifact_type not in node["artifacts"]:
            node["artifacts"][artifact_type] = []

        rel_path = os.path.relpath(artifact_path, self.kb_root)
        if rel_path not in node["artifacts"][artifact_type]:
            node["artifacts"][artifact_type].append(rel_path)

        node["confidence"] = confidence
        node["last_updated"] = datetime.now(timezone.utc).isoformat()

        # Update release index
        if release_id not in graph["release_index"]:
            graph["release_index"][release_id] = {"features": [], "created_at": datetime.now(timezone.utc).isoformat()}
        feature_key = f"{epic_name}/{feature_name}"
        if feature_key not in graph["release_index"][release_id]["features"]:
            graph["release_index"][release_id]["features"].append(feature_key)

        graph["last_updated"] = datetime.now(timezone.utc).isoformat()
        self.graph_write(graph)
        self._log("kb_store", f"Graph updated: {node_id} / {artifact_type}")

    def graph_add_edge(
        self,
        from_node: str,
        to_node: str,
        relationship: str,
        strength: str = "direct",
        notes: str = "",
    ):
        """Add a directed edge between two nodes."""
        graph = self.graph_read()
        edge_id = f"edge_{len(graph['edges']) + 1:04d}"
        edge = {
            "edge_id": edge_id,
            "from": from_node,
            "to": to_node,
            "relationship": relationship,
            "strength": strength,
            "notes": notes,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        graph["edges"].append(edge)
        graph["last_updated"] = datetime.now(timezone.utc).isoformat()
        self.graph_write(graph)

    def graph_find_related(self, epic_name: str, feature_name: Optional[str] = None) -> List[dict]:
        """
        Find all nodes related to an epic or feature.
        Returns list of node dicts.
        """
        graph = self.graph_read()
        results = []
        for node_id, node in graph["nodes"].items():
            if node["epic"] == epic_name:
                if feature_name is None or node["feature"] == feature_name:
                    results.append(node)
        return results

    def graph_mark_complete(self, epic_name: str, feature_name: str):
        """Mark a feature node as complete."""
        graph = self.graph_read()
        node_id = f"node_{epic_name}_{feature_name}"
        if node_id in graph["nodes"]:
            graph["nodes"][node_id]["status"] = "complete"
            graph["nodes"][node_id]["completed_at"] = datetime.now(timezone.utc).isoformat()
            self.graph_write(graph)

    # ── Helpers ───────────────────────────────────────────────────

    def _timestamp(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    def _log(self, agent_id: str, message: str):
        if self.logger:
            self.logger.debug(agent_id, message)
