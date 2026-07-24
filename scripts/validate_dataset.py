from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cdii.engine import PropagationError, validate_only


def main() -> int:
    try:
        summary = validate_only(ROOT)
    except PropagationError as exc:
        print(f"VALIDATION FAILED\n{exc}", file=sys.stderr)
        return 1
    print(f"\nDataset validation passed for {summary.incidents} incidents.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
