from __future__ import annotations

import hashlib
import importlib
import json
import math
import re
import shutil
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import yaml
from jsonschema import Draft202012Validator


class PropagationError(RuntimeError):
    pass


SCENARIO_FAMILY_ID_PATTERN = re.compile(r"^SF-[A-Z0-9-]+$")
ALLOWED_SPLITS = ("train", "validation", "held_out_test")
ALLOWED_FAMILY_STATUSES = {"approved", "needs_human_review"}
ALLOWED_GROUPING_BASIS_TYPES = {
    "independent_scenario",
    "common_diagnostic_scenario",
    "shared_source_event",
    "synthetic_variant_group",
}


@dataclass(frozen=True)
class PropagationSummary:
    incidents: int
    combinations: int
    scenario_reports: int
    fixtures: int
    split_counts: dict[str, int]
    human_review: tuple[str, ...]


def _read_yaml(path: Path) -> dict[str, Any]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise PropagationError(f"missing canonical specification: {path}") from exc
    if not isinstance(data, dict):
        raise PropagationError(f"expected YAML mapping in {path}")
    return data


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = content.rstrip() + "\n"
    path.write_text(normalized, encoding="utf-8")


def _write_json(path: Path, value: Any) -> None:
    _write_text(path, json.dumps(value, indent=2, sort_keys=True))


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _fingerprint(value: Any) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_specs(root: Path) -> dict[str, Any]:
    return {
        "system": _read_yaml(root / "spec/system.yaml"),
        "taxonomy": _read_yaml(root / "spec/taxonomy.yaml"),
        "contract": _read_yaml(root / "spec/annotation-contract.yaml"),
        "dataset": _read_yaml(root / "spec/dataset-plan.yaml"),
        "versions": _read_yaml(root / "spec/versions.yaml"),
        "corpus": _read_yaml(root / "spec/corpus-requirements.yaml"),
    }


def _taxonomy_combinations(taxonomy: dict[str, Any]) -> list[tuple[str, str]]:
    combinations: list[tuple[str, str]] = []
    for component, component_spec in taxonomy["components"].items():
        for failure_mode in component_spec["failure_modes"]:
            combinations.append((component, failure_mode))
    return sorted(combinations)


def _validate_specs(specs: dict[str, Any]) -> None:
    errors: list[str] = []
    system = specs["system"]
    taxonomy = specs["taxonomy"]
    contract = specs["contract"]
    dataset = specs["dataset"]
    versions = specs["versions"]
    corpus = specs["corpus"]

    if system.get("principle") is None:
        errors.append("system.yaml must state the governing principle")
    if not taxonomy.get("components"):
        errors.append("taxonomy.yaml must define components")
    if not contract.get("fields"):
        errors.append("annotation-contract.yaml must define fields")
    split_policy = dataset.get("split_policy", {})
    if split_policy.get("unit") != "scenario_family":
        errors.append("dataset split unit must be scenario_family")
    if split_policy.get("assignment_source") != "ground_truth/scenario-families.yaml":
        errors.append(
            "dataset split assignment_source must be ground_truth/scenario-families.yaml"
        )
    ratios = split_policy.get("target_ratios", {})
    ratio_values = [ratios.get(name, 0) for name in ALLOWED_SPLITS]
    if not math.isclose(sum(ratio_values), 1.0, abs_tol=1e-9):
        errors.append(f"split target ratios must sum to 1.0, got {sum(ratio_values)}")
    if split_policy.get("immutable_after_approval") is not True:
        errors.append("approved scenario-family split assignments must be immutable")
    if not versions.get("versions"):
        errors.append("versions.yaml must define compatibility versions")
    if not corpus.get("required_sections"):
        errors.append("corpus-requirements.yaml must define required sections")

    taxonomy_combos = set(_taxonomy_combinations(taxonomy))
    coverage = dataset.get("coverage", {})
    coverage_combos = {
        (component, failure_mode)
        for component, failure_modes in coverage.items()
        for failure_mode in failure_modes
    }
    missing_plans = sorted(taxonomy_combos - coverage_combos)
    unknown_plans = sorted(coverage_combos - taxonomy_combos)
    if missing_plans:
        errors.append(f"dataset plan missing taxonomy combinations: {missing_plans}")
    if unknown_plans:
        errors.append(f"dataset plan references unknown combinations: {unknown_plans}")

    required_runtime_fields = set(system.get("runtime", {}).get("injected_fields", []))
    missing_runtime_fields = required_runtime_fields - set(contract.get("fields", {}))
    if missing_runtime_fields:
        errors.append(f"runtime injected fields absent from contract: {sorted(missing_runtime_fields)}")

    if errors:
        raise PropagationError("canonical specification validation failed:\n- " + "\n- ".join(errors))


def _schema_property(field: dict[str, Any], taxonomy: dict[str, Any]) -> dict[str, Any]:
    field_type = field["type"]
    if field_type == "string":
        prop: dict[str, Any] = {"type": "string"}
    elif field_type == "string_or_null":
        prop = {"type": ["string", "null"]}
    elif field_type == "number":
        prop = {"type": "number"}
    elif field_type == "boolean":
        prop = {"type": "boolean"}
    elif field_type == "array[string]":
        prop = {"type": "array", "items": {"type": "string"}}
    elif field_type == "taxonomy_component":
        prop = {"type": "string", "enum": sorted(taxonomy["components"])}
    elif field_type == "component_failure_mode":
        modes = sorted(
            {
                mode
                for component in taxonomy["components"].values()
                for mode in component["failure_modes"]
            }
        )
        prop = {"type": "string", "enum": modes}
    elif field_type == "probable_cause":
        causes = {"unknown"}
        for component in taxonomy["components"].values():
            for mode in component["failure_modes"].values():
                causes.update(mode["probable_causes"])
        prop = {"type": "string", "enum": sorted(causes)}
    elif field_type == "severity":
        prop = {"type": "string", "enum": taxonomy["severity"]["values"]}
    elif field_type == "urgency":
        prop = {"type": "string", "enum": taxonomy["urgency"]["values"]}
    else:
        raise PropagationError(f"unsupported contract field type: {field_type}")

    if "pattern" in field:
        prop["pattern"] = field["pattern"]
    if "min_length" in field:
        prop["minLength"] = field["min_length"]
    if "min_items" in field:
        prop["minItems"] = field["min_items"]
    if "minimum" in field:
        prop["minimum"] = field["minimum"]
    if "maximum" in field:
        prop["maximum"] = field["maximum"]
    return prop


def _generate_schema(specs: dict[str, Any], spec_fingerprints: dict[str, str]) -> dict[str, Any]:
    contract = specs["contract"]
    taxonomy = specs["taxonomy"]
    properties = {
        name: _schema_property(field, taxonomy)
        for name, field in contract["fields"].items()
    }
    required = [
        name for name, field in contract["fields"].items() if field.get("required", False)
    ]

    all_of: list[dict[str, Any]] = []
    for component, component_spec in taxonomy["components"].items():
        modes = sorted(component_spec["failure_modes"])
        all_of.append(
            {
                "if": {"properties": {"component": {"const": component}}, "required": ["component"]},
                "then": {"properties": {"failure_mode": {"enum": modes}}},
            }
        )
        for failure_mode, mode_spec in component_spec["failure_modes"].items():
            causes = sorted(set(mode_spec["probable_causes"]) | {"unknown"})
            severities = mode_spec["allowed_severities"]
            all_of.append(
                {
                    "if": {
                        "properties": {
                            "component": {"const": component},
                            "failure_mode": {"const": failure_mode},
                        },
                        "required": ["component", "failure_mode"],
                    },
                    "then": {
                        "properties": {
                            "probable_cause": {"enum": causes},
                            "severity": {"enum": severities},
                        }
                    },
                }
            )

    all_of.extend(
        [
            {
                "if": {
                    "properties": {"severity": {"const": "critical"}},
                    "required": ["severity"],
                },
                "then": {
                    "properties": {"urgency": {"const": "immediate"}},
                    "required": ["urgency"],
                },
            },
            {
                "if": {
                    "properties": {"probable_cause": {"const": "unknown"}},
                    "required": ["probable_cause"],
                },
                "then": {
                    "properties": {"requires_human_review": {"const": True}},
                    "required": ["requires_human_review"],
                },
            },
            {
                "if": {
                    "properties": {"abstain": {"const": True}},
                    "required": ["abstain"],
                },
                "then": {
                    "properties": {
                        "requires_human_review": {"const": True},
                        "review_notes": {"type": "string", "minLength": 1},
                    },
                    "required": ["requires_human_review", "review_notes"],
                },
            },
        ]
    )

    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://example.invalid/cdii/incident.schema.json",
        "title": contract["title"],
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
        "required": required,
        "allOf": all_of,
        "x-contract-version": contract["contract_version"],
        "x-contract-fingerprint": spec_fingerprints["contract"],
        "x-taxonomy-fingerprint": spec_fingerprints["taxonomy"],
    }


def _python_type(field: dict[str, Any], taxonomy: dict[str, Any]) -> str:
    kind = field["type"]
    if kind == "string":
        return "str"
    if kind == "string_or_null":
        return "str | None"
    if kind == "number":
        return "float"
    if kind == "boolean":
        return "bool"
    if kind == "array[string]":
        return "list[str]"
    if kind == "taxonomy_component":
        values = sorted(taxonomy["components"])
    elif kind == "component_failure_mode":
        values = sorted(
            {
                mode
                for component in taxonomy["components"].values()
                for mode in component["failure_modes"]
            }
        )
    elif kind == "probable_cause":
        values = sorted(
            {"unknown"}
            | {
                cause
                for component in taxonomy["components"].values()
                for mode in component["failure_modes"].values()
                for cause in mode["probable_causes"]
            }
        )
    elif kind == "severity":
        values = taxonomy["severity"]["values"]
    elif kind == "urgency":
        values = taxonomy["urgency"]["values"]
    else:
        raise PropagationError(f"unsupported model field type: {kind}")
    return "Literal[" + ", ".join(repr(v) for v in values) + "]"


def _generate_models_text(specs: dict[str, Any], contract_fp: str) -> str:
    contract = specs["contract"]
    taxonomy = specs["taxonomy"]
    required_fields = [
        (name, field) for name, field in contract["fields"].items() if field.get("required", False)
    ]
    optional_fields = [
        (name, field) for name, field in contract["fields"].items() if not field.get("required", False)
    ]
    lines = [
        '"""Generated by scripts/propagate.py. Do not hand edit."""',
        "from __future__ import annotations",
        "",
        "from dataclasses import dataclass",
        "from typing import Literal",
        "",
        f"CONTRACT_FINGERPRINT = {contract_fp!r}",
        "",
        "@dataclass(frozen=True, slots=True)",
        "class IncidentAnnotation:",
    ]
    for name, field in required_fields:
        lines.append(f"    {name}: {_python_type(field, taxonomy)}")
    for name, field in optional_fields:
        lines.append(f"    {name}: {_python_type(field, taxonomy)} = None")
    lines.append("")
    return "\n".join(lines)


def _load_scenario_families(root: Path) -> tuple[str, dict[str, dict[str, Any]]]:
    path = root / "ground_truth/scenario-families.yaml"
    document = _read_yaml(path)
    registry_version = document.get("registry_version")
    families = document.get("scenario_families")
    if not isinstance(registry_version, str) or not registry_version.strip():
        raise PropagationError(
            "ground_truth/scenario-families.yaml must define registry_version"
        )
    if not isinstance(families, dict):
        raise PropagationError(
            "ground_truth/scenario-families.yaml must define scenario_families as a mapping"
        )
    return registry_version, families


def _previous_family_to_split(root: Path) -> dict[str, str]:
    path = root / "generated/splits/split-manifest.json"
    if not path.exists():
        return {}
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PropagationError(f"invalid existing split manifest: {path}") from exc
    mapping = manifest.get("family_to_split", {})
    if not isinstance(mapping, dict):
        raise PropagationError(f"invalid family_to_split mapping in {path}")
    return {str(family): str(split) for family, split in mapping.items()}


def _validate_scenario_families(
    families: dict[str, dict[str, Any]],
    incidents: list[dict[str, Any]],
    taxonomy: dict[str, Any],
    previous_assignments: dict[str, str],
) -> list[str]:
    errors: list[str] = []
    human_review: list[str] = []
    valid_combinations = set(_taxonomy_combinations(taxonomy))

    for family_id, family in sorted(families.items()):
        if (
            not isinstance(family_id, str)
            or not SCENARIO_FAMILY_ID_PATTERN.fullmatch(family_id)
        ):
            errors.append(f"invalid scenario family id: {family_id!r}")
            continue
        if not isinstance(family, dict):
            errors.append(f"{family_id}: registry entry must be a mapping")
            continue

        component = family.get("component")
        failure_mode = family.get("failure_mode")
        if (component, failure_mode) not in valid_combinations:
            errors.append(
                f"{family_id}: unknown taxonomy relationship {component!r}/{failure_mode!r}"
            )

        summary = family.get("summary")
        if not isinstance(summary, str) or len(summary.strip()) < 10:
            errors.append(f"{family_id}: summary must be a meaningful non-blank string")

        grouping_basis = family.get("grouping_basis")
        if not isinstance(grouping_basis, dict):
            errors.append(f"{family_id}: grouping_basis must be a mapping")
        else:
            basis_type = grouping_basis.get("type")
            if basis_type not in ALLOWED_GROUPING_BASIS_TYPES:
                errors.append(
                    f"{family_id}: unsupported grouping_basis.type {basis_type!r}"
                )
            notes = grouping_basis.get("notes")
            if not isinstance(notes, str) or not notes.strip():
                errors.append(f"{family_id}: grouping_basis.notes must be non-blank")

        split_name = family.get("split")
        if split_name not in ALLOWED_SPLITS:
            errors.append(f"{family_id}: invalid split {split_name!r}")

        status = family.get("status")
        if status not in ALLOWED_FAMILY_STATUSES:
            errors.append(f"{family_id}: invalid status {status!r}")
        elif status == "needs_human_review":
            human_review.append(f"scenario family: {family_id}")

        previous_split = previous_assignments.get(family_id)
        if (
            previous_split is not None
            and status == "approved"
            and split_name in ALLOWED_SPLITS
            and split_name != previous_split
        ):
            errors.append(
                f"{family_id}: approved split assignment is immutable "
                f"({previous_split} -> {split_name}); use an explicit split migration"
            )

    incident_family_ids = {
        incident.get("scenario_family_id")
        for incident in incidents
        if isinstance(incident.get("scenario_family_id"), str)
    }
    registry_family_ids = set(families)

    missing = sorted(incident_family_ids - registry_family_ids)
    if missing:
        errors.append(f"incidents reference unregistered scenario families: {missing}")

    orphaned = sorted(registry_family_ids - incident_family_ids)
    if orphaned:
        errors.append(f"scenario-family registry entries have no incidents: {orphaned}")

    for incident in incidents:
        family_id = incident.get("scenario_family_id")
        family = families.get(family_id)
        if not isinstance(family, dict):
            continue
        if incident.get("component") != family.get("component"):
            errors.append(
                f"{incident.get('incident_id')}: component does not match {family_id}"
            )
        if incident.get("failure_mode") != family.get("failure_mode"):
            errors.append(
                f"{incident.get('incident_id')}: failure_mode does not match {family_id}"
            )

    if errors:
        raise PropagationError(
            "scenario-family registry validation failed:\n- " + "\n- ".join(errors)
        )
    return human_review


def _load_incidents(root: Path) -> list[dict[str, Any]]:
    path = root / "ground_truth/incidents.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise PropagationError(f"missing authored dataset: {path}") from exc
    if not isinstance(data, list):
        raise PropagationError("ground_truth/incidents.json must be a JSON array")
    return data


def _validate_incidents(
    incidents: list[dict[str, Any]],
    schema: dict[str, Any],
    taxonomy: dict[str, Any],
    require_evidence_from_report: bool,
) -> None:
    validator = Draft202012Validator(schema)
    errors: list[str] = []
    ids: set[str] = set()
    for index, incident in enumerate(incidents):
        label = incident.get("incident_id", f"index {index}")
        if label in ids:
            errors.append(f"{label}: duplicate incident_id")
        ids.add(label)
        for error in sorted(validator.iter_errors(incident), key=lambda item: list(item.path)):
            location = ".".join(str(part) for part in error.path) or "<root>"
            errors.append(f"{label}.{location}: {error.message}")
        if require_evidence_from_report and isinstance(incident.get("report"), str):
            report = incident["report"]
            for evidence in incident.get("evidence", []):
                if evidence not in report:
                    errors.append(f"{label}: evidence is not an exact report substring: {evidence!r}")
    if errors:
        raise PropagationError("ground-truth validation failed:\n- " + "\n- ".join(errors))


def _normalize_report(report: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[a-z0-9]+", report.lower()))


def _jaccard(left: Iterable[str], right: Iterable[str]) -> float:
    a, b = set(left), set(right)
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def _diversity_report(
    incidents: list[dict[str, Any]], dataset_spec: dict[str, Any]
) -> dict[str, Any]:
    policy = dataset_spec["diversity_policy"]
    threshold = float(policy["near_duplicate_threshold"])
    minimum_tokens = int(policy["minimum_report_tokens"])
    normalized: dict[str, tuple[str, ...]] = {}
    exact_groups: dict[tuple[str, ...], list[str]] = defaultdict(list)
    too_short: list[str] = []

    for incident in incidents:
        tokens = _normalize_report(incident["report"])
        normalized[incident["incident_id"]] = tokens
        exact_groups[tokens].append(incident["incident_id"])
        if len(tokens) < minimum_tokens:
            too_short.append(incident["incident_id"])

    exact_duplicates = [ids for ids in exact_groups.values() if len(ids) > 1]
    near_duplicates: list[dict[str, Any]] = []
    ids = sorted(normalized)
    for pos, left_id in enumerate(ids):
        for right_id in ids[pos + 1 :]:
            score = _jaccard(normalized[left_id], normalized[right_id])
            if score >= threshold and normalized[left_id] != normalized[right_id]:
                near_duplicates.append(
                    {"left": left_id, "right": right_id, "token_jaccard": round(score, 4)}
                )

    return {
        "metric": policy["near_duplicate_metric"],
        "threshold": threshold,
        "exact_duplicate_groups": exact_duplicates,
        "near_duplicate_pairs": near_duplicates,
        "reports_below_minimum_tokens": too_short,
        "passed": not exact_duplicates and not near_duplicates and not too_short,
    }


def _coverage_report(
    incidents: list[dict[str, Any]], dataset_spec: dict[str, Any]
) -> dict[str, Any]:
    grouped: dict[tuple[str, str], dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for incident in incidents:
        key = (incident["component"], incident["failure_mode"])
        grouped[key][incident["scenario_family_id"]].append(incident["incident_id"])

    matrix: list[dict[str, Any]] = []
    errors: list[str] = []
    for component, modes in dataset_spec["coverage"].items():
        for failure_mode, requirement in modes.items():
            families = grouped.get((component, failure_mode), {})
            expected_families = int(requirement["independent_scenarios"])
            expected_variants = int(requirement["narrative_variants_per_scenario"])
            variant_counts = {family: len(ids) for family, ids in sorted(families.items())}
            entry = {
                "component": component,
                "failure_mode": failure_mode,
                "required_independent_scenarios": expected_families,
                "actual_independent_scenarios": len(families),
                "required_variants_per_scenario": expected_variants,
                "actual_variants_by_family": variant_counts,
            }
            matrix.append(entry)
            if len(families) != expected_families:
                errors.append(
                    f"{component}/{failure_mode}: expected {expected_families} scenario families, got {len(families)}"
                )
            for family, count in variant_counts.items():
                if count != expected_variants:
                    errors.append(
                        f"{component}/{failure_mode}/{family}: expected {expected_variants} variants, got {count}"
                    )

    return {"matrix": matrix, "errors": errors, "passed": not errors}


def _build_splits(
    incidents: list[dict[str, Any]], scenario_families: dict[str, dict[str, Any]]
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, str]]:
    by_family: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for incident in incidents:
        by_family[incident["scenario_family_id"]].append(incident)

    family_to_split = {
        family_id: str(scenario_families[family_id]["split"])
        for family_id in sorted(by_family)
    }
    splits: dict[str, list[dict[str, Any]]] = {name: [] for name in ALLOWED_SPLITS}
    for family_id, family_incidents in sorted(by_family.items()):
        split_name = family_to_split[family_id]
        splits[split_name].extend(
            sorted(family_incidents, key=lambda item: item["incident_id"])
        )

    return splits, family_to_split


def _validate_no_family_leakage(
    splits: dict[str, list[dict[str, Any]]]
) -> None:
    family_locations: dict[str, set[str]] = defaultdict(set)
    for split_name, incidents in splits.items():
        for incident in incidents:
            family_locations[incident["scenario_family_id"]].add(split_name)
    leaks = {family: sorted(names) for family, names in family_locations.items() if len(names) > 1}
    if leaks:
        raise PropagationError(f"cross-split scenario-family leakage detected: {leaks}")


def _generate_scenario_reports(
    root: Path, incidents: list[dict[str, Any]], taxonomy: dict[str, Any]
) -> int:
    output_root = root / "generated/scenario-reports"
    if output_root.exists():
        shutil.rmtree(output_root)
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for incident in incidents:
        grouped[(incident["component"], incident["failure_mode"])].append(incident)

    count = 0
    for component, failure_mode in _taxonomy_combinations(taxonomy):
        rows = grouped.get((component, failure_mode), [])
        causes = Counter(item["probable_cause"] for item in rows)
        lines = [
            f"# Scenario Report: {component} / {failure_mode}",
            "",
            f"- Incident count: {len(rows)}",
            f"- Independent scenario families: {len({item['scenario_family_id'] for item in rows})}",
            f"- Probable-cause coverage: {', '.join(f'{cause} ({n})' for cause, n in sorted(causes.items()))}",
            "",
            "## Incidents",
            "",
        ]
        for incident in sorted(rows, key=lambda item: item["incident_id"]):
            lines.extend(
                [
                    f"### {incident['incident_id']} — {incident['scenario_family_id']}",
                    "",
                    incident["report"],
                    "",
                    f"- Severity / urgency: `{incident['severity']}` / `{incident['urgency']}`",
                    f"- Probable cause: `{incident['probable_cause']}`",
                    f"- Recommended action: {incident['recommended_action']}",
                    "",
                ]
            )
        _write_text(
            output_root / component / f"{failure_mode}.md",
            "\n".join(lines),
        )
        count += 1
    return count


def _parse_frontmatter(text: str, path: Path) -> tuple[dict[str, Any], str]:
    if not text.startswith("---\n"):
        raise PropagationError(f"{path}: missing YAML frontmatter")
    try:
        _, frontmatter_text, body = text.split("---", 2)
    except ValueError as exc:
        raise PropagationError(f"{path}: malformed YAML frontmatter") from exc
    data = yaml.safe_load(frontmatter_text)
    if not isinstance(data, dict):
        raise PropagationError(f"{path}: frontmatter must be a mapping")
    return data, body


def _ensure_and_validate_corpus(
    root: Path, specs: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[str]]:
    taxonomy = specs["taxonomy"]
    corpus_spec = specs["corpus"]
    template = corpus_spec["required_documents"]["template"]
    required_sections = corpus_spec["required_sections"]
    required_frontmatter = corpus_spec["required_frontmatter"]
    allowed_status = set(corpus_spec["allowed_status"])
    docs: list[dict[str, Any]] = []
    human_review: list[str] = []

    for component, failure_mode in _taxonomy_combinations(taxonomy):
        relative = Path(template.format(component=component, failure_mode=failure_mode))
        path = root / relative
        if not path.exists():
            scaffold = [
                "---",
                f"component: {component}",
                f"failure_mode: {failure_mode}",
                "status: needs_human_review",
                f"document_type: {corpus_spec['document_type']}",
                "---",
                "",
                f"# {component} / {failure_mode}",
                "",
            ]
            for section in required_sections:
                scaffold.extend([f"## {section}", "", "TODO: Author and review this section.", ""])
            _write_text(path, "\n".join(scaffold))

        text = path.read_text(encoding="utf-8")
        frontmatter, body = _parse_frontmatter(text, path)
        errors: list[str] = []
        for key in required_frontmatter:
            if key not in frontmatter:
                errors.append(f"missing frontmatter field {key}")
        if frontmatter.get("component") != component:
            errors.append("frontmatter component does not match path")
        if frontmatter.get("failure_mode") != failure_mode:
            errors.append("frontmatter failure_mode does not match path")
        if frontmatter.get("status") not in allowed_status:
            errors.append(f"invalid status {frontmatter.get('status')!r}")
        for section in required_sections:
            if f"## {section}" not in body:
                errors.append(f"missing section {section}")
        if frontmatter.get("status") == "approved" and "TODO:" in body:
            errors.append("approved document contains TODO")
        if errors:
            raise PropagationError(f"{relative}: " + "; ".join(errors))

        if frontmatter["status"] == "needs_human_review":
            human_review.append(f"corpus document: {relative}")
        docs.append(
            {
                "path": relative.as_posix(),
                "component": component,
                "failure_mode": failure_mode,
                "status": frontmatter["status"],
                "sha256": _file_hash(path),
            }
        )
    return docs, human_review


def _generate_prompt_taxonomy(specs: dict[str, Any], fingerprints: dict[str, str]) -> str:
    taxonomy = specs["taxonomy"]
    contract = specs["contract"]
    lines = [
        "# Generated Prompt Taxonomy",
        "",
        f"Taxonomy fingerprint: `{fingerprints['taxonomy']}`",
        f"Contract fingerprint: `{fingerprints['contract']}`",
        "",
        "This file is generated. Do not hand edit.",
        "",
        "## Controlled vocabulary",
        "",
    ]
    for component, component_spec in sorted(taxonomy["components"].items()):
        lines.extend([f"### `{component}`", "", component_spec["description"], ""])
        for failure_mode, mode_spec in sorted(component_spec["failure_modes"].items()):
            lines.extend(
                [
                    f"- `{failure_mode}` — {mode_spec['description']}",
                    f"  - probable causes: {', '.join(f'`{c}`' for c in mode_spec['probable_causes'])}, `unknown`",
                    f"  - allowed severities: {', '.join(f'`{s}`' for s in mode_spec['allowed_severities'])}",
                ]
            )
        lines.append("")
    lines.extend(["## Contract rules", ""])
    for rule in contract["rules"]:
        lines.append(f"- `{rule['id']}`: when `{rule['when']}`, require `{json.dumps(rule['require'], sort_keys=True)}`.")
    lines.extend(
        [
            "",
            "## Evidence rule",
            "",
            "Every evidence item must be copied exactly from the incident report. Paraphrases are invalid.",
        ]
    )
    return "\n".join(lines)


def _generate_fixtures(
    root: Path,
    incidents: list[dict[str, Any]],
    injected_fields: list[str],
    contract_fp: str,
) -> int:
    output_root = root / "generated/evaluation-fixtures"
    if output_root.exists():
        shutil.rmtree(output_root)
    for incident in incidents:
        fixture = {
            "contract_fingerprint": contract_fp,
            "input": {field: incident[field] for field in injected_fields},
            "expected_model_output": {
                key: value for key, value in incident.items() if key not in injected_fields
            },
        }
        _write_json(output_root / f"{incident['incident_id']}.json", fixture)
    return len(incidents)


def _validate_runtime_compatibility(root: Path, incident: dict[str, Any]) -> None:
    importlib.invalidate_caches()
    if str(root / "src") not in sys.path:
        sys.path.insert(0, str(root / "src"))
    runtime = importlib.import_module("cdii.runtime")
    payload = {
        key: value
        for key, value in incident.items()
        if key not in {"incident_id", "report"}
    }
    parsed = runtime.parse_prediction(
        payload,
        incident_id=incident["incident_id"],
        report=incident["report"],
        root=root,
    )
    if parsed != incident:
        raise PropagationError("runtime parser compatibility regression: reconstructed incident differs")
    api_doc = runtime.api_contract_document(root)
    manifest = runtime.load_compatibility_manifest(root)
    if api_doc["contract_fingerprint"] != manifest["contract_fingerprint"]:
        raise PropagationError("API contract identity does not match compatibility manifest")


def _snapshot(specs: dict[str, Any], fingerprints: dict[str, str]) -> dict[str, Any]:
    taxonomy_map = {
        component: sorted(component_spec["failure_modes"])
        for component, component_spec in sorted(specs["taxonomy"]["components"].items())
    }
    return {
        "spec_fingerprints": fingerprints,
        "taxonomy": taxonomy_map,
        "dataset_coverage": specs["dataset"]["coverage"],
        "versions": specs["versions"]["versions"],
    }


def _change_impact(previous: dict[str, Any] | None, current: dict[str, Any], specs: dict[str, Any]) -> dict[str, Any]:
    if previous is None:
        changes = {"baseline_created": True}
    else:
        old_components = previous.get("taxonomy", {})
        new_components = current.get("taxonomy", {})
        added_components = sorted(set(new_components) - set(old_components))
        removed_components = sorted(set(old_components) - set(new_components))
        added_modes: list[str] = []
        removed_modes: list[str] = []
        for component in sorted(set(old_components) | set(new_components)):
            old_modes = set(old_components.get(component, []))
            new_modes = set(new_components.get(component, []))
            added_modes.extend(f"{component}/{mode}" for mode in sorted(new_modes - old_modes))
            removed_modes.extend(f"{component}/{mode}" for mode in sorted(old_modes - new_modes))
        changes = {
            "baseline_created": False,
            "added_components": added_components,
            "removed_components": removed_components,
            "added_failure_modes": added_modes,
            "removed_failure_modes": removed_modes,
            "dataset_plan_changed": previous.get("dataset_coverage") != current.get("dataset_coverage"),
            "version_changes": {
                key: {"from": previous.get("versions", {}).get(key), "to": value}
                for key, value in current.get("versions", {}).items()
                if previous.get("versions", {}).get(key) != value
            },
        }

    model = specs["versions"].get("model_artifacts", {}).get("lora_adapter", {})
    stale_reasons: list[str] = []
    if model.get("status") != "current":
        stale_reasons.append(f"status is {model.get('status', 'missing')}")
    if model.get("based_on_contract_fingerprint") != current["spec_fingerprints"]["contract"]:
        stale_reasons.append("contract fingerprint mismatch")
    if model.get("based_on_taxonomy_fingerprint") != current["spec_fingerprints"]["taxonomy"]:
        stale_reasons.append("taxonomy fingerprint mismatch")

    return {
        "changes": changes,
        "required_follow_up": {
            "dataset_review": bool(
                changes.get("added_components")
                or changes.get("removed_components")
                or changes.get("added_failure_modes")
                or changes.get("removed_failure_modes")
                or changes.get("dataset_plan_changed")
            ),
            "corpus_review": bool(
                changes.get("added_components")
                or changes.get("removed_components")
                or changes.get("added_failure_modes")
                or changes.get("removed_failure_modes")
            ),
            "model_artifacts": {
                "lora_adapter_stale": bool(stale_reasons),
                "reasons": stale_reasons,
            },
        },
    }


def _change_impact_markdown(impact: dict[str, Any]) -> str:
    changes = impact["changes"]
    lines = ["# Change Impact Report", ""]
    if changes.get("baseline_created"):
        lines.extend(["Initial canonical baseline recorded.", ""])
    else:
        lines.extend(
            [
                f"- Added components: {changes.get('added_components', [])}",
                f"- Removed components: {changes.get('removed_components', [])}",
                f"- Added failure modes: {changes.get('added_failure_modes', [])}",
                f"- Removed failure modes: {changes.get('removed_failure_modes', [])}",
                f"- Dataset plan changed: {changes.get('dataset_plan_changed', False)}",
                f"- Version changes: {json.dumps(changes.get('version_changes', {}), sort_keys=True)}",
                "",
            ]
        )
    follow = impact["required_follow_up"]
    lines.extend(
        [
            "## Required follow-up",
            "",
            f"- Dataset review required: {follow['dataset_review']}",
            f"- Corpus review required: {follow['corpus_review']}",
            f"- LoRA adapter stale: {follow['model_artifacts']['lora_adapter_stale']}",
        ]
    )
    for reason in follow["model_artifacts"]["reasons"]:
        lines.append(f"  - {reason}")
    return "\n".join(lines)


def _artifact_manifest(
    root: Path,
    fingerprints: dict[str, str],
) -> dict[str, Any]:
    generated_root = root / "generated"
    excluded_roots = {
        generated_root / "migration",
    }

    artifacts = []

    for path in sorted(generated_root.rglob("*")):
        if not path.is_file():
            continue

        if path.name == "artifact-manifest.json":
            continue

        if any(path.is_relative_to(excluded) for excluded in excluded_roots):
            continue

        artifacts.append(
            {
                "path": path.relative_to(root).as_posix(),
                "sha256": _file_hash(path),
                "bytes": path.stat().st_size,
            }
        )

    return {
        "spec_fingerprints": fingerprints,
        "artifacts": artifacts,
    }

def _write_split_artifacts(
    root: Path,
    splits: dict[str, list[dict[str, Any]]],
    family_to_split: dict[str, str],
    dataset_spec: dict[str, Any],
    registry_version: str,
    registry_sha256: str,
) -> None:
    output = root / "generated/splits"
    if output.exists():
        shutil.rmtree(output)
    for split_name, records in splits.items():
        _write_json(output / f"{split_name}.json", records)

    record_counts = {name: len(records) for name, records in splits.items()}
    family_counts = {
        name: sum(1 for split in family_to_split.values() if split == name)
        for name in ALLOWED_SPLITS
    }
    record_total = sum(record_counts.values())
    family_total = sum(family_counts.values())

    _write_json(
        output / "split-manifest.json",
        {
            "dataset_version": dataset_spec["dataset_version"],
            "unit": dataset_spec["split_policy"]["unit"],
            "assignment_source": dataset_spec["split_policy"]["assignment_source"],
            "registry_version": registry_version,
            "registry_sha256": registry_sha256,
            "target_ratios": dataset_spec["split_policy"]["target_ratios"],
            "family_to_split": dict(sorted(family_to_split.items())),
            "counts": record_counts,
            "family_counts": family_counts,
            "actual_record_ratios": {
                name: round(count / record_total, 6) if record_total else 0.0
                for name, count in record_counts.items()
            },
            "actual_family_ratios": {
                name: round(count / family_total, 6) if family_total else 0.0
                for name, count in family_counts.items()
            },
            "cross_split_family_leaks": 0,
        },
    )


def propagate(root: Path) -> PropagationSummary:
    root = root.resolve()
    generated = root / "generated"
    generated.mkdir(parents=True, exist_ok=True)

    previous_snapshot_path = generated / "state/spec-snapshot.json"
    previous_snapshot = (
        json.loads(previous_snapshot_path.read_text(encoding="utf-8"))
        if previous_snapshot_path.exists()
        else None
    )

    specs = _load_specs(root)
    _validate_specs(specs)
    fingerprints = {name: _fingerprint(value) for name, value in specs.items()}

    schema = _generate_schema(specs, fingerprints)
    _write_json(generated / "incident.schema.json", schema)
    _write_text(
        root / "src/cdii/generated_models.py",
        _generate_models_text(specs, fingerprints["contract"]),
    )
    _write_json(
        generated / "taxonomy.json",
        {
            "taxonomy_version": specs["taxonomy"]["taxonomy_version"],
            "taxonomy_fingerprint": fingerprints["taxonomy"],
            "components": specs["taxonomy"]["components"],
            "severity": specs["taxonomy"]["severity"],
            "urgency": specs["taxonomy"]["urgency"],
            "reserved_values": specs["taxonomy"]["reserved_values"],
        },
    )
    _write_json(
        generated / "dataset-requirements.json",
        {
            "dataset_version": specs["dataset"]["dataset_version"],
            "dataset_plan_fingerprint": fingerprints["dataset"],
            "coverage": specs["dataset"]["coverage"],
            "split_policy": specs["dataset"]["split_policy"],
            "diversity_policy": specs["dataset"]["diversity_policy"],
        },
    )
    _write_text(
        generated / "prompt-taxonomy.md",
        _generate_prompt_taxonomy(specs, fingerprints),
    )

    incidents = _load_incidents(root)
    _validate_incidents(
        incidents,
        schema,
        specs["taxonomy"],
        bool(specs["system"]["policies"]["require_evidence_from_report"]),
    )
    registry_version, scenario_families = _load_scenario_families(root)
    scenario_family_human_review = _validate_scenario_families(
        scenario_families,
        incidents,
        specs["taxonomy"],
        _previous_family_to_split(root),
    )

    coverage = _coverage_report(incidents, specs["dataset"])
    _write_json(generated / "coverage-report.json", coverage)
    if not coverage["passed"] and specs["system"]["policies"]["fail_on_missing_dataset_coverage"]:
        raise PropagationError("dataset coverage validation failed:\n- " + "\n- ".join(coverage["errors"]))

    diversity = _diversity_report(incidents, specs["dataset"])
    _write_json(generated / "diversity-report.json", diversity)
    if not diversity["passed"]:
        problems = []
        if diversity["exact_duplicate_groups"]:
            problems.append(f"exact duplicates: {diversity['exact_duplicate_groups']}")
        if diversity["near_duplicate_pairs"]:
            problems.append(f"near duplicates: {diversity['near_duplicate_pairs']}")
        if diversity["reports_below_minimum_tokens"]:
            problems.append(f"reports below minimum tokens: {diversity['reports_below_minimum_tokens']}")
        raise PropagationError("dataset diversity validation failed:\n- " + "\n- ".join(problems))

    splits, family_to_split = _build_splits(incidents, scenario_families)
    _validate_no_family_leakage(splits)
    registry_path = root / "ground_truth/scenario-families.yaml"
    _write_split_artifacts(
        root,
        splits,
        family_to_split,
        specs["dataset"],
        registry_version,
        _file_hash(registry_path),
    )

    scenario_report_count = _generate_scenario_reports(root, incidents, specs["taxonomy"])
    corpus_docs, corpus_human_review = _ensure_and_validate_corpus(root, specs)
    _write_json(
        generated / "corpus-manifest.json",
        {
            "corpus_version": specs["corpus"]["corpus_version"],
            "corpus_spec_fingerprint": fingerprints["corpus"],
            "documents": corpus_docs,
        },
    )

    compatibility_manifest = {
        "contract_fingerprint": fingerprints["contract"],
        "taxonomy_fingerprint": fingerprints["taxonomy"],
        "schema_sha256": _file_hash(generated / "incident.schema.json"),
        "runtime": specs["system"]["runtime"],
        "versions": specs["versions"]["versions"],
    }
    _write_json(generated / "compatibility-manifest.json", compatibility_manifest)

    fixture_count = _generate_fixtures(
        root,
        incidents,
        specs["system"]["runtime"]["injected_fields"],
        fingerprints["contract"],
    )
    _validate_runtime_compatibility(root, incidents[0])

    current_snapshot = _snapshot(specs, fingerprints)
    impact = _change_impact(previous_snapshot, current_snapshot, specs)
    _write_json(generated / "change-impact-report.json", impact)
    _write_text(generated / "change-impact-report.md", _change_impact_markdown(impact))
    _write_json(previous_snapshot_path, current_snapshot)

    human_review = list(scenario_family_human_review) + list(corpus_human_review)
    if impact["required_follow_up"]["model_artifacts"]["lora_adapter_stale"]:
        human_review.append("LoRA adapter is stale or not yet trained")

    _write_json(generated / "artifact-manifest.json", _artifact_manifest(root, fingerprints))

    summary = PropagationSummary(
        incidents=len(incidents),
        combinations=len(_taxonomy_combinations(specs["taxonomy"])),
        scenario_reports=scenario_report_count,
        fixtures=fixture_count,
        split_counts={name: len(records) for name, records in splits.items()},
        human_review=tuple(human_review),
    )

    print("Propagation result")
    print()
    print("Generated:")
    print("  incident.schema.json")
    print("  taxonomy.json")
    print(f"  {summary.scenario_reports} scenario reports")
    print(f"  {summary.fixtures} evaluation fixtures")
    print()
    print("Validated:")
    print(f"  {summary.incidents} ground-truth incidents")
    print(f"  {summary.combinations} component/failure-mode combinations")
    print("  0 cross-split family leaks")
    print(
        "  split counts: "
        + ", ".join(f"{name}={count}" for name, count in summary.split_counts.items())
    )
    print()
    print("Human review required:")
    if summary.human_review:
        for item in summary.human_review:
            print(f"  {item}")
    else:
        print("  none")
    return summary


def validate_only(root: Path) -> PropagationSummary:
    return propagate(root)
