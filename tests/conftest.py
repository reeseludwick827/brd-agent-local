"""Shared pytest fixtures for the BRD agent test suite."""

import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def stub_config_factory():
    """Build a SimpleNamespace that mimics SDLCConfig attributes used by agents."""

    def _make(**overrides):
        cfg = types.SimpleNamespace()
        cfg.project_name = "TestProject"
        cfg.epic_name = "TestEpic"
        cfg.feature_name = "TestFeature"
        cfg.release_id = "TEST_R1"
        cfg.kb_root_path = "./KB"
        cfg.repo_path = ""
        cfg.llm_provider = "openai"
        cfg.llm_model = "gpt-4o"
        cfg.llm_proxy_url = "http://127.0.0.1:3100/v1"
        cfg.ui_mode = "cli"
        cfg.hitl_mode = "auto_approve"
        cfg.clarification_mode = "interactive"
        cfg.code_gen_mode = "full"
        cfg.git_enabled = False
        cfg.test_framework = "none"
        cfg.artifact_prefix = "Test_Feature"
        cfg.context_graph_milestones = []
        cfg.phase = "local"
        cfg.log_level = "warn"
        for k, v in overrides.items():
            setattr(cfg, k, v)
        return cfg

    return _make


@pytest.fixture
def temp_kb(tmp_path, stub_config_factory):
    """Create a KB rooted at tmp_path with a feature folder initialised."""
    from utils.kb_store import KBStore

    config = stub_config_factory(kb_root_path=str(tmp_path))
    kb = KBStore(str(tmp_path))
    feature_folder = kb.init_feature_folder(config.epic_name, config.feature_name)
    return {"kb": kb, "feature_folder": feature_folder, "config": config, "root": tmp_path}


@pytest.fixture
def stub_llm():
    """A MagicMock LLM client whose .call / .call_structured return deterministic
    responses shaped by the output spec declared in the user prompt.

    - .call is used for `paragraph`-shaped sections and returns a short string.
    - .call_structured is used for `list_of_strings`, `list_of_objects`, and
      `object` shapes; it inspects the prompt for `"type": "<shape>"` and
      returns the empty value for that shape plus one filler entry when the
      shape calls for it (so structural-completeness checks still pass).
    """
    import re
    llm = MagicMock()
    llm.total_tokens_used = 0

    def _call(system_prompt, user_prompt, max_tokens=4096, temperature=0.3):
        m = re.search(r"'([^']+)' section", user_prompt)
        title = m.group(1) if m else "Section"
        return f"Deterministic paragraph content for {title}."

    def _call_structured(system_prompt, user_prompt, max_tokens=4096):
        m = re.search(r'"type"\s*:\s*"([^"]+)"', user_prompt)
        shape = m.group(1) if m else "list_of_strings"
        if shape == "list_of_strings":
            return ["stub-item-1", "stub-item-2"]
        if shape == "list_of_objects":
            import json
            title_match = re.search(r"Generate the content for the '([^']+)' section", user_prompt)
            title = title_match.group(1) if title_match else ""
            minimum = 1
            try:
                with open("config/brd_schema.json", "r", encoding="utf-8") as f:
                    schema = json.load(f)
                section = next((s for s in schema["sections"] if s["title"] == title), None)
                if section:
                    minimum = max(section.get("min_items", 1), 1)
            except Exception:
                minimum = 1
            return [{"id": f"X{i}", "description": "stub", "detail": "stub"} for i in range(1, minimum + 1)]
        if shape == "object":
            return {"training_plan": "stub", "documentation": ["stub.md"],
                    "support_model": "stub", "rollout_plan": "stub"}
        return []

    llm.call.side_effect = _call
    llm.call_structured.side_effect = _call_structured
    return llm


@pytest.fixture
def stub_logger():
    logger = MagicMock()
    logger.agent_start = MagicMock()
    logger.agent_complete = MagicMock()
    logger.info = MagicMock()
    logger.warn = MagicMock()
    logger.error = MagicMock()
    logger.success = MagicMock()
    logger.debug = MagicMock()
    return logger


@pytest.fixture
def seeded_feature(temp_kb):
    """Drop deterministic locked_scope, assumption_registry, context_summary into a KB feature."""
    import json
    from pathlib import Path

    feature_folder = Path(temp_kb["feature_folder"])
    brd_dir = feature_folder / "BRD"
    brd_dir.mkdir(parents=True, exist_ok=True)

    (brd_dir / "locked_scope.json").write_text(
        json.dumps({
            "in_scope": ["Feature A", "Feature B"],
            "out_of_scope": ["Mobile app"],
            "confirmed_actors": ["Customer", "Admin"],
            "confirmed_dependencies": ["PaymentService"],
            "confirmed_channels": ["Web"],
            "scope_confidence": "HIGH",
        }),
        encoding="utf-8",
    )
    (brd_dir / "assumption_registry.json").write_text(
        json.dumps({
            "feature": "TestEpic/TestFeature",
            "total_assumptions": 1,
            "assumptions": [
                {
                    "id": "ASM-001",
                    "statement": "SSO is available",
                    "risk_if_wrong": "MEDIUM",
                    "owner": "Architect",
                    "status": "OPEN",
                }
            ],
        }),
        encoding="utf-8",
    )
    (feature_folder / "context_summary.json").write_text(
        json.dumps({
            "greenfield": False,
            "summary": "Prior auth work exists.",
            "related_artifacts": [
                {"path": "KB/TestEpic/Prior/BRD_v1.md", "relevance": "HIGH", "key_content": "Auth flow reference"}
            ],
            "confidence": "HIGH",
        }),
        encoding="utf-8",
    )
    return temp_kb
