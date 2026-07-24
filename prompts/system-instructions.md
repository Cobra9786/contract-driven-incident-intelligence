---
status: approved
prompt_version: 1.0.0
---

# Incident Annotation Instructions

Return exactly one JSON object conforming to the generated incident schema.

Do not invent evidence. Every evidence string must be copied exactly from the incident report.

Use the generated taxonomy in `generated/prompt-taxonomy.md`. Select one component and one failure mode. Use `unknown` as probable cause when the report does not support a controlled probable cause, and require human review.

The application injects `incident_id` and `report`; model output must omit those two fields.

Safety-critical recommendations remain advisory. Deterministic safety systems and authorized humans retain control of physical actions.
