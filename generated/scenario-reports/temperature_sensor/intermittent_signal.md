# Scenario Report: temperature_sensor / intermittent_signal

- Incident count: 3
- Independent scenario families: 3
- Probable-cause coverage: damaged_signal_cable (1), loose_signal_connector (1), moisture_intrusion (1)

## Incidents

### INC-0004 — SF-TEMP-INT-CONN-01

Temperature sensor TS-118 dropped to no-data for two to five seconds whenever the cabinet door was moved. Reseating the terminal connector temporarily restored a stable signal.

- Severity / urgency: `high` / `within_24_hours`
- Probable cause: `loose_signal_connector`
- Recommended action: Isolate the channel, replace or secure the connector, and perform a movement test before return to service.

### INC-0005 — SF-TEMP-INT-CABLE-02

The reactor temperature trace shows sharp one-sample spikes during pump vibration. Inspection found abrasion through the outer jacket of the sensor cable near the support clamp.

- Severity / urgency: `high` / `within_24_hours`
- Probable cause: `damaged_signal_cable`
- Recommended action: Replace the damaged cable, correct the clamp support, and verify signal integrity under vibration.

### INC-0006 — SF-TEMP-INT-MOIST-03

After washdown, temperature sensor TS-509 alternated between valid readings and open-circuit alarms. Moisture droplets were visible inside the junction-box window.

- Severity / urgency: `critical` / `immediate`
- Probable cause: `moisture_intrusion`
- Recommended action: Remove the channel from automatic control, dry and reseal the junction box, and test insulation before reuse.
