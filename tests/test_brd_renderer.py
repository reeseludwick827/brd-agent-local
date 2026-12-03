"""Unit tests for utils.brd_renderer — pure deterministic rendering of BRD JSON to markdown."""
from __future__ import annotations

import json
from pathlib import Path

from utils.brd_renderer import render_markdown, build_metadata


def _schema():
    return {
        "sections": [
            {"id": "executive_summary", "title": "Executive Summary",
             "required": True, "output": {"type": "paragraph"}},
            {"id": "goals", "title": "Goals", "required": True,
             "output": {"type": "list_of_objects", "schema": {"id": "", "description": "", "target": ""}}},
            {"id": "scope", "title": "In Scope", "required": True,
             "output": {"type": "list_of_strings"}},
            {"id": "user_journeys", "title": "User Journeys", "required": True,
             "output": {"type": "list_of_objects"}},
            {"id": "training_support", "title": "Training & Support", "required": False,
             "output": {"type": "object", "schema": {"training_plan": "", "support_model": ""}}},
        ]
    }


def _brd():
    return {
        "_metadata": {
            "epic_name": "E", "feature_name": "F", "release_id": "R1",
            "version": "v1", "date": "2026-12-02", "status": "DRAFT", "confidence": "HIGH",
        },
        "sections": {
            "executive_summary": "A one-paragraph summary of the feature.",
            "goals": [{"id": "G1", "description": "Grow users", "target": "10%"}],
            "scope": ["item A", "item B"],
            "user_journeys": [{
                "name": "Login", "actor": "Customer", "trigger": "opens app",
                "steps": ["tap login", "enter creds"], "outcome": "authenticated",
                "error_paths": ["wrong password"],
            }],
            "training_support": {"training_plan": "TBD", "support_model": "tier-2"},
        },
    }


def test_header_contains_metadata():
    md = render_markdown(_brd(), _schema())
    assert "# Business Requirements Document" in md
    assert "| Epic | E |" in md
    assert "| Feature | F |" in md
    assert "| Version | v1 |" in md


def test_paragraph_section_renders_as_prose():
    md = render_markdown(_brd(), _schema())
    assert "## Executive Summary" in md
    assert "A one-paragraph summary" in md


def test_list_of_strings_renders_as_bullets():
    md = render_markdown(_brd(), _schema())
    assert "## In Scope" in md
    assert "- item A" in md
    assert "- item B" in md


def test_list_of_objects_renders_as_table():
    md = render_markdown(_brd(), _schema())
    assert "## Goals" in md
    assert "| Id | Description | Target |" in md
    assert "| G1 | Grow users | 10% |" in md


def test_user_journeys_render_as_labeled_blocks():
    md = render_markdown(_brd(), _schema())
    assert "### 1. Login" in md
    assert "**Actor:** Customer" in md
    assert "1. tap login" in md
    assert "**Outcome:** authenticated" in md
    assert "- wrong password" in md


def test_object_section_renders_as_labeled_pairs():
    md = render_markdown(_brd(), _schema())
    assert "## Training & Support" in md
    assert "**Training Plan:** TBD" in md
    assert "**Support Model:** tier-2" in md


def test_missing_section_renders_placeholder():
    brd = _brd()
    brd["sections"].pop("goals")
    md = render_markdown(brd, _schema())
    # The placeholder sentence appears once under Goals
    assert "## Goals" in md
    assert "_No content for this section" in md


def test_empty_list_renders_placeholder():
    brd = _brd()
    brd["sections"]["scope"] = []
    md = render_markdown(brd, _schema())
    assert "## In Scope" in md
    assert "_No content for this section" in md


def test_build_metadata_shape():
    class _Cfg:
        epic_name = "E"
        feature_name = "F"
        release_id = "R1"
    m = build_metadata(_Cfg(), version="v2", scope_confidence="MEDIUM")
    assert m["epic_name"] == "E"
    assert m["version"] == "v2"
    assert m["confidence"] == "MEDIUM"
    assert m["status"].startswith("DRAFT")
