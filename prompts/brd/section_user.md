Generate the content for the '{section_title}' section of a BRD, as structured JSON.

SECTION INSTRUCTION: {section_prompt}

EXPECTED OUTPUT SHAPE:
{output_schema_json}

{source_block}{rag_block}LOCKED SCOPE (confirmed by Architect during clarification):
Feature: {epic_name} / {feature_name}
In scope: {in_scope_json}
Out of scope: {out_of_scope_json}
Actors confirmed: {actors_json}
Dependencies confirmed: {dependencies_json}
Channels: {channels_json}
Prior context: {context_summary}

{feedback_block}RULES:
- Facts MUST come from the AUTHORITATIVE SOURCE above, never from the structural guidance.
- If a fact in LOCKED SCOPE conflicts with the AUTHORITATIVE SOURCE, use LOCKED SCOPE (it was architect-confirmed).
- No weasel words (should, usually, typically, might, maybe, may).
- Every actor must be named specifically — never 'the system' or 'the user'.
- Every outcome must be stated clearly.
- Be specific about what triggers each behavior and what the outcome is.
- Do not fabricate thresholds, dates, percentages, or multipliers that are not in the source or scope.
- If information for this section is not in the source or locked scope, return an empty value appropriate for the shape (empty list for lists, empty string for paragraph).

Return ONLY valid JSON matching the EXPECTED OUTPUT SHAPE above.
- If shape is "paragraph" return a JSON string.
- If shape is "list_of_strings" return a JSON array of strings.
- If shape is "list_of_objects" return a JSON array of objects whose keys match the schema.
- If shape is "object" return a JSON object whose keys match the schema.

No prose, no preamble, no markdown fences — JSON only.
