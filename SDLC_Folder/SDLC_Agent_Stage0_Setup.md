# SDLC Agent — Stage 0: Project Setup & Shared Utilities

**Version 1.0 | Phase 1 — Local POC**
*Foundation layer — must be completed before any stage runs*

---

## Table of Contents

1. [Stage Overview](#1-stage-overview)
2. [Project Initialisation](#2-project-initialisation)
3. [config_loader.py](#3-config_loaderpy)
4. [logger.py](#4-loggerpy)
5. [state_manager.py](#5-state_managerpy)
6. [llm_client.py](#6-llm_clientpy)
7. [kb_store.py](#7-kb_storepy)
8. [svg_generator.py](#8-svg_generatorpy)
9. [config/brd_template.json](#9-configbrd_templatejson)
10. [main.py entry point](#10-mainpy-entry-point)
11. [Stage 0 Validation](#11-stage-0-validation)

---

## 1. Stage Overview

**Entry condition:** Nothing exists. Fresh machine with Python 3.11+ and Git installed.

**Exit condition:**
- Virtual environment created and all dependencies installed
- All shared utility modules written and importable
- `config.yaml` filled in and validated
- `KB/` folder initialised with empty graph index
- `python main.py --init` runs without errors
- `python main.py --test-utils` passes all utility tests

**What Stage 0 builds:**

```
sdlc-agent/
├── main.py
├── config.yaml
├── config.template.yaml
├── requirements.txt
├── .env
├── .env.example
├── utils/
│   ├── __init__.py
│   ├── config_loader.py
│   ├── logger.py
│   ├── state_manager.py
│   ├── llm_client.py
│   ├── kb_store.py
│   └── svg_generator.py
├── agents/
│   └── __init__.py
├── config/
│   └── brd_template.json
└── KB/
    └── graph/
        └── knowledge_graph.json
```

---

## 2. Project Initialisation

### 2.1 Create the project folder

```bash
mkdir sdlc-agent
cd sdlc-agent
```

### 2.2 Create virtual environment

**macOS / Linux:**
```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

**Windows (PowerShell):**
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**Windows (Command Prompt):**
```cmd
python -m venv .venv
.venv\Scripts\activate.bat
```

### 2.3 Create requirements.txt

```
# Core LLM
anthropic>=0.28.0
openai>=1.30.0

# Config and environment
python-dotenv>=1.0.0
pyyaml>=6.0.1
jsonschema>=4.22.0

# File handling
openpyxl>=3.1.2
python-docx>=1.1.0
markdown>=3.6

# Graph and visualisation
networkx>=3.3
matplotlib>=3.9.0
svgwrite>=1.4.3

# Testing
pytest>=8.2.0
pytest-cov>=5.0.0

# Static analysis
pylint>=3.2.0
radon>=6.0.1

# CLI and UI
click>=8.1.7
streamlit>=1.35.0
rich>=13.7.0

# Utilities
tabulate>=0.9.0
watchdog>=4.0.0
```

Install:
```bash
pip install -r requirements.txt
```

### 2.4 Create .env.example

```bash
# Copy this to .env and fill in your credentials
# Never commit .env to Git

# Option A — Anthropic Claude API
ANTHROPIC_API_KEY=

# Option B — GitHub Copilot (fallback)
GITHUB_TOKEN=

# Optional
SDLC_LOG_LEVEL=info
```

### 2.5 Create .gitignore

```
.venv/
.env
__pycache__/
*.pyc
*.pyo
.pytest_cache/
KB/
*.log
run_state.json
```

### 2.6 Create package __init__ files

```bash
mkdir -p utils agents config KB/graph
touch utils/__init__.py
touch agents/__init__.py
```

---

## 3. config_loader.py

**File:** `utils/config_loader.py`

Loads and validates `config.yaml`. Provides a typed config object to all agents. Called once by `main.py` at startup — result passed to Orchestrator and injected into every agent.

```python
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
    "llm_provider":        ["anthropic", "copilot"],
    "ui_mode":             ["cli", "streamlit"],
    "hitl_mode":           ["wait_for_input", "auto_approve"],
    "clarification_mode":  ["interactive", "file_based"],
    "code_gen_mode":       ["full", "md_only", "direct"],
    "test_framework":      ["pytest", "jest", "none"],
    "phase":               ["local", "apex"],
    "log_level":           ["debug", "info", "warn"],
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


def load_config(config_path: str = "config.yaml") -> SDLCConfig:
    """
    Load config.yaml, apply defaults, validate, and return SDLCConfig.
    Raises ValueError with a clear message if validation fails.
    """
    config_path = Path(config_path)
    if not config_path.exists():
        raise FileNotFoundError(
            f"config.yaml not found at {config_path.resolve()}.\n"
            "Copy config.template.yaml to config.yaml and fill in your values."
        )

    with open(config_path, "r") as f:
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

    else:
        raise ValueError(f"Unknown LLM provider: {provider}. Use 'anthropic' or 'copilot'.")


def create_config_template(output_path: str = "config.template.yaml"):
    """
    Write the blank annotated config template to disk.
    Called once during project setup.
    """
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
    with open(output_path, "w") as f:
        f.write(template)
```

---

## 4. logger.py

**File:** `utils/logger.py`

Structured logger used by every agent. Writes to console (Rich formatted) and to `run_log.json` in the feature folder. Every log entry includes timestamp, agent ID, level, and message.

```python
# utils/logger.py

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from rich.console import Console
from rich.text import Text

console = Console()

# Log level hierarchy
LEVELS = {"debug": 0, "info": 1, "warn": 2, "error": 3}


class SDLCLogger:
    """
    Structured logger for the SDLC Agent pipeline.
    Writes formatted output to console and appends to run_log.json.
    """

    def __init__(self, log_dir: str, log_level: str = "info", run_id: str = ""):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.log_path = self.log_dir / "run_log.json"
        self.log_level = log_level.lower()
        self.run_id = run_id
        self._entries = []

        # Initialise log file
        if not self.log_path.exists():
            self._flush()

    def _should_log(self, level: str) -> bool:
        return LEVELS.get(level, 0) >= LEVELS.get(self.log_level, 1)

    def _write(self, level: str, agent_id: str, message: str, data: Optional[dict] = None):
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "run_id": self.run_id,
            "agent_id": agent_id,
            "level": level.upper(),
            "message": message,
        }
        if data:
            entry["data"] = data

        self._entries.append(entry)
        self._flush()

        if self._should_log(level):
            self._print(level, agent_id, message)

    def _print(self, level: str, agent_id: str, message: str):
        colour_map = {
            "debug": "dim white",
            "info":  "cyan",
            "warn":  "yellow",
            "error": "bold red",
        }
        agent_map = {
            "orchestrator":       "bold blue",
            "intake_agent":       "green",
            "context_agent":      "green",
            "clarification_agent":"green",
            "brd_agent":          "green",
            "story_agent":        "magenta",
            "plan_agent":         "magenta",
            "code_agent":         "yellow",
            "git_agent":          "yellow",
            "review_agent":       "yellow",
            "sanity_agent":       "red",
            "release_agent":      "blue",
            "kb_store":           "dim cyan",
        }
        level_colour = colour_map.get(level, "white")
        agent_colour = agent_map.get(agent_id, "white")
        ts = datetime.now().strftime("%H:%M:%S")
        console.print(
            f"[dim]{ts}[/dim] "
            f"[{level_colour}]{level.upper():5}[/{level_colour}] "
            f"[{agent_colour}][{agent_id}][/{agent_colour}] "
            f"{message}"
        )

    def _flush(self):
        with open(self.log_path, "w") as f:
            json.dump(self._entries, f, indent=2)

    def debug(self, agent_id: str, message: str, data: Optional[dict] = None):
        self._write("debug", agent_id, message, data)

    def info(self, agent_id: str, message: str, data: Optional[dict] = None):
        self._write("info", agent_id, message, data)

    def warn(self, agent_id: str, message: str, data: Optional[dict] = None):
        self._write("warn", agent_id, message, data)

    def error(self, agent_id: str, message: str, data: Optional[dict] = None):
        self._write("error", agent_id, message, data)

    def section(self, title: str):
        """Print a visual section divider to console only."""
        console.rule(f"[bold cyan]{title}[/bold cyan]")

    def hitl(self, agent_id: str, message: str):
        """Print a HITL gate prompt — always shown regardless of log level."""
        console.print(f"\n[bold yellow]⏸  HITL GATE — {agent_id}[/bold yellow]")
        console.print(f"[yellow]{message}[/yellow]")

    def success(self, agent_id: str, message: str):
        """Print a success message — always shown."""
        console.print(f"[bold green]✓  [{agent_id}] {message}[/bold green]")

    def agent_start(self, agent_id: str, description: str):
        console.print(f"\n[bold cyan]▶  {agent_id.upper().replace('_', ' ')}[/bold cyan]")
        console.print(f"[dim]{description}[/dim]")
        self.info(agent_id, f"Agent started: {description}")

    def agent_complete(self, agent_id: str):
        console.print(f"[bold green]■  {agent_id.upper().replace('_', ' ')} COMPLETE[/bold green]")
        self.info(agent_id, "Agent completed")
```

---

## 5. state_manager.py

**File:** `utils/state_manager.py`

Manages `run_state.json` — the working memory for one complete pipeline run. Every agent reads from and writes to this file. The Orchestrator uses it to determine what has completed and what is pending.

```python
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
        with open(self.state_path, "r") as f:
            self._state = json.load(f)

    def _save(self):
        self._state["updated_at"] = datetime.now(timezone.utc).isoformat()
        with open(self.state_path, "w") as f:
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

    def log_hitl_decision(self, gate: str, decision: str, notes: str = ""):
        entry = {
            "gate": gate,
            "decision": decision,
            "notes": notes,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        self._state["hitl_decisions"].append(entry)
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
```

---

## 6. llm_client.py

**File:** `utils/llm_client.py`

LLM abstraction layer. All agents call this — never call Anthropic or OpenAI SDKs directly. Supports Anthropic Claude and GitHub Copilot (OpenAI-compatible). Handles retries, token logging, and error surfacing.

```python
# utils/llm_client.py

import os
import time
import click
from typing import Optional
from utils.config_loader import SDLCConfig, get_api_key


class LLMClient:
    """
    Unified LLM client for Anthropic Claude and GitHub Copilot.
    All agents use this — never import anthropic or openai directly.
    """

    # GitHub Copilot uses OpenAI-compatible endpoint
    COPILOT_BASE_URL = "https://api.githubcopilot.com"
    MAX_RETRIES = 3
    RETRY_DELAY = 2  # seconds

    def __init__(self, config: SDLCConfig):
        self.provider = config.llm_provider
        self.model = config.llm_model
        self.api_key = get_api_key(self.provider)
        self._client = self._init_client()
        self.total_tokens_used = 0

    def _init_client(self):
        if self.provider == "anthropic":
            import anthropic
            return anthropic.Anthropic(api_key=self.api_key)
        elif self.provider == "copilot":
            from openai import OpenAI
            return OpenAI(
                api_key=self.api_key,
                base_url=self.COPILOT_BASE_URL,
            )
        else:
            raise ValueError(f"Unknown provider: {self.provider}")

    def call(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 4096,
        temperature: float = 0.3,
    ) -> str:
        """
        Make a single LLM call. Returns the response text.
        Handles retries on transient errors.
        Raises RuntimeError if all retries fail.
        """
        for attempt in range(1, self.MAX_RETRIES + 1):
            try:
                if self.provider == "anthropic":
                    return self._call_anthropic(system_prompt, user_prompt, max_tokens, temperature)
                elif self.provider == "copilot":
                    return self._call_copilot(system_prompt, user_prompt, max_tokens, temperature)
            except Exception as e:
                if attempt == self.MAX_RETRIES:
                    raise RuntimeError(
                        f"LLM call failed after {self.MAX_RETRIES} attempts. "
                        f"Last error: {str(e)}"
                    )
                time.sleep(self.RETRY_DELAY * attempt)

    def _call_anthropic(
        self, system_prompt: str, user_prompt: str, max_tokens: int, temperature: float
    ) -> str:
        response = self._client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            temperature=temperature,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        self.total_tokens_used += response.usage.input_tokens + response.usage.output_tokens
        return response.content[0].text

    def _call_copilot(
        self, system_prompt: str, user_prompt: str, max_tokens: int, temperature: float
    ) -> str:
        response = self._client.chat.completions.create(
            model=self.model,
            max_tokens=max_tokens,
            temperature=temperature,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        if response.usage:
            self.total_tokens_used += response.usage.total_tokens
        return response.choices[0].message.content

    def call_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 4096,
    ) -> dict:
        """
        LLM call that expects a JSON response.
        Strips markdown fences if present. Parses and returns dict.
        Raises ValueError if response cannot be parsed as JSON.
        """
        import json
        response_text = self.call(
            system_prompt=system_prompt + "\n\nRespond ONLY with valid JSON. No preamble, no markdown fences.",
            user_prompt=user_prompt,
            max_tokens=max_tokens,
            temperature=0.1,  # Lower temperature for structured output
        )
        # Strip markdown fences if model adds them despite instruction
        cleaned = response_text.strip()
        if cleaned.startswith("```"):
            lines = cleaned.split("\n")
            cleaned = "\n".join(lines[1:-1]) if lines[-1] == "```" else "\n".join(lines[1:])

        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as e:
            raise ValueError(
                f"LLM returned invalid JSON.\nError: {e}\nResponse: {cleaned[:500]}"
            )

    def test_connection(self) -> bool:
        """Quick connection test. Returns True on success."""
        try:
            response = self.call(
                system_prompt="You are a test assistant.",
                user_prompt="Reply with exactly: Hello from Claude.",
                max_tokens=20,
            )
            return "Hello" in response
        except Exception:
            return False


# ── CLI test command ──────────────────────────────────────────────
# Run: python utils/llm_client.py --test
@click.command()
@click.option("--test", is_flag=True, help="Test LLM connection")
def cli(test):
    if test:
        from utils.config_loader import load_config
        config = load_config()
        client = LLMClient(config)
        click.echo(f"Testing LLM connection...")
        click.echo(f"Provider: {config.llm_provider} ({config.llm_model})")
        if client.test_connection():
            click.echo("Status: OK")
        else:
            click.echo("Status: FAILED — check your API key and network connection")


if __name__ == "__main__":
    cli()
```

---

## 7. kb_store.py

**File:** `utils/kb_store.py`

Shared KB utility used by every agent to read and write artifacts, update the JSON graph index, and trigger SVG generation. This is the lightweight KB layer for the POC — no RAG, no vector store, pure file I/O with a JSON graph index.

```python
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
            with open(self.graph_path, "w") as f:
                json.dump(empty_graph, f, indent=2)

    def graph_read(self) -> dict:
        """Read the full knowledge graph. Returns dict."""
        with open(self.graph_path, "r") as f:
            return json.load(f)

    def graph_write(self, graph: dict):
        """Write updated graph. Auto-backs up before write."""
        backup_path = self.graph_path.parent / f"knowledge_graph_backup_{self._timestamp()}.json"
        if self.graph_path.exists():
            shutil.copy2(self.graph_path, backup_path)
        with open(self.graph_path, "w") as f:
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
```

---

## 8. svg_generator.py

**File:** `utils/svg_generator.py`

Generates context graph SVG snapshots at pipeline milestones. Uses NetworkX for layout and matplotlib for rendering. Reads the current graph state from the JSON index.

```python
# utils/svg_generator.py

import json
import os
from pathlib import Path
from typing import Optional
import networkx as nx
import matplotlib
matplotlib.use("Agg")  # Non-interactive backend — no display needed
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches


# ── Visual constants ──────────────────────────────────────────────
NODE_COLOURS = {
    "HIGH":       "#2ecc71",   # Green
    "MEDIUM":     "#f39c12",   # Amber
    "LOW":        "#e74c3c",   # Red
    "REFERENCED": "#95a5a6",   # Grey — prior KB artifact
    "NEW":        "#3498db",   # Blue — generated this run
}

NODE_SHAPES = {
    "brd":          "s",   # Square
    "story":        "o",   # Circle
    "plan":         "o",   # Circle
    "code":         "D",   # Diamond
    "test":         "D",   # Diamond
    "release":      "^",   # Triangle
    "dependency":   "h",   # Hexagon (approximated)
    "default":      "o",   # Circle fallback
}

EDGE_STYLES = {
    "direct": {"style": "solid",  "width": 2.0, "alpha": 0.8},
    "weak":   {"style": "dashed", "width": 1.0, "alpha": 0.5},
}


def generate_context_graph_svg(
    graph_json_path: str,
    output_path: str,
    snapshot_name: str,
    highlight_nodes: Optional[list] = None,
    title: str = "",
):
    """
    Generate a context graph SVG from the knowledge_graph.json.

    Args:
        graph_json_path: Path to knowledge_graph.json
        output_path:     Where to save the SVG file
        snapshot_name:   Label shown in SVG footer (e.g. "Pre-BRD")
        highlight_nodes: List of node IDs to highlight as "NEW this run"
        title:           Title shown at top of SVG
    """
    # Load graph data
    with open(graph_json_path, "r") as f:
        graph_data = json.load(f)

    if not graph_data["nodes"]:
        _generate_empty_graph_svg(output_path, snapshot_name, title)
        return

    # Build NetworkX directed graph
    G = nx.DiGraph()
    node_colours = []
    node_sizes = []
    labels = {}

    for node_id, node in graph_data["nodes"].items():
        G.add_node(node_id)

        # Determine colour
        if highlight_nodes and node_id in highlight_nodes:
            colour = NODE_COLOURS["NEW"]
        else:
            colour = NODE_COLOURS.get(node.get("confidence", "MEDIUM"), NODE_COLOURS["MEDIUM"])

        node_colours.append(colour)
        node_sizes.append(2000)

        # Short label for display
        feature = node.get("feature", node_id)
        epic = node.get("epic", "")
        labels[node_id] = f"{epic}\n{feature}" if epic else feature

    # Add edges
    edge_styles = []
    for edge in graph_data["edges"]:
        if edge["from"] in G.nodes and edge["to"] in G.nodes:
            G.add_edge(edge["from"], edge["to"], relationship=edge.get("relationship", ""))
            strength = edge.get("strength", "direct")
            edge_styles.append(EDGE_STYLES.get(strength, EDGE_STYLES["direct"]))

    # Layout
    if len(G.nodes) == 1:
        pos = {list(G.nodes)[0]: (0, 0)}
    else:
        try:
            pos = nx.spring_layout(G, seed=42, k=2.0)
        except Exception:
            pos = nx.circular_layout(G)

    # Draw
    fig, ax = plt.subplots(figsize=(14, 9))
    ax.set_facecolor("#1a1a2e")
    fig.patch.set_facecolor("#1a1a2e")

    # Draw nodes
    nx.draw_networkx_nodes(
        G, pos, ax=ax,
        node_color=node_colours,
        node_size=node_sizes,
        alpha=0.9,
    )

    # Draw edges — split by style
    direct_edges = [
        (u, v) for i, (u, v) in enumerate(G.edges())
        if i < len(edge_styles) and edge_styles[i]["style"] == "solid"
    ]
    weak_edges = [
        (u, v) for i, (u, v) in enumerate(G.edges())
        if i < len(edge_styles) and edge_styles[i]["style"] == "dashed"
    ]

    if direct_edges:
        nx.draw_networkx_edges(
            G, pos, edgelist=direct_edges, ax=ax,
            edge_color="#ecf0f1", width=2.0, alpha=0.8,
            arrows=True, arrowsize=20,
            connectionstyle="arc3,rad=0.1",
        )
    if weak_edges:
        nx.draw_networkx_edges(
            G, pos, edgelist=weak_edges, ax=ax,
            edge_color="#7f8c8d", width=1.0, alpha=0.5,
            style="dashed", arrows=True, arrowsize=15,
            connectionstyle="arc3,rad=0.1",
        )

    # Draw labels
    nx.draw_networkx_labels(
        G, pos, labels, ax=ax,
        font_size=8, font_color="white", font_weight="bold",
    )

    # Draw edge labels
    edge_labels = {
        (e["from"], e["to"]): e.get("relationship", "")
        for e in graph_data["edges"]
        if e["from"] in G.nodes and e["to"] in G.nodes
    }
    if edge_labels:
        nx.draw_networkx_edge_labels(
            G, pos, edge_labels, ax=ax,
            font_size=6, font_color="#bdc3c7",
        )

    # Title
    display_title = title or f"SDLC Agent — Context Graph ({snapshot_name})"
    ax.set_title(display_title, color="white", fontsize=13, fontweight="bold", pad=15)

    # Legend
    legend_elements = [
        mpatches.Patch(color=NODE_COLOURS["NEW"],       label="Generated this run"),
        mpatches.Patch(color=NODE_COLOURS["HIGH"],      label="HIGH confidence"),
        mpatches.Patch(color=NODE_COLOURS["MEDIUM"],    label="MEDIUM confidence"),
        mpatches.Patch(color=NODE_COLOURS["REFERENCED"],label="Prior KB artifact"),
        plt.Line2D([0], [0], color="#ecf0f1", linewidth=2, label="Direct relationship"),
        plt.Line2D([0], [0], color="#7f8c8d", linewidth=1, linestyle="--", label="Weak relationship"),
    ]
    ax.legend(
        handles=legend_elements,
        loc="lower left",
        facecolor="#2c3e50",
        edgecolor="#7f8c8d",
        labelcolor="white",
        fontsize=8,
    )

    # Footer
    from datetime import datetime
    footer = f"Snapshot: {snapshot_name}  |  Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}  |  SDLC Agent v1.0"
    fig.text(0.5, 0.01, footer, ha="center", color="#7f8c8d", fontsize=7)

    ax.axis("off")
    plt.tight_layout()

    # Save as SVG
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(output_path, format="svg", bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)


def _generate_empty_graph_svg(output_path: str, snapshot_name: str, title: str):
    """Generate a placeholder SVG when no graph data exists yet (greenfield run)."""
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.set_facecolor("#1a1a2e")
    fig.patch.set_facecolor("#1a1a2e")
    ax.text(
        0.5, 0.5,
        "No prior KB artifacts found.\nThis is a greenfield run.",
        ha="center", va="center",
        color="white", fontsize=14,
        transform=ax.transAxes,
    )
    ax.set_title(title or f"Context Graph — {snapshot_name}", color="white", fontsize=12)
    ax.axis("off")
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(output_path, format="svg", bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
```

---

## 9. config/brd_template.json

**File:** `config/brd_template.json`

Standard BRD section template used by the BRD Agent. Defines all required sections, their prompts, and minimum content requirements. Modify this file to customise the BRD structure.

```json
{
  "template_version": "1.0",
  "sections": [
    {
      "id": "goals",
      "title": "Goals",
      "required": true,
      "prompt": "What are the primary business and user goals this feature must achieve? List 3-5 specific, measurable goals.",
      "min_items": 2
    },
    {
      "id": "user_personas",
      "title": "User Personas",
      "required": true,
      "prompt": "Who are the users of this feature? For each persona include: name, role, primary goal, pain point this feature solves.",
      "min_items": 1
    },
    {
      "id": "success_metrics",
      "title": "Success Metrics",
      "required": true,
      "prompt": "How will we measure success? List specific, quantifiable metrics with target values where possible.",
      "min_items": 2
    },
    {
      "id": "scope",
      "title": "In Scope",
      "required": true,
      "prompt": "What is explicitly included in this feature? Be specific.",
      "min_items": 1
    },
    {
      "id": "out_of_scope",
      "title": "Out of Scope",
      "required": true,
      "prompt": "What is explicitly NOT included in this feature? List items that could cause scope creep if not called out.",
      "min_items": 1
    },
    {
      "id": "actors",
      "title": "Actors",
      "required": true,
      "prompt": "List all human users, system actors, and external services that interact with this feature. For each: name, type (human/system/external), role.",
      "min_items": 1
    },
    {
      "id": "user_journeys",
      "title": "User Journeys",
      "required": true,
      "prompt": "Describe each user journey through this feature. For each journey include: name, actor, trigger, steps (numbered), expected outcome, error paths.",
      "min_items": 1
    },
    {
      "id": "business_rules",
      "title": "Business Rules",
      "required": true,
      "prompt": "List all business rules that govern this feature. Format each rule as: ID | Plain English statement | Condition | Outcome.",
      "min_items": 1
    },
    {
      "id": "api_structure",
      "title": "API Structure",
      "required": false,
      "prompt": "Describe the API contracts needed for this feature. For each endpoint: method, path, request payload, response payload, error codes.",
      "min_items": 0
    },
    {
      "id": "acceptance_criteria",
      "title": "Acceptance Criteria",
      "required": true,
      "prompt": "Write acceptance criteria in Given/When/Then format. One AC per user journey and per business rule. Cover happy path, error paths, and edge cases.",
      "min_items": 2
    },
    {
      "id": "dependencies",
      "title": "Dependencies",
      "required": true,
      "prompt": "List all technical dependencies (services, APIs, databases) and team dependencies (other teams that must deliver something for this feature to work).",
      "min_items": 0
    },
    {
      "id": "risks",
      "title": "Risks",
      "required": true,
      "prompt": "List risks to delivery. For each: description, likelihood (HIGH/MEDIUM/LOW), impact (HIGH/MEDIUM/LOW), mitigation.",
      "min_items": 0
    },
    {
      "id": "assumptions",
      "title": "Assumptions",
      "required": true,
      "prompt": "List all assumptions made. These are populated from the assumption_registry.json produced by the Clarification Agent.",
      "min_items": 0
    },
    {
      "id": "references",
      "title": "References",
      "required": false,
      "prompt": "List all prior artifacts referenced in producing this BRD — parent BRDs, prior feature BRDs, external documents.",
      "min_items": 0
    }
  ]
}
```

---

## 10. main.py entry point

**File:** `main.py`

The single entry point for the entire pipeline. Handles all CLI flags. Loads config, initialises shared utilities, and dispatches to the Orchestrator or individual agents.

```python
# main.py

import sys
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

import click
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from utils.config_loader import load_config, create_config_template
from utils.logger import SDLCLogger
from utils.state_manager import StateManager
from utils.kb_store import KBStore
from utils.llm_client import LLMClient

console = Console()

BANNER = """
╔══════════════════════════════════════════════════════╗
║           SDLC AGENT — v1.0  Phase 1 Local           ║
║   Intake → BRD → Stories → Plan → Code → Release     ║
╚══════════════════════════════════════════════════════╝
"""


def _build_run_id(config) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return f"{config.epic_name}_{config.feature_name}_{ts}"


def _init_shared_utils(config, run_id: str):
    """Initialise all shared utilities and return them as a dict."""
    kb = KBStore(config.kb_root_path)
    feature_folder = kb.init_feature_folder(config.epic_name, config.feature_name)
    logger = SDLCLogger(feature_folder, config.log_level, run_id)
    state = StateManager(feature_folder, run_id)
    llm = LLMClient(config)
    return {
        "config": config,
        "kb": kb,
        "logger": logger,
        "state": state,
        "llm": llm,
        "feature_folder": feature_folder,
        "run_id": run_id,
    }


@click.group()
def cli():
    pass


@cli.command()
def init():
    """Initialise project — validate config, create KB folders, test LLM."""
    console.print(BANNER, style="bold cyan")
    console.rule("Initialisation")

    try:
        config = load_config()
        console.print("[green]✓[/green]  Config loaded: config.yaml")
    except (FileNotFoundError, ValueError) as e:
        console.print(f"[red]✗[/red]  Config error: {e}")
        sys.exit(1)

    # Create template if missing
    if not Path("config.template.yaml").exists():
        create_config_template()
        console.print("[green]✓[/green]  config.template.yaml created")

    # Init KB
    kb = KBStore(config.kb_root_path)
    feature_folder = kb.init_feature_folder(config.epic_name, config.feature_name)
    console.print(f"[green]✓[/green]  KB root: {config.kb_root_path}")
    console.print(f"[green]✓[/green]  KB graph: {kb.graph_path}")
    console.print(f"[green]✓[/green]  Feature folder: {feature_folder}")

    # Test LLM
    try:
        llm = LLMClient(config)
        ok = llm.test_connection()
        status = "[green]✓  OK[/green]" if ok else "[red]✗  FAILED[/red]"
        console.print(f"{status}  LLM: {config.llm_provider} / {config.llm_model}")
        if not ok:
            console.print("[yellow]  Check your API key in .env[/yellow]")
    except EnvironmentError as e:
        console.print(f"[red]✗[/red]  LLM error: {e}")

    # Check repo
    if config.repo_path:
        repo_exists = Path(config.repo_path).exists()
        is_git = (Path(config.repo_path) / ".git").exists()
        console.print(
            f"[green]✓[/green]  Repo: {config.repo_path} "
            f"({'git repo' if is_git else 'folder — no .git detected'})"
            if repo_exists else
            f"[yellow]⚠[/yellow]  Repo path not found: {config.repo_path}"
        )
    else:
        console.print("[cyan]i[/cyan]  repo_path is blank — greenfield mode")

    # Check git
    if config.git_enabled:
        import subprocess
        result = subprocess.run(["git", "--version"], capture_output=True, text=True)
        git_ok = result.returncode == 0
        console.print(
            f"[green]✓[/green]  Git: {result.stdout.strip()}" if git_ok
            else "[red]✗[/red]  Git not found. Install git or set git_enabled: false"
        )

    console.rule()
    console.print("[bold green]Ready.[/bold green]  Run: [cyan]python main.py run[/cyan]")


@cli.command()
@click.option("--config-file", default="config.yaml", help="Path to config file")
def run(config_file):
    """Run the full pipeline from intake to release."""
    console.print(BANNER, style="bold cyan")

    config = load_config(config_file)

    if config.ui_mode == "streamlit":
        console.print("[cyan]Launching Streamlit UI...[/cyan]")
        os.system("streamlit run streamlit_app.py")
        return

    run_id = _build_run_id(config)
    utils = _init_shared_utils(config, run_id)

    from agents.orchestrator import Orchestrator
    orch = Orchestrator(**utils)
    orch.run_full_pipeline()


@cli.command()
@click.argument("step_name")
@click.option("--config-file", default="config.yaml")
def step(step_name, config_file):
    """Run a single pipeline step by name."""
    valid_steps = StateManager.PIPELINE_STEPS
    if step_name not in valid_steps:
        console.print(f"[red]Unknown step: {step_name}[/red]")
        console.print(f"Valid steps: {', '.join(valid_steps)}")
        sys.exit(1)

    config = load_config(config_file)
    run_id = _build_run_id(config)
    utils = _init_shared_utils(config, run_id)

    from agents.orchestrator import Orchestrator
    orch = Orchestrator(**utils)
    orch.run_step(step_name)


@cli.command(name="from")
@click.argument("step_name")
@click.option("--config-file", default="config.yaml")
def run_from(step_name, config_file):
    """Run pipeline from a specific step onwards."""
    config = load_config(config_file)
    run_id = _build_run_id(config)
    utils = _init_shared_utils(config, run_id)

    from agents.orchestrator import Orchestrator
    orch = Orchestrator(**utils)
    orch.run_from_step(step_name)


@cli.command()
@click.option("--config-file", default="config.yaml")
def dry_run(config_file):
    """Validate config and check all paths without running any agents."""
    config = load_config(config_file)
    console.print("[bold]Dry run — no agents will execute.[/bold]")
    console.print(f"  project_name:   {config.project_name}")
    console.print(f"  epic_name:      {config.epic_name}")
    console.print(f"  feature_name:   {config.feature_name}")
    console.print(f"  llm_provider:   {config.llm_provider} / {config.llm_model}")
    console.print(f"  ui_mode:        {config.ui_mode}")
    console.print(f"  hitl_mode:      {config.hitl_mode}")
    console.print(f"  phase:          {config.phase}")
    console.print(f"  kb_root_path:   {config.kb_root_path}")
    console.print(f"  repo_path:      {config.repo_path or '(greenfield)'}")
    console.print("[green]Dry run complete — config looks valid.[/green]")


@cli.command()
@click.confirmation_option(prompt="This will archive current run artifacts. Continue?")
@click.option("--config-file", default="config.yaml")
def reset(config_file):
    """Archive current run state and start fresh."""
    config = load_config(config_file)
    run_id = _build_run_id(config)
    kb = KBStore(config.kb_root_path)
    feature_folder = kb.init_feature_folder(config.epic_name, config.feature_name)
    state = StateManager(feature_folder, run_id)
    state.reset()
    console.print("[green]Run state reset. Ready for a fresh run.[/green]")


@cli.command(name="test-utils")
def test_utils():
    """Run utility module validation tests."""
    console.print("[bold]Testing shared utilities...[/bold]")
    import subprocess
    result = subprocess.run(
        ["python", "-m", "pytest", "tests/test_utils.py", "-v"],
        capture_output=False
    )
    sys.exit(result.returncode)


if __name__ == "__main__":
    cli()
```

---

## 11. Stage 0 Validation

Run these checks in order. Each must pass before moving to Stage 1.

### Check 1 — Dependencies installed

```bash
python -c "import anthropic, yaml, networkx, matplotlib, click, rich; print('All imports OK')"
```

Expected: `All imports OK`

### Check 2 — Config loads and validates

```bash
python -c "from utils.config_loader import load_config; c = load_config(); print('Config OK:', c.project_name)"
```

Expected: `Config OK: {your project_name}`

### Check 3 — LLM connection

```bash
python utils/llm_client.py --test
```

Expected:
```
Testing LLM connection...
Provider: anthropic (claude-sonnet-4-20250514)
Status: OK
```

### Check 4 — Full init

```bash
python main.py init
```

Expected: All items show green tick. No red errors.

### Check 5 — KB utilities

```bash
python -c "
from utils.config_loader import load_config
from utils.kb_store import KBStore
config = load_config()
kb = KBStore(config.kb_root_path)
ff = kb.init_feature_folder(config.epic_name, config.feature_name)
kb.graph_upsert_node(config.epic_name, config.feature_name, config.release_id, 'test', ff + '/test.txt')
g = kb.graph_read()
print('Graph nodes:', list(g['nodes'].keys()))
"
```

Expected: `Graph nodes: ['node_{epic}_{feature}']`

### Check 6 — SVG generator

```bash
python -c "
from utils.config_loader import load_config
from utils.kb_store import KBStore
from utils.svg_generator import generate_context_graph_svg
config = load_config()
kb = KBStore(config.kb_root_path)
out = config.feature_folder + '/ContextGraphs/test_graph.svg'
generate_context_graph_svg(str(kb.graph_path), out, 'Test Snapshot')
print('SVG generated:', out)
"
```

Expected: `SVG generated: ./KB/{epic}/{feature}/ContextGraphs/test_graph.svg`

Open the SVG in a browser to confirm it renders.

---

**All 6 checks pass → Stage 0 complete. Proceed to Stage 1.**

---

*SDLC Agent — Stage 0: Project Setup & Shared Utilities | Version 1.0*
