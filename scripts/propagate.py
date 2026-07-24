from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cdii.engine import PropagationError, propagate


def main() -> int:
    try:
        propagate(ROOT)
    except PropagationError as exc:
        print(f"PROPAGATION FAILED\n{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
