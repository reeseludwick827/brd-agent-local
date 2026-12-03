# utils/config_loader.py

import os
import yaml
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv

# Load .env file on import
load_dotenv()

# ── Required fields — pipeline will not start without these ──
REQUIRED_FIELDS = [
    "project_name",
    "epic_name",
    "feature_name",
    "release_id",
    "kb_root_path",
    "llm_provider",
    "llm_model",
]

# ── Valid values for enum fields ──────────────────────────────
VALID_VALUES = {
    "llm_provider":        ["anthropic", "copilot", "openai"],
    "ui_mode":             ["cli", "streamlit"],
    "hitl_mode":           ["wait_for_input", "auto_approve"],
    "clarification_mode":  ["interactive", "file_based"],
    "code_gen_mode":       ["full", "md_only", "direct"],
    "test_framework":      ["pytest", "jest", "none"],
    "phase":               ["local", "apex"],
    "log_level":           ["debug", "info", "warn"],
}

VALID_RAG_EMBEDDING_PROVIDERS = ["openai", "sentence_transformers"]
VALID_BRD_EXPORT_FORMATS = ["md", "docx", "pdf"]

RAG_DEFAULTS = {
    "enabled": True,
    "source_dir": "./SDLC_Folder",
    "index_path": "./KB/_rag/chroma",
    "collection_name": "sdlc_kb",
    "embedding_provider": "openai",
    "embedding_model": "text-embedding-3-small",
    "top_k": 5,
    "chunk_size": 1200,
    "chunk_overlap": 200,
}

BRD_EXPORT_DEFAULTS = {
    "formats": ["md", "docx", "pdf"],
}

# ── Defaults applied when field is absent or blank ────────────
DEFAULTS = {
    "ui_mode":                    "cli",
    "hitl_mode":                  "wait_for_input",
    "clarification_mode":         "interactive",
    "code_gen_mode":              "full",
    "git_enabled":                False,
    "git_remote_url":             "",
    "git_default_branch":         "main",
    "git_branch_prefix":          "feature",
    "test_framework":             "pytest",
    "test_directory":             "tests",
    "artifact_prefix":            "",
    "phase":                      "local",
    "log_level":                  "info",
    "apex_mcp_url":               "",
    "apex_epic_template_id":      "",
    "apex_story_template_id":     "",
    "apex_defect_template_id":    "",
    "confluence_url":             "",
    "repo_path":                  "",
    "context_graph_milestones":   ["context_agent", "plan_agent", "release_agent"],
}


class SDLCConfig:
    """
    Typed config object. All agents receive an instance of this class.
    Access fields as attributes: config.epic_name, config.llm_model etc.
    """

    def __init__(self, data: dict):
        # Apply defaults for missing or blank fields
        for key, default in DEFAULTS.items():
            if key not in data or data[key] == "" or data[key] is None:
                data[key] = default

        # Merge nested RAG and export blocks with their defaults
        rag_cfg = dict(RAG_DEFAULTS)
        rag_cfg.update(data.get("rag") or {})
        data["rag"] = rag_cfg

        export_cfg = dict(BRD_EXPORT_DEFAULTS)
        export_cfg.update(data.get("brd_export") or {})
        data["brd_export"] = export_cfg

        # Set all fields as attributes
        for key, value in data.items():
            setattr(self, key, value)

        # Derived convenience fields
        self.feature_folder = os.path.join(
            self.kb_root_path,
            self.epic_name,
            self.feature_name
        )
        self.graph_path = os.path.join(self.kb_root_path, "graph", "knowledge_graph.json")
        self.brd_folder = os.path.join(self.feature_folder, "BRD")
        self.process_folder = os.path.join(self.feature_folder, "Process")
        self.dev_tasks_folder = os.path.join(self.feature_folder, "DevTasks")
        self.context_graphs_folder = os.path.join(self.feature_folder, "ContextGraphs")

        # Auto-generate artifact_prefix if blank
        if not self.artifact_prefix:
            self.artifact_prefix = f"{self.epic_name}_{self.feature_name}"

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}


CONFIG_SEARCH_ORDER = [
    "config/config.yaml",
    "config.yaml",
]


def resolve_config_path(config_path: Optional[str] = None) -> Path:
    """
    Resolve which config file to load.

    Order: explicit arg → config/config.yaml → config.yaml (root, deprecated).
    If an explicit path is given, it must exist. Otherwise we search.
    """
    if config_path:
        p = Path(config_path)
        if not p.exists():
            raise FileNotFoundError(
                f"Config file not found at {p.resolve()}."
            )
        return p

    for candidate in CONFIG_SEARCH_ORDER:
        p = Path(candidate)
        if p.exists():
            if candidate == "config.yaml":
                import warnings
                warnings.warn(
                    "Loading config from repo root is deprecated. "
                    "Move config.yaml into the config/ directory.",
                    DeprecationWarning,
                    stacklevel=3,
                )
            return p

    raise FileNotFoundError(
        "config.yaml not found. Expected at config/config.yaml.\n"
        "Copy config/config.template.yaml to config/config.yaml and fill in your values."
    )


def load_config(config_path: Optional[str] = None) -> SDLCConfig:
    """
    Load config.yaml, apply defaults, validate, and return SDLCConfig.
    Raises ValueError with a clear message if validation fails.

    If config_path is None, searches config/config.yaml then config.yaml.
    """
    config_path = resolve_config_path(config_path)

    with open(config_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    if data is None:
        raise ValueError("config.yaml is empty. Fill in required fields.")

    # Check required fields
    errors = []
    for field in REQUIRED_FIELDS:
        if field not in data or not data[field]:
            errors.append(f"  - Required field '{field}' is missing or empty")
    if errors:
        raise ValueError("Config validation failed:\n" + "\n".join(errors))

    # Check enum fields
    for field, valid in VALID_VALUES.items():
        if field in data and data[field] and data[field] not in valid:
            errors.append(
                f"  - Field '{field}' has invalid value '{data[field]}'. "
                f"Valid values: {valid}"
            )

    # Validate nested rag + brd_export blocks if present
    rag_block = data.get("rag") or {}
    if rag_block.get("embedding_provider") and rag_block["embedding_provider"] not in VALID_RAG_EMBEDDING_PROVIDERS:
        errors.append(
            f"  - rag.embedding_provider '{rag_block['embedding_provider']}' invalid. "
            f"Valid: {VALID_RAG_EMBEDDING_PROVIDERS}"
        )

    export_block = data.get("brd_export") or {}
    for fmt in export_block.get("formats", []) or []:
        if fmt not in VALID_BRD_EXPORT_FORMATS:
            errors.append(
                f"  - brd_export.formats contains invalid value '{fmt}'. "
                f"Valid: {VALID_BRD_EXPORT_FORMATS}"
            )

    if errors:
        raise ValueError("Config validation failed:\n" + "\n".join(errors))

    return SDLCConfig(data)


def get_api_key(provider: str) -> str:
    """
    Retrieve the API key for the configured LLM provider from environment.
    Raises EnvironmentError with setup instructions if key is missing.
    """
    if provider == "anthropic":
        key = os.getenv("ANTHROPIC_API_KEY", "")
        if not key:
            raise EnvironmentError(
                "ANTHROPIC_API_KEY not found in environment.\n"
                "Add it to your .env file: ANTHROPIC_API_KEY=sk-ant-..."
            )
        return key

    elif provider == "copilot":
        key = os.getenv("GITHUB_TOKEN", "")
        if not key:
            raise EnvironmentError(
                "GITHUB_TOKEN not found in environment.\n"
                "Add it to your .env file: GITHUB_TOKEN=ghp_..."
            )
        return key

    elif provider == "openai":
        key = os.getenv("OPENAI_API_KEY", "")
        if not key:
            raise EnvironmentError(
                "OPENAI_API_KEY not found in environment.\n"
                "Add it to your .env file: OPENAI_API_KEY=sk-..."
            )
        return key

    else:
        raise ValueError(f"Unknown LLM provider: {provider}. Use 'anthropic', 'copilot' or 'openai'.")


def create_config_template(output_path: str = "config/config.template.yaml"):
    """
    Write the blank annotated config template to disk.
    Called once during project setup.
    """
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    template = """\
# ═══════════════════════════════════════════════════════════════
# SDLC AGENT — config.yaml
# Copy this file to config.yaml and fill in your values.
# ═══════════════════════════════════════════════════════════════

project_name: ""
epic_name: ""
feature_name: ""
release_id: ""

repo_path: ""
kb_root_path: "./KB"

llm_provider: "anthropic"
llm_model: "claude-sonnet-4-20250514"

ui_mode: "cli"
hitl_mode: "wait_for_input"
clarification_mode: "interactive"
code_gen_mode: "full"

git_enabled: false
git_remote_url: ""
git_default_branch: "main"
git_branch_prefix: "feature"

test_framework: "pytest"
test_directory: "tests"

artifact_prefix: ""

context_graph_milestones:
  - "context_agent"
  - "plan_agent"
  - "release_agent"

phase: "local"

apex_mcp_url: ""
apex_epic_template_id: ""
apex_story_template_id: ""
apex_defect_template_id: ""
confluence_url: ""

log_level: "info"
"""
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(template)
