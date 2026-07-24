# Generated Prompt Taxonomy

Taxonomy fingerprint: `bf58dfdfdcf3fef4dc337b322ede4b15ecdb3df25894d853d5f9daaf71cf6a25`
Contract fingerprint: `76c8d3f26fbcdb85037a38ede9019bb9df02b1c47646bb366e26b868b2497a22`

This file is generated. Do not hand edit.

## Controlled vocabulary

### `pressure_sensor`

Measures fluid or gas pressure.

- `offset_drift` — Pressure output has a persistent zero or span offset.
  - probable causes: `zero_reference_shift`, `diaphragm_fatigue`, `calibration_error`, `unknown`
  - allowed severities: `low`, `medium`, `high`
- `signal_loss` — Pressure telemetry is absent or unusable.
  - probable causes: `open_signal_circuit`, `failed_transmitter`, `connector_corrosion`, `unknown`
  - allowed severities: `medium`, `high`, `critical`

### `temperature_sensor`

Measures process or equipment temperature.

- `calibration_drift` — Sensor output has a stable offset from a trusted reference.
  - probable causes: `instrument_calibration_drift`, `reference_offset`, `thermal_aging`, `unknown`
  - allowed severities: `low`, `medium`, `high`
- `intermittent_signal` — Sensor output drops, spikes, or reconnects unpredictably.
  - probable causes: `loose_signal_connector`, `damaged_signal_cable`, `moisture_intrusion`, `unknown`
  - allowed severities: `medium`, `high`, `critical`

## Contract rules

- `critical_requires_immediate`: when `severity == critical`, require `{"urgency": "immediate"}`.
- `unknown_cause_requires_review`: when `probable_cause == unknown`, require `{"requires_human_review": true}`.
- `abstention_requires_review`: when `abstain == true`, require `{"requires_human_review": true, "review_notes": "non_blank"}`.

## Evidence rule

Every evidence item must be copied exactly from the incident report. Paraphrases are invalid.
