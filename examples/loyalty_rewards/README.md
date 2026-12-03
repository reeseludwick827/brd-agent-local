# Loyalty Rewards Demo

A self-contained demo of the BRD agent that turns `product_brief.md` into a
signed Business Requirements Document in `.md`, `.docx`, and `.pdf`.

## Prerequisites — do this once per machine

```bash
# From the project root
pip install -r requirements.txt     # installs chromadb, reportlab, etc.
python main.py init                 # creates KB folders, verifies LLM key,
                                    # ingests SDLC_Folder into the RAG index
```

The `init` command prints a line like `RAG (initial): 24 files indexed, 1605 chunks`.
If you see `RAG setup error: ModuleNotFoundError: chromadb`, you installed into
a different venv than you're running from — activate the right one.

The demo will **auto-ingest** on first run if the RAG index is empty, so you
can skip `python main.py init` if you only want to demo. But running init
once up front is faster because the first ingest is the slow step
(embedding ~1,600 chunks via OpenAI).

## Three ways to run the demo

### 1. `--mode auto` (default) — fully headless

```bash
python scripts/demo_run.py
```

- Clarification answers come from `demo_answers.json`.
- Scope-lock and BRD sign-off gates are auto-approved.
- Finishes in ~90 seconds. Produces the full artifact set.

Use this for smoke tests, for rebuilding demo artifacts after a code change,
and for recording a quick screen capture.

### 2. `--mode hitl` — canned answers, real HITL gates

```bash
python scripts/demo_run.py --mode hitl --reset
```

- Clarification Q&A is still canned (so the audience doesn't wait for you
  to type 8 answers), BUT the pipeline **pauses** at:
  1. **scope_lock** — after clarification produces `locked_scope.json`.
     You see the scope summary and type `approve` / `bypass` / anything
     else to go back.
  2. **brd_signoff** — after the BRD markdown is written.
     Open the file in your editor, review it live, then type `approve`,
     `changes: <your feedback>`, or `pm-bypass`.

This is the recommended **live-demo** mode: shows the human-in-the-loop UX
without burning stage time on manual Q&A.

### 3. `--mode interactive` — real-user walkthrough

```bash
python scripts/demo_run.py --mode interactive --reset
```

- You type every clarification answer at the terminal.
- You approve every HITL gate.
- Nothing is canned except the intake file path (which still points to the brief,
  so you don't have to paste the whole brief as a requirement).

Use this when someone wants to drive it themselves.

## Flags

| Flag | Default | Purpose |
|---|---|---|
| `--mode {auto,hitl,interactive}` | `auto` | Controls canned vs. real input |
| `--reset` | off | Wipe `KB/CustomerExperience/LoyaltyPlus/` before running so steps rerun instead of being skipped as "already complete" |
| `--brief <path>` | `examples/loyalty_rewards/product_brief.md` | Swap in a different brief |

## Output locations

Everything lands under `KB/CustomerExperience/LoyaltyPlus/`:

```
BRD/
  BRD_LoyaltyPlus_v1.md              ← first draft (before HITL)
  BRD_LoyaltyPlus_v2.md              ← if you asked for changes at signoff
  BRD_LoyaltyPlus_signed.md          ← canonical signed artifact
  BRD_LoyaltyPlus_signed.docx        ← polished DOCX export (opens in Word)
  BRD_LoyaltyPlus_signed.pdf         ← PDF export
  locked_scope.json                  ← output of clarification
  assumption_registry.json           ← deferred / skipped questions become assumptions
context_summary.json                 ← what the context agent synthesised from KB + RAG
ContextGraphs/
  context_graph_pre_brd.svg          ← visual knowledge graph snapshot
run_state.json
run_log.json
```

## Troubleshooting

**"Step 'intake' already complete — skipping" on every step**
State from a previous run is cached. Use `--reset` to clear the feature folder.

**"RAG setup error: ModuleNotFoundError: chromadb"**
You're running from a venv that doesn't have `chromadb` installed. Activate
the venv where you ran `pip install -r requirements.txt` and try again.
The demo will fall back to RAG-off mode if you continue — BRD still generates,
just without the SDLC_Folder guidance.

**"OPENAI_API_KEY not found"**
Set the key in `.env` at the project root: `OPENAI_API_KEY=sk-...`.

**HITL gate hangs and I want to cancel**
`Ctrl-C` exits cleanly. Rerun with `--reset` or from a specific step via
`python main.py from brd` to resume.

## What to say during the demo

1. "Here's a product brief a real team might hand to an analyst."
   *(show `product_brief.md`)*
2. "The intake agent normalises it. The context agent searches our KB."
3. "The clarification agent asks the architect targeted questions before
   anything downstream commits."
   *(in `hitl` mode, point out that this is where you'd normally type answers;
   the demo pre-fills them so we can move faster)*
4. "Scope is locked — the human approves it."
   *(pause at scope_lock gate in hitl mode)*
5. "The BRD agent writes the document, pulling structure from the SDLC
   knowledge base via RAG, and pulling facts only from the brief."
6. "The human reviews and signs off."
   *(pause at brd_signoff gate; open the .md in Word via the .docx)*
7. "Three formats land on disk, all indexed in the knowledge graph."
