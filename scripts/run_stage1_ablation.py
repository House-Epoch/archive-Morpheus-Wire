#!/usr/bin/env python3
"""Generate Stage 1 claim-vs-manifest ablation markdown (S6 scaffold).

Usage (from repo root)::

    py -3 scripts/run_stage1_ablation.py
    py -3 scripts/run_stage1_ablation.py --out docs/inspections/s6_ablation_canned.md

Does not flip MORPHEUSWIRE_STAGE1_MODE. Live cost cells stay blank for
operator fill after hermetic + claim live runs.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline.graph.claim_ablation import (  # noqa: E402
    run_canned_claim_ablation,
    write_ablation_report,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 1 claim ablation scaffold")
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "docs" / "inspections" / "s6_ablation_canned.md",
        help="Output markdown path",
    )
    parser.add_argument(
        "--no-enrich",
        action="store_true",
        help="Skip field enrichment (shell graph only)",
    )
    args = parser.parse_args()
    result = run_canned_claim_ablation(with_enrichment=not args.no_enrich)
    path = write_ablation_report(args.out, result["markdown"])
    claim = result["rows"][1]
    print(f"Wrote {path}")
    print(
        f"claim: beats={claim['beats']} frames={claim['frames']} "
        f"spine={claim['spine_complete']} findings={claim['projection_findings']} "
        f"enrich_fail%={claim['enrichment_fallback_rate']*100:.1f}"
    )
    print("manifest row is a placeholder — fill after live hermetic run.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
