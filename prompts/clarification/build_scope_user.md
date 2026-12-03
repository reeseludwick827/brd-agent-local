Build a locked scope document from the following inputs.

REQUIREMENT:
{requirement_object_json}

CLARIFICATION Q&A:
{qa_pairs_json}

Return a locked scope JSON:
{{
  "in_scope": ["specific item 1", "specific item 2"],
  "out_of_scope": ["item explicitly excluded 1"],
  "deferred": ["item deferred to later sprint"],
  "confirmed_actors": ["actor 1", "actor 2"],
  "confirmed_dependencies": ["service or team 1"],
  "confirmed_channels": ["web", "mobile"],
  "boundary_notes": "Any important notes about scope boundaries",
  "scope_confidence": "HIGH/MEDIUM/LOW"
}}
