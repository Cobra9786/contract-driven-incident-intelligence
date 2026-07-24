from __future__ import annotations

import json
from pathlib import Path

from cdii.migration_assessment import assess_migration


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def build_project(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "project"
    generated = root / "generated"

    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "incident_id": {"type": "string", "pattern": "^INC-[0-9]{4}$"},
            "scenario_family_id": {"type": "string"},
            "report": {"type": "string"},
            "component": {"type": "string", "enum": ["temperature_sensor"]},
            "failure_mode": {"type": "string", "enum": ["calibration_drift"]},
            "severity": {"type": "string"},
            "urgency": {"type": "string"},
            "probable_cause": {"type": "string", "enum": ["instrument_calibration_drift", "unknown"]},
            "evidence": {"type": "array", "items": {"type": "string"}},
            "recommended_action": {"type": "string"},
            "confidence": {"type": "number"},
            "abstain": {"type": "boolean"},
            "requires_human_review": {"type": "boolean"},
            "review_notes": {"type": ["string", "null"]},
        },
        "required": [
            "incident_id",
            "scenario_family_id",
            "report",
            "component",
            "failure_mode",
            "severity",
            "urgency",
            "probable_cause",
            "evidence",
            "recommended_action",
            "confidence",
            "abstain",
            "requires_human_review",
        ],
        "x-contract-fingerprint": "contract-test",
    }
    taxonomy = {
        "taxonomy_fingerprint": "taxonomy-test",
        "components": {
            "temperature_sensor": {
                "failure_modes": {
                    "calibration_drift": {
                        "probable_causes": ["instrument_calibration_drift"]
                    }
                }
            }
        },
    }
    requirements = {"diversity_policy": {"near_duplicate_threshold": 0.70}}
    write_json(generated / "incident.schema.json", schema)
    write_json(generated / "taxonomy.json", taxonomy)
    write_json(generated / "dataset-requirements.json", requirements)

    base_annotation = {
        "schema_version": "1.0.0",
        "incident_id": "SYN-0001",
        "report": "Temperature sensor reads five degrees high against the calibrated reference.",
        "component": "temperature_sensor",
        "failure_mode": "calibration_drift",
        "severity": "medium",
        "urgency": "within_24_hours",
        "probable_cause": "instrument_calibration_drift",
        "evidence": ["reads five degrees high against the calibrated reference"],
        "recommended_action": "Recalibrate the sensor and verify it at multiple points.",
        "confidence": 0.95,
        "abstain": False,
        "requires_human_review": False,
        "review_notes": None,
    }
    second_annotation = dict(base_annotation)
    second_annotation["incident_id"] = "SYN-0002"
    second_annotation["report"] = (
        "Work order states the temperature sensor reads five degrees high against the calibrated reference."
    )
    second_annotation["evidence"] = ["reads five degrees high against the calibrated reference"]

    quarantine = {
        "migration_status": "unapproved",
        "record_count": 2,
        "lineage_summary": [],
        "records": [
            {
                "migration_review": {"approved": False},
                "annotation": base_annotation,
                "provenance": {
                    "lineage_sources": [
                        {
                            "source_file": "candidate.json",
                            "annotation_matches_primary": True,
                            "generation_metadata": {"template_id": "T-1"},
                            "review": {"status": "approved"},
                        }
                    ]
                },
            },
            {
                "migration_review": {"approved": False},
                "annotation": second_annotation,
                "provenance": {
                    "lineage_sources": [
                        {
                            "source_file": "candidate.json",
                            "annotation_matches_primary": False,
                            "generation_metadata": {"template_id": "T-1"},
                            "review": {"status": "corrected"},
                        }
                    ]
                },
            },
        ],
    }
    input_path = root / "staging/imported-incidents.json"
    write_json(input_path, quarantine)
    return root, input_path


def test_assessment_generates_reports_without_admission(tmp_path: Path) -> None:
    root, input_path = build_project(tmp_path)
    approved_path = root / "ground_truth/incidents.json"
    write_json(approved_path, [{"incident_id": "INC-9999"}])
    before = approved_path.read_bytes()

    summary = assess_migration(project_root=root, input_path=input_path)

    assert summary.records == 2
    assert summary.exact_taxonomy_pair == 2
    assert summary.evidence_valid == 2
    assert summary.candidate_groups >= 1
    assert approved_path.read_bytes() == before

    output = root / "generated/migration"
    expected = {
        "summary.json",
        "contract-validation-report.json",
        "taxonomy-mapping-report.json",
        "evidence-validation-report.json",
        "duplicate-report.json",
        "lineage-review-report.json",
        "scenario-family-review.json",
        "admission-candidates.json",
    }
    assert expected == {path.name for path in output.iterdir()}

    summary_doc = json.loads((output / "summary.json").read_text())
    assert summary_doc["record_count"] == 2
    assert summary_doc["ground_truth_modified"] is False
    assert summary_doc["annotations_changed_during_v1_review"] == 1


def test_invalid_evidence_blocks_candidate(tmp_path: Path) -> None:
    root, input_path = build_project(tmp_path)
    quarantine = json.loads(input_path.read_text())
    quarantine["records"][0]["annotation"]["evidence"] = ["not present in report"]
    write_json(input_path, quarantine)

    assess_migration(project_root=root, input_path=input_path)

    admission = json.loads(
        (root / "generated/migration/admission-candidates.json").read_text()
    )
    first = next(item for item in admission["records"] if item["incident_id"] == "SYN-0001")
    assert first["status"] == "blocked"
    assert "evidence_not_exactly_grounded_in_report" in first["blocking_reasons"]
