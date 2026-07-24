import json
from pathlib import Path


def test_generated_artifact_manifest_hashes_match(project_root):
    manifest = json.loads(
        (project_root / "generated/artifact-manifest.json").read_text()
    )
    import hashlib

    for artifact in manifest["artifacts"]:
        path = project_root / artifact["path"]
        assert path.exists()
        assert hashlib.sha256(path.read_bytes()).hexdigest() == artifact["sha256"]


def test_vertical_slice_counts(project_root):
    incidents = json.loads((project_root / "ground_truth/incidents.json").read_text())
    coverage = json.loads((project_root / "generated/coverage-report.json").read_text())
    assert len(incidents) == 12
    assert len(coverage["matrix"]) == 4
    assert coverage["passed"] is True


def test_typed_model_is_generated(project_root):
    text = (project_root / "src/cdii/generated_models.py").read_text()
    assert "class IncidentAnnotation" in text
    assert "CONTRACT_FINGERPRINT" in text
    assert "temperature_sensor" in text

def test_artifact_manifest_excludes_local_migration_reports(project_root):
    import json

    manifest = json.loads(
        (project_root / "generated/artifact-manifest.json").read_text()
    )

    artifact_paths = {
        artifact["path"]
        for artifact in manifest["artifacts"]
    }

    assert not any(
        path.startswith("generated/migration/")
        for path in artifact_paths
    )