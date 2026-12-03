"""Prompt library for the BRD agent pipeline.

Each agent's system and user prompts live as plain-text `.md` files under this
package. Keeping them in markdown lets non-engineers edit them without touching
Python, and makes prompt diffs easy to review in PRs.

Usage:
    from prompts import INTAKE_SYSTEM, BRD_SECTION_USER, render

    user_msg = render(BRD_SECTION_USER, section_title="Goals", scope="...")
    llm.call(INTAKE_SYSTEM, user_msg)

The `render()` helper is a str.format wrapper that tolerates missing keys — a
missing `{key}` is left in place rather than raising KeyError. This matters
because prompts contain literal curly braces inside JSON examples.
"""
from pathlib import Path

_PROMPT_DIR = Path(__file__).parent


def _load(rel_path: str) -> str:
    return (_PROMPT_DIR / rel_path).read_text(encoding="utf-8")


def render(template: str, **kwargs) -> str:
    """Safe str.format: unknown `{key}` placeholders are left untouched."""

    class _Safe(dict):
        def __missing__(self, key):
            return "{" + key + "}"

    return template.format_map(_Safe(**kwargs))


# ── Intake ────────────────────────────────────────────────────────────
INTAKE_SYSTEM = _load("intake/system.md")
INTAKE_NORMALISE_USER = _load("intake/normalise_user.md")
INTAKE_AMBIGUITY_USER = _load("intake/ambiguity_user.md")

# ── Clarification ────────────────────────────────────────────────────
CLARIFICATION_SYSTEM = _load("clarification/system.md")
CLARIFICATION_BUILD_QUESTIONS_USER = _load("clarification/build_questions_user.md")
CLARIFICATION_BUILD_SCOPE_USER = _load("clarification/build_scope_user.md")

# ── Context ──────────────────────────────────────────────────────────
CONTEXT_SYSTEM = _load("context/system.md")
CONTEXT_SYNTHESIZE_USER = _load("context/synthesize_user.md")

# ── BRD ──────────────────────────────────────────────────────────────
BRD_SYSTEM = _load("brd/system.md")
BRD_SECTION_USER = _load("brd/section_user.md")

__all__ = [
    "render",
    "INTAKE_SYSTEM",
    "INTAKE_NORMALISE_USER",
    "INTAKE_AMBIGUITY_USER",
    "CLARIFICATION_SYSTEM",
    "CLARIFICATION_BUILD_QUESTIONS_USER",
    "CLARIFICATION_BUILD_SCOPE_USER",
    "CONTEXT_SYSTEM",
    "CONTEXT_SYNTHESIZE_USER",
    "BRD_SYSTEM",
    "BRD_SECTION_USER",
]
