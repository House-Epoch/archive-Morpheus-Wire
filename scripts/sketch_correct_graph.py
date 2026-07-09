#!/usr/bin/env python3
"""CLI entry for sketch corrector (wrapper around agent skill).

  python scripts/sketch_correct_graph.py --project-dir PATH --packet-only
  python scripts/sketch_correct_graph.py --project-dir PATH --import-lucid EXPORT
  python scripts/sketch_correct_graph.py --project-dir PATH --ops-file ops.json
  python scripts/sketch_correct_graph.py --project-dir PATH --llm
"""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "pipeline" / "agent" / "skills" / "graph_sketch_correct"


def main() -> int:
    # Execute skill as __main__ with same argv
    sys.argv[0] = str(SKILL)
    runpy.run_path(str(SKILL), run_name="__main__")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
