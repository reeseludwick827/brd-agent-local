# BRD Agent — Build Handoff Guide

> **For the next Claude session:** Read this file top to bottom before taking any action. It is the single source of truth for what to build, in what order, where, and under what constraints. Prior conversation context is not needed — everything required is either in this file or in the specific markdown files referenced below.

---

## 0. How to use this document (next Claude, read this first)

The user (Reese) will open a new session and say some variant of *"refer to the markdown and begin building"*. When that happens:

1. **Read this file end-to-end first.**
2. **Then read, in this order:**
   - `C:\Users\980894\Documents\modernization\EA-Repo\SDLC_Folder\SDLC_Agent_POC_arch 1.md` — the project structure, config template, dependency list, running instructions (sections 3, 4, 5, 6, 7)
   - `C:\Users\980894\Documents\modernization\EA-Repo\SDLC_Folder\SDLC_Agent_Stage0_Setup.md` — bootstrap/setup specifics
   - `C:\Users\980894\Documents\modernization\EA-Repo\SDLC_Folder\SDLC_Agent_Stage1_Requirements.md` — the actual Python code for the four agents + Orchestrator (this is the main source material; code is literally printed in this markdown)
3. **Then respect the standing rules in Section 10** of this file — the user has strong preferences that supersede default behaviors.
4. **Then propose the first batch of files to create** using Section 10's per-file approval gate before writing any code.

Do not skip the per-file approval gate even if "it's just scaffolding." The user has been burned by that before.

---

## 1. Context — what you're about to build and why

### Who the user is
- **Reese Ludwick**, Cognizant engineer, works on the EA Modernization program (legacy Java EE → Spring Boot).
- Python-proficient. Familiar with the concepts of agent frameworks and LangGraph at a high level (what nodes/edges/state are, how conditional routing works) but hasn't built a multi-agent system end-to-end before.
- Prefers point-answers, reads code himself, approves file-by-file before implementation.

### The backstory in two sentences
Reese's boss asked him to "build the BRD agent and demo it tomorrow." Four teammates (Rutwik, Bhargav, Lakshmy, Abhey) have already built *some version* of a BRD agent — Reese has reached out but they haven't replied yet. This build is **parallel insurance** — we build a working reference implementation from the Stage1 markdown so he has a demo even if the teammates go dark, and so he has a mental model to compare against whatever they send when they do reply.

### Why this specific scope (and not something bigger)
The SDLC_Folder contains designs for two overlapping products with similar names:
1. The **BRD Agentic Framework** per *Build Plan v6.2* — an 8-agent pipeline that reverse-engineers legacy Java code into a locked BRD. **This is not what we're building.** Full v6.2 scope is multi-week work; the official plan has it still in Phase 5 build-out.
2. The **BRD Agent as Stage 1 of the SDLC pipeline** — a simpler 4-agent flow (Intake → Context → Clarification → BRD) that takes a *requirement* (text, Excel, file upload) and produces a *signed BRD markdown*. **This is what we're building.** The full Python code is already written in `SDLC_Agent_Stage1_Requirements.md`.

The user has explicitly chosen this scope. Do not expand it. If a question comes up about "should we also add A5 synthesis gates / fact core / tree-sitter parsing" — the answer is no, those belong to the v6.2 product, not to this one.

### What success looks like
By end of build:
- CLI tool at `C:\Users\980894\Documents\modernization\brd-agent-local\` that runs `python main.py --init` and then `python main.py --run`
- Takes a text or file requirement as input
- Runs Intake → Context → Clarification (with real HITL Q&A) → BRD generation
- Produces a signed BRD markdown file + a context-graph SVG
- Clean run on a small sample input in under 2 minutes
- Reese can demo it tomorrow and narrate the pipeline

---

## 2. Scope — what's in, what's out

### In scope
- Four agent classes: `IntakeAgent`, `ContextAgent`, `ClarificationAgent`, `BRDAgent`
- Orchestrator (`Orchestrator` class) that sequences them and handles HITL gates
- Shared utilities: `kb_store`, `llm_client`, `state_manager`, `config_loader`, `logger`, `svg_generator`
- CLI entry point (`main.py`) with `--init`, `--run`, `--step`, `--from`, `--dry-run`, `--reset`
- Config template + filled-in config for demo
- KB folder structure auto-created on first `--init`
- JSON graph index (`knowledge_graph.json`) maintained by `kb_store`
- Context graph SVG snapshot generated at the `context_agent` milestone (the one BRD-stage milestone that falls inside this build's scope)
- Requirement input supports direct text and file paths (`.txt`, `.md`, `.xlsx`, `.docx`)
- Rich-based terminal output

### Out of scope (do not build, even if tempted)
- Story Agent, Plan Agent, Code Agent, Git Agent, Review Agent, Sanity Agent, Release Agent (these are Stage 2–4 of the SDLC pipeline)
- Streamlit UI (CLI only)
- Apex / Confluence / Jira integration (placeholders in config only)
- RAG / vector store / ChromaDB / LightRAG
- Tree-sitter, semgrep, javalang (these are for the v6.2 reverse-engineering product, not this one)
- Knowledge Layer hypergraph, LightRAG, write-back loops
- Fact core, G3 evidence gate, A5 lock gate, confidence computation from source counts (all v6.2 concepts)
- Git operations (`git_enabled: false` in config)
- Any Phase 2 placeholder work

### Grey areas (ask the user)
- The POC arch doc mentions all three context-graph milestones (pre-BRD, pre-plan, post-release). Only pre-BRD is reachable in this build since there's no Plan or Release agent. **Decision**: generate only `context_graph_pre_brd.svg`; leave the other two milestone hooks wired but inactive.

---

## 3. Source material (where the code comes from)

### Primary code source
`C:\Users\980894\Documents\modernization\EA-Repo\SDLC_Folder\SDLC_Agent_Stage1_Requirements.md`

This file contains the **full working Python source** for:
- `agents/orchestrator.py` (section 2 of the markdown)
- `agents/intake_agent.py` (section 3)
- `agents/context_agent.py` (section 4)
- `agents/clarification_agent.py` (section 5)
- `agents/brd_agent.py` (section 6)

**These are not pseudo-code — they're complete class implementations.** Your job is to copy them verbatim into the target directory structure. Do not rewrite them unless there is a specific bug that prevents them from running.

### Primary structural reference
`C:\Users\980894\Documents\modernization\EA-Repo\SDLC_Folder\SDLC_Agent_POC_arch 1.md`

- Section 3 — target project directory structure (copy it)
- Section 4 — installation steps and `requirements.txt` contents (copy them)
- Section 5 — full annotated `config.template.yaml` (copy it)
- Section 6 — `--init` command behavior
- Section 7 — run modes (`--run`, `--step`, `--from`, `--dry-run`, `--reset`)
- Section 8 — pipeline step reference for each agent (useful if something feels off)
- Section 13 — file reference table (every file the pipeline reads or produces)

### What the source material does NOT provide
The Stage1 markdown gives you the agent classes but references utility modules that aren't shown as code:
- `utils/kb_store.py` — needs to be built. API surface: see where it's called in the agent code (`self.kb.read()`, `self.kb.write()`, `self.kb.write_json()`, `self.kb.read_json()`, `self.kb.find_artifacts()`, `self.kb.graph_upsert_node()`, `self.kb.get_next_version()`, `self.kb.graph_path` property)
- `utils/llm_client.py` — needs to be built. API surface: `self.llm.call(system, user, max_tokens=...)` returns str, `self.llm.call_structured(system, user)` returns dict (JSON-parsed)
- `utils/state_manager.py` — needs to be built. API surface: `.get(key)`, `.set(key, value)`, `.update(dict)`, `.is_step_complete(step)`, `.mark_step_complete(step)`, `.mark_step_failed(step, reason)`, `.log_hitl_decision(gate, decision, reason)`, `.get_status_summary()`, `.close()`, class constant `PIPELINE_STEPS`
- `utils/logger.py` — needs to be built. API surface: `.info(agent, msg)`, `.warn(agent, msg)`, `.error(agent, msg)`, `.success(agent, msg)`, `.section(label)`, `.hitl(agent, msg)`, `.agent_start(agent, msg)`, `.agent_complete(agent)`
- `utils/config_loader.py` — needs to be built. Loads YAML, returns a dotted-access object (dataclass or SimpleNamespace or Pydantic model). Must expose every field in Section 5.2 of the POC arch doc.
- `utils/svg_generator.py` — needs to be built. Single function `generate_context_graph_svg(graph_json_path, output_path, snapshot_name, title)`. Uses NetworkX + matplotlib.
- `main.py` — needs to be built. CLI with `--init`, `--run`, `--step <name>`, `--from <name>`, `--dry-run`, `--reset`. Dispatches to `Orchestrator` methods.
- `config/brd_template.json` — needs to be built. Defines the BRD sections list. Standard sections (section 3 of the POC arch): Goals, User Personas, Success Metrics, Scope, Out of Scope, Actors, User Journeys, Business Rules, API Structure, Acceptance Criteria, Dependencies, Risks, Assumptions, References.

### Reference-only (for conventions, patterns, tone)
`C:\Users\980894\Documents\modernization\EA-Repo\CLAUDE.md` and `C:\Users\980894\Documents\modernization\EA-Repo\` codebase in general. Reese worked on this repo; it uses many of the same patterns you'll be building (LangGraph state, Pydantic models, Anthropic SDK, structured logging, Rich CLI). Look there for how he likes code organized. **Do not import from EA-Repo** — the new project is standalone — but feel free to crib structural patterns.

---

## 4. Target directory structure

Create at: `C:\Users\980894\Documents\modernization\brd-agent-local\`

```
brd-agent-local/
├── main.py                         # CLI entry point — build from scratch
├── config.yaml                     # Filled-in config — copy & customize from template
├── config.template.yaml            # Blank annotated template — copy from POC arch Section 5.2
├── requirements.txt                # Copy from POC arch Section 4
├── .env                            # ANTHROPIC_API_KEY — created locally, gitignored
├── .env.example                    # Example env file — safe to commit
├── .gitignore                      # Standard Python gitignore + .env + KB/ + .venv/
├── README.md                       # Brief run instructions (optional for demo; nice-to-have)
│
├── agents/
│   ├── __init__.py                 # Empty or with public exports
│   ├── orchestrator.py             # Copy verbatim from Stage1 markdown §2
│   ├── intake_agent.py             # Copy verbatim from Stage1 markdown §3
│   ├── context_agent.py            # Copy verbatim from Stage1 markdown §4
│   ├── clarification_agent.py      # Copy verbatim from Stage1 markdown §5
│   └── brd_agent.py                # Copy verbatim from Stage1 markdown §6
│
├── utils/
│   ├── __init__.py                 # Empty
│   ├── kb_store.py                 # Build from API surface in Section 3 above
│   ├── llm_client.py               # Build — wraps anthropic SDK
│   ├── state_manager.py            # Build — JSON file-backed state
│   ├── config_loader.py            # Build — YAML loader
│   ├── logger.py                   # Build — Rich-based structured logger
│   └── svg_generator.py            # Build — NetworkX + matplotlib
│
├── config/
│   └── brd_template.json           # Build — BRD sections list
│
└── KB/                             # Auto-created at runtime by --init
    └── graph/
        └── knowledge_graph.json    # Auto-created with empty graph schema
```

---

## 5. Build order (sequence matters)

Propose files in batches via the per-file approval gate. Here's the sequence:

### Batch 1 — Project scaffolding (no code logic)
1. `.gitignore`
2. `.env.example`
3. `requirements.txt` (copy from POC arch §4)
4. `config.template.yaml` (copy from POC arch §5.2)
5. `config.yaml` (filled-in — see Section 6 of this guide)

### Batch 2 — Utilities (build order matters — upstream deps first)
6. `utils/__init__.py`
7. `utils/logger.py` — everything depends on this
8. `utils/config_loader.py` — needed by main.py
9. `utils/state_manager.py` — needed by orchestrator
10. `utils/llm_client.py` — needed by all agents
11. `utils/kb_store.py` — needed by context, clarification, BRD agents
12. `utils/svg_generator.py` — needed by orchestrator at milestones
13. `config/brd_template.json` — needed by BRDAgent

### Batch 3 — Agent classes (copy from Stage1 markdown)
14. `agents/__init__.py`
15. `agents/intake_agent.py`
16. `agents/context_agent.py`
17. `agents/clarification_agent.py`
18. `agents/brd_agent.py`
19. `agents/orchestrator.py`

### Batch 4 — Entry point
20. `main.py` — CLI dispatcher

### Batch 5 — First run
21. Create `.env` with Reese's `ANTHROPIC_API_KEY` (he'll do this himself, not you — just remind him)
22. `uv venv .venv` or `python -m venv .venv` + activate
23. `pip install -r requirements.txt`
24. `python main.py --init` — expected output per POC arch §6
25. `python main.py --run` with a small test requirement

### Batch 6 — Debug first run, iterate until clean

### Batch 7 — Demo prep
- Pick one clean test input
- Rehearse the 5-minute arc from the earlier plan file
- Backup screenshot/recording

---

## 6. Configuration — pre-filled values ready to use

Create `config.yaml` with these values (customize `repo_path` and `kb_root_path` to Reese's machine):

```yaml
# ── Project Identity ──
project_name: "DemoFeature_BRD_Agent"

# ── Hierarchy ──
epic_name: "DemoEpic"
feature_name: "FirstFeature"
release_id: "DEMO_2026_11_25"

# ── Paths ──
repo_path: ""                                     # Leave blank — greenfield demo
kb_root_path: "./KB"

# ── LLM Configuration ──
llm_provider: "anthropic"
llm_model: "claude-sonnet-4-5"                   # Or whatever the current Sonnet is; confirm model ID before first run

# ── Interface Mode ──
ui_mode: "cli"

# ── HITL Mode ──
hitl_mode: "wait_for_input"                       # Interactive for demo; switch to "auto_approve" for canned demo runs

# ── Clarification Mode ──
clarification_mode: "interactive"

# ── Code Generation Mode ──
code_gen_mode: "full"                             # Unused in this build (no Code Agent) but config requires it

# ── Git Configuration ──
git_enabled: false
git_remote_url: ""
git_default_branch: "main"
git_branch_prefix: "feature"

# ── Testing ──
test_framework: "none"                            # No Sanity Agent in this build
test_directory: "tests"

# ── Artifact Naming ──
artifact_prefix: "Demo_FirstFeature"

# ── Context Graph Milestones ──
context_graph_milestones:
  - "context_agent"

# ── Phase ──
phase: "local"

# ── Phase 2 Placeholders (leave blank) ──
apex_mcp_url: ""
apex_epic_template_id: ""
apex_story_template_id: ""
apex_defect_template_id: ""
confluence_url: ""

# ── Logging ──
log_level: "info"
```

`.env.example` contents:
```
# Required
ANTHROPIC_API_KEY=sk-ant-...

# Optional (leave blank unless using GitHub Copilot fallback — not in scope)
GITHUB_TOKEN=
```

---

## 7. Dependencies — `requirements.txt`

Pull these from POC arch §4 (reproduced here for convenience):

```
# Core
anthropic>=0.28.0
python-dotenv>=1.0.0
pyyaml>=6.0.1
rich>=13.7.0

# File handling
openpyxl>=3.1.2
python-docx>=1.1.0
markdown>=3.6

# Graph and visualisation
networkx>=3.3
matplotlib>=3.9.0
svgwrite>=1.4.3

# Validation
jsonschema>=4.22.0

# CLI
click>=8.1.7

# Utilities
tabulate>=0.9.0
```

**Dependencies to NOT install** (they're in the POC arch doc but belong to Stage 2–4):
- `pytest`, `pytest-cov` — no Sanity Agent in this build
- `pylint`, `radon` — no Review Agent in this build
- `streamlit` — CLI-only build
- `openai` — not using Copilot fallback
- `watchdog` — no file-based clarification mode needed

---

## 8. Running it — expected commands & output

### First time
```powershell
cd C:\Users\980894\Documents\modernization\brd-agent-local
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
# Create .env with real ANTHROPIC_API_KEY
python main.py --init
```

Expected `--init` output (from POC arch §6):
```
──────────────────────────────────────────────
  SDLC Agent — Initialisation
──────────────────────────────────────────────
  Config loaded:        config.yaml ✓
  KB root:              ./KB ✓  (created)
  KB graph:             ./KB/graph/knowledge_graph.json ✓  (created)
  Feature folder:       ./KB/DemoEpic/FirstFeature/ ✓  (created)
  LLM connection:       anthropic / claude-sonnet-4-5 ✓
  Repo path:            (greenfield — no repo)
  Git enabled:          false
  Test framework:       none

  Ready. Run: python main.py --run
──────────────────────────────────────────────
```

### Running the pipeline
```powershell
python main.py --run
```

It will prompt for a requirement. For the demo, use something like:

> *"We need to add a 'Save for Later' button to the cart page that lets guest and logged-in users save items for up to 30 days. Must work on web and mobile. Logged-in users should see saved items across devices. Integrate with the existing wishlist service if one exists."*

Expected flow:
1. Intake Agent normalizes the requirement, prints the structured object
2. Context Agent searches KB (empty on first run → greenfield), generates SVG #1
3. Clarification Agent asks ~3–5 interactive questions
4. HITL gate: architect confirms scope is locked
5. BRD Agent generates BRD sections
6. HITL gate: approve / changes / pm-bypass
7. Signed BRD written to `KB/DemoEpic/FirstFeature/BRD/BRD_Demo_FirstFeature_signed.md`

---

## 9. Verification checklist (end-of-build)

Before declaring done:
- [ ] `python main.py --init` runs clean, creates KB folder and graph JSON
- [ ] `python main.py --run` completes end-to-end on a sample requirement
- [ ] `locked_scope.json` and `assumption_registry.json` exist in `KB/DemoEpic/FirstFeature/BRD/`
- [ ] Signed BRD markdown exists and is readable
- [ ] Context graph SVG renders when opened in a browser
- [ ] No weasel words in the BRD output (grep for "should", "usually", "typically" — if BRD contains any, the `_validate_brd` function needs to be stricter)
- [ ] Rerun with `hitl_mode: auto_approve` to confirm non-interactive mode works for canned demos
- [ ] Re-run via `python main.py --step brd` after editing `locked_scope.json` manually (confirms state persistence works)

---

## 10. Standing rules (read these before writing any code)

These are Reese's persistent preferences. They supersede default assistant behaviors.

### Per-file approval gate (hard rule)
Before writing *any* file, present a file-by-file plan to Reese covering:
- File path
- What layer it belongs to (agent / util / config / entry)
- What it does (one sentence)
- Why it's needed right now

Wait for explicit "yes, proceed" before creating files. Batch proposals are fine (e.g., "I'd like to create these 6 utility files — here's each one"), but don't skip the gate. He's been burned by assistants that silently scaffold "obvious" code.

### Communication style
- **Point-answers**, not long-form walkthroughs. He reads code himself and takes notes.
- No ceremony. Don't announce phases or workflows. Just do the work.
- Flag industry-standard deviations immediately (if you're about to use a non-standard pattern instead of a well-known stdlib/framework approach, say so and get approval).
- One sentence per update is enough. Brief is good; silent is not.

### Tool & action rules
- **Never commit to git** without explicit approval.
- **Never push** without explicit approval.
- **Never merge PRs** (even if this were EA-Repo, which it isn't). On this project, merge permission is Reese's to give.
- Ask before taking stage-shared or hard-to-reverse actions: `gh issue create`, `git push`, PR creation, overwriting uncommitted changes, deleting files, etc.
- Plan approval ≠ action authorization. Present exact drafts and get separate approval before firing a shared-state action.

### Code conventions
- Python 3.11+. Type hints throughout.
- Pydantic models for config and structured data.
- Structured logging via Rich (no `print()` statements, no `import logging` directly).
- `(str, Enum)` dual inheritance for any enum (lets you JSON-serialize and use as string directly).
- Prefer explicit over implicit. No "clever" one-liners where a readable two-liner works.
- Don't add error handling or fallbacks for scenarios that can't happen. Trust internal code.
- Default to no comments. Only add a comment when the WHY is non-obvious.

### Scope discipline
- Don't add features, refactors, or abstractions beyond what the task requires.
- Don't design for hypothetical future requirements.
- Don't half-finish — if you start a file, finish it; if you can't finish it, don't start.
- If something feels like it needs a new abstraction, pause and ask first. Three similar lines is better than a premature abstraction.

---

## 11. Hard decisions already made (don't re-litigate)

| Decision | Choice | Why |
|---|---|---|
| Which BRD agent product | Stage 1 simple variant, not v6.2 | 24-hour demo window; Stage1 code is already written |
| LLM provider | Anthropic (API key via env) | Reese has a working key; subscription auth doesn't work programmatically |
| Model | `claude-sonnet-4-5` (confirm current ID) | Default recommendation in POC arch |
| UI | CLI only (Rich) | Streamlit is unneeded for demo |
| HITL mode | `wait_for_input` for live demo, `auto_approve` for recordings | Both must work |
| Git integration | Disabled (`git_enabled: false`) | Not demonstrating git flows |
| Test runner | None (`test_framework: "none"`) | No Sanity Agent in this build |
| Repo path | Blank (greenfield) | Simplest demo; add a real repo later if teammates provide one |
| Output location | `./KB/` relative to project folder | Standard Stage1 pattern |
| Only one SVG milestone active | `context_agent` only | Plan & Release agents aren't in this build |

If you catch yourself thinking "but what if we also..." — stop. Those are v6.2 or Stage 2+ concerns.

---

## 12. What to do if the teammates reply mid-build

Likely scenarios:

1. **They share a repo URL** → pause the build, clone it, compare against what we've built so far. If their code is close to Stage1 pattern, you've been building in parallel and learning. If it's a different design entirely (v6.2 cut, different framework), switch to running theirs and keep your build as a backup.

2. **They offer a call** → take it. Reese screen-shares and learns their setup live. Our build becomes the "backup plan" — keep it running but don't actively develop.

3. **They say they're too busy** → continue with our build. Our demo is the demo.

In all three cases, **don't throw away this build immediately.** It's already producing learning value.

---

## 13. File priority order when the user asks about something

If Reese references "the project," "the BRD agent," or asks about details, check these in order:

1. This file (`BUILD_GUIDE_brd_agent.md`) — execution plan + decisions
2. `SDLC_Agent_Stage1_Requirements.md` — authoritative source for agent code
3. `SDLC_Agent_POC_arch 1.md` — authoritative source for structure, config, run commands
4. `SDLC_Agent_Stage0_Setup.md` — bootstrap specifics
5. `C:\Users\980894\.claude\plans\sent-waiting-on-replies-synchronous-thunder.md` — the earlier Plan + Learning Guide (Part 2 of that file is the system-wide learning guide; useful if Reese asks "what IS this thing I'm building" at a conceptual level)
6. `SDLC_Folder/` other markdowns + `.extracted.txt` files — deep background on the full v6.2 vision, Agent Harness, Knowledge Layer, TestCover (useful context but not authoritative for this build)

---

## 14. Opening move (first action in the new session)

After reading everything, your first message to Reese should be:

> *"Got it, read the guide + the Stage1 markdown + POC arch. Ready to start. First batch is project scaffolding — 5 files: `.gitignore`, `.env.example`, `requirements.txt`, `config.template.yaml`, `config.yaml`. The config.yaml is pre-filled per the guide. OK to create these five?"*

Then wait for his go-ahead. Don't scaffold without the gate.

---

## 15. Things to flag to Reese during the build

- **Model ID verification**: `claude-sonnet-4-5` is the default in POC arch, but Anthropic's naming shifts. Before first LLM call, check `anthropic.Anthropic().models.list()` or just try it and see what works. If the model ID is wrong, pick the current Sonnet from his environment.
- **Windows paths**: forward slashes work in config even on Windows. If `FileNotFoundError` appears with mangled paths, that's usually it.
- **Tokens / cost**: each run is ~5–15 LLM calls with a sample requirement (intake normalization + ambiguity analysis + context synthesis + question building + scope locking + 14 BRD section writes). Cost ~$0.10–0.30 per run depending on BRD size. Not a concern for demo but worth noting.
- **The Orchestrator's `_trigger_svg` function** (Stage1 markdown line ~177) silently swallows SVG errors. If SVG doesn't appear, the error is logged as a warning and the run continues. Check logs if SVG is missing.
- **BRD validation** (`_validate_brd` in `brd_agent.py`): the current implementation flags weasel words as issues but doesn't block the run. If Reese wants a stricter gate for the demo, change `validation_issues` to raise an error when non-empty (but ask first).

---

**End of guide. Read Stage1 markdown + POC arch next, then wait for Reese to greenlight the first batch.**
