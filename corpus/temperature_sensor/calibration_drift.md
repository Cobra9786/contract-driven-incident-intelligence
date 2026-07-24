---
component: temperature_sensor
failure_mode: calibration_drift
status: approved
document_type: incident_diagnostic_guidance
---

# Temperature Sensor Calibration Drift

## Diagnostic Guidance

Confirm the offset against at least one traceable reference at multiple stable operating points. Distinguish a fixed zero offset from span error and from transient signal instability. Review calibration history, installation changes, reference-probe uncertainty, and environmental exposure before assigning a cause.

## Retrieval Guidance

Retrieve this document when the report describes a stable temperature difference against a trusted reference, repeated bias across checkpoints, or gradual offset growth. Do not retrieve it for short dropouts, isolated spikes, or confirmed cable opens.

## Operational Recommendations

Remove a materially biased sensor from control duty when the offset can affect process limits. Perform documented zero and span checks. Replace the instrument when drift recurs after calibration or when aging evidence is strong.

## Safety Constraints

Recommendations are advisory. Do not bypass deterministic shutdowns or return a safety-related channel to service without the required authorized review and proof testing.
