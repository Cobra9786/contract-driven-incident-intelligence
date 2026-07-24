# Scenario Report: pressure_sensor / signal_loss

- Incident count: 3
- Independent scenario families: 3
- Probable-cause coverage: connector_corrosion (1), failed_transmitter (1), open_signal_circuit (1)

## Incidents

### INC-0010 — SF-PRESS-LOSS-OPEN-01

Pressure channel PS-410 changed immediately to no-signal after a cable tray modification. Continuity testing found an open conductor between the marshalling cabinet and transmitter.

- Severity / urgency: `high` / `within_24_hours`
- Probable cause: `open_signal_circuit`
- Recommended action: Repair the open conductor, inspect adjacent tray wiring, and complete a loop check before restoration.

### INC-0011 — SF-PRESS-LOSS-TX-02

Pressure transmitter PS-512 has supply voltage at its terminals but produces no current-loop output. A known-good simulator confirms the control-system input channel is operational.

- Severity / urgency: `critical` / `immediate`
- Probable cause: `failed_transmitter`
- Recommended action: Transfer control to the approved backup measurement and replace the failed transmitter.

### INC-0012 — SF-PRESS-LOSS-CORR-03

Pressure sensor PS-618 lost telemetry during a salt-spray exposure. Green corrosion and wet residue were found on the connector pins when the plug was opened.

- Severity / urgency: `high` / `within_24_hours`
- Probable cause: `connector_corrosion`
- Recommended action: Replace the connector, correct environmental sealing, and perform insulation and loop tests.
