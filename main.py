# main.py

import sys
import os
import uuid

# Force UTF-8 on stdout/stderr so Rich's box-drawing chars render on Windows
# terminals whose default code page is cp1252 (e.g. piped output, old cmd.exe).
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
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
from utils.rag_store import RAGStore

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
    rag = RAGStore(config, logger) if (getattr(config, "rag", {}) or {}).get("enabled") else None
    return {
        "config": config,
        "kb": kb,
        "logger": logger,
        "state": state,
        "llm": llm,
        "feature_folder": feature_folder,
        "run_id": run_id,
        "rag": rag,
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
        from utils.config_loader import resolve_config_path
        resolved = resolve_config_path(None)
        config = load_config()
        console.print(f"[green]✓[/green]  Config loaded: {resolved}")
    except (FileNotFoundError, ValueError) as e:
        console.print(f"[red]✗[/red]  Config error: {e}")
        sys.exit(1)

    # Create template if missing
    template_path = Path("config/config.template.yaml")
    if not template_path.exists():
        create_config_template()
        console.print(f"[green]✓[/green]  {template_path} created")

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

    # RAG ingestion from SDLC source folder
    rag_cfg = getattr(config, "rag", {}) or {}
    if rag_cfg.get("enabled"):
        source_dir = rag_cfg.get("source_dir", "./SDLC_Folder")
        if Path(source_dir).exists():
            try:
                rag = RAGStore(config, logger=None)
                already_indexed = rag.is_indexed()
                report = rag.ingest(source_dir, force=False)
                prefix = "[green]✓[/green]" if not report.errors else "[yellow]⚠[/yellow]"
                status_note = "(incremental)" if already_indexed else "(initial)"
                console.print(
                    f"{prefix}  RAG {status_note}: {report.summary()}"
                )
                for err in report.errors[:3]:
                    console.print(f"    [yellow]{err}[/yellow]")
            except Exception as e:
                console.print(f"[yellow]⚠[/yellow]  RAG ingest skipped: {e}")
        else:
            console.print(
                f"[yellow]⚠[/yellow]  RAG source_dir not found: {source_dir} "
                f"(set rag.enabled: false to silence)"
            )
    else:
        console.print("[cyan]i[/cyan]  RAG disabled (config.rag.enabled: false)")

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
@click.option("--config-file", default=None, help="Path to config file (defaults to config/config.yaml)")
def run(config_file):
    """Run the full pipeline from intake to release."""
    console.print(BANNER, style="bold cyan")

    config = load_config(config_file)

    if config.ui_mode == "streamlit":
        console.print("[cyan]Launching Streamlit UI...[/cyan]")
        cfg_arg = config_file or ""
        cmd = f'streamlit run ui/streamlit_app.py -- --config "{cfg_arg}"' if cfg_arg else "streamlit run ui/streamlit_app.py"
        os.system(cmd)
        return

    run_id = _build_run_id(config)
    utils = _init_shared_utils(config, run_id)

    from agents.orchestrator import Orchestrator
    orch = Orchestrator(**utils)
    orch.run_full_pipeline()


@cli.command()
@click.argument("step_name")
@click.option("--config-file", default=None)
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
@click.option("--config-file", default=None)
def run_from(step_name, config_file):
    """Run pipeline from a specific step onwards."""
    config = load_config(config_file)
    run_id = _build_run_id(config)
    utils = _init_shared_utils(config, run_id)

    from agents.orchestrator import Orchestrator
    orch = Orchestrator(**utils)
    orch.run_from_step(step_name)


@cli.command()
@click.option("--config-file", default=None)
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
    rag_cfg = getattr(config, "rag", {}) or {}
    console.print(
        f"  rag.enabled:    {rag_cfg.get('enabled')}  "
        f"(source={rag_cfg.get('source_dir')}, provider={rag_cfg.get('embedding_provider')})"
    )
    export_cfg = getattr(config, "brd_export", {}) or {}
    console.print(f"  brd_export:     formats={export_cfg.get('formats')}")
    console.print("[green]Dry run complete — config looks valid.[/green]")


@cli.command()
@click.confirmation_option(prompt="This will archive current run artifacts. Continue?")
@click.option("--config-file", default=None)
def reset(config_file):
    """Archive current run state and start fresh."""
    config = load_config(config_file)
    run_id = _build_run_id(config)
    kb = KBStore(config.kb_root_path)
    feature_folder = kb.init_feature_folder(config.epic_name, config.feature_name)
    state = StateManager(feature_folder, run_id)
    state.reset()
    console.print("[green]Run state reset. Ready for a fresh run.[/green]")


@cli.command(name="rag-rebuild")
@click.option("--config-file", default=None)
def rag_rebuild(config_file):
    """Force a full re-ingest of the RAG source folder.

    Deletes existing hashes-per-file skip logic by passing `force=True`.
    Use after dropping new reference material into SDLC_Folder/.
    """
    config = load_config(config_file)
    rag_cfg = getattr(config, "rag", {}) or {}
    if not rag_cfg.get("enabled"):
        console.print("[yellow]RAG is disabled in config.[/yellow]")
        sys.exit(1)

    source_dir = rag_cfg.get("source_dir", "./SDLC_Folder")
    if not Path(source_dir).exists():
        console.print(f"[red]Source dir not found: {source_dir}[/red]")
        sys.exit(1)

    console.print(f"[cyan]Rebuilding RAG index from {source_dir}...[/cyan]")
    rag = RAGStore(config, logger=None)
    report = rag.ingest(source_dir, force=True)
    console.print(f"[green]✓[/green]  {report.summary()}")
    for err in report.errors:
        console.print(f"  [yellow]{err}[/yellow]")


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
