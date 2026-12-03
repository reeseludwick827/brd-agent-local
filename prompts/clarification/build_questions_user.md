You are preparing questions for a requirement clarification session
with a Senior Architect. Build a focused, non-redundant question list.

REQUIREMENT:
{requirement_object_json}

AMBIGUITY FLAGS:
{ambiguity_flags_json}

DEPENDENCY FLAGS:
{dependency_flags_json}

CONTEXT FINDINGS:
{focus_areas_json}

{reopen_gaps_block}Rules:
- Maximum 8 questions total
- Each question must be specific and answerable
- Group related questions
- Most important questions first
- Do not ask what is already clearly stated in the requirement
- Think like a Senior Architect who wants to prevent surprises during development

Return JSON array:
[
  {{
    "id": "Q1",
    "category": "scope | dependency | business_rule | actor | technical | priority",
    "question": "The exact question to ask",
    "why_important": "Why this matters for development",
    "default_assumption": "What we will assume if architect says skip",
    "risk_if_wrong": "HIGH/MEDIUM/LOW"
  }}
]
