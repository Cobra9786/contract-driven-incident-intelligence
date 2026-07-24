from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


CANDIDATE_PATHS = (
    "ground_truth/incidents.json",
    "data/annotated/incidents.json",
    "data/incidents.json",
)


def find_source_file(source_root: Path) -> Path:
    for relative in CANDIDATE_PATHS:
        candidate = source_root / relative
        if candidate.exists():
            return candidate
    searched = ", ".join(CANDIDATE_PATHS)
    raise FileNotFoundError(f"no v1 incident file found; searched: {searched}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Import v1 incidents into a quarantine staging file."
    )
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    source_root = args.source.resolve()
    source_file = find_source_file(source_root)
    records: Any = json.loads(source_file.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise ValueError(f"{source_file} must contain a JSON array")

    quarantined = {
        "migration_status": "unapproved",
        "source_repository": str(source_root),
        "source_file": str(source_file),
        "record_count": len(records),
        "records": [
            {
                "migration_review": {
                    "approved": False,
                    "taxonomy_mapping_reviewed": False,
                    "scenario_family_reviewed": False,
                    "duplicate_reviewed": False,
                    "evidence_reviewed": False,
                    "safety_reviewed": False,
                },
                "source_record": record,
            }
            for record in records
        ],
    }

    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(quarantined, indent=2) + "\n", encoding="utf-8")
    print(f"Imported {len(records)} records into quarantine: {output}")
    print("No records were added to ground_truth/incidents.json.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
