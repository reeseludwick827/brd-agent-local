# SDLC Agent — POC Implementation Guide

**Version 1.0 | Phase 1 — Local**
*End-to-End Feature Development Automation: Intake → BRD → Stories → Sprint Plan → Code → Review → Sanity → Release*

---

## Table of Contents

1. [Overview](#1-overview)
2. [Prerequisites](#2-prerequisites)
3. [Project Structure](#3-project-structure)
4. [Installation](#4-installation)
5. [Configuration](#5-configuration)
6. [KB Folder Initialisation](#6-kb-folder-initialisation)
7. [Running the POC](#7-running-the-poc)
8. [Pipeline Steps Reference](#8-pipeline-steps-reference)
9. [HITL Gates — What to Expect](#9-hitl-gates--what-to-expect)
10. [Context Graph Snapshots](#10-context-graph-snapshots)
11. [Streamlit UI](#11-streamlit-ui)
12. [Troubleshooting](#12-troubleshooting)
13. [File Reference](#13-file-reference)

---

## 1. Overview

The SDLC Agent is a local, config-driven agentic pipeline that automates the full software development lifecycle for new feature development. It takes a raw requirement as input and produces — through a sequence of specialised agents — a signed BRD, a groomed backlog, a sprint plan, generated code, a code review report, unit test results, and a QA handoff package.

Every artifact is stored in a structured local KB folder that mirrors what a production KB-Store would maintain. A JSON graph index tracks all relationships between artifacts. Static SVG context graphs are generated at three milestones to show which prior artifacts each agent referenced.

**This is Phase 1 — everything runs locally. No external integrations are live. Apex, Confluence, and RAG are placeholders for Phase 2.**

### What the POC demonstrates

- Agents thinking in domain personas — BA, PO, Scrum Master, Developer, Tech Lead, QA
- KB-forward behaviour — every agent checks what exists before doing any work
- Graceful fallback — if no prior artifacts exist the pipeline starts fresh; if they do it builds on them
- Configurable human control — HITL gates at every major decision point
- Knowledge accumulation — each run enriches the local KB for future runs
- Context graph visualisation — shows the knowledge trail at three pipeline milestones

---

## 2. Prerequisites

### 2.1 Python

Python 3.11 or higher required.

**Check your version:**
```bash
python --version        # macOS / Linux
python --version        # Windows (Command Prompt or PowerShell)
```

**Install Python 3.11+ if needed:**
- macOS: `brew install python@3.11` or download from python.org
- Windows: Download from python.org — installer includes pip. Check "Add Python to PATH" during install.
- Ubuntu/Linux: `sudo apt-get install python3.11 python3.11-venv python3-pip`

### 2.2 Git

Git must be installed for the Git Agent to function. If `git_enabled: false` in config, Git is not required but must still be installed for repo operations.

**Check:**
```bash
git --version
```

**Install if needed:**
- macOS: `brew install git` or Xcode Command Line Tools (`xcode-select --install`)
- Windows: Download Git for Windows from git-scm.com. Use Git Bash or PowerShell.
- Ubuntu/Linux: `sudo apt-get install git`

### 2.3 LLM API Access — Choose One

You need one of the following. The pipeline will not run without at least one configured.

**Option A — Anthropic Claude API (recommended)**

1. Create an account at console.anthropic.com
2. Generate an API key under API Keys
3. Note the key — you will set it as an environment variable in Section 4

**Option B — GitHub Copilot API (fallback)**

1. Ensure you have an active GitHub Copilot subscription
2. Generate a GitHub Personal Access Token at github.com → Settings → Developer Settings → Personal Access Tokens
3. Token needs scope: `copilot` (or `read:user` + Copilot access)
4. Note the token — you will set it as an environment variable in Section 4

### 2.4 Local Repository

You need a local code repository to point the pipeline at. This can be any repository — an existing project you are working on, or any open source repo cloned to your machine.

**The pipeline does not modify your existing code without explicit Architect approval at the HITL gate.** Code generation writes to the repo only after you approve the code plan and confirm at the commit gate.

**Clone any repo you want to use:**
```bash
git clone https://github.com/{owner}/{repo}.git /path/to/your/repo
```

Or point `repo_path` in config at an existing local repo.

### 2.5 Node.js (optional — for Streamlit alternative rendering only)

Not required for core pipeline. Only needed if you extend the UI. Node 18+ if used.

---

## 3. Project Structure

After setup, your project folder will look like this:

```
sdlc-agent/
│
├── main.py                         # Entry point — full pipeline or --step flag
├── config.yaml                     # Your configuration file (you fill this in)
├── config.template.yaml            # Blank annotated template — reference copy
├── requirements.txt                # Python dependencies
├── .env                            # API keys — never commit this
├── .env.example                    # Example env file — safe to commit
│
├── agents/
│   ├── orchestrator.py             # Pipeline manager and state keeper
│   ├── intake_agent.py             # Requirement ingestion
│   ├── context_agent.py            # KB lookup and context graph builder
│   ├── clarification_agent.py      # Scope locking Q&A loop
│   ├── brd_agent.py                # BRD generation and versioning
│   ├── story_agent.py              # Epic / Story / Subtask decomposition
│   ├── plan_agent.py               # Sprint plan generation
│   ├── code_agent.py               # Code generation — two-step
│   ├── git_agent.py                # Git operations sub-agent
│   ├── review_agent.py             # Code review against BRD AC
│   ├── sanity_agent.py             # Unit test execution and AC mapping
│   └── release_agent.py            # Release notes and QA handoff
│
├── utils/
│   ├── kb_store.py                 # KB Store light utility — shared read/write/graph
│   ├── svg_generator.py            # Context graph SVG generation (NetworkX)
│   ├── llm_client.py               # LLM abstraction — Anthropic or Copilot
│   ├── config_loader.py            # Config file loader and validator
│   ├── state_manager.py            # run_state.json manager
│   └── logger.py                   # Structured run logger
│
├── config/
│   └── brd_template.json           # Standard BRD section template
│
├── streamlit_app.py                # Streamlit UI entry point (if ui_mode: streamlit)
│
└── KB/                             # Generated at runtime — your knowledge base
    ├── graph/
    │   └── knowledge_graph.json    # JSON graph index — auto-created on first run
    └── {epic_name}/
        └── {feature_name}/
            ├── BRD/
            ├── Process/
            ├── DevTasks/
            └── ContextGraphs/
```

---

## 4. Installation

### Step 1 — Clone the sdlc-agent repository

```bash
git clone https://github.com/{your-org}/sdlc-agent.git
cd sdlc-agent
```

Or create the folder manually and copy the project files in.

### Step 2 — Create a virtual environment

**macOS / Linux:**
```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

**Windows (Command Prompt):**
```cmd
python -m venv .venv
.venv\Scripts\activate.bat
```

**Windows (PowerShell):**
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

> If PowerShell blocks script execution, run first:
> `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser`

You should see `(.venv)` in your terminal prompt after activation.

### Step 3 — Install dependencies

```bash
pip install -r requirements.txt
```

**requirements.txt contents:**

```
# Core
anthropic>=0.28.0           # Anthropic Claude API client
openai>=1.30.0              # GitHub Copilot API (OpenAI-compatible endpoint)
python-dotenv>=1.0.0        # .env file loader
pyyaml>=6.0.1               # Config file parser
rich>=13.7.0                # Terminal output formatting

# File handling
openpyxl>=3.1.2             # Excel file parsing (Intake Agent)
python-docx>=1.1.0          # Word document reading
markdown>=3.6               # Markdown rendering utilities

# Graph and visualisation
networkx>=3.3               # Graph construction and traversal
matplotlib>=3.9.0           # SVG / PNG graph rendering
svgwrite>=1.4.3             # SVG file generation

# Testing (Sanity Agent)
pytest>=8.2.0               # Default test runner
pytest-cov>=5.0.0           # Coverage reporting

# Static analysis (Code Review Agent)
pylint>=3.2.0               # Python linting
radon>=6.0.1                # Code complexity analysis

# CLI and UI
click>=8.1.7                # CLI argument parsing for main.py
streamlit>=1.35.0           # Streamlit UI (only needed if ui_mode: streamlit)

# Utilities
jsonschema>=4.22.0          # JSON schema validation
tabulate>=0.9.0             # Table formatting for CLI output
watchdog>=4.0.0             # File change detection (file_based clarification mode)
```

### Step 4 — Set up environment variables

Copy the example env file and fill in your credentials:

```bash
cp .env.example .env
```

Edit `.env`:

```bash
# ── LLM Provider ──────────────────────────────────────────
# Set the one you are using. Leave the other blank.

# Option A — Anthropic Claude API
ANTHROPIC_API_KEY=sk-ant-...your-key-here...

# Option B — GitHub Copilot (fallback)
GITHUB_TOKEN=ghp_...your-token-here...

# ── Optional overrides ─────────────────────────────────────
# Leave blank to use config.yaml values
SDLC_LOG_LEVEL=info
```

> **Never commit `.env` to Git.** It is already in `.gitignore`. The `.env.example` file (which has no real keys) is safe to commit.

**Verify your API key works:**
```bash
python utils/llm_client.py --test
```

Expected output:
```
Testing LLM connection...
Provider: anthropic (claude-sonnet-4-20250514)
Status: OK
Response: Hello from Claude.
```

---

## 5. Configuration

### 5.1 The config.yaml file

The config file is the single point of control for the entire pipeline. Copy the template and fill it in:

```bash
cp config.template.yaml config.yaml
```

Then edit `config.yaml` with your values. **Every field is described below.**

### 5.2 Annotated config template

```yaml
# ═══════════════════════════════════════════════════════════════
# SDLC AGENT — config.yaml
# Fill this in before running the pipeline.
# All paths should be absolute paths or relative to project root.
# ═══════════════════════════════════════════════════════════════

# ── Project Identity ──────────────────────────────────────────
# A human-readable label for this pipeline run.
# Used in logs, run IDs, and artifact filenames.
# Example: "OrderMgmt_ShopMore" or "PaymentsRefactor_v2"
project_name: ""

# ── Hierarchy ─────────────────────────────────────────────────
# epic_name: The SERVICE-level grouping. This becomes the top-level
#   KB folder. Think of it as the domain or service name.
#   Example: "OrderManagement", "Payments", "Identity", "Catalog"
epic_name: ""

# feature_name: The SPECIFIC WORK being done within that service.
#   This becomes the second-level KB folder.
#   Example: "ShopMore", "RefundFlow", "GuestCheckout"
feature_name: ""

# release_id: A label for the sprint or release cycle.
#   All features built in the same sprint share this ID.
#   The context graph uses this to show sibling features.
#   Example: "R2026_Q2_01" or "Sprint_42" or "v2.3.0"
release_id: ""

# ── Paths ─────────────────────────────────────────────────────
# repo_path: Absolute path to your local source code repository.
#   The Code Agent reads from and writes to this path.
#   Example (macOS/Linux): "/home/dev/repos/my-project"
#   Example (Windows):     "C:/Users/dev/repos/my-project"
#   Leave blank for greenfield (no existing repo).
repo_path: ""

# kb_root_path: Where the KB folder structure will be created.
#   Agent artifacts, BRDs, stories, and graphs are stored here.
#   Recommended: create a "KB" folder inside the sdlc-agent project.
#   Example: "./KB" (relative) or "/home/dev/KB" (absolute)
kb_root_path: "./KB"

# ── LLM Configuration ─────────────────────────────────────────
# llm_provider: Which LLM API to use.
#   Values: "anthropic" | "copilot"
#   Requires the matching key in .env (ANTHROPIC_API_KEY or GITHUB_TOKEN)
llm_provider: "anthropic"

# llm_model: Specific model to use.
#   Anthropic options: "claude-sonnet-4-20250514" | "claude-haiku-4-5-20251001"
#   Copilot options:   "gpt-4o" | "gpt-4-turbo"
#   Recommendation: use sonnet for quality, haiku for speed/cost during dev.
llm_model: "claude-sonnet-4-20250514"

# ── Interface Mode ────────────────────────────────────────────
# ui_mode: How the pipeline interacts with you.
#   Values: "cli" | "streamlit"
#   cli:       All interaction via terminal. Simpler. Works everywhere.
#   streamlit: Browser UI at localhost:8501. Visual. Better for demos.
ui_mode: "cli"

# ── Human-in-the-Loop (HITL) Mode ────────────────────────────
# hitl_mode: Controls whether the pipeline waits for human approval
#   at defined gates or auto-approves everything.
#   Values: "wait_for_input" | "auto_approve"
#   wait_for_input: Pipeline pauses at each gate. You review and approve.
#                   Recommended for real use.
#   auto_approve:   Pipeline never pauses. All gates auto-approved.
#                   Use for demos or testing the full pipeline quickly.
hitl_mode: "wait_for_input"

# ── Clarification Mode ────────────────────────────────────────
# How the Clarification Agent asks you questions about the requirement.
#   Values: "interactive" | "file_based"
#   interactive: Questions appear one at a time in terminal or Streamlit.
#                You type answers in real time.
#   file_based:  Agent writes all questions to KB/{epic}/{feature}/clarification.txt
#                You open the file, add your answers, save it, then press Enter.
#                Good for complex requirements where you want to think before answering.
clarification_mode: "interactive"

# ── Code Generation Mode ──────────────────────────────────────
# Controls how much automation to apply to code generation.
#   Values: "full" | "md_only" | "direct"
#   full:    Step 1 — generate code_plan.md for your review.
#            Step 2 — after your approval, generate actual code files.
#            Recommended. Gives you full visibility before any code is written.
#   md_only: Agent only generates code_plan.md. You write the code yourself
#            using the plan as a guide. No actual code files are generated.
#   direct:  Skip the plan review. Agent generates actual code immediately.
#            Use only when you fully trust the agent output.
#   Note: You can override this at runtime when the agent asks.
code_gen_mode: "full"

# ── Git Configuration ─────────────────────────────────────────
# git_enabled: Whether the Git Agent runs Git operations.
#   Values: true | false
#   true:  Git Agent creates branches, commits, pushes, generates PRs.
#          Requires git to be installed and repo_path to be a Git repo.
#   false: Git steps are documented in the log but not executed.
#          Code files are still written to repo_path.
git_enabled: true

# git_remote_url: URL of the remote repository for push/PR operations.
#   Only used when git_enabled: true.
#   Example: "https://github.com/your-org/your-repo.git"
#   Leave blank to commit locally only (no push).
git_remote_url: ""

# git_default_branch: The main branch name in your repository.
#   Git Agent targets this branch for merge after review.
#   Common values: "main" | "master" | "develop"
git_default_branch: "main"

# git_branch_prefix: Prefix for feature branches created by the Git Agent.
#   Branch name format: {prefix}/{epic_name}/{feature_name}/{task_id}
#   Example prefix "feature" creates: feature/OrderManagement/ShopMore/TASK-001
git_branch_prefix: "feature"

# ── Testing Configuration ─────────────────────────────────────
# test_framework: Test runner the Sanity Agent uses.
#   Values: "pytest" | "jest" | "none"
#   pytest: Python projects. Runs pytest in repo_path.
#   jest:   JavaScript/Node projects. Runs jest in repo_path.
#   none:   Skip test execution. AC validation only (static check).
test_framework: "pytest"

# test_directory: Where test files are located within the repo.
#   Relative to repo_path.
#   Example: "tests" | "test" | "src/__tests__"
test_directory: "tests"

# ── Artifact Naming ───────────────────────────────────────────
# artifact_prefix: Prefix applied to all generated artifact filenames.
#   Format: {brand}_{epic}_{feature} — but brand is optional.
#   If you have a brand: "TW_OrderMgmt_ShopMore"
#   If no brand:         "OrderMgmt_ShopMore"
#   Leave blank to auto-generate from epic_name and feature_name.
artifact_prefix: ""

# ── Context Graph Milestones ──────────────────────────────────
# Which pipeline steps trigger a context graph SVG snapshot.
# These are the agent IDs that trigger SVG generation on completion.
# Default: three snapshots at the key milestones described in architecture.
# You can add or remove agents from this list.
context_graph_milestones:
  - "context_agent"        # Snapshot #1: after KB lookup, before BRD
  - "plan_agent"           # Snapshot #2: after plan sign-off
  - "release_agent"        # Snapshot #3: after full run completes

# ── Phase ─────────────────────────────────────────────────────
# phase: Deployment phase. Controls which storage and integration
#   adapters are active.
#   Values: "local" | "apex"
#   local: Phase 1 POC. All storage is local files. No Apex connection.
#   apex:  Phase 2. Tickets pushed to Apex via MCP. (Not yet implemented.)
phase: "local"

# ── Phase 2 Placeholders (do not fill in for Phase 1) ─────────
# These fields are reserved for Phase 2 Apex integration.
# Leave blank. They are read by agents but ignored when phase: local.
apex_mcp_url: ""
apex_epic_template_id: ""
apex_story_template_id: ""
apex_defect_template_id: ""
confluence_url: ""

# ── Logging ───────────────────────────────────────────────────
# log_level: Verbosity of run log output.
#   Values: "debug" | "info" | "warn"
#   debug: Every tool call and LLM prompt/response logged. Verbose.
#   info:  Agent actions and key decisions logged. Recommended.
#   warn:  Only warnings and errors logged. Minimal output.
log_level: "info"
```

### 5.3 Filled-in example config

This is what a real populated config looks like. Use this as a reference when filling in your own.

```yaml
project_name: "OrderMgmt_ShopMore"

epic_name: "OrderManagement"
feature_name: "ShopMore"
release_id: "R2026_Q2_01"

repo_path: "/home/dev/repos/order-management"
kb_root_path: "./KB"

llm_provider: "anthropic"
llm_model: "claude-sonnet-4-20250514"

ui_mode: "streamlit"
hitl_mode: "wait_for_input"
clarification_mode: "interactive"
code_gen_mode: "full"

git_enabled: true
git_remote_url: "https://github.com/my-org/order-management.git"
git_default_branch: "main"
git_branch_prefix: "feature"

test_framework: "pytest"
test_directory: "tests"

artifact_prefix: "TW_OrderMgmt_ShopMore"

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
```

---

## 6. KB Folder Initialisation

Before running the pipeline for the first time, initialise the KB folder structure and JSON graph index.

```bash
python main.py --init
```

This command:
- Creates the `KB/` folder at the path set in `kb_root_path`
- Creates `KB/graph/knowledge_graph.json` with an empty graph schema
- Creates `KB/{epic_name}/{feature_name}/` and all sub-folders
- Validates your config file and reports any missing required fields
- Tests your LLM connection and reports the result
- Reports whether `repo_path` is accessible and is a valid Git repo

**Expected output:**
```
──────────────────────────────────────────────
  SDLC Agent — Initialisation
──────────────────────────────────────────────
  Config loaded:        config.yaml ✓
  KB root:              ./KB ✓  (created)
  KB graph:             ./KB/graph/knowledge_graph.json ✓  (created)
  Feature folder:       ./KB/OrderManagement/ShopMore/ ✓  (created)
  LLM connection:       anthropic / claude-sonnet-4-20250514 ✓
  Repo path:            /home/dev/repos/order-management ✓  (git repo detected)
  Git enabled:          true ✓
  Test framework:       pytest ✓

  Ready. Run: python main.py --run
──────────────────────────────────────────────
```

**If prior artifacts already exist in the KB** (e.g. you ran a previous feature under the same EPIC), `--init` will detect them and report:
```
  Existing KB context found for EPIC: OrderManagement
  Related artifacts: 3 BRDs, 12 stories, 2 sprint plans
  Context Agent will reference these in the next run.
```

This is expected and correct. The pipeline will use them.

### Greenfield — no existing repo

If you are building a completely new feature with no existing codebase, set `repo_path: ""` in config. The pipeline will skip repo-dependent steps (pattern detection, code reading) and generate code to a new folder inside `KB/{epic}/{feature}/DevTasks/generated_code/`. Git Agent will initialise a new repo there if `git_enabled: true`.

---

## 7. Running the POC

### 7.1 Full pipeline run

Runs all agents from Intake through to Release in sequence:

```bash
python main.py --run
```

If `ui_mode: streamlit` — this launches the Streamlit app instead. See Section 11.

### 7.2 Run a specific step only

Use the `--step` flag to run a single agent. Useful for re-running a specific stage after making changes, or for testing individual agents during development.

```bash
python main.py --step intake
python main.py --step context
python main.py --step clarification
python main.py --step brd
python main.py --step story
python main.py --step plan
python main.py --step code
python main.py --step git
python main.py --step review
python main.py --step sanity
python main.py --step release
```

Each `--step` run reads from `run_state.json` so it picks up where a prior run left off. If a required prior step has not completed, the agent will report what is missing.

### 7.3 Run from a specific step onwards

Resume the pipeline from a particular agent and run all subsequent agents:

```bash
python main.py --from brd        # Re-run from BRD Agent onwards
python main.py --from story      # Re-run from Story Agent onwards
python main.py --from code       # Re-run from Code Agent onwards
```

Useful after editing a prior artifact (e.g. Architect edited the BRD after sign-off — re-run from `--from story` to regenerate downstream artifacts).

### 7.4 Dry run — no LLM calls, no file writes

Validates config, checks all paths, reports what would happen without executing anything:

```bash
python main.py --dry-run
```

### 7.5 Reset a run

Clears `run_state.json` and all generated artifacts for the current epic/feature. Does not delete prior run artifacts — archives them with a timestamp.

```bash
python main.py --reset
```

**Prompted confirmation before any deletion.**

### 7.6 Providing the requirement

When the pipeline starts (Intake Agent), it will prompt you for the requirement input. You have three options:

**Option A — Type or paste directly in terminal:**
```
Enter requirement (type or paste, then press Enter twice when done):
> We need to add a "Shop More" button to the order confirmation page
> that suggests related products based on the current order.
> The feature should work on web and mobile. Guest and logged-in users.
>
```

**Option B — Provide a file path:**
```
Enter requirement (or file path to .txt, .md, .xlsx, .png):
> /path/to/requirement_brief.xlsx
```

Supported file types: `.txt`, `.md`, `.xlsx`, `.csv`, `.png` (sequence diagram image), `.docx`

**Option C — If using Streamlit UI:**
File upload drag-and-drop panel plus free-text input area. Both available simultaneously.

---

## 8. Pipeline Steps Reference

This section documents exactly what happens at each step, what the agent does, and what files it produces.

### Step 1 — Intake Agent

**What it does:**
Reads your requirement input. Normalises it into a structured object with: what (the feature), who (actors), why (business goal), constraints, and known dependencies. Runs a static weasel-word check. Flags ambiguities for the Clarification Agent.

**Files produced:**
- `run_state.json` updated with `requirement_object` and `ambiguity_flags`

**No HITL gate at this step.**

---

### Step 2 — Context Agent

**What it does:**
Queries `knowledge_graph.json` for all nodes related to this EPIC and feature. Reads all related artifact files found. Builds `context_summary.json`. If this is the first run on this EPIC — reports greenfield and continues. Generates Context Graph SVG #1.

**Files produced:**
- `KB/{epic}/{feature}/context_summary.json`
- `KB/{epic}/{feature}/ContextGraphs/context_graph_pre_brd.svg`
- `run_state.json` updated with `context_findings` and `dependency_flags`

**No HITL gate at this step.**

---

### Step 3 — Clarification Agent

**What it does:**
Presents existing context to you first. Then works through the question list built from ambiguity flags and dependency flags. Locks the scope. Registers all unresolved items as assumptions.

**Interactive mode — what you see:**
```
──────────────────────────────────────────
  Clarification Agent — Scope Locking
──────────────────────────────────────────

  Here is what already exists in the KB for OrderManagement:
  - BRD_OrderMgmt_CartFlow_signed.md  (HIGH confidence)
  - 8 User Stories for CartFlow feature
  - Known dependency: Identity Auth service

  ──────────────────────────────────────
  Question 1 of 4:

  The requirement mentions "related products" — should the
  recommendation logic be built new, or does an existing
  recommendation service exist that this feature should call?

  Your answer (or type 'skip' to defer):
>
```

**File-based mode — what happens:**
Agent writes `KB/{epic}/{feature}/clarification.txt` with all questions numbered. Terminal shows:
```
  Questions written to: KB/OrderManagement/ShopMore/clarification.txt
  Open the file, add your answers after each question, save it,
  then press Enter here to continue.
>
```

**Files produced:**
- `KB/{epic}/{feature}/BRD/locked_scope.json`
- `KB/{epic}/{feature}/BRD/assumption_registry.json`
- `KB/{epic}/{feature}/clarification.txt` (file_based mode only)

**HITL gate: Scope lock confirmation.** Agent summarises the locked scope and asks you to confirm before proceeding.

---

### Step 4 — BRD Agent

**What it does:**
Generates a complete BRD using the standard template, locked scope, assumption registry, and context summary. Validates the BRD — no weasel words, no empty required sections. Presents for sign-off.

**BRD sections generated:**
Goals | User Personas | Success Metrics | Scope | Out of Scope | Actors | User Journeys | Business Rules | API Structure | Acceptance Criteria | Dependencies | Risks | Assumptions | References

**Files produced:**
- `KB/{epic}/{feature}/BRD/BRD_{epic}_{feature}_v1.md`
- `KB/{epic}/{feature}/BRD/BRD_{epic}_{feature}_signed.md` (after sign-off)
- `knowledge_graph.json` updated

**HITL gate: BRD sign-off.** Both Architect and PM must approve. Agent presents the full BRD. You can:
- Type `approve` to sign off
- Type `changes: {your feedback}` to request changes — agent re-generates affected sections
- Type `pm-bypass` if PM is unavailable — logged as a risk assumption

---

### Step 5 — Story Agent

**What it does:**
Reads the signed BRD. Decomposes every user journey into User Stories. Writes AC for each story. Creates Subtasks. Estimates story points. Maps dependencies. Prioritises. Flags critical path stories.

**Estimation logic:**
- 1-2 points: Config change only, no new code
- 3 points: New function on existing pattern
- 5 points: New API integration or new data model field
- 8 points: New service or complex business logic
- 13 points: Flagged for splitting — too large for one story

**Files produced:**
- `KB/{epic}/{feature}/Process/stories/EPIC_{epic}_{feature}.json`
- `KB/{epic}/{feature}/Process/stories/STORY_{id}_{title}.json` (one per story)
- `KB/{epic}/{feature}/Process/subtasks/TASK_{id}_{title}.json` (one per subtask)
- `KB/{epic}/{feature}/Process/dependency_map.json`
- `knowledge_graph.json` updated

**No HITL gate.** Story output reviewed as part of Plan Agent gate (Step 6).

---

### Step 6 — Plan Agent

**What it does:**
Builds the sprint plan from all stories. Applies capacity defaults (configurable). Runs critical path analysis. Flags risks. Assigns `release_id` to all stories. Creates QA handoff ticket stub. Generates Context Graph SVG #2.

**Files produced:**
- `KB/{epic}/{feature}/Process/sprint_plan.md`
- `KB/{epic}/{feature}/Process/tickets/qa_handoff_ticket.json` (stub — completed by Release Agent)
- `KB/{epic}/{feature}/ContextGraphs/context_graph_pre_plan.svg`
- `run_state.json` updated

**HITL gate: Sprint plan approval.** Agent presents the full plan including story list, estimates, critical path, and risks. You can:
- Type `approve` to proceed to development
- Type `re-estimate: STORY-003` to request a specific story be re-estimated
- Type `remove: STORY-005` to defer a story to next sprint

---

### Step 7 — Code Agent

**What it does:**
Works through each subtask in dependency order. Two steps — plan then code (configurable).

**Step 1 — Code Plan (unless `code_gen_mode: direct`):**
For each task, writes an entry in `code_plan.md` describing: which file to create or modify, function signatures, logic description, which AC it satisfies, which unit tests to write. No actual code yet.

**Step 2 — Code Generation (after plan approval or if `code_gen_mode: direct`):**
Writes actual code files to `repo_path`. Writes unit test stubs alongside. Runs static analysis on generated files before surfacing.

**Files produced:**
- `KB/{epic}/{feature}/DevTasks/code_plan_{feature}_v1.md` (Step 1)
- Code files written to `repo_path` (Step 2)
- Unit test files written to `repo_path/{test_directory}` (Step 2)

**HITL gate: Code plan review.** You see the full code plan and choose:
- `approve` — proceed to code generation
- `changes: {feedback}` — agent revises plan
- `md-only` — override to md_only mode (you will code manually)
- `direct` — override to direct mode (skip plan, generate code now)

---

### Step 8 — Git Agent

**What it does (when `git_enabled: true`):**
Creates a feature branch. Commits code per task (one commit per subtask). Pushes to remote (if `git_remote_url` set). Generates PR description.

**Branch naming:** `{git_branch_prefix}/{epic_name}/{feature_name}/{task_id}`

**Commit message format:** `[{task_id}] {story_title}: {subtask_description}`

**If a merge conflict is detected:**
```
  !! Merge conflict detected in: src/orders/cart.py

  Conflict section:
  <<<<<<< HEAD
  return cart.items
  =======
  return cart.items_with_recommendations
  >>>>>>> feature/OrderManagement/ShopMore/TASK-003

  Options:
  [1] Accept HEAD (current main branch version)
  [2] Accept incoming (new feature branch version)
  [3] Open file manually and resolve, then press Enter
>
```

**Files produced:**
- `KB/{epic}/{feature}/DevTasks/pr_description.md`
- `KB/{epic}/{feature}/DevTasks/git_log.json`

**HITL gate: Push confirmation.** Agent asks before pushing to remote. If `git_remote_url` is blank, push is skipped automatically.

---

### Step 9 — Review Agent

**What it does:**
Reviews all generated code against BRD AC. Runs static analysis (pylint, radon complexity). Maps every AC to corresponding code and test. Flags issues by severity. Produces review report.

**Severity levels:**
- CRITICAL: AC not implemented, missing auth check, data not persisted — blocks approval
- HIGH: Error path not handled, test missing for AC — should fix before commit
- MEDIUM: Code quality, naming, complexity issues — recommended fix
- LOW: Style, comments, minor improvements — optional

**Files produced:**
- `KB/{epic}/{feature}/DevTasks/code_review_report.md`

**HITL gate: Review approval.** CRITICAL issues block approval — Code Agent re-runs those tasks. HIGH issues are presented with a recommendation to fix. You can override a finding with justification — logged in review report.

---

### Step 10 — Git Agent (post-review)

Commits any fixes from Code Review. Merges feature branch to `git_default_branch`.

**HITL gate: Merge confirmation.**

---

### Step 11 — Sanity Agent

**What it does:**
Runs the configured test framework (`pytest` by default) in `repo_path`. Parses results. Maps each passing or failing test to a BRD AC item. Logs a defect ticket for each failed AC.

**Files produced:**
- `KB/{epic}/{feature}/DevTasks/unit_test_results.md`
- `KB/{epic}/{feature}/DevTasks/ac_sanity_report.md`
- `KB/{epic}/{feature}/Process/tickets/defects/DEFECT_{id}.json` (one per failed AC)

**HITL gate: Only on FAIL.** If all tests pass — pipeline continues automatically. If failures exist — agent presents the failure summary and asks:
- `proceed` — continue to release with defects logged
- `fix` — return to Code Agent to fix failing tests
- `defer` — log defects and mark for next sprint

---

### Step 12 — Release Agent

**What it does:**
Writes release notes from BRD summary and git log. Completes the QA handoff ticket with all artifact links, AC list, defect list, and release ID. Updates `knowledge_graph.json` with all new artifacts from this run. Generates Context Graph SVG #3. Closes the run.

**Files produced:**
- `KB/{epic}/{feature}/DevTasks/release_notes_{release_id}.md`
- `KB/{epic}/{feature}/Process/tickets/qa_handoff_ticket.json` (completed)
- `KB/{epic}/{feature}/ContextGraphs/context_graph_post_release.svg`
- `KB/{epic}/{feature}/run_log.json`
- `knowledge_graph.json` updated

**No HITL gate.** Pipeline closes after this step.

---

## 9. HITL Gates — What to Expect

Summary of all human approval points in the pipeline. Each gate pauses the pipeline and waits for your input.

| Gate | Agent | Who Approves | Can Skip? |
|------|-------|-------------|-----------|
| Scope lock confirmation | Clarification Agent | Architect | No — scope must be confirmed |
| BRD sign-off | BRD Agent | Architect + PM | PM optional — logged as risk |
| Sprint plan approval | Plan Agent | Architect | Yes — with auto_approve mode |
| Code plan review | Code Agent | Architect | Yes — use direct mode |
| Push confirmation | Git Agent | Architect | Yes — leave git_remote_url blank |
| Code review approval | Review Agent | Architect | Yes — with auto_approve mode |
| Merge confirmation | Git Agent | Architect | Yes — with auto_approve mode |
| Sanity FAIL decision | Sanity Agent | Architect | Yes — choose proceed or defer |

**To skip all gates for a full demo run:** set `hitl_mode: auto_approve` in config.

**To bypass a specific gate at runtime:** when the gate appears, type `bypass` and confirm. The bypass is logged in `run_log.json`.

---

## 10. Context Graph Snapshots

Three SVG snapshots are generated automatically at configured milestones. Each is saved to `KB/{epic}/{feature}/ContextGraphs/` and displayed in the Streamlit UI when generated.

### Reading a context graph

- **Rectangle nodes** — BRD artifacts
- **Circle nodes** — Story and Plan artifacts
- **Diamond nodes** — Code and Test artifacts
- **Hexagon nodes** — External dependencies
- **Green nodes** — HIGH confidence
- **Amber nodes** — MEDIUM confidence
- **Grey nodes** — Referenced but not generated this run (prior KB artifacts)
- **Solid edges** — Direct / strong relationship (SAME_EPIC, DERIVED_FROM, SAME_RELEASE)
- **Dotted edges** — Weak / inferred relationship (REFERENCES, POSSIBLE_DEPENDENCY)

### Snapshot #1 — Pre-BRD (`context_graph_pre_brd.svg`)

Generated after Context Agent completes. Shows only what was found in the KB — prior artifacts referenced as inputs. This is the "what we already know" picture. If this is the first run, the graph will show only the requirement node.

### Snapshot #2 — Pre-Plan (`context_graph_pre_plan.svg`)

Generated after Plan Agent completes. Adds the new BRD and all stories generated this run. Shows the BRD connected to prior artifacts it derived from. Shows stories connected to the BRD.

### Snapshot #3 — Post-Release (`context_graph_post_release.svg`)

Generated after Release Agent completes. Full picture. All artifacts from this run. Release grouping visible. If a sibling feature was run earlier under the same `release_id`, it appears as a related node with a `SAME_RELEASE` edge.

---

## 11. Streamlit UI

### Starting the UI

If `ui_mode: streamlit` in config:
```bash
python main.py --run
```

This launches the Streamlit app and opens it in your browser at `http://localhost:8501`.

If you want to launch Streamlit directly without going through `main.py`:
```bash
streamlit run streamlit_app.py
```

### UI screens

**Config Setup** — shown on first run or when config is incomplete. Fill in all required fields and click Save Config.

**Pipeline Dashboard** — main screen during a run. Progress bar at top shows current step. Agent log on the right updates in real time.

**Clarification Chat** — appears during Step 3. Chat-style interface. Switch to file-based mode via the toggle if preferred.

**HITL Approval Panel** — appears at each gate. Shows the artifact (BRD, plan, code plan, review report) rendered with formatting. Approve and Request Changes buttons. Free-text feedback field.

**Context Graph Viewer** — appears automatically when each SVG is generated. Renders inline. Download button available.

**Feature Folder Explorer** — always accessible from the sidebar. File tree of the KB feature folder. Click any file to preview.

### Streamlit not available?

Set `ui_mode: cli` in config. All functionality is identical — the only difference is terminal-based interaction instead of browser-based.

---

## 12. Troubleshooting

### LLM connection fails

```
Error: Could not connect to LLM provider.
```

**Check:**
1. `.env` file exists in the project root — `ls .env` (Linux/Mac) or `dir .env` (Windows)
2. The correct key is set — `ANTHROPIC_API_KEY` for Anthropic, `GITHUB_TOKEN` for Copilot
3. Key has no leading or trailing spaces
4. Test directly: `python utils/llm_client.py --test`

If using Copilot and seeing 401 errors — ensure your GitHub token has Copilot access enabled and the token has not expired.

---

### Config validation fails on --init

```
Error: Required field 'epic_name' is empty.
```

Open `config.yaml` and ensure all required fields have values. Required fields: `project_name`, `epic_name`, `feature_name`, `release_id`, `kb_root_path`, `llm_provider`, `llm_model`.

---

### repo_path not found

```
Warning: repo_path does not exist or is not accessible.
```

If you have no existing repo — set `repo_path: ""` in config. The pipeline will treat this as greenfield. If you do have a repo — check the path is absolute and correct for your OS. On Windows use forward slashes: `C:/Users/dev/repos/my-project`.

---

### Git push fails

```
Error: Git push failed. Remote rejected.
```

**Check:**
1. `git_remote_url` is correct in config
2. You have push access to the remote repository
3. Your Git credentials are configured: `git config --global user.email` and `git config --global user.name`
4. For HTTPS remotes — a credential helper may be needed: `git config --global credential.helper store`

If you do not need remote push for the POC — set `git_remote_url: ""` to commit locally only.

---

### pytest not found

```
Error: Test framework 'pytest' not found in repo_path.
```

**Check:**
1. Virtual environment is activated — `(.venv)` should appear in your prompt
2. pytest is installed — `pip install pytest`
3. `test_directory` in config matches where your tests actually live
4. If the repo has no tests yet — set `test_framework: none` in config

---

### Streamlit port already in use

```
Error: Port 8501 is already in use.
```

Either close the other Streamlit instance or run on a different port:
```bash
streamlit run streamlit_app.py --server.port 8502
```

---

### run_state.json conflict — agent says prior step not complete

This happens if a step failed partway through and left an inconsistent state.

**Reset and start fresh:**
```bash
python main.py --reset
```

Or manually delete `run_state.json` from the feature folder and re-run from the beginning.

---

### Context graph SVG not rendering in Streamlit

Streamlit renders SVG inline. If the SVG appears blank:
1. Check the SVG file exists: `KB/{epic}/{feature}/ContextGraphs/`
2. Check `matplotlib` is installed: `pip install matplotlib`
3. Try opening the SVG file directly in a browser to confirm it is valid

---

## 13. File Reference

Quick reference for every file the pipeline reads or produces.

### Configuration files (project root)

| File | Purpose | Edit? |
|------|---------|-------|
| `config.yaml` | Your configuration — all settings | Yes — before every run |
| `config.template.yaml` | Blank annotated template | No — reference copy |
| `.env` | API keys | Yes — once at setup |
| `.env.example` | Example env — no real keys | No |
| `config/brd_template.json` | BRD section template used by BRD Agent | Yes — to customise BRD sections |

### Runtime files (KB feature folder)

| File | Produced By | Purpose |
|------|-------------|---------|
| `run_state.json` | Orchestrator | Working memory — pipeline progress |
| `run_log.json` | Release Agent | Full run summary and audit trail |
| `context_summary.json` | Context Agent | Summary of all prior KB findings |
| `clarification.txt` | Clarification Agent | Q&A file (file_based mode) |
| `locked_scope.json` | Clarification Agent | Confirmed scope — in/out/deferred |
| `assumption_registry.json` | Clarification Agent | All logged assumptions |
| `BRD_{epic}_{feature}_v{n}.md` | BRD Agent | Versioned BRD working copy |
| `BRD_{epic}_{feature}_signed.md` | BRD Agent | Immutable signed copy |
| `EPIC_{epic}_{feature}.json` | Story Agent | Epic definition |
| `STORY_{id}_{title}.json` | Story Agent | User Story with AC |
| `TASK_{id}_{title}.json` | Story Agent | Subtask definition |
| `dependency_map.json` | Story Agent | Story dependency graph |
| `sprint_plan.md` | Plan Agent | Full sprint plan |
| `code_plan_{feature}_v1.md` | Code Agent | Code generation plan (review copy) |
| `code_review_report.md` | Review Agent | Code review findings |
| `unit_test_results.md` | Sanity Agent | Raw test runner output |
| `ac_sanity_report.md` | Sanity Agent | AC pass/fail mapped to BRD |
| `DEFECT_{id}.json` | Sanity Agent | Defect ticket per failed AC |
| `qa_handoff_ticket.json` | Release Agent | QA team handoff package |
| `release_notes_{release_id}.md` | Release Agent | Release notes |
| `pr_description.md` | Git Agent | Pull request description |
| `git_log.json` | Git Agent | Git operations audit log |
| `context_graph_pre_brd.svg` | Context Agent | Context graph snapshot #1 |
| `context_graph_pre_plan.svg` | Plan Agent | Context graph snapshot #2 |
| `context_graph_post_release.svg` | Release Agent | Context graph snapshot #3 |

### KB graph files

| File | Purpose |
|------|---------|
| `KB/graph/knowledge_graph.json` | JSON graph index — all nodes, edges, artifact refs, alias index |
| `KB/graph/knowledge_graph_backup_{date}.json` | Auto-backup before every graph write |

---

*SDLC Agent — POC Implementation Guide | Version 1.0 | Phase 1 Local*
