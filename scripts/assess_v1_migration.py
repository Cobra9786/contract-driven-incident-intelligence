from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cdii.migration_assessment import MigrationAssessmentError, assess_migration


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Assess quarantined v1 incidents without admitting them into CDII ground truth."
    )
    parser.add_argument(
        "--input",
        required=True,
        type=Path,
        help="Quarantined import JSON produced by scripts/import_v1_dataset.py",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "generated/migration",
        help="Directory for generated migration assessment reports",
    )
    args = parser.parse_args()

    try:
        assess_migration(
            project_root=ROOT,
            input_path=args.input,
            output_dir=args.output_dir,
        )
    except MigrationAssessmentError as exc:
        print(f"MIGRATION ASSESSMENT FAILED\n{exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
