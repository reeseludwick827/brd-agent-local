"""End-to-end verification: run BRDAgent with real RAG + real LLM, inspect outputs.

Seeds a fresh feature folder with deterministic locked_scope / assumption_registry /
context_summary, then invokes the BRDAgent in auto_approve mode. Confirms the full
output set (signed .md + .docx + .pdf) is produced and RAG snippets are retrieved.

Run from project root:
    python scripts/e2e_verify.py
"""

import json
import os
import sys
from pathlib import Path

# UTF-8 stdout so Rich's box-drawing chars don't blow up on Windows legacy cp1252
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import yaml
from utils.config_loader import load_config
from utils.kb_store import KBStore
from utils.logger import SDLCLogger
from utils.state_manager import StateManager
from utils.llm_client import LLMClient
from utils.rag_store import RAGStore
from agents.brd_agent import BRDAgent


def main():
    # Build an auto-approve copy of config
    with open("config/config.yaml") as f:
        cfg = yaml.safe_load(f)
    cfg["epic_name"] = "E2EEpic"
    cfg["feature_name"] = "E2EFeature"
    cfg["artifact_prefix"] = "E2E_Feature"
    cfg["hitl_mode"] = "auto_approve"
    with open("config/config.e2e.yaml", "w") as f:
        yaml.safe_dump(cfg, f)

    config = load_config("config/config.e2e.yaml")
    kb = KBStore(config.kb_root_path)
    feature_folder = kb.init_feature_folder(config.epic_name, config.feature_name)
    logger = SDLCLogger(feature_folder, "info", "e2e-run")
    state = StateManager(feature_folder, "e2e-run")

    state.update({
        "scope_locked": True,
        "requirement_object": {
            "summary": "Add OAuth2 login via GitHub to the customer portal.",
            "known_dependencies": ["GitHub OAuth"],
        },
    })

    brd_dir = Path(feature_folder) / "BRD"
    brd_dir.mkdir(parents=True, exist_ok=True)
    (brd_dir / "locked_scope.json").write_text(json.dumps({
        "in_scope": ["OAuth2 login via GitHub", "Session token management"],
        "out_of_scope": ["Mobile SSO"],
        "confirmed_actors": ["Customer", "Admin"],
        "confirmed_dependencies": ["GitHub OAuth", "PaymentService"],
        "confirmed_channels": ["Web"],
        "scope_confidence": "HIGH",
    }, indent=2))
    (brd_dir / "assumption_registry.json").write_text(json.dumps({
        "feature": "E2EEpic/E2EFeature",
        "total_assumptions": 1,
        "assumptions": [{
            "id": "ASM-001",
            "statement": "GitHub OAuth is available and uptime guaranteed",
            "risk_if_wrong": "MEDIUM",
            "owner": "Architect",
            "status": "OPEN",
        }],
    }, indent=2))
    (Path(feature_folder) / "context_summary.json").write_text(json.dumps({
        "greenfield": False,
        "summary": "Prior auth work exists in Identity epic.",
        "related_artifacts": [],
        "confidence": "HIGH",
        "rag_hits": [],
    }, indent=2))

    llm = LLMClient(config)
    rag = RAGStore(config, logger)
    print(f"RAG indexed: {rag.is_indexed()}")

    agent = BRDAgent(config, kb, logger, state, llm, feature_folder, rag=rag)
    success = agent.run()
    print(f"\nBRD agent success: {success}")

    print("\n--- Outputs in BRD/ ---")
    for path in sorted(brd_dir.iterdir()):
        print(f"  {path.name}  ({path.stat().st_size} bytes)")

    print(f"\nState fields:")
    for key in ("brd_path", "brd_signed_path", "brd_signed_docx_path",
                "brd_signed_pdf_path", "brd_structural_gaps"):
        print(f"  {key:25s} = {state.get(key)}")


if __name__ == "__main__":
    main()
