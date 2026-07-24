from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from jsonschema import Draft202012Validator


class MigrationAssessmentError(RuntimeError):
    """Raised when quarantined migration material cannot be assessed safely."""


@dataclass(frozen=True, slots=True)
class AssessmentSummary:
    records: int
    contract_valid: int
    exact_taxonomy_pair: int
    evidence_valid: int
    candidate_groups: int
    ready_for_human_review: int
    output_dir: Path


@dataclass(frozen=True, slots=True)
class AssessmentContext:
    project_root: Path
    input_path: Path
    output_dir: Path
    schema: dict[str, Any]
    taxonomy: dict[str, Any]
    dataset_requirements: dict[str, Any]


_GENERIC_ID_KEYS = {
    "scenario_family_id",
    "lineage_group_id",
    "split_group_id",
    "scenario_id",
    "source_scenario_id",
    "base_scenario_id",
    "template_id",
    "family_id",
}


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise MigrationAssessmentError(f"missing required file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise MigrationAssessmentError(f"invalid JSON in {path}: {exc}") from exc


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _normalize_tokens(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[a-z0-9]+", text.lower()))


def _jaccard(left: Iterable[str], right: Iterable[str]) -> float:
    a, b = set(left), set(right)
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def _connected_components(nodes: list[str], edges: list[tuple[str, str]]) -> list[list[str]]:
    graph: dict[str, set[str]] = {node: set() for node in nodes}
    for left, right in edges:
        graph[left].add(right)
        graph[right].add(left)

    visited: set[str] = set()
    components: list[list[str]] = []
    for node in sorted(nodes):
        if node in visited:
            continue
        stack = [node]
        component: list[str] = []
        while stack:
            current = stack.pop()
            if current in visited:
                continue
            visited.add(current)
            component.append(current)
            stack.extend(sorted(graph[current] - visited, reverse=True))
        components.append(sorted(component))
    return components


def _taxonomy_maps(taxonomy: dict[str, Any]) -> tuple[set[str], dict[str, set[str]], dict[tuple[str, str], set[str]], set[str]]:
    components = set(taxonomy.get("components", {}))
    modes_by_component: dict[str, set[str]] = {}
    causes_by_pair: dict[tuple[str, str], set[str]] = {}
    all_modes: set[str] = set()

    for component, component_spec in taxonomy.get("components", {}).items():
        failure_modes = component_spec.get("failure_modes", {})
        modes_by_component[component] = set(failure_modes)
        all_modes.update(failure_modes)
        for failure_mode, mode_spec in failure_modes.items():
            causes_by_pair[(component, failure_mode)] = set(mode_spec.get("probable_causes", [])) | {"unknown"}

    return components, modes_by_component, causes_by_pair, all_modes


def _load_context(project_root: Path, input_path: Path, output_dir: Path) -> AssessmentContext:
    project_root = project_root.resolve()
    input_path = input_path.resolve()
    output_dir = output_dir.resolve()

    schema = _read_json(project_root / "generated/incident.schema.json")
    taxonomy = _read_json(project_root / "generated/taxonomy.json")
    dataset_requirements = _read_json(project_root / "generated/dataset-requirements.json")

    if not isinstance(schema, dict):
        raise MigrationAssessmentError("generated incident schema must be a JSON object")
    if not isinstance(taxonomy, dict):
        raise MigrationAssessmentError("generated taxonomy must be a JSON object")
    if not isinstance(dataset_requirements, dict):
        raise MigrationAssessmentError("generated dataset requirements must be a JSON object")

    return AssessmentContext(
        project_root=project_root,
        input_path=input_path,
        output_dir=output_dir,
        schema=schema,
        taxonomy=taxonomy,
        dataset_requirements=dataset_requirements,
    )


def _load_quarantine(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    document = _read_json(path)
    if not isinstance(document, dict):
        raise MigrationAssessmentError("quarantine input must be a JSON object")
    if document.get("migration_status") != "unapproved":
        raise MigrationAssessmentError("quarantine input must have migration_status='unapproved'")

    records = document.get("records")
    if not isinstance(records, list):
        raise MigrationAssessmentError("quarantine input records must be a JSON array")
    if document.get("record_count") != len(records):
        raise MigrationAssessmentError(
            f"quarantine record_count={document.get('record_count')} does not match actual records={len(records)}"
        )

    normalized: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, wrapper in enumerate(records):
        if not isinstance(wrapper, dict):
            raise MigrationAssessmentError(f"quarantine record {index} must be an object")
        annotation = wrapper.get("annotation")
        if not isinstance(annotation, dict):
            raise MigrationAssessmentError(f"quarantine record {index} has no annotation object")
        incident_id = annotation.get("incident_id")
        if not isinstance(incident_id, str) or not incident_id.strip():
            raise MigrationAssessmentError(f"quarantine record {index} has no valid incident_id")
        if incident_id in seen_ids:
            raise MigrationAssessmentError(f"duplicate quarantine incident_id: {incident_id}")
        seen_ids.add(incident_id)
        normalized.append(
            {
                "incident_id": incident_id,
                "annotation": annotation,
                "migration_review": wrapper.get("migration_review", {}),
                "provenance": wrapper.get("provenance", {}),
                "input_index": index,
            }
        )
    return document, normalized


def _contract_report(records: list[dict[str, Any]], schema: dict[str, Any]) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    validator = Draft202012Validator(schema)
    results: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    field_presence: Counter[str] = Counter()
    error_keywords: Counter[str] = Counter()

    for record in records:
        annotation = record["annotation"]
        for field in annotation:
            field_presence[field] += 1

        errors = []
        for error in sorted(validator.iter_errors(annotation), key=lambda item: (list(item.path), item.message)):
            path = ".".join(str(part) for part in error.path) or "<root>"
            errors.append(
                {
                    "path": path,
                    "validator": error.validator,
                    "message": error.message,
                }
            )
            error_keywords[str(error.validator)] += 1

        result = {
            "incident_id": record["incident_id"],
            "valid": not errors,
            "error_count": len(errors),
            "errors": errors,
        }
        results.append(result)
        by_id[record["incident_id"]] = result

    valid_count = sum(1 for item in results if item["valid"])
    return (
        {
            "record_count": len(records),
            "valid_records": valid_count,
            "invalid_records": len(records) - valid_count,
            "field_presence_counts": dict(sorted(field_presence.items())),
            "validator_error_counts": dict(sorted(error_keywords.items())),
            "records": results,
        },
        by_id,
    )


def _classify_taxonomy(
    annotation: dict[str, Any],
    components: set[str],
    modes_by_component: dict[str, set[str]],
    causes_by_pair: dict[tuple[str, str], set[str]],
    all_modes: set[str],
) -> dict[str, Any]:
    component = annotation.get("component")
    failure_mode = annotation.get("failure_mode")
    probable_cause = annotation.get("probable_cause")

    component_known = isinstance(component, str) and component in components
    exact_pair = component_known and isinstance(failure_mode, str) and failure_mode in modes_by_component.get(component, set())
    failure_mode_known_elsewhere = isinstance(failure_mode, str) and failure_mode in all_modes and not exact_pair
    probable_cause_valid = exact_pair and isinstance(probable_cause, str) and probable_cause in causes_by_pair[(component, failure_mode)]

    if exact_pair and probable_cause_valid:
        status = "exact_pair_and_cause"
    elif exact_pair:
        status = "exact_pair_cause_requires_mapping"
    elif not component_known:
        status = "component_requires_mapping"
    elif failure_mode_known_elsewhere:
        status = "failure_mode_exists_under_other_component"
    else:
        status = "failure_mode_requires_mapping"

    return {
        "component": component,
        "failure_mode": failure_mode,
        "probable_cause": probable_cause,
        "component_known": component_known,
        "exact_component_failure_mode_pair": exact_pair,
        "failure_mode_known_elsewhere": failure_mode_known_elsewhere,
        "probable_cause_valid_for_pair": probable_cause_valid,
        "status": status,
    }


def _taxonomy_report(records: list[dict[str, Any]], taxonomy: dict[str, Any]) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    components, modes_by_component, causes_by_pair, all_modes = _taxonomy_maps(taxonomy)
    results: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    status_counts: Counter[str] = Counter()
    pair_counts: Counter[str] = Counter()
    component_counts: Counter[str] = Counter()

    for record in records:
        classification = _classify_taxonomy(
            record["annotation"], components, modes_by_component, causes_by_pair, all_modes
        )
        classification["incident_id"] = record["incident_id"]
        results.append(classification)
        by_id[record["incident_id"]] = classification
        status_counts[classification["status"]] += 1
        component_counts[str(classification["component"])] += 1
        pair_counts[f"{classification['component']}/{classification['failure_mode']}"] += 1

    exact_pairs = sum(1 for item in results if item["exact_component_failure_mode_pair"])
    exact_pair_and_cause = sum(1 for item in results if item["status"] == "exact_pair_and_cause")

    return (
        {
            "record_count": len(records),
            "exact_component_failure_mode_pairs": exact_pairs,
            "exact_pair_and_probable_cause": exact_pair_and_cause,
            "records_requiring_taxonomy_decision": len(records) - exact_pair_and_cause,
            "status_counts": dict(sorted(status_counts.items())),
            "source_component_counts": dict(sorted(component_counts.items())),
            "source_pair_counts": dict(sorted(pair_counts.items())),
            "current_taxonomy_components": sorted(components),
            "records": results,
        },
        by_id,
    )


def _evidence_report(records: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    results: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}

    for record in records:
        annotation = record["annotation"]
        report = annotation.get("report")
        evidence = annotation.get("evidence")
        errors: list[dict[str, Any]] = []

        if not isinstance(report, str) or not report.strip():
            errors.append({"type": "invalid_report", "message": "report must be a non-blank string"})
        if not isinstance(evidence, list) or not evidence:
            errors.append({"type": "invalid_evidence", "message": "evidence must be a non-empty array"})
        else:
            for index, item in enumerate(evidence):
                if not isinstance(item, str) or not item.strip():
                    errors.append(
                        {
                            "type": "blank_evidence",
                            "evidence_index": index,
                            "message": "evidence item must be a non-blank string",
                        }
                    )
                elif isinstance(report, str) and item not in report:
                    errors.append(
                        {
                            "type": "not_exact_substring",
                            "evidence_index": index,
                            "evidence": item,
                            "message": "evidence is not an exact substring of report",
                        }
                    )

        result = {
            "incident_id": record["incident_id"],
            "valid": not errors,
            "error_count": len(errors),
            "errors": errors,
        }
        results.append(result)
        by_id[record["incident_id"]] = result

    valid_count = sum(1 for item in results if item["valid"])
    return (
        {
            "record_count": len(records),
            "valid_records": valid_count,
            "invalid_records": len(records) - valid_count,
            "records": results,
        },
        by_id,
    )


def _duplicate_report(records: list[dict[str, Any]], threshold: float) -> dict[str, Any]:
    tokens_by_id: dict[str, tuple[str, ...]] = {}
    normalized_text_groups: dict[tuple[str, ...], list[str]] = defaultdict(list)

    for record in records:
        report = record["annotation"].get("report", "")
        tokens = _normalize_tokens(report if isinstance(report, str) else "")
        tokens_by_id[record["incident_id"]] = tokens
        normalized_text_groups[tokens].append(record["incident_id"])

    exact_groups = [sorted(ids) for ids in normalized_text_groups.values() if len(ids) > 1]
    near_pairs: list[dict[str, Any]] = []
    edges: list[tuple[str, str]] = []
    ids = sorted(tokens_by_id)

    for position, left_id in enumerate(ids):
        for right_id in ids[position + 1 :]:
            if tokens_by_id[left_id] == tokens_by_id[right_id]:
                continue
            score = _jaccard(tokens_by_id[left_id], tokens_by_id[right_id])
            if score >= threshold:
                near_pairs.append(
                    {
                        "left": left_id,
                        "right": right_id,
                        "token_jaccard": round(score, 6),
                    }
                )
                edges.append((left_id, right_id))

    involved = sorted({item for edge in edges for item in edge})
    clusters = [component for component in _connected_components(involved, edges) if len(component) > 1]

    return {
        "metric": "token_jaccard",
        "threshold": threshold,
        "exact_duplicate_groups": exact_groups,
        "near_duplicate_pairs": near_pairs,
        "near_duplicate_clusters": clusters,
        "records_in_near_duplicate_clusters": sum(len(cluster) for cluster in clusters),
    }


def _walk_id_hints(value: Any, prefix: str = "") -> list[dict[str, str]]:
    hints: list[dict[str, str]] = []
    if isinstance(value, dict):
        for key, child in value.items():
            path = f"{prefix}.{key}" if prefix else key
            normalized_key = key.lower()
            if normalized_key in _GENERIC_ID_KEYS or (
                "id" in normalized_key and any(term in normalized_key for term in ("scenario", "family", "template", "source"))
            ):
                if isinstance(child, (str, int, float)):
                    hints.append({"path": path, "value": str(child)})
            hints.extend(_walk_id_hints(child, path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            hints.extend(_walk_id_hints(child, f"{prefix}[{index}]"))
    return hints


def _lineage_report(records: list[dict[str, Any]], quarantine_document: dict[str, Any]) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    results: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    changed_ids: list[str] = []
    hint_counts: Counter[str] = Counter()

    for record in records:
        provenance = record.get("provenance") if isinstance(record.get("provenance"), dict) else {}
        lineage_sources = provenance.get("lineage_sources", [])
        if not isinstance(lineage_sources, list):
            lineage_sources = []

        sources: list[dict[str, Any]] = []
        explicit_hints: list[dict[str, str]] = []
        changed = False
        for source in lineage_sources:
            if not isinstance(source, dict):
                continue
            match = source.get("annotation_matches_primary")
            if match is False:
                changed = True
            hints = _walk_id_hints(source.get("generation_metadata")) + _walk_id_hints(source.get("review"))
            explicit_hints.extend(hints)
            for hint in hints:
                hint_counts[hint["path"]] += 1
            sources.append(
                {
                    "source_file": source.get("source_file"),
                    "annotation_matches_primary": match,
                    "generation_metadata_present": source.get("generation_metadata") is not None,
                    "review_present": source.get("review") is not None,
                    "grouping_hints": hints,
                }
            )

        if changed:
            changed_ids.append(record["incident_id"])

        result = {
            "incident_id": record["incident_id"],
            "primary_annotation_changed_from_any_lineage_source": changed,
            "lineage_source_count": len(sources),
            "grouping_hints": explicit_hints,
            "sources": sources,
        }
        results.append(result)
        by_id[record["incident_id"]] = result

    return (
        {
            "record_count": len(records),
            "primary_annotations_changed_during_review": len(changed_ids),
            "changed_incident_ids": sorted(changed_ids),
            "grouping_hint_path_counts": dict(sorted(hint_counts.items())),
            "importer_lineage_summary": quarantine_document.get("lineage_summary", []),
            "records": results,
        },
        by_id,
    )


def _signature_value(annotation: dict[str, Any]) -> dict[str, Any]:
    return {
        "component": annotation.get("component"),
        "failure_mode": annotation.get("failure_mode"),
        "severity": annotation.get("severity"),
        "urgency": annotation.get("urgency"),
        "probable_cause": annotation.get("probable_cause"),
        "recommended_action": annotation.get("recommended_action"),
    }


def _scenario_family_report(
    records: list[dict[str, Any]],
    lineage_by_id: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, str]]:
    explicit_groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    signature_groups: dict[str, list[str]] = defaultdict(list)
    annotations_by_id = {record["incident_id"]: record["annotation"] for record in records}

    for record in records:
        incident_id = record["incident_id"]
        hints = lineage_by_id[incident_id].get("grouping_hints", [])
        for hint in hints:
            explicit_groups[(hint["path"], hint["value"])].append(incident_id)
        signature_groups[_canonical_hash(_signature_value(record["annotation"]))].append(incident_id)

    candidates: list[dict[str, Any]] = []
    assigned_group: dict[str, str] = {}

    # Explicit metadata hints are strongest, but still require human approval.
    used_memberships: set[tuple[str, ...]] = set()
    for (hint_path, hint_value), incident_ids in sorted(explicit_groups.items()):
        members = tuple(sorted(set(incident_ids)))
        if len(members) < 2 or members in used_memberships:
            continue
        group_id = f"MIG-HINT-{_canonical_hash([hint_path, hint_value])[:12].upper()}"
        candidates.append(
            {
                "candidate_group_id": group_id,
                "basis": "shared_lineage_metadata_hint",
                "hint_path": hint_path,
                "hint_value": hint_value,
                "incident_ids": list(members),
                "record_count": len(members),
                "requires_human_review": True,
            }
        )
        used_memberships.add(members)
        for incident_id in members:
            assigned_group.setdefault(incident_id, group_id)

    # Shared annotation signatures identify likely synthetic narrative families.
    for signature_hash, incident_ids in sorted(signature_groups.items()):
        members = tuple(sorted(incident_ids))
        if len(members) < 2 or members in used_memberships:
            continue
        group_id = f"MIG-SIG-{signature_hash[:12].upper()}"
        pair_scores: list[float] = []
        for position, left_id in enumerate(members):
            left_tokens = _normalize_tokens(str(annotations_by_id[left_id].get("report", "")))
            for right_id in members[position + 1 :]:
                right_tokens = _normalize_tokens(str(annotations_by_id[right_id].get("report", "")))
                pair_scores.append(_jaccard(left_tokens, right_tokens))
        candidates.append(
            {
                "candidate_group_id": group_id,
                "basis": "shared_annotation_signature",
                "signature": _signature_value(annotations_by_id[members[0]]),
                "incident_ids": list(members),
                "record_count": len(members),
                "minimum_pairwise_report_jaccard": round(min(pair_scores), 6) if pair_scores else 1.0,
                "maximum_pairwise_report_jaccard": round(max(pair_scores), 6) if pair_scores else 1.0,
                "requires_human_review": True,
            }
        )
        used_memberships.add(members)
        for incident_id in members:
            assigned_group.setdefault(incident_id, group_id)

    singleton_ids = sorted(set(annotations_by_id) - set(assigned_group))
    for incident_id in singleton_ids:
        group_id = f"MIG-SINGLE-{_canonical_hash(incident_id)[:12].upper()}"
        assigned_group[incident_id] = group_id

    return (
        {
            "record_count": len(records),
            "candidate_multi_record_groups": len(candidates),
            "records_in_candidate_multi_record_groups": len(set(assigned_group) - set(singleton_ids)),
            "singleton_records": len(singleton_ids),
            "warning": (
                "Candidate groups are conservative review aids, not approved scenario-family assignments. "
                "A human must confirm shared real-world or generation lineage before admission."
            ),
            "candidate_groups": candidates,
            "singleton_incident_ids": singleton_ids,
        },
        assigned_group,
    )


def _admission_report(
    records: list[dict[str, Any]],
    contract_by_id: dict[str, dict[str, Any]],
    taxonomy_by_id: dict[str, dict[str, Any]],
    evidence_by_id: dict[str, dict[str, Any]],
    lineage_by_id: dict[str, dict[str, Any]],
    candidate_group_by_id: dict[str, str],
) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    status_counts: Counter[str] = Counter()

    for record in records:
        incident_id = record["incident_id"]
        annotation = record["annotation"]
        blockers: list[str] = []
        review_items: list[str] = []

        taxonomy = taxonomy_by_id[incident_id]
        if not taxonomy["exact_component_failure_mode_pair"]:
            blockers.append("taxonomy_pair_not_in_current_v2_taxonomy")
        elif not taxonomy["probable_cause_valid_for_pair"]:
            blockers.append("probable_cause_not_valid_for_current_taxonomy_pair")

        if not evidence_by_id[incident_id]["valid"]:
            blockers.append("evidence_not_exactly_grounded_in_report")

        contract_errors = contract_by_id[incident_id]["errors"]
        non_migration_contract_errors = []
        for error in contract_errors:
            message = error["message"]
            path = error["path"]
            is_expected_migration_gap = (
                (error["validator"] == "required" and "scenario_family_id" in message)
                or (path == "incident_id" and error["validator"] == "pattern")
                or (error["validator"] == "additionalProperties" and "schema_version" in message)
            )
            if not is_expected_migration_gap:
                non_migration_contract_errors.append(error)

        if non_migration_contract_errors:
            blockers.append("nontrivial_v2_contract_errors")

        review_items.extend(
            [
                "assign_or_confirm_v2_incident_id",
                "approve_scenario_family_membership",
                "approve_target_split",
                "review_operational_recommendation_and_safety",
            ]
        )
        if lineage_by_id[incident_id]["primary_annotation_changed_from_any_lineage_source"]:
            review_items.append("review_documented_annotation_change")

        if blockers:
            status = "blocked"
        else:
            status = "ready_for_human_review"

        status_counts[status] += 1
        results.append(
            {
                "incident_id": incident_id,
                "status": status,
                "blocking_reasons": sorted(set(blockers)),
                "required_human_review": sorted(set(review_items)),
                "candidate_scenario_group_id": candidate_group_by_id.get(incident_id),
                "source_component": annotation.get("component"),
                "source_failure_mode": annotation.get("failure_mode"),
            }
        )

    return {
        "record_count": len(records),
        "status_counts": dict(sorted(status_counts.items())),
        "policy": (
            "No record is admitted automatically. ready_for_human_review means only that automated blockers "
            "were not found; taxonomy, scenario-family, split, recommendation, and safety decisions remain authored work."
        ),
        "records": results,
    }


def assess_migration(
    *,
    project_root: Path,
    input_path: Path,
    output_dir: Path | None = None,
) -> AssessmentSummary:
    project_root = project_root.resolve()
    output_dir = (output_dir or project_root / "generated/migration").resolve()
    context = _load_context(project_root, input_path, output_dir)
    quarantine_document, records = _load_quarantine(context.input_path)

    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    contract_report, contract_by_id = _contract_report(records, context.schema)
    taxonomy_report, taxonomy_by_id = _taxonomy_report(records, context.taxonomy)
    evidence_report, evidence_by_id = _evidence_report(records)

    threshold = float(
        context.dataset_requirements.get("diversity_policy", {}).get("near_duplicate_threshold", 0.82)
    )
    duplicate_report = _duplicate_report(records, threshold)
    lineage_report, lineage_by_id = _lineage_report(records, quarantine_document)
    scenario_report, candidate_group_by_id = _scenario_family_report(records, lineage_by_id)
    admission_report = _admission_report(
        records,
        contract_by_id,
        taxonomy_by_id,
        evidence_by_id,
        lineage_by_id,
        candidate_group_by_id,
    )

    reports = {
        "contract-validation-report.json": contract_report,
        "taxonomy-mapping-report.json": taxonomy_report,
        "evidence-validation-report.json": evidence_report,
        "duplicate-report.json": duplicate_report,
        "lineage-review-report.json": lineage_report,
        "scenario-family-review.json": scenario_report,
        "admission-candidates.json": admission_report,
    }
    for filename, report in reports.items():
        _write_json(output_dir / filename, report)

    ready_count = admission_report["status_counts"].get("ready_for_human_review", 0)
    summary_document = {
        "assessment_version": "1.0.0",
        "input_file": str(context.input_path),
        "input_sha256": hashlib.sha256(context.input_path.read_bytes()).hexdigest(),
        "record_count": len(records),
        "current_contract_fingerprint": context.schema.get("x-contract-fingerprint"),
        "current_taxonomy_fingerprint": context.taxonomy.get("taxonomy_fingerprint"),
        "contract_valid_records": contract_report["valid_records"],
        "exact_taxonomy_pair_records": taxonomy_report["exact_component_failure_mode_pairs"],
        "exact_taxonomy_pair_and_cause_records": taxonomy_report["exact_pair_and_probable_cause"],
        "evidence_valid_records": evidence_report["valid_records"],
        "exact_duplicate_groups": len(duplicate_report["exact_duplicate_groups"]),
        "near_duplicate_pairs": len(duplicate_report["near_duplicate_pairs"]),
        "candidate_multi_record_scenario_groups": scenario_report["candidate_multi_record_groups"],
        "annotations_changed_during_v1_review": lineage_report["primary_annotations_changed_during_review"],
        "ready_for_human_review": ready_count,
        "blocked": admission_report["status_counts"].get("blocked", 0),
        "reports": sorted(reports),
        "admission_effect": "none",
        "ground_truth_modified": False,
    }
    _write_json(output_dir / "summary.json", summary_document)

    print("V1 migration assessment")
    print()
    print(f"Input records: {len(records)}")
    print(f"Contract-valid as v2: {contract_report['valid_records']}")
    print(f"Exact v2 taxonomy pairs: {taxonomy_report['exact_component_failure_mode_pairs']}")
    print(f"Evidence-valid: {evidence_report['valid_records']}")
    print(f"Near-duplicate pairs: {len(duplicate_report['near_duplicate_pairs'])}")
    print(f"Candidate multi-record scenario groups: {scenario_report['candidate_multi_record_groups']}")
    print(f"Annotations changed during v1 review: {lineage_report['primary_annotations_changed_during_review']}")
    print(f"Ready for human review: {ready_count}")
    print(f"Blocked: {admission_report['status_counts'].get('blocked', 0)}")
    print()
    print(f"Reports written to: {output_dir}")
    print("No records were added to ground_truth/incidents.json.")

    return AssessmentSummary(
        records=len(records),
        contract_valid=contract_report["valid_records"],
        exact_taxonomy_pair=taxonomy_report["exact_component_failure_mode_pairs"],
        evidence_valid=evidence_report["valid_records"],
        candidate_groups=scenario_report["candidate_multi_record_groups"],
        ready_for_human_review=ready_count,
        output_dir=output_dir,
    )
