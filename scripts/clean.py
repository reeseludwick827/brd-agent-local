"""Clean run artifacts so the next demo starts from a fresh slate.

Three levels of cleanup — pick based on how clean you want to start:

    --feature     Clear one feature folder only (default: CustomerExperience/LoyaltyPlus).
                  Fast. Keeps the RAG index. Use for a re-demo on the same brief.

    --kb          Clear ALL feature folders and the knowledge graph.
                  Keeps the RAG index (./KB/_rag/chroma — expensive to rebuild).
                  Use when switching briefs or demoing to a new audience.

    --all         Clear everything under ./KB, plus temp demo configs.
                  Next run will re-ingest the RAG index (~90 seconds).
                  Use for a true from-scratch state.

    --dry-run     Print what would be deleted without actually deleting.

Nothing in source control (agents/, utils/, scripts/, tests/, examples/,
SDLC_Folder/, config.yaml, requirements.txt, .env) is ever touched.

Run from project root:
    python scripts/clean.py --feature              # default, safe
    python scripts/clean.py --kb                   # bigger reset
    python scripts/clean.py --all                  # full nuke
    python scripts/clean.py --all --dry-run        # preview only
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
KB_ROOT = PROJECT_ROOT / "KB"


# What `--feature` targets by default. Change with --epic / --feature-name.
DEFAULT_EPIC = "CustomerExperience"
DEFAULT_FEATURE = "LoyaltyPlus"

# Protected paths the cleaner will never remove, even with --all
NEVER_DELETE = {
    PROJECT_ROOT / "agents",
    PROJECT_ROOT / "utils",
    PROJECT_ROOT / "scripts",
    PROJECT_ROOT / "tests",
    PROJECT_ROOT / "examples",
    PROJECT_ROOT / "config",
    PROJECT_ROOT / "SDLC_Folder",
    PROJECT_ROOT / ".venv",
    PROJECT_ROOT / ".git",
    PROJECT_ROOT / "config" / "config.yaml",
    PROJECT_ROOT / "config" / "config.template.yaml",
    PROJECT_ROOT / "requirements.txt",
    PROJECT_ROOT / ".env",
    PROJECT_ROOT / ".env.example",
}


def _rm(path: Path, dry_run: bool) -> int:
    """Remove a file or directory. Returns bytes freed (0 if path missing)."""
    if path in NEVER_DELETE or any(parent in NEVER_DELETE for parent in path.parents):
        print(f"  skip (protected): {path}")
        return 0
    if not path.exists():
        return 0
    size = _size_of(path)
    if dry_run:
        print(f"  would delete ({_fmt(size)}): {path}")
        return size
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()
    print(f"  deleted ({_fmt(size)}): {path}")
    return size


def _size_of(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    total = 0
    for p in path.rglob("*"):
        if p.is_file():
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return total


def _fmt(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def clean_feature(epic: str, feature: str, dry_run: bool) -> int:
    """Remove a single feature folder — the typical re-demo reset."""
    print(f"\n[feature] Clearing {epic}/{feature}")
    return _rm(KB_ROOT / epic / feature, dry_run)


def clean_kb(dry_run: bool) -> int:
    """Remove all feature folders + graph. Keep the RAG index."""
    print("\n[kb] Clearing all feature folders + knowledge graph (keeping RAG index)")
    if not KB_ROOT.exists():
        print("  KB/ does not exist — nothing to do.")
        return 0
    total = 0
    for child in sorted(KB_ROOT.iterdir()):
        if child.name == "_rag":
            print(f"  keep (RAG index): {child}")
            continue
        total += _rm(child, dry_run)
    return total


def clean_all(dry_run: bool) -> int:
    """Remove everything under KB/ (including RAG) plus temp demo configs."""
    print("\n[all] Clearing KB/ (including RAG index) + temp demo configs")
    total = 0
    if KB_ROOT.exists():
        for child in sorted(KB_ROOT.iterdir()):
            total += _rm(child, dry_run)
        total += _rm(KB_ROOT, dry_run)
    for temp in (
        PROJECT_ROOT / "config" / "config.demo.yaml",
        PROJECT_ROOT / "config" / "config.e2e.yaml",
    ):
        total += _rm(temp, dry_run)
    return total


def _parse_args():
    p = argparse.ArgumentParser(description="Clean BRD agent run artifacts.")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--feature", action="store_true", help="Clear one feature folder")
    g.add_argument("--kb", action="store_true", help="Clear all feature folders + graph")
    g.add_argument("--all", action="store_true", help="Clear everything including RAG")
    p.add_argument("--epic", default=DEFAULT_EPIC, help=f"Epic name for --feature (default: {DEFAULT_EPIC})")
    p.add_argument("--feature-name", default=DEFAULT_FEATURE,
                   help=f"Feature name for --feature (default: {DEFAULT_FEATURE})")
    p.add_argument("--dry-run", action="store_true", help="Print what would be deleted without deleting")
    return p.parse_args()


def main():
    args = _parse_args()

    if args.feature:
        total = clean_feature(args.epic, args.feature_name, args.dry_run)
    elif args.kb:
        total = clean_kb(args.dry_run)
    else:
        total = clean_all(args.dry_run)

    verb = "Would free" if args.dry_run else "Freed"
    print(f"\n{verb}: {_fmt(total)}")

    if not args.dry_run:
        print("\nDone. Next steps:")
        print("  python scripts/demo_run.py --mode auto           # fresh headless run")
        print("  python scripts/demo_run.py --mode hitl --reset   # HITL demo")


if __name__ == "__main__":
    main()
