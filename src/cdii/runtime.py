from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


def _root(root: Path | None = None) -> Path:
    return root or Path(__file__).resolve().parents[2]


def load_compatibility_manifest(root: Path | None = None) -> dict[str, Any]:
    path = _root(root) / "generated" / "compatibility-manifest.json"
    return json.loads(path.read_text(encoding="utf-8"))


def contract_identity(root: Path | None = None) -> str:
    return str(load_compatibility_manifest(root)["contract_fingerprint"])


def parse_prediction(
    payload: str | dict[str, Any],
    *,
    incident_id: str,
    report: str,
    root: Path | None = None,
) -> dict[str, Any]:
    project_root = _root(root)
    data = json.loads(payload) if isinstance(payload, str) else dict(payload)
    manifest = load_compatibility_manifest(project_root)
    supplied = {"incident_id": incident_id, "report": report}

    for field in manifest["runtime"]["injected_fields"]:
        if field in data:
            raise ValueError(f"model payload must omit runtime-injected field: {field}")
        data[field] = supplied[field]

    schema = json.loads(
        (project_root / "generated" / "incident.schema.json").read_text(encoding="utf-8")
    )
    Draft202012Validator(schema).validate(data)
    return data


def api_contract_document(root: Path | None = None) -> dict[str, Any]:
    manifest = load_compatibility_manifest(root)
    return {
        "api_version": manifest["versions"]["api"],
        "contract_fingerprint": manifest["contract_fingerprint"],
        "prediction_format": manifest["runtime"]["prediction_format"],
        "injected_fields": manifest["runtime"]["injected_fields"],
    }
