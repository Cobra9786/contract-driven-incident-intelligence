import json

import pytest
from jsonschema import Draft202012Validator


def load_schema(project_root):
    return json.loads((project_root / "generated/incident.schema.json").read_text())


def load_incidents(project_root):
    return json.loads((project_root / "ground_truth/incidents.json").read_text())


def test_all_ground_truth_records_validate(project_root):
    validator = Draft202012Validator(load_schema(project_root))
    for incident in load_incidents(project_root):
        validator.validate(incident)


def test_critical_requires_immediate(project_root):
    incident = dict(load_incidents(project_root)[0])
    incident["severity"] = "critical"
    incident["urgency"] = "within_24_hours"
    with pytest.raises(Exception):
        Draft202012Validator(load_schema(project_root)).validate(incident)


def test_unknown_cause_requires_human_review(project_root):
    incident = dict(load_incidents(project_root)[0])
    incident["probable_cause"] = "unknown"
    incident["requires_human_review"] = False
    with pytest.raises(Exception):
        Draft202012Validator(load_schema(project_root)).validate(incident)


def test_component_failure_mode_relationship_is_enforced(project_root):
    incident = dict(load_incidents(project_root)[0])
    incident["failure_mode"] = "signal_loss"
    with pytest.raises(Exception):
        Draft202012Validator(load_schema(project_root)).validate(incident)
