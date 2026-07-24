import json
import sys


def test_runtime_parser_reconstructs_ground_truth(project_root):
    sys.path.insert(0, str(project_root / "src"))
    from cdii.runtime import parse_prediction

    incident = json.loads((project_root / "ground_truth/incidents.json").read_text())[0]
    payload = {
        key: value
        for key, value in incident.items()
        if key not in {"incident_id", "report"}
    }
    assert (
        parse_prediction(
            payload,
            incident_id=incident["incident_id"],
            report=incident["report"],
            root=project_root,
        )
        == incident
    )


def test_model_payload_cannot_override_injected_fields(project_root):
    import pytest
    sys.path.insert(0, str(project_root / "src"))
    from cdii.runtime import parse_prediction

    incident = json.loads((project_root / "ground_truth/incidents.json").read_text())[0]
    payload = dict(incident)
    with pytest.raises(ValueError):
        parse_prediction(
            payload,
            incident_id=incident["incident_id"],
            report=incident["report"],
            root=project_root,
        )
