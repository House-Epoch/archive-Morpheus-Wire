"""Q0 — Stage 1 benchmark baseline metrics capture.

Computes structural metrics from the frozen claim canned path (always) and
writes the committed inspection doc. Live $ / wall cells stay blank until
operators run hermetic Stage 1→2 on ``tests/fixtures/stage1_benchmark/``.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from pipeline.graph.claim_ablation import (
    AblationRow,
    metrics_from_graph,
    placeholder_manifest_row,
    render_ablation_markdown,
)


REPO_ROOT = Path(__file__).resolve().parents[2]
BENCHMARK_DIR = REPO_ROOT / "tests" / "fixtures" / "stage1_benchmark"
CLAIMS_DIR = REPO_ROOT / "tests" / "fixtures" / "claims"
DEFAULT_METRICS_MD = REPO_ROOT / "docs" / "inspections" / "q0_baseline_metrics.md"
DEFAULT_ABLATION_MD = REPO_ROOT / "docs" / "inspections" / "s6_ablation_canned.md"


def benchmark_source_text() -> str:
    path = BENCHMARK_DIR / "source.md"
    if path.is_file():
        return path.read_text(encoding="utf-8")
    return "LIN\nThey will ask for the books.\n"


def run_claim_structural_baseline(
    *,
    with_enrichment: bool = True,
) -> dict[str, Any]:
    """Deterministic claim-mode metrics from canned bible/story fixtures."""
    from pipeline.graph.claim_pipeline import build_from_source_and_claims
    from pipeline.graph.field_enrichment import mock_field_completer

    bible = json.loads((CLAIMS_DIR / "canned_bible.json").read_text(encoding="utf-8"))
    story = json.loads((CLAIMS_DIR / "canned_story.json").read_text(encoding="utf-8"))
    # Prefer short dialogue source for stable claim builder; orchid is inventory
    source = (
        "INT. HARBOR CUSTOMS DESK - NIGHT\n"
        "LIN\nThey will ask for the books.\n\n"
        "BRANT\nOpen the books.\n"
    )
    pkg = build_from_source_and_claims(
        source,
        bible,
        story,
        project_id="q0_benchmark_canned",
        title="Q0 Harbor baseline",
        run_enrichment=with_enrichment,
        enrichment_completer=mock_field_completer if with_enrichment else None,
    )
    row = metrics_from_graph(
        pkg["graph"],
        mode="claim",
        project_id="q0_benchmark_canned",
        notes="canned claim structural baseline (mock enrich; $ blank)",
    )
    return {"row": row, "package": pkg, "graph": pkg["graph"]}


def render_q0_markdown(
    claim_row: AblationRow,
    manifest_row: Optional[AblationRow] = None,
    *,
    generated_at: Optional[str] = None,
) -> str:
    ts = generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    man = manifest_row or placeholder_manifest_row(
        project_id="stage1_benchmark_orchid",
        notes="mode=manifest — fill $ / wall / counts after live hermetic Stage 1→2",
    )
    # Reuse ablation table shape for S0/S6 comparability
    body = render_ablation_markdown(
        [man, claim_row],
        title="Q0 Stage 1 baseline metrics",
        generated_at=ts,
    )
    extra = f"""
## Benchmark fixture

- Dir: `tests/fixtures/stage1_benchmark/`
- Source: `source.md` (The Orchid and the Stone — inventory freeze)
- Onboarding: `onboarding.json`
- Claim structural row: canned bible/story under `tests/fixtures/claims/` (stable ids)

## Q0 Confirm checklist

| Metric | Status |
|---|---|
| #beats / #frames / cast / loc / prop (claim structural) | recorded in table |
| % empty entry / exit / title (claim) | recorded |
| spine complete (claim) | recorded |
| $ LLM Stage1 / Stage2 | **operator live** (blank until hermetic run) |
| wall time | **operator live** |
| gate violations | record on live run notes |

## Live capture procedure

1. Create project from `tests/fixtures/stage1_benchmark/source.md` + `onboarding.json`.
2. `MORPHEUSWIRE_STAGE1_MODE=manifest` → Phase 1–2 dry run; note `$` and wall.
3. Optional: claim mode on same source; fill second live row.
4. Update this file and `s6_ablation_canned.md`; do **not** flip S6 default until two live rows green.

## S6 readiness

See `docs/inspections/s6_d7_flip_checklist.md`. Production defaults remain:

```text
MORPHEUSWIRE_STAGE1_MODE=manifest
MORPHEUSWIRE_SPATIAL_BACKEND=leaf
```
"""
    # Strip the generic "How to complete" if we add richer section — keep both
    return body.rstrip() + "\n" + extra


def write_q0_docs(
    *,
    metrics_path: Optional[Path] = None,
    ablation_path: Optional[Path] = None,
    with_enrichment: bool = True,
) -> dict[str, Any]:
    result = run_claim_structural_baseline(with_enrichment=with_enrichment)
    claim_row: AblationRow = result["row"]
    manifest_row = placeholder_manifest_row(
        project_id="stage1_benchmark_orchid",
        notes="mode=manifest — operator live hermetic Stage 1→2",
    )
    md = render_q0_markdown(claim_row, manifest_row)
    out = metrics_path or DEFAULT_METRICS_MD
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")

    # Keep S6 ablation table aligned with Q0 claim structural row
    if ablation_path is not False:
        ab_path = ablation_path or DEFAULT_ABLATION_MD
        from pipeline.graph.claim_ablation import write_ablation_report

        ab_md = render_ablation_markdown([manifest_row, claim_row])
        write_ablation_report(ab_path, ab_md)

    json_path = BENCHMARK_DIR / "last_structural_metrics.json"
    json_path.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "claim": claim_row.to_dict(),
                "manifest": manifest_row.to_dict(),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return {
        "metrics_path": str(out),
        "claim": claim_row.to_dict(),
        "manifest": manifest_row.to_dict(),
    }


__all__ = [
    "BENCHMARK_DIR",
    "benchmark_source_text",
    "render_q0_markdown",
    "run_claim_structural_baseline",
    "write_q0_docs",
]
