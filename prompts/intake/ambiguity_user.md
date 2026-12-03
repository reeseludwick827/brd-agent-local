A requirement has been normalised into this structured object:

{requirement_object_json}

ORIGINAL TEXT:
{raw_input_excerpt}

Identify gaps, ambiguities, or missing information that a Senior Architect would
want to clarify before starting development. Be specific.

Return a JSON array of flag objects:
[
  {{
    "type": "missing_info | ambiguous_scope | unclear_actor | undefined_behavior | missing_constraint",
    "description": "What is unclear or missing",
    "suggested_question": "The exact question to ask the architect to resolve this"
  }}
]

Return empty array [] if requirement is complete and unambiguous.
