# agents/intake_agent.py

import os
import re
import json
from pathlib import Path
from typing import Optional
from rich.console import Console
from rich.prompt import Prompt

from prompts import INTAKE_SYSTEM, INTAKE_NORMALISE_USER, INTAKE_AMBIGUITY_USER, render

console = Console()

# Static weasel word patterns — no LLM needed for this check
WEASEL_PATTERNS = [
    r"\bshould\b", r"\busually\b", r"\btypically\b", r"\bmight\b",
    r"\bmaybe\b", r"\bprobably\b", r"\bsometimes\b", r"\bgenerally\b",
    r"\bapproximately\b", r"\baround\b", r"\bbasically\b", r"\bsomehow\b",
]

WEASEL_RE = re.compile("|".join(WEASEL_PATTERNS), re.IGNORECASE)


class IntakeAgent:
    """
    Requirement ingestion and normalisation.
    Entry: raw input (text, file path)
    Exit: structured requirement_object in run_state.json
    """

    AGENT_ID = "intake_agent"

    def __init__(self, config, kb, logger, state, llm, feature_folder):
        self.config = config
        self.kb = kb
        self.logger = logger
        self.state = state
        self.llm = llm
        self.feature_folder = feature_folder

    def run(self) -> bool:
        self.logger.agent_start(self.AGENT_ID, "Ingesting and normalising requirement input")

        # Step 1: Get raw input
        raw_input = self._get_raw_input()
        if not raw_input:
            self.logger.error(self.AGENT_ID, "No requirement input provided")
            return False

        self.logger.info(self.AGENT_ID, f"Input received ({len(raw_input)} chars)")

        # Step 2: Detect greenfield
        greenfield = self._detect_greenfield(raw_input)
        self.state.set("greenfield_flag", greenfield)
        self.logger.info(self.AGENT_ID, f"Greenfield: {greenfield}")

        # Step 3: Weasel word check (static — no LLM)
        weasel_flags = self._check_weasel_words(raw_input)
        if weasel_flags:
            self.logger.warn(self.AGENT_ID, f"Weasel words found: {weasel_flags}")

        # Step 4: LLM normalisation
        requirement_object = self._normalise_requirement(raw_input)

        # Step 5: Build ambiguity flags
        ambiguity_flags = self._build_ambiguity_flags(raw_input, requirement_object, weasel_flags)

        # Step 6: Write to state
        self.state.update({
            "requirement_object": requirement_object,
            "ambiguity_flags": ambiguity_flags,
            "raw_input_length": len(raw_input),
            # Preserve the raw input so downstream agents (BRD) can treat it as the
            # authoritative source of facts rather than relying on the LLM's
            # lossy normalised summary.
            "intake_source_text": raw_input,
        })

        self.logger.info(
            self.AGENT_ID,
            f"Normalised. Actors: {len(requirement_object.get('actors', []))}, "
            f"Ambiguity flags: {len(ambiguity_flags)}"
        )
        self.logger.agent_complete(self.AGENT_ID)
        return True

    def _get_raw_input(self) -> str:
        """
        Get requirement input from user.
        Supports: direct text, file path (.txt .md .xlsx .docx).

        If the pipeline is driven by a UI that has already collected input, the
        UI stores it on state as `intake_initial_input` — we use that verbatim
        and skip the interactive prompt.
        """
        preloaded = self.state.get("intake_initial_input") or ""
        if preloaded:
            path = Path(preloaded.strip())
            if path.exists() and path.is_file():
                return self._read_file(str(path))
            return preloaded

        console.print("\n[bold cyan]Intake Agent — Requirement Input[/bold cyan]")
        console.print(
            "Provide the requirement. Options:\n"
            "  1. Type or paste text directly, press Enter twice when done\n"
            "  2. Enter a file path (.txt, .md, .xlsx, .docx)\n"
        )

        response = Prompt.ask("[cyan]Requirement or file path[/cyan]")

        # Check if it's a file path
        if response.strip() and Path(response.strip()).exists():
            return self._read_file(response.strip())

        # Multi-line text input — collect until double Enter
        lines = [response]
        console.print("[dim]Continue typing. Press Enter on empty line to finish.[/dim]")
        while True:
            line = input()
            if line == "":
                break
            lines.append(line)

        return "\n".join(lines).strip()

    def _read_file(self, file_path: str) -> str:
        """Read requirement from a file. Supports txt, md, xlsx, docx."""
        path = Path(file_path)
        suffix = path.suffix.lower()

        if suffix in (".txt", ".md"):
            with open(path, "r", encoding="utf-8") as f:
                return f.read()

        elif suffix == ".xlsx":
            import openpyxl
            wb = openpyxl.load_workbook(path)
            ws = wb.active
            lines = []
            for row in ws.iter_rows(values_only=True):
                row_text = " | ".join(str(c) for c in row if c is not None)
                if row_text.strip():
                    lines.append(row_text)
            return "\n".join(lines)

        elif suffix == ".docx":
            from docx import Document
            doc = Document(path)
            return "\n".join(p.text for p in doc.paragraphs if p.text.strip())

        else:
            # Try reading as plain text anyway
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                return f.read()

    def _detect_greenfield(self, raw_input: str) -> bool:
        """
        Heuristic greenfield detection.
        If repo_path is empty OR if input contains greenfield signals — True.
        """
        if not self.config.repo_path:
            return True

        greenfield_signals = [
            "new service", "new system", "from scratch", "greenfield",
            "brand new", "no existing", "build from", "create new",
        ]
        lower = raw_input.lower()
        return any(sig in lower for sig in greenfield_signals)

    def _check_weasel_words(self, text: str) -> list:
        """
        Static weasel word scan. Returns list of (word, position) tuples.
        No LLM call — pure regex.
        """
        matches = []
        for match in WEASEL_RE.finditer(text):
            # Get surrounding context
            start = max(0, match.start() - 20)
            end = min(len(text), match.end() + 20)
            context = text[start:end].replace("\n", " ")
            matches.append({
                "word": match.group(),
                "context": f"...{context}...",
            })
        return matches

    def _normalise_requirement(self, raw_input: str) -> dict:
        """
        Use LLM to normalise raw input into a structured requirement object.
        """
        user_prompt = render(
            INTAKE_NORMALISE_USER,
            raw_input=raw_input,
            epic_name=self.config.epic_name,
            feature_name=self.config.feature_name,
        )

        result = self.llm.call_structured(INTAKE_SYSTEM, user_prompt)
        return result

    def _build_ambiguity_flags(
        self, raw_input: str, requirement_object: dict, weasel_flags: list
    ) -> list:
        """
        Build the ambiguity flag list from:
        1. Weasel words found (static)
        2. LLM analysis of gaps in the requirement
        """
        flags = []

        # Add weasel word flags
        for w in weasel_flags:
            flags.append({
                "type": "weasel_word",
                "word": w["word"],
                "context": w["context"],
                "suggested_question": f"What exactly is meant by '{w['word']}' here? Please be specific.",
            })

        # LLM gap analysis
        user_prompt = render(
            INTAKE_AMBIGUITY_USER,
            requirement_object_json=json.dumps(requirement_object, indent=2),
            raw_input_excerpt=raw_input[:2000],
        )

        try:
            llm_flags = self.llm.call_structured(INTAKE_SYSTEM, user_prompt)
            if isinstance(llm_flags, list):
                flags.extend(llm_flags)
        except Exception as e:
            self.logger.warn(self.AGENT_ID, f"LLM ambiguity analysis failed: {e}")

        return flags
