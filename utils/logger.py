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
        with open(self.log_path, "w", encoding="utf-8") as f:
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
