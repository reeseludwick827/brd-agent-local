You are reviewing existing KB artifacts before starting work on a new feature.

NEW FEATURE:
Epic: {epic_name}
Feature: {feature_name}
Requirement summary: {requirement_summary}

EXISTING KB ARTIFACTS FOUND:
{artifact_text}

Synthesise a context summary. Return JSON:
{{
  "greenfield": false,
  "summary": "2-3 sentence summary of what already exists and how relevant it is",
  "related_artifacts": [
    {{"path": "filename", "relevance": "HIGH/MEDIUM/LOW", "key_content": "1 sentence"}}
  ],
  "key_findings": ["finding 1", "finding 2"],
  "potential_conflicts": ["any conflicting information or overlapping scope"],
  "suggested_focus_areas": ["areas the Clarification Agent should probe"],
  "dependency_flags": {dependency_flags_json},
  "confidence": "HIGH/MEDIUM/LOW"
}}
