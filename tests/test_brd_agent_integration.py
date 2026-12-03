"""Integration: BRDAgent with RAG enabled and exporter wired at sign-off.

These tests stub the RAG store and the LLM client so the BRDAgent path runs
end-to-end but no embeddings or LLM calls are made. We verify:
  - With RAG enabled, retrieved snippets are injected into the LLM user prompt
  - On sign-off, DOCX and PDF siblings are written next to the signed .md
  - KB graph has entries for brd_signed_docx and brd_signed_pdf
  - State records brd_signed_docx_path and brd_signed_pdf_path
  - With RAG disabled, no retrieval is attempted (RAG object is None)
"""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from agents.brd_agent import BRDAgent
from utils.rag_store import Chunk
from utils.state_manager import StateManager


def _state(feature_folder):
    s = StateManager(feature_folder, "r-int")
    s.update({"scope_locked": True, "requirement_object": {"summary": "OAuth login"}})
    return s


def _fake_rag():
    """A MagicMock that mimics a RAGStore. Returns a fixed chunk for any query."""
    rag = MagicMock()
    rag.enabled = True
    sample = Chunk(
        text="A BRD must contain Goals, Acceptance Criteria, and Assumptions.",
        source_path="SDLC_Agent_Stage1_Requirements.md",
        heading_path="BRD Structure",
        doc_kind="sdlc_stage_guide",
        score=0.9,
    )
    rag.retrieve.return_value = [sample]
    rag.retrieve_template.return_value = [sample]
    rag.retrieve_examples.return_value = [sample]
    return rag


def test_rag_enabled_injects_reference_material_into_prompt(seeded_feature, stub_llm, stub_logger):
    rag = _fake_rag()
    state = _state(seeded_feature["feature_folder"])

    agent = BRDAgent(
        config=seeded_feature["config"],
        kb=seeded_feature["kb"],
        logger=stub_logger,
        state=state,
        llm=stub_llm,
        feature_folder=seeded_feature["feature_folder"],
        rag=rag,
    )
    assert agent.run() is True

    # Inspect all user prompts — at least one must carry the retrieved reference
    prompts = (
        [call.args[1] for call in stub_llm.call.call_args_list]
        + [call.args[1] for call in stub_llm.call_structured.call_args_list]
    )
    assert any("STRUCTURAL GUIDANCE" in p for p in prompts), "Expected RAG snippets injected into at least one section prompt"
    assert any("Goals, Acceptance Criteria, and Assumptions" in p for p in prompts)


def test_rag_disabled_does_not_inject_reference(seeded_feature, stub_llm, stub_logger):
    state = _state(seeded_feature["feature_folder"])

    agent = BRDAgent(
        config=seeded_feature["config"],
        kb=seeded_feature["kb"],
        logger=stub_logger,
        state=state,
        llm=stub_llm,
        feature_folder=seeded_feature["feature_folder"],
        rag=None,
    )
    assert agent.run() is True

    prompts = (
        [call.args[1] for call in stub_llm.call.call_args_list]
        + [call.args[1] for call in stub_llm.call_structured.call_args_list]
    )
    assert not any("STRUCTURAL GUIDANCE" in p for p in prompts)


def test_signoff_produces_docx_and_pdf(seeded_feature, stub_llm, stub_logger):
    """On sign-off, the signed .md must get a .docx and .pdf sibling per config.brd_export.formats."""
    state = _state(seeded_feature["feature_folder"])
    config = seeded_feature["config"]
    config.brd_export = {"formats": ["md", "docx", "pdf"]}

    agent = BRDAgent(
        config=config,
        kb=seeded_feature["kb"],
        logger=stub_logger,
        state=state,
        llm=stub_llm,
        feature_folder=seeded_feature["feature_folder"],
        rag=None,
    )
    assert agent.run() is True

    brd_dir = Path(seeded_feature["feature_folder"]) / "BRD"
    assert (brd_dir / "BRD_Test_Feature_signed.md").exists()
    docx_path = brd_dir / "BRD_Test_Feature_signed.docx"
    pdf_path = brd_dir / "BRD_Test_Feature_signed.pdf"
    assert docx_path.exists(), "DOCX export missing"
    assert pdf_path.exists(), "PDF export missing"

    assert state.get("brd_signed_docx_path") == str(docx_path)
    assert state.get("brd_signed_pdf_path") == str(pdf_path)

    graph = seeded_feature["kb"].graph_read()
    artifacts = graph["nodes"]["node_TestEpic_TestFeature"]["artifacts"]
    assert "brd_signed_docx" in artifacts
    assert "brd_signed_pdf" in artifacts


def test_signoff_respects_formats_subset(seeded_feature, stub_llm, stub_logger):
    """If formats = ['md'] only, no docx/pdf siblings are produced."""
    state = _state(seeded_feature["feature_folder"])
    config = seeded_feature["config"]
    config.brd_export = {"formats": ["md"]}

    agent = BRDAgent(
        config=config,
        kb=seeded_feature["kb"],
        logger=stub_logger,
        state=state,
        llm=stub_llm,
        feature_folder=seeded_feature["feature_folder"],
        rag=None,
    )
    assert agent.run() is True

    brd_dir = Path(seeded_feature["feature_folder"]) / "BRD"
    assert (brd_dir / "BRD_Test_Feature_signed.md").exists()
    assert not (brd_dir / "BRD_Test_Feature_signed.docx").exists()
    assert not (brd_dir / "BRD_Test_Feature_signed.pdf").exists()
    assert state.get("brd_signed_docx_path") is None
    assert state.get("brd_signed_pdf_path") is None


def test_structural_check_identifies_missing_required_sections(seeded_feature, stub_llm, stub_logger):
    """_structural_check returns required sections whose payload is missing/empty in the BRD JSON."""
    state = _state(seeded_feature["feature_folder"])

    agent = BRDAgent(
        config=seeded_feature["config"],
        kb=seeded_feature["kb"],
        logger=stub_logger,
        state=state,
        llm=stub_llm,
        feature_folder=seeded_feature["feature_folder"],
        rag=None,
    )

    schema = {
        "sections": [
            {"id": "goals", "title": "Goals", "required": True, "output": {"type": "list_of_objects"}},
            {"id": "scope", "title": "In Scope", "required": True, "output": {"type": "list_of_strings"}},
            {"id": "ac", "title": "Acceptance Criteria", "required": True, "output": {"type": "list_of_objects"}},
            {"id": "api", "title": "API Structure", "required": False, "output": {"type": "list_of_objects"}},
        ]
    }

    # Payload missing required Acceptance Criteria but has optional API
    brd_json = {
        "_metadata": {},
        "sections": {
            "goals": [{"id": "G1"}],
            "scope": ["item"],
            "api": [{"method": "GET"}],
        },
    }
    assert agent._structural_check(brd_json, schema) == ["Acceptance Criteria"]

    # Empty list for required section is also a gap
    brd_json_2 = {"_metadata": {}, "sections": {"goals": [{"id": "G1"}], "scope": [], "ac": [{"id": "AC1"}]}}
    assert agent._structural_check(brd_json_2, schema) == ["In Scope"]

    # All required present — no gaps
    brd_json_3 = {"_metadata": {}, "sections": {"goals": [{"id": "G1"}], "scope": ["item"], "ac": [{"id": "AC1"}]}}
    assert agent._structural_check(brd_json_3, schema) == []


def test_structural_gaps_persisted_to_state_during_run(seeded_feature, stub_llm, stub_logger):
    """After run(), state.brd_structural_gaps is set (empty when everything present)."""
    state = _state(seeded_feature["feature_folder"])
    config = seeded_feature["config"]
    config.brd_export = {"formats": ["md"]}

    agent = BRDAgent(
        config=config,
        kb=seeded_feature["kb"],
        logger=stub_logger,
        state=state,
        llm=stub_llm,
        feature_folder=seeded_feature["feature_folder"],
        rag=None,
    )
    assert agent.run() is True
    # stub_llm generates all template sections, so gaps should be empty
    assert state.get("brd_structural_gaps") == []
