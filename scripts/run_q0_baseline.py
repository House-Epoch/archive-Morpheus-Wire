#!/usr/bin/env python3
"""Generate Q0 baseline metrics docs (structural; no live LLM $).

Usage (repo root)::

    py -3 scripts/run_q0_baseline.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline.graph.q0_baseline import write_q0_docs  # noqa: E402


def main() -> int:
    result = write_q0_docs()
    claim = result["claim"]
    print(f"Wrote {result['metrics_path']}")
    print(
        f"claim structural: beats={claim['beats']} frames={claim['frames']} "
        f"empty_entry%={claim['pct_empty_entry']} spine={claim['spine_complete']}"
    )
    print("manifest $ / wall still operator-live (Q0/S6).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
