# Scenario Report: pressure_sensor / offset_drift

- Incident count: 3
- Independent scenario families: 3
- Probable-cause coverage: calibration_error (1), diaphragm_fatigue (1), zero_reference_shift (1)

## Incidents

### INC-0007 — SF-PRESS-OFF-ZERO-01

With the impulse line vented to atmosphere, pressure sensor PS-101 continued to report 14 psi. Repeating the zero check produced the same reading.

- Severity / urgency: `medium` / `within_24_hours`
- Probable cause: `zero_reference_shift`
- Recommended action: Remove PS-101 from service and perform a documented zero and span calibration.

### INC-0008 — SF-PRESS-OFF-DIAPH-02

Pressure sensor PS-220 reads correctly near zero but increasingly low above 180 psi. The unit has exceeded its rated pressure cycle count and fails the upper-span verification.

- Severity / urgency: `high` / `within_24_hours`
- Probable cause: `diaphragm_fatigue`
- Recommended action: Replace the transmitter and inspect the process for pressure cycling beyond the design envelope.

### INC-0009 — SF-PRESS-OFF-CAL-03

Following maintenance, pressure sensor PS-305 reports 12 psi above the test manifold at every calibration point. The work order records a zero adjustment but no completed span check.

- Severity / urgency: `medium` / `within_24_hours`
- Probable cause: `calibration_error`
- Recommended action: Repeat the full zero and span procedure and review the maintenance calibration record.
