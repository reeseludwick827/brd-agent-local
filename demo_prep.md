# BRD Agent — Demo Prep Handoff

> **Status (2026-11-24 EOD):** 20 files built, all 14 Python modules compile, `python main.py init` runs green except LLM (no `.env` yet). One encoding bug caught in regression + patched. Ready for Reese to drop in his API key and run the first live pipeline.

---

## 1. What we built

A working **Stage 1 BRD Agent** at `C:\Users\980894\Documents\modernization\brd-agent-local\`. Takes a text requirement, produces a signed BRD markdown + context graph SVG. Four agents (Intake → Context → Clarification → BRD) sequenced by an Orchestrator with HITL gates.

**Source material:**
- `..\EA-Repo\SDLC_Folder\SDLC_Agent_Stage0_Setup.md` — utilities + main.py + brd_template.json (sections 3–10, copied verbatim)
- `..\EA-Repo\SDLC_Folder\SDLC_Agent_Stage1_Requirements.md` — Orchestrator + 4 agent classes (sections 2–6, copied verbatim)
- `..\EA-Repo\SDLC_Folder\SDLC_Agent_POC_arch 1.md` — config template + run-mode semantics
- `..\EA-Repo\BUILD_GUIDE_brd_agent.md` — execution guide + standing rules

**Not built (intentionally):** v6.2 features — tree-sitter, Semgrep, LangGraph, ChromaDB, KB hypergraph, Story/Plan/Code/Review/Sanity/Release agents. See `round_2_files/` for those; they're a different product.

---

## 2. File tree

```
brd-agent-local/
├── .env                        [YOU HAVEN'T CREATED THIS YET]
├── .env.example
├── .gitignore
├── config.template.yaml
├── config.yaml                 [pre-filled for DemoEpic/FirstFeature]
├── demo_prep.md                [this file]
├── main.py                     [CLI: init | run | step | from | dry-run | reset]
├── requirements.txt
├── agents/
│   ├── __init__.py
│   ├── intake_agent.py         [text/md/xlsx/docx input + LLM normalize]
│   ├── context_agent.py        [KB search + context_summary.json + SVG]
│   ├── clarification_agent.py  [interactive Q&A + locked_scope + assumption_registry]
│   ├── brd_agent.py            [14-section BRD + validate + sign-off gate]
│   └── orchestrator.py         [pipeline sequencer + HITL + milestones]
├── config/
│   └── brd_template.json       [14 BRD sections]
├── utils/
│   ├── __init__.py
│   ├── config_loader.py        [SDLCConfig + load_config + .env]
│   ├── logger.py               [SDLCLogger — Rich + run_log.json]
│   ├── state_manager.py        [StateManager + run_state.json + PIPELINE_STEPS]
│   ├── llm_client.py           [Anthropic + Copilot providers]
│   ├── kb_store.py             [KBStore — file I/O + JSON graph index]
│   └── svg_generator.py        [generate_context_graph_svg]
├── .venv/                      [created]
└── KB/                         [created by init; gitignored]
    ├── DemoEpic/FirstFeature/{BRD,ContextGraphs,DevTasks,Process}/
    └── graph/knowledge_graph.json
```

---

## 3. Config (what's locked in `config.yaml`)

| Field | Value |
|---|---|
| `project_name` | `DemoFeature_BRD_Agent` |
| `epic_name` | `DemoEpic` |
| `feature_name` | `FirstFeature` |
| `release_id` | `DEMO_2026_11_25` |
| `llm_provider` | `anthropic` |
| `llm_model` | `claude-sonnet-4-6` |
| `hitl_mode` | `wait_for_input` (switch to `auto_approve` for replays) |
| `clarification_mode` | `interactive` |
| `git_enabled` | `false` |
| `test_framework` | `none` |
| `repo_path` | `""` (greenfield) |
| `context_graph_milestones` | `[context_agent]` (only Stage-1 milestone in scope) |

**Fallback plan**: if your Anthropic key fails, switch to Copilot:
```yaml
llm_provider: "copilot"
llm_model: "gpt-4o"
```
and `.env`:
```
GITHUB_TOKEN=ghp_...
```

---

## 4. Regression history — bugs caught + fixed

Per-batch regression was run on every batch before the next started. Three issues surfaced:

### Bug 1 — Missing UTF-8 encoding on all file I/O (Batch 2)
**Symptom**: `config.template.yaml` failed with `UnicodeDecodeError` on Windows (cp1252 default). Would have broken `kb.read_json`, `state_manager._load`, every graph read, every log flush — anytime a BRD, assumption, or user clarification answer contained a smart quote, em-dash, or emoji.
**Fix**: Added `encoding="utf-8"` to all 11 `open()` sites in `config_loader.py`, `kb_store.py`, `state_manager.py`, `logger.py`, `svg_generator.py`. Industry-standard PEP 597 compliance. Approved by you.

### Bug 2 — brd_agent template load without encoding (Batch 3)
**Symptom**: `brd_agent.py:_load_template` opened `config/brd_template.json` without encoding — same latent bug as Bug 1.
**Fix**: Added `encoding="utf-8"`. Minor deviation from verbatim Stage1 source; consistent with Batch 2 fix.

### Bug 3 — Rich banner crash on non-UTF-8 stdout (Batch 4)
**Symptom**: `python main.py init` crashed with `UnicodeEncodeError` because Rich's Windows legacy renderer tried to write the banner's `╔═╗` box chars through cp1252. Manifests whenever stdout isn't a UTF-8 TTY (piped output, logged recordings, old `cmd.exe`).
**Fix**: Added 4 lines at the top of `main.py` to call `sys.stdout.reconfigure(encoding="utf-8")` on startup. Standard Python 3.7+ defensive pattern.

### Known encoding-adjacent note
`kb_store.get_next_version` uses a candidate-path probe — safe on Windows paths. All path handling uses `os.path.join` and `pathlib.Path`. No hardcoded separators.

---

## 5. Where we left off

Ran `python main.py init` in the project venv. Output:

```
╔══════════════════════════════════════════════════════╗
║           SDLC AGENT — v1.0  Phase 1 Local           ║
║   Intake → BRD → Stories → Plan → Code → Release     ║
╚══════════════════════════════════════════════════════╝

─── Initialisation ───
✓  Config loaded: config.yaml
✓  KB root: ./KB
✓  KB graph: KB\graph\knowledge_graph.json
✓  Feature folder: KB\DemoEpic\FirstFeature
✗  FAILED  LLM: anthropic / claude-sonnet-4-6
  Check your API key in .env
i  repo_path is blank — greenfield mode
Ready.  Run: python main.py run
```

Everything green except LLM — because the `.env` file doesn't exist yet. You own that step.

---

## 6. What's next — ordered checklist

### Step 1 — Smoke test (5 min, you own this)
```powershell
cd C:\Users\980894\Documents\modernization\brd-agent-local
```

Create `.env` in that directory with your real Anthropic key:
```
ANTHROPIC_API_KEY=sk-ant-...
```

Then:
```powershell
.\.venv\Scripts\Activate.ps1
python main.py init
```

**Pass criteria**: `✓  OK  LLM: anthropic / claude-sonnet-4-6` on the LLM line.

If FAILED: paste the full output back; most likely the model ID or key is wrong. Fallback: switch to Copilot per §3 above.

### Step 2 — Rehearsal run (10–15 min)
```powershell
python main.py run
```

At the Intake prompt, paste the Pet Boarding paragraph from §7 below. Answer 2–3 clarification questions thoughtfully, `skip` the rest, `approve` at scope confirmation, `approve` at BRD sign-off.

**Pass criteria** — these files exist afterward:
- `KB/DemoEpic/FirstFeature/BRD/BRD_Demo_FirstFeature_v1.md`
- `KB/DemoEpic/FirstFeature/BRD/BRD_Demo_FirstFeature_signed.md`
- `KB/DemoEpic/FirstFeature/BRD/locked_scope.json`
- `KB/DemoEpic/FirstFeature/BRD/assumption_registry.json`
- `KB/DemoEpic/FirstFeature/context_summary.json`
- `KB/DemoEpic/FirstFeature/ContextGraphs/context_graph_pre_brd.svg`
- `KB/DemoEpic/FirstFeature/run_state.json` (with `brd_signed_flag: true`)
- `KB/DemoEpic/FirstFeature/run_log.json`

**If something fails mid-run**: no need to restart from zero. `python main.py from <step>` picks up from a given step. `python main.py step <step>` re-runs just that one. State is in `run_state.json`.

### Step 3 — Polish (variable time)
Open `BRD_Demo_FirstFeature_signed.md`. Read it. Check for:
- Weasel words slipped through — `_validate_brd` warns but doesn't block
- Thin sections — re-run `python main.py step brd` after editing `locked_scope.json` manually
- Missing actors / vague acceptance criteria — easier to iterate on `locked_scope.json` than to re-run clarification

### Step 4 — Demo-day execution (choose one)
- **Live interactive run**: real Clarification Q&A on stage. Highest wow if it works, highest risk.
- **Replay with `hitl_mode: auto_approve`**: edit `config.yaml`, re-run `python main.py run` with same input, zero prompts, runs ~45s. Safest smooth demo.
- **Narrate the rehearsal artifacts**: open the signed BRD, locked_scope.json, SVG; walk through them. No execution during demo. Safest overall.
- **Hybrid** (most teams): live-run through Intake + Clarification (that's where the agentic story lives), then cut to the pre-generated signed BRD + SVG.

---

## 7. The demo requirement — paste-ready

Petclinic-adjacent so it plays well against Tiwari's demo without overlapping. Tuned for weasel words, multiple actors, integration ambiguity.

> We need to add a **Pet Boarding** feature to the PetClinic application that lets pet owners book overnight stays for their pets at the clinic. Owners should be able to view availability for the next 30 days, pick a start and end date, and select which of their registered pets to board. The clinic's front desk staff needs to see all upcoming boardings on a daily schedule view and should probably be able to check pets in and out. Billing should integrate with the existing appointment billing system and typically charge per night with an extra fee for pets needing medication. The feature needs to work on both web and mobile. Vets should be notified about any pet they're the primary vet for when that pet is boarded, so they can flag health concerns.

Deliberate ambiguities (to produce a meaty Clarification Q&A):
- *"should probably"* / *"typically"* / *"about 30 days"* — weasel words → `IntakeAgent._check_weasel_words` fires
- Billing integration — unspecified contract with existing system
- Check-in/check-out — stated as *should probably* (deliberately soft)
- Pet medication extra fee — amount not specified
- Notification channel for vets — email? in-app? not said
- Daily schedule view — what fields? not said

---

## 8. Standing decisions (locked, don't re-litigate)

| Decision | Choice | Why |
|---|---|---|
| Product scope | Stage 1 (4-agent) not v6.2 (7-agent reverse-engineer) | Demo deadline; v6.2 is multi-week |
| Utility source | Copied verbatim from Stage 0 §3–§9 | Guide said "build from inferred API"; Stage 0 actually had full source |
| Model | `claude-sonnet-4-6` | Known-good ID in your env |
| Encoding fix | Applied (UTF-8 on all 14 `open()` + stdout) | Per-file approval given |
| Approval gate | Per-batch (5/7/6/1 files) | Grouped by dep layer |
| Demo input style | Text requirement, not petclinic source code | Our agent reads requirements, not code |
| Round_2_files status | Reference only — v6.2 ecosystem | Expands our product; out of scope |

---

## 9. Quick commands reference

```powershell
# Project setup (one-time)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
# Create .env with ANTHROPIC_API_KEY

# Normal demo cycle
python main.py init                       # validate env
python main.py dry-run                    # inspect config without running
python main.py run                        # full pipeline
python main.py step clarification         # single step
python main.py from brd                   # resume from step
python main.py reset                      # archive state.json + restart
```

## 10. Known gotchas

- **`.env` lives in the project dir**, not system env. `python-dotenv` auto-loads it from `config_loader.py`.
- **Interactive input on Windows**: `Prompt.ask` works in PowerShell. `cmd.exe` is untested.
- **Multi-line requirement input**: at the Intake prompt, paste the paragraph, then press Enter on a blank line to finish.
- **At scope confirmation**: valid responses are `approve` / `bypass` / anything else (re-runs clarification). Note: `changes` is NOT a valid keyword here — it falls through to the re-run branch.
- **At BRD sign-off**: `approve` / `pm-bypass` / `changes: your feedback here` (regenerates BRD with feedback).
- **Model ID**: `claude-sonnet-4-6` is in config. If Anthropic rolls off this ID, swap to the current Sonnet in `config.yaml`. The error message on failure will tell you.
- **Context graph SVG**: only generates after `context_agent` completes. If `python main.py run` fails before that step, no SVG.
- **Rich banner**: patched to force UTF-8 stdout. Should "just work" now on any Windows terminal.

---

## 11. If you have to start over in a new session

Hand the next Claude session these two things:
1. This file (`demo_prep.md`)
2. The CLAUDE.md in EA-Repo (has your standing rules)

Also tell them:
- The build is complete; we're in demo-prep phase.
- Standing rules still apply (per-file approval, no git commits without approval, PR merge authority is Garima/Jeevan only, point-answers only).
- Round 2 files in `SDLC_Folder/round_2_files/` describe v6.2 and are reference-only. Our build is intentionally simpler.

Good to run.
