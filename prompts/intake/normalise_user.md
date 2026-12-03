Analyse this requirement and extract a structured understanding.

RAW REQUIREMENT:
{raw_input}

EPIC (service context): {epic_name}
FEATURE (specific work): {feature_name}

Return a JSON object with this exact structure:
{{
  "summary": "One sentence summary of what is being built",
  "what": "Detailed description of the feature",
  "why": "Business justification — why does this need to exist",
  "who": "Who are the primary users or beneficiaries",
  "actors": ["list", "of", "actors", "mentioned"],
  "constraints": ["list of constraints, limitations, or non-negotiables mentioned"],
  "known_dependencies": ["list of systems, services, or teams mentioned"],
  "channels": ["web", "mobile", "api", "batch — only those mentioned"],
  "stated_scope": ["items explicitly in scope"],
  "implied_scope": ["items implied but not explicitly stated"],
  "confidence": "HIGH if requirement is detailed, MEDIUM if partial, LOW if very sparse"
}}
