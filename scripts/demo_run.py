"""End-to-end demo runner for the BRD Agent.

Three modes:

    --mode auto         (default — fully headless)
        Clarification answers come from examples/loyalty_rewards/demo_answers.json.
        HITL gates are auto-approved. Use this to smoke-test the pipeline or
        rebuild the demo artifacts quickly.

    --mode hitl
        Clarification answers are still canned, but HITL gates (scope_lock and
        brd_signoff) PAUSE and wait for real keyboard input. Use this to show
        the human-in-the-loop UX without manually answering 8 clarification
        questions on stage.

    --mode interactive
        Full manual mode. You answer every clarification question and every
        HITL gate at the terminal. Nothing is canned. Closest to a real user.

Additional flags:
    --reset             Wipe the feature folder before running so steps rerun
                        from scratch instead of being skipped as "already complete".
    --brief <path>      Override the product brief file (default: loyalty_rewards).

Run from project root:
    python scripts/demo_run.py                        # auto mode
    python scripts/demo_run.py --mode hitl --reset    # demo mode with gates
    python scripts/demo_run.py --mode interactive --reset
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

# Force UTF-8 on stdout so Rich glyphs survive Windows cp1252 consoles
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import yaml
from rich.console import Console

from utils.config_loader import load_config
from utils.kb_store import KBStore
from utils.logger import SDLCLogger
from utils.state_manager import StateManager
from utils.llm_client import LLMClient
from utils.rag_store import RAGStore
from agents.orchestrator import Orchestrator

console = Console()


# ── Config: a demo profile layered onto config.yaml ───────────────

BASE_DEMO_CONFIG = {
    "epic_name": "CustomerExperience",
    "feature_name": "LoyaltyPlus",
    "release_id": "R2027_Q2",
    "artifact_prefix": "LoyaltyPlus",
    "clarification_mode": "interactive",
    "context_graph_milestones": ["context"],
    "log_level": "info",
}

# Per-mode overrides applied on top of BASE_DEMO_CONFIG
MODE_OVERRIDES = {
    "auto":        {"hitl_mode": "auto_approve"},
    "hitl":        {"hitl_mode": "wait_for_input"},
    "interactive": {"hitl_mode": "wait_for_input"},
}

DEMO_CONFIG_PATH = PROJECT_ROOT / "config" / "config.demo.yaml"
BASE_CONFIG_PATH = PROJECT_ROOT / "config" / "config.yaml"
DEFAULT_BRIEF_PATH = PROJECT_ROOT / "examples" / "loyalty_rewards" / "product_brief.md"
ANSWERS_PATH = PROJECT_ROOT / "examples" / "loyalty_rewards" / "demo_answers.json"


def _build_demo_config(mode: str) -> Path:
    """Write a demo config by overlaying mode-specific settings on top of config.yaml."""
    with open(BASE_CONFIG_PATH, "r", encoding="utf-8") as f:
        base = yaml.safe_load(f)
    base.update(BASE_DEMO_CONFIG)
    base.update(MODE_OVERRIDES[mode])
    with open(DEMO_CONFIG_PATH, "w", encoding="utf-8") as f:
        yaml.safe_dump(base, f, sort_keys=False)
    return DEMO_CONFIG_PATH


# ── Canned answer dispatcher ──────────────────────────────────────


class AnswerBank:
    """Keyword-matched answer lookup used to drive the clarification agent."""

    def __init__(self, answers_path: Path):
        data = json.loads(answers_path.read_text(encoding="utf-8"))
        self.rules = data.get("answers", [])
        self.fallback = data.get("fallback", "skip")
        self.hit_log: list[tuple[str, str]] = []  # (keyword_matched, question)
        self.miss_log: list[str] = []

    def answer(self, question_text: str) -> str:
        q = (question_text or "").lower()
        for rule in self.rules:
            for kw in rule.get("keywords", []):
                if kw.lower() in q:
                    self.hit_log.append((kw, question_text))
                    return rule["answer"]
        self.miss_log.append(question_text)
        return self.fallback

    def report(self) -> str:
        lines = [
            f"AnswerBank: {len(self.hit_log)} matched, {len(self.miss_log)} fell back",
        ]
        for kw, q in self.hit_log:
            lines.append(f"  match [{kw}] -> {q[:80]}")
        for q in self.miss_log:
            lines.append(f"  fallback          -> {q[:80]}")
        return "\n".join(lines)


# ── Stub user-input layer ─────────────────────────────────────────


def _make_prompt_stub(answer_bank: AnswerBank, brief_path: Path):
    """Build a drop-in replacement for rich.prompt.Prompt.ask.

    Dispatches by the first argument (the rendered prompt string):
      - Intake 'Requirement or file path' -> absolute path to the brief
      - Clarification 'Your answer'       -> AnswerBank match
      - Any other prompt                  -> 'approve' (safe default for demos)
    """
    last_question_holder = {"text": ""}

    # Monkeypatch console.print to capture the most recent prompt text the
    # agent printed BEFORE asking — that's the LLM-generated question body.
    # Simpler path: the agent prints the question via console.print just
    # before Prompt.ask("Your answer"). We intercept console.print to log it.
    return last_question_holder


def _install_prompt_patches(answer_bank: AnswerBank | None, brief_path: Path, mode: str):
    """Patch rich.prompt.Prompt.ask across all agent modules.

    The clarification agent prints several lines before each `Prompt.ask("Your answer")`:
      1. "Question {i} of {n} [{risk} risk]"
      2. "[cyan]{question}[/cyan]"         <-- what we want to match on
      3. "[dim]Why this matters: ...[/dim]"

    We maintain a small ring buffer of the recent `console.print` calls so when
    the prompt fires we can pick out the actual question line (the one that is
    NOT "Why this matters" and NOT "Question N of M").
    """
    from collections import deque
    from rich import console as rich_console

    recent_prints: deque = deque(maxlen=8)
    orig_print = rich_console.Console.print

    def tracking_print(self, *args, **kwargs):
        if args:
            import re
            text = " ".join(str(a) for a in args)
            stripped = re.sub(r"\[/?[^\]]+\]", "", text).strip()
            if stripped:
                recent_prints.append(stripped)
        return orig_print(self, *args, **kwargs)

    def _recent_question_text() -> str:
        """Find the actual question line among recent prints."""
        for line in reversed(recent_prints):
            lc = line.lower()
            if lc.startswith("why this matters"):
                continue
            if lc.startswith("question ") and "of" in lc and "risk" in lc:
                continue
            if lc.startswith("your answer"):
                continue
            return line
        return ""

    # Capture the real Prompt.ask so we can fall through to it when appropriate
    from rich.prompt import Prompt as RealPrompt
    real_ask = RealPrompt.ask

    def prompt_stub(*args, **kwargs):
        rendered = str(args[0]) if args else str(kwargs.get("prompt", ""))
        rendered_lc = rendered.lower()

        # Intake file path: always stubbed to the brief (otherwise the demo asks the user
        # to paste a requirement, which defeats the purpose of having a brief file).
        if "requirement or file path" in rendered_lc or ("requirement" in rendered_lc and "path" in rendered_lc):
            console.print(f"[dim]  demo: intake -> {brief_path}[/dim]")
            return str(brief_path)

        # Clarification Q&A
        if "your answer" in rendered_lc:
            question = _recent_question_text()
            if mode == "interactive":
                # Real user types the answer
                console.print(f"[dim]  (demo: real input — type 'skip' to defer)[/dim]")
                return real_ask(*args, **kwargs)
            # auto or hitl mode: use the canned answer bank
            assert answer_bank is not None
            ans = answer_bank.answer(question)
            console.print(f"[dim]  demo: q='{question[:80]}' -> ans='{ans[:60]}...'[/dim]")
            return ans

        # Any other prompt (scope_lock gate, brd_signoff gate):
        # - auto mode: never fires (config hitl_mode=auto_approve bypasses it)
        # - hitl / interactive: ALWAYS defer to the real prompt so the user actually sees the gate
        if mode in ("hitl", "interactive"):
            console.print(f"[dim]  (demo: real HITL gate — your input required)[/dim]")
            return real_ask(*args, **kwargs)
        console.print(f"[dim]  demo: unmatched auto prompt: {rendered[:60]} -> approve[/dim]")
        return "approve"

    return [
        patch("agents.intake_agent.Prompt.ask", side_effect=prompt_stub),
        patch("agents.clarification_agent.Prompt.ask", side_effect=prompt_stub),
        patch("agents.brd_agent.Prompt.ask", side_effect=prompt_stub),
        patch("agents.orchestrator.Prompt.ask", side_effect=prompt_stub),
        patch.object(rich_console.Console, "print", tracking_print),
    ]


# ── Main runner ───────────────────────────────────────────────────


def _preflight(config) -> bool:
    """Fail-fast checks before we hit the pipeline.

    Verifies:
      - OPENAI_API_KEY is visible to Python (dotenv loaded).
      - The configured LLM can be reached with a 1-token ping.
      - chromadb is importable (warning only — demo can continue without RAG).

    Returns True if the pipeline can proceed, False to abort.
    """
    console.print("[bold]Preflight[/bold]")
    import os

    # 1. API key visible
    key_env = {
        "openai": "OPENAI_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY",
        "copilot": "GITHUB_TOKEN",
        "vscode_copilot": None,
    }.get(config.llm_provider)
    if key_env:
        key_val = os.getenv(key_env, "")
        if not key_val:
            console.print(
                f"  [red]x[/red] {key_env} not found in environment.\n"
                f"    Fix: add it to .env in the project root (format: {key_env}=...).\n"
                f"    Then re-run."
            )
            return False
        console.print(f"  [green]ok[/green] {key_env} visible to Python (length {len(key_val)})")

    # 2. 1-token LLM ping
    try:
        llm = LLMClient(config)
        resp = llm.call(
            system_prompt="You are a connectivity check.",
            user_prompt="Reply with exactly: ok",
            max_tokens=5,
        )
        console.print(f"  [green]ok[/green] LLM reachable ({config.llm_provider} / {config.llm_model}) — reply: {resp.strip()[:20]}")
    except Exception as e:
        console.print(
            f"  [red]x[/red] LLM ping failed: {type(e).__name__}: {str(e)[:200]}\n"
            f"    Likely causes:\n"
            f"      - Corporate proxy/firewall blocking api.{config.llm_provider}.com\n"
            f"      - API key invalid or revoked (try {key_env}-rotate)\n"
            f"      - Wrong venv (openai SDK missing or outdated)\n"
            f"    Quick test outside the demo:\n"
            f"      python -c \"from openai import OpenAI; from dotenv import load_dotenv; load_dotenv(); print(OpenAI().chat.completions.create(model='gpt-4o-mini', messages=[{{'role':'user','content':'ping'}}], max_tokens=5).choices[0].message.content)\""
        )
        return False

    # 3. chromadb importable (non-fatal)
    try:
        import chromadb  # noqa: F401
        console.print(f"  [green]ok[/green] chromadb importable")
    except ImportError:
        console.print(
            f"  [yellow]![/yellow] chromadb not installed in this venv\n"
            f"    Fix: pip install -r requirements.txt\n"
            f"    Demo will continue without RAG — BRD quality will drop."
        )
    return True


def _check_or_ingest_rag(rag: RAGStore, source_dir: Path) -> bool:
    """Diagnose RAG state and auto-ingest if the collection is empty.

    Returns True if the demo can proceed with RAG, False if we should warn-and-continue
    without it (only on fatal setup errors — the pipeline still runs, just without
    retrieval-augmented prompts).
    """
    status = rag.status()
    if status["error"]:
        console.print(
            f"[red]RAG setup error:[/red] {status['error']}\n"
            f"  [yellow]Likely cause:[/yellow] the active venv is missing `chromadb`.\n"
            f"  Fix: `pip install -r requirements.txt` inside this venv, then re-run.\n"
            f"  The demo will continue WITHOUT RAG — generated BRD will be less structured."
        )
        return False

    if status["count"] == 0:
        if not source_dir.exists():
            console.print(
                f"[yellow]RAG source folder not found:[/yellow] {source_dir}\n"
                f"  Continuing without RAG."
            )
            return False
        console.print(f"[cyan]RAG collection is empty — ingesting {source_dir}...[/cyan]")
        report = rag.ingest(str(source_dir), force=False)
        console.print(f"[green]  {report.summary()}[/green]")
        for err in report.errors[:3]:
            console.print(f"  [yellow]{err}[/yellow]")
        if report.chunks_written == 0 and report.files_skipped_unchanged == 0:
            console.print("[yellow]No chunks indexed — continuing without RAG.[/yellow]")
            return False
        return True

    console.print(
        f"[green]RAG ready:[/green] {status['count']:,} chunks indexed at {status['index_path']}"
    )
    return True


def _reset_feature_folder(feature_folder: Path):
    """Delete the feature folder so a fresh run doesn't skip steps as 'already complete'."""
    if feature_folder.exists():
        shutil.rmtree(feature_folder)
        console.print(f"[yellow]Reset: cleared {feature_folder}[/yellow]")


def _parse_args():
    p = argparse.ArgumentParser(description="BRD Agent demo runner")
    p.add_argument(
        "--mode", choices=["auto", "hitl", "interactive"], default="auto",
        help="auto = headless (canned answers, auto-approve); "
             "hitl = canned clarification but real HITL gates; "
             "interactive = you answer everything",
    )
    p.add_argument("--reset", action="store_true",
                   help="Wipe the feature folder before running")
    p.add_argument("--brief", type=Path, default=DEFAULT_BRIEF_PATH,
                   help=f"Path to the product brief (default: {DEFAULT_BRIEF_PATH})")
    return p.parse_args()


def main():
    args = _parse_args()
    brief_path = args.brief.resolve()

    console.rule(f"[bold cyan]BRD Agent — Demo (mode: {args.mode})[/bold cyan]")

    if not brief_path.exists():
        console.print(f"[red]Brief not found: {brief_path}[/red]")
        sys.exit(1)
    if args.mode != "interactive" and not ANSWERS_PATH.exists():
        console.print(f"[red]Answer bank not found: {ANSWERS_PATH}[/red]")
        sys.exit(1)

    config_path = _build_demo_config(args.mode)
    config = load_config(str(config_path))
    console.print(f"[green]Loaded demo config:[/green] {config_path}")
    console.print(f"  Epic/Feature: {config.epic_name} / {config.feature_name}")
    console.print(f"  Release:      {config.release_id}")
    console.print(f"  HITL mode:    {config.hitl_mode}")
    console.print(f"  Brief:        {brief_path}")

    if not _preflight(config):
        console.print("\n[red]Preflight failed — aborting before the pipeline starts.[/red]")
        sys.exit(1)

    # Init shared utils
    run_id = f"{config.epic_name}_{config.feature_name}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
    kb = KBStore(config.kb_root_path)
    feature_folder_path = Path(kb.init_feature_folder(config.epic_name, config.feature_name))

    if args.reset:
        _reset_feature_folder(feature_folder_path)
        feature_folder_path = Path(kb.init_feature_folder(config.epic_name, config.feature_name))

    feature_folder = str(feature_folder_path)
    logger = SDLCLogger(feature_folder, config.log_level, run_id)
    state = StateManager(feature_folder, run_id)
    llm = LLMClient(config)
    rag = RAGStore(config, logger) if (getattr(config, "rag", {}) or {}).get("enabled") else None

    if rag:
        rag_ok = _check_or_ingest_rag(rag, Path(config.rag.get("source_dir", "./SDLC_Folder")))
        if not rag_ok:
            rag = None  # proceed without RAG rather than silently returning empty retrieval

    answer_bank = AnswerBank(ANSWERS_PATH) if args.mode != "interactive" else None

    orch = Orchestrator(
        config=config, kb=kb, logger=logger, state=state, llm=llm,
        feature_folder=feature_folder, run_id=run_id, rag=rag,
    )

    patches = _install_prompt_patches(answer_bank, brief_path, args.mode)

    stage_1 = ["intake", "context", "clarification", "brd"]

    for p in patches:
        p.start()
    try:
        for step in stage_1:
            console.rule(f"[cyan]Step: {step}[/cyan]")
            ok = orch._run_step_internal(step)
            if not ok:
                console.print(f"[red]Step {step} failed; stopping demo.[/red]")
                break
    finally:
        for p in patches:
            p.stop()

    if answer_bank is not None:
        console.rule("[cyan]Answer bank usage[/cyan]")
        console.print(answer_bank.report())

    console.rule("[cyan]Artifacts[/cyan]")
    _print_tree(feature_folder_path)

    console.rule("[cyan]State summary[/cyan]")
    for key in (
        "brd_path",
        "brd_signed_path",
        "brd_signed_docx_path",
        "brd_signed_pdf_path",
        "brd_structural_gaps",
    ):
        console.print(f"  {key:25s} = {state.get(key)}")


def _print_tree(root: Path, prefix: str = "  "):
    if not root.exists():
        console.print(f"{prefix}(no feature folder)")
        return
    for path in sorted(root.rglob("*")):
        if path.is_file():
            rel = path.relative_to(root)
            size = path.stat().st_size
            console.print(f"{prefix}{rel}  ({size:,} bytes)")


if __name__ == "__main__":
    main()
