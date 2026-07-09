"""S6 — Claim vs manifest ablation metrics (scaffold).

Produces a comparable metrics row for claim-mode graphs without flipping
``MORPHEUSWIRE_STAGE1_MODE`` default. Live LLM cost/wall-time cells are left
for operators to fill after a real Stage 1 run; structure and narrative
health metrics are computed deterministically from a graph snapshot.

Does **not** change production defaults (G-C3 / S6 gate).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence


@dataclass
class AblationRow:
    """One mode's metrics for the ablation table."""

    mode: str  # manifest | claim
    project_id: str = ""
    beats: int = 0
    frames: int = 0
    cast: int = 0
    locations: int = 0
    props: int = 0
    # Narrative health (% empty among beats that should have fields)
    pct_empty_entry: float = 0.0
    pct_empty_exit: float = 0.0
    pct_empty_title: float = 0.0
    pct_empty_intent: float = 0.0
    spine_complete: bool = False
    projection_findings: int = 0
    projection_kinds: list[str] = field(default_factory=list)
    enrichment_filled: int = 0
    enrichment_failed: int = 0
    enrichment_fallback_rate: float = 0.0
    provisional_entities: int = 0
    # Live-run slots (operator-filled)
    llm_cost_usd: Optional[float] = None
    wall_time_s: Optional[float] = None
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _beat_list(graph: Any) -> list[Any]:
    beats = getattr(graph, "beats", None) or {}
    order = list(getattr(graph, "beat_order", None) or beats.keys())
    out = []
    for bid in order:
        b = beats.get(bid) if isinstance(beats, Mapping) else None
        if b is not None:
            out.append(b)
    if not out and isinstance(beats, Mapping):
        out = list(beats.values())
    return out


def _empty_rate(values: Sequence[str]) -> float:
    if not values:
        return 0.0
    empty = sum(1 for v in values if not str(v or "").strip())
    return round(100.0 * empty / len(values), 1)


def metrics_from_graph(
    graph: Any,
    *,
    mode: str = "claim",
    project_id: str = "",
    notes: str = "",
    llm_cost_usd: Optional[float] = None,
    wall_time_s: Optional[float] = None,
) -> AblationRow:
    """Compute deterministic ablation metrics from a NarrativeGraph-like object."""
    beats = _beat_list(graph)
    frames = getattr(graph, "frames", None) or {}
    cast = getattr(graph, "cast", None) or {}
    locs = getattr(graph, "locations", None) or {}
    props = getattr(graph, "props", None) or {}

    entries = [str(getattr(b, "entry_state", "") or "") for b in beats]
    exits = [str(getattr(b, "exit_state", "") or "") for b in beats]
    titles = [str(getattr(b, "title", "") or "") for b in beats]
    intents = [
        str(getattr(b, "beat_intent", "") or getattr(b, "scene_intent", "") or "")
        for b in beats
    ]

    spine = getattr(graph, "story_spine", None)
    logline = str(getattr(spine, "logline", "") or "") if spine else ""
    throughline = str(getattr(spine, "throughline", "") or "") if spine else ""
    arc = list(getattr(spine, "arc", None) or []) if spine else []
    spine_ok = bool(logline.strip() and throughline.strip() and len([a for a in arc if str(a).strip()]) >= 3)

    findings = list(getattr(graph, "story_projection_findings", None) or [])
    kinds = sorted({str(f.get("kind") or "") for f in findings if isinstance(f, Mapping) and f.get("kind")})

    ledger = dict(getattr(graph, "enrichment_ledger", None) or {})
    filled = sum(1 for v in ledger.values() if v == "filled")
    failed = sum(1 for v in ledger.values() if v == "failed")
    attempted = filled + failed
    fallback = round(failed / attempted, 4) if attempted else 0.0

    meta = getattr(graph, "claim_meta", None) or {}
    if isinstance(meta, Mapping):
        enrich_meta = meta.get("enrichment") or {}
        if isinstance(enrich_meta, Mapping) and enrich_meta.get("fallbackRate") is not None:
            try:
                fallback = float(enrich_meta["fallbackRate"])
            except (TypeError, ValueError):
                pass

    return AblationRow(
        mode=mode,
        project_id=project_id or str(getattr(getattr(graph, "project", None), "project_id", "") or ""),
        beats=len(beats),
        frames=len(frames) if isinstance(frames, Mapping) else 0,
        cast=len(cast) if isinstance(cast, Mapping) else 0,
        locations=len(locs) if isinstance(locs, Mapping) else 0,
        props=len(props) if isinstance(props, Mapping) else 0,
        pct_empty_entry=_empty_rate(entries),
        pct_empty_exit=_empty_rate(exits),
        pct_empty_title=_empty_rate(titles),
        pct_empty_intent=_empty_rate(intents),
        spine_complete=spine_ok,
        projection_findings=len(findings),
        projection_kinds=kinds,
        enrichment_filled=filled,
        enrichment_failed=failed,
        enrichment_fallback_rate=fallback,
        provisional_entities=len(list(getattr(graph, "provisional_entity_ids", None) or [])),
        llm_cost_usd=llm_cost_usd,
        wall_time_s=wall_time_s,
        notes=notes,
    )


def placeholder_manifest_row(
    *,
    project_id: str = "",
    notes: str = "Fill from live hermetic Stage 1 run (mode=manifest).",
) -> AblationRow:
    """Empty manifest row for operators to complete after a live dry-run."""
    return AblationRow(mode="manifest", project_id=project_id, notes=notes)


def render_ablation_markdown(
    rows: Sequence[AblationRow],
    *,
    title: str = "Stage 1 ablation — manifest vs claim",
    generated_at: Optional[str] = None,
) -> str:
    """Render a commit-ready markdown table."""
    ts = generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    lines = [
        f"# {title}",
        "",
        f"Generated: `{ts}`",
        "",
        "Default production mode remains **`manifest`** until this table is green",
        "on two benchmarks and G-C3 checklist is satisfied (S6).",
        "",
        "| mode | beats | frames | cast | loc | prop | %empty entry | %empty exit | %empty title | spine | findings | enrich fail% | $ LLM | wall s | notes |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---|",
    ]
    for r in rows:
        cost = "" if r.llm_cost_usd is None else f"{r.llm_cost_usd:.3f}"
        wall = "" if r.wall_time_s is None else f"{r.wall_time_s:.1f}"
        lines.append(
            f"| {r.mode} | {r.beats} | {r.frames} | {r.cast} | {r.locations} | {r.props} | "
            f"{r.pct_empty_entry} | {r.pct_empty_exit} | {r.pct_empty_title} | "
            f"{'yes' if r.spine_complete else 'no'} | {r.projection_findings} | "
            f"{r.enrichment_fallback_rate * 100:.1f} | {cost} | {wall} | {r.notes[:60]} |"
        )
    lines.extend(
        [
            "",
            "## How to complete live cells",
            "",
            "1. Run hermetic Stage 1 on the benchmark project (`mode=manifest`); record $ and wall time.",
            "2. Run claim path: census + Bible/Story claims (grok) + `claim_pipeline` + enrich (DeepSeek).",
            "3. Fill `$ LLM` and `wall s` for both rows; commit under `docs/inspections/`.",
            "4. Only then flip `MORPHEUSWIRE_STAGE1_MODE` default to `claim` (S6).",
            "",
            "## Rollback",
            "",
            "```text",
            "MORPHEUSWIRE_STAGE1_MODE=manifest",
            "```",
            "",
        ]
    )
    return "\n".join(lines) + "\n"


def run_canned_claim_ablation(
    *,
    fixtures_dir: Optional[Path] = None,
    with_enrichment: bool = True,
) -> dict[str, Any]:
    """Build claim metrics from canned fixtures (no network)."""
    from pipeline.graph.claim_pipeline import build_from_source_and_claims
    from pipeline.graph.field_enrichment import mock_field_completer

    root = fixtures_dir or Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "claims"
    bible = json.loads((root / "canned_bible.json").read_text(encoding="utf-8"))
    story = json.loads((root / "canned_story.json").read_text(encoding="utf-8"))
    source = "LIN\nThey will ask for the books.\n\nBRANT\nOpen the books.\n"
    pkg = build_from_source_and_claims(
        source,
        bible,
        story,
        project_id="ablation_canned",
        title="Harbor ablation",
        run_enrichment=with_enrichment,
        enrichment_completer=mock_field_completer if with_enrichment else None,
    )
    claim_row = metrics_from_graph(
        pkg["graph"],
        mode="claim",
        project_id="ablation_canned",
        notes="canned fixtures + mock enrich (not live LLM cost)",
    )
    manifest_row = placeholder_manifest_row(project_id="ablation_canned")
    md = render_ablation_markdown([manifest_row, claim_row])
    return {
        "rows": [manifest_row.to_dict(), claim_row.to_dict()],
        "markdown": md,
        "package": {
            "provisional": pkg.get("merged", {}).get("provisional_ids"),
            "enrichment": (pkg.get("enrichment") or {}).get("metrics"),
        },
    }


def write_ablation_report(path: Path | str, markdown: str) -> Path:
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(markdown, encoding="utf-8")
    return dest


__all__ = [
    "AblationRow",
    "metrics_from_graph",
    "placeholder_manifest_row",
    "render_ablation_markdown",
    "run_canned_claim_ablation",
    "write_ablation_report",
]
