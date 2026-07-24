from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


PRIMARY_CANDIDATE_PATHS = (
    "data/ground_truth/incidents.json",
    "ground_truth/incidents.json",
    "data/annotated/incidents.json",
    "data/incidents.json",
)

AUTO_LINEAGE_PATHS = (
    "data/ground_truth/generated_incident_candidates.json",
    "data/candidates_manual_reviewed/man_generated_incident_candidates.json",
)


def canonical_sha256(value: Any) -> str:
    encoded = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    return hashlib.sha256(encoded).hexdigest()


def read_json_array(path: Path) -> list[Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"JSON source does not exist: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON in {path}: {exc}") from exc

    if not isinstance(value, list):
        raise ValueError(f"{path} must contain a JSON array")

    return value


def find_primary_source(source: Path) -> Path:
    if source.is_file():
        return source

    if not source.is_dir():
        raise FileNotFoundError(
            f"source must be a repository directory or JSON file: {source}"
        )

    for relative_path in PRIMARY_CANDIDATE_PATHS:
        candidate = source / relative_path

        if candidate.exists():
            return candidate

    searched = ", ".join(PRIMARY_CANDIDATE_PATHS)

    raise FileNotFoundError(
        f"no v1 incident file found under {source}; searched: {searched}"
    )


def normalize_record(
    record: Any,
    *,
    source_path: Path,
    record_index: int,
) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError(
            f"{source_path}[{record_index}] must be a JSON object, "
            f"got {type(record).__name__}"
        )

    if isinstance(record.get("incident_id"), str):
        annotation = record
        source_format = "flat_annotation"
        generation_metadata = None
        review = None

    elif isinstance(record.get("annotation"), dict):
        annotation = record["annotation"]
        source_format = "wrapped_candidate"
        generation_metadata = record.get("generation_metadata")
        review = record.get("review")

    else:
        raise ValueError(
            f"{source_path}[{record_index}] is neither a flat annotation "
            "nor a wrapped candidate"
        )

    incident_id = annotation.get("incident_id")

    if not isinstance(incident_id, str) or not incident_id.strip():
        raise ValueError(
            f"{source_path}[{record_index}] annotation has no valid incident_id"
        )

    return {
        "incident_id": incident_id,
        "annotation": annotation,
        "source_format": source_format,
        "record_index": record_index,
        "source_record_sha256": canonical_sha256(record),
        "annotation_sha256": canonical_sha256(annotation),
        "generation_metadata": generation_metadata,
        "review": review,
    }


def load_normalized_records(path: Path) -> dict[str, dict[str, Any]]:
    raw_records = read_json_array(path)
    normalized_by_id: dict[str, dict[str, Any]] = {}

    for index, raw_record in enumerate(raw_records):
        normalized = normalize_record(
            raw_record,
            source_path=path,
            record_index=index,
        )

        incident_id = normalized["incident_id"]

        if incident_id in normalized_by_id:
            raise ValueError(
                f"{path} contains duplicate incident_id: {incident_id}"
            )

        normalized_by_id[incident_id] = normalized

    return normalized_by_id


def resolve_lineage_paths(
    *,
    source_argument: Path,
    primary_source: Path,
    explicit_paths: list[Path],
) -> list[Path]:
    if explicit_paths:
        candidates = [path.resolve() for path in explicit_paths]
    elif source_argument.is_dir():
        candidates = [
            (source_argument / relative_path).resolve()
            for relative_path in AUTO_LINEAGE_PATHS
        ]
    else:
        candidates = []

    resolved: list[Path] = []

    for candidate in candidates:
        if not candidate.exists():
            continue

        if candidate == primary_source:
            continue

        if candidate not in resolved:
            resolved.append(candidate)

    return resolved


def build_lineage_summary(
    *,
    primary_records: dict[str, dict[str, Any]],
    lineage_path: Path,
    lineage_records: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    primary_ids = set(primary_records)
    lineage_ids = set(lineage_records)

    shared_ids = primary_ids & lineage_ids
    only_primary = sorted(primary_ids - lineage_ids)
    only_lineage = sorted(lineage_ids - primary_ids)

    identical_ids: list[str] = []
    changed_ids: list[str] = []

    for incident_id in sorted(shared_ids):
        primary_annotation = primary_records[incident_id]["annotation"]
        lineage_annotation = lineage_records[incident_id]["annotation"]

        if primary_annotation == lineage_annotation:
            identical_ids.append(incident_id)
        else:
            changed_ids.append(incident_id)

    return {
        "source_file": str(lineage_path),
        "record_count": len(lineage_records),
        "shared_incident_ids": len(shared_ids),
        "identical_annotations": len(identical_ids),
        "changed_annotations": len(changed_ids),
        "changed_incident_ids": changed_ids,
        "incident_ids_only_in_primary": only_primary,
        "incident_ids_only_in_lineage": only_lineage,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Import v1 incidents into quarantine while preserving "
            "candidate-generation and review lineage."
        )
    )

    parser.add_argument(
        "--source",
        required=True,
        type=Path,
        help="V1 repository directory or direct JSON file",
    )

    parser.add_argument(
        "--output",
        required=True,
        type=Path,
        help="Quarantine output JSON file",
    )

    parser.add_argument(
        "--lineage-source",
        action="append",
        default=[],
        type=Path,
        help=(
            "Optional wrapped candidate JSON file. May be supplied more "
            "than once. When omitted for a repository source, known v1 "
            "candidate files are discovered automatically."
        ),
    )

    args = parser.parse_args()

    source_argument = args.source.resolve()
    primary_source = find_primary_source(source_argument).resolve()

    primary_records = load_normalized_records(primary_source)

    lineage_paths = resolve_lineage_paths(
        source_argument=source_argument,
        primary_source=primary_source,
        explicit_paths=args.lineage_source,
    )

    lineage_datasets = {
        path: load_normalized_records(path)
        for path in lineage_paths
    }

    lineage_summaries = [
        build_lineage_summary(
            primary_records=primary_records,
            lineage_path=path,
            lineage_records=records,
        )
        for path, records in lineage_datasets.items()
    ]

    quarantined_records: list[dict[str, Any]] = []

    for incident_id in sorted(primary_records):
        primary_record = primary_records[incident_id]
        primary_annotation = primary_record["annotation"]

        lineage_sources: list[dict[str, Any]] = []

        for lineage_path, lineage_records in lineage_datasets.items():
            lineage_record = lineage_records.get(incident_id)

            if lineage_record is None:
                continue

            lineage_sources.append(
                {
                    "source_file": str(lineage_path),
                    "source_format": lineage_record["source_format"],
                    "record_index": lineage_record["record_index"],
                    "source_record_sha256": lineage_record[
                        "source_record_sha256"
                    ],
                    "annotation_sha256": lineage_record[
                        "annotation_sha256"
                    ],
                    "annotation_matches_primary": (
                        lineage_record["annotation"]
                        == primary_annotation
                    ),
                    "generation_metadata": lineage_record[
                        "generation_metadata"
                    ],
                    "review": lineage_record["review"],
                }
            )

        quarantined_records.append(
            {
                "migration_review": {
                    "approved": False,
                    "taxonomy_mapping_reviewed": False,
                    "scenario_family_reviewed": False,
                    "duplicate_reviewed": False,
                    "evidence_reviewed": False,
                    "safety_reviewed": False,
                },
                "annotation": primary_annotation,
                "provenance": {
                    "primary_source_file": str(primary_source),
                    "primary_source_format": primary_record[
                        "source_format"
                    ],
                    "primary_record_index": primary_record[
                        "record_index"
                    ],
                    "primary_source_record_sha256": primary_record[
                        "source_record_sha256"
                    ],
                    "primary_annotation_sha256": primary_record[
                        "annotation_sha256"
                    ],
                    "lineage_sources": lineage_sources,
                },
            }
        )

    source_repository = (
        source_argument
        if source_argument.is_dir()
        else primary_source.parent
    )

    output_document = {
        "migration_status": "unapproved",
        "source_repository": str(source_repository),
        "primary_source_file": str(primary_source),
        "record_count": len(quarantined_records),
        "lineage_summary": lineage_summaries,
        "records": quarantined_records,
    }

    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    output.write_text(
        json.dumps(output_document, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"Primary source: {primary_source}")
    print(f"Imported annotations: {len(quarantined_records)}")
    print(f"Quarantine output: {output}")

    for summary in lineage_summaries:
        print()
        print(f"Lineage source: {summary['source_file']}")
        print(
            "  identical annotations: "
            f"{summary['identical_annotations']}"
        )
        print(
            "  changed annotations: "
            f"{summary['changed_annotations']}"
        )

        if summary["changed_incident_ids"]:
            print(
                "  changed incident IDs: "
                + ", ".join(summary["changed_incident_ids"])
            )

    print()
    print("No records were added to ground_truth/incidents.json.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())