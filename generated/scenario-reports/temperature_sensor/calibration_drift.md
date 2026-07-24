# Scenario Report: temperature_sensor / calibration_drift

- Incident count: 3
- Independent scenario families: 3
- Probable-cause coverage: instrument_calibration_drift (1), thermal_aging (1), unknown (1)

## Incidents

### INC-0001 — SF-TEMP-CAL-REF-01

During the morning verification, temperature sensor TS-101 read 8 C above the calibrated handheld reference across three stable checkpoints. Wiring inspection found no looseness or damage.

- Severity / urgency: `medium` / `within_24_hours`
- Probable cause: `instrument_calibration_drift`
- Recommended action: Remove TS-101 from control duty and perform a documented multi-point recalibration.

### INC-0002 — SF-TEMP-CAL-AGING-02

Oven temperature sensor TS-204 has gradually shifted high over six weekly checks, moving from 1 C to 6 C above the certified reference while the process remained stable.

- Severity / urgency: `low` / `routine`
- Probable cause: `thermal_aging`
- Recommended action: Schedule recalibration and evaluate replacement if the offset returns after calibration.

### INC-0003 — SF-TEMP-CAL-UNKNOWN-03

Temperature sensor TS-311 reads 5 C below two independent reference probes. The sensor was replaced last month, and the report contains no calibration history or installation measurements.

- Severity / urgency: `medium` / `within_24_hours`
- Probable cause: `unknown`
- Recommended action: Verify installation, wiring, and calibration records before assigning a specific cause.
