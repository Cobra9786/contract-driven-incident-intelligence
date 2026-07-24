from copy import deepcopy
import json
import sys

import pytest
import yaml


def _load_registry(project_root):
    document = yaml.safe_load(
        (project_root / "ground_truth/scenario-families.yaml").read_text()
    )
    return document["scenario_families"]


def _load_incidents(project_root):
    return json.loads((project_root / "ground_truth/incidents.json").read_text())


def _load_taxonomy(project_root):
    return yaml.safe_load((project_root / "spec/taxonomy.yaml").read_text())


def test_registry_covers_every_incident_family(project_root):
    registry = _load_registry(project_root)
    incident_family_ids = {
        incident["scenario_family_id"] for incident in _load_incidents(project_root)
    }
    assert set(registry) == incident_family_ids


def test_manifest_is_projection_of_registry(project_root):
    registry = _load_registry(project_root)
    manifest = json.loads(
        (project_root / "generated/splits/split-manifest.json").read_text()
    )
    expected = {
        family_id: family["split"] for family_id, family in sorted(registry.items())
    }
    assert manifest["assignment_source"] == "ground_truth/scenario-families.yaml"
    assert manifest["family_to_split"] == expected


def test_registry_component_mismatch_is_rejected(project_root):
    sys.path.insert(0, str(project_root / "src"))
    from cdii.engine import PropagationError, _validate_scenario_families

    registry = deepcopy(_load_registry(project_root))
    incidents = _load_incidents(project_root)
    registry["SF-TEMP-CAL-REF-01"]["component"] = "pressure_sensor"

    with pytest.raises(PropagationError, match="component does not match"):
        _validate_scenario_families(
            registry,
            incidents,
            _load_taxonomy(project_root),
            {},
        )


def test_unregistered_incident_family_is_rejected(project_root):
    sys.path.insert(0, str(project_root / "src"))
    from cdii.engine import PropagationError, _validate_scenario_families

    registry = deepcopy(_load_registry(project_root))
    registry.pop("SF-TEMP-CAL-REF-01")

    with pytest.raises(PropagationError, match="unregistered scenario families"):
        _validate_scenario_families(
            registry,
            _load_incidents(project_root),
            _load_taxonomy(project_root),
            {},
        )


def test_approved_split_assignment_is_immutable(project_root):
    sys.path.insert(0, str(project_root / "src"))
    from cdii.engine import PropagationError, _validate_scenario_families

    registry = deepcopy(_load_registry(project_root))
    registry["SF-TEMP-CAL-REF-01"]["split"] = "validation"

    with pytest.raises(PropagationError, match="approved split assignment is immutable"):
        _validate_scenario_families(
            registry,
            _load_incidents(project_root),
            _load_taxonomy(project_root),
            {"SF-TEMP-CAL-REF-01": "train"},
        )


def test_adding_a_new_family_does_not_move_existing_assignments(project_root):
    sys.path.insert(0, str(project_root / "src"))
    from cdii.engine import _build_splits

    registry = deepcopy(_load_registry(project_root))
    incidents = deepcopy(_load_incidents(project_root))
    _, before = _build_splits(incidents, registry)

    registry["SF-TEMP-CAL-NEW-04"] = {
        "component": "temperature_sensor",
        "failure_mode": "calibration_drift",
        "summary": "Independent temporary test family for stable assignment verification.",
        "grouping_basis": {
            "type": "independent_scenario",
            "notes": "Test-only family used to verify existing assignments do not move.",
        },
        "split": "train",
        "status": "approved",
    }
    new_incident = deepcopy(incidents[0])
    new_incident["incident_id"] = "INC-9999"
    new_incident["scenario_family_id"] = "SF-TEMP-CAL-NEW-04"
    incidents.append(new_incident)

    _, after = _build_splits(incidents, registry)
    assert {family: after[family] for family in before} == before
    assert after["SF-TEMP-CAL-NEW-04"] == "train"
