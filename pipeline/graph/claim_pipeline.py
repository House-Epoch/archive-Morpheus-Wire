"""Claim-mode Stage 1 entry (S1→S3). Opt-in via MORPHEUSWIRE_STAGE1_MODE=claim.

Does not replace hermetic manifest path until S6. Pure orchestration of:
  census → (external) bible/story LLM claims → merge → claim_builder graph

This module runs the **deterministic** legs; callers supply claim JSON from
grok structured calls (or fixtures/tests).
"""

from __future__ import annotations

from typing import Any, Mapping, Optional

from pipeline.graph.census import run_census
from pipeline.graph.claim_builder import build_graph_from_claims
from pipeline.graph.claim_merge import merge_claims
from pipeline.graph.claim_schemas import (
    bible_claim_json_schema,
    parse_bible_claim,
    parse_story_claim,
    story_claim_json_schema,
)
from pipeline.graph.field_enrichment import run_field_enrichment
from pipeline.graph.schema import NarrativeGraph
from pipeline.phases.stage1_flags import stage1_claim_mode_enabled


def claim_json_schemas() -> dict[str, dict[str, Any]]:
    """Schemas for xai strict json_schema structured calls."""
    return {
        "bible_claim": bible_claim_json_schema(),
        "story_claim": story_claim_json_schema(),
    }


def build_from_source_and_claims(
    source_text: str,
    bible_claim: Mapping[str, Any] | Any,
    story_claim: Mapping[str, Any] | Any,
    *,
    project_id: str = "claim_project",
    title: str = "",
    creative_freedom: str = "balanced",
    ontology_v2: bool = False,
    run_enrichment: bool = True,
    enrichment_completer: Any = None,
) -> dict[str, Any]:
    """Census + merge + graph (+ optional S4 field enrichment)."""
    census = run_census(source_text)
    census_ids = {c["id"] for c in census.get("candidates") or [] if c.get("id")}
    # Evidence map: entity id → evidence windows
    census_evidence: dict[str, list[str]] = {}
    for cand in census.get("candidates") or []:
        cid = str(cand.get("id") or "").strip()
        if cid:
            census_evidence[cid] = list(cand.get("evidence") or [])

    merged = merge_claims(bible_claim, story_claim, census_ids=census_ids)
    graph = build_graph_from_claims(
        merged["bible"],
        merged["story"],
        project_id=project_id,
        title=title,
        creative_freedom=creative_freedom,
        census_ids=census_ids,
        ontology_v2=ontology_v2,
    )
    # Tier A/B sketch layer: entity evidence, beat triples/attachments,
    # presence, co-occurrence edges, act containers, composition seeds.
    sketch_report: dict[str, Any] = {}
    try:
        from pipeline.graph.sketch_project import (
            apply_sketch_layer,
            culled_from_census_noise,
        )

        kept_ids = set(census_ids) | set(graph.cast) | set(graph.locations) | set(graph.props)
        # Candidates that never landed as nodes → culled context for correctors
        culled = culled_from_census_noise(
            list(census.get("candidates") or []),
            kept_ids,
            reason="not_materialized_in_claim_graph",
        )
        extract = census.get("extract") if isinstance(census.get("extract"), dict) else None
        sketch_report = apply_sketch_layer(
            graph,
            census=census,
            extract=extract,
            culled=culled,
            source="o2_extract+claim",
        )
    except Exception as exc:  # noqa: BLE001
        sketch_report = {"error": str(exc)}
        try:
            graph.build_log.append(f"sketch_project_failed: {exc}")
        except Exception:  # noqa: BLE001
            pass

    enrich_result: dict[str, Any] = {}
    if run_enrichment:
        enrich_result = run_field_enrichment(
            graph,
            completer=enrichment_completer,
            census_evidence=census_evidence,
        )
    return {
        "census": census,
        "merged": {
            "provisional_ids": merged["provisional_ids"],
            "claim_tensions": merged["claim_tensions"],
            "unresolved_fixed": merged["unresolved_fixed"],
        },
        "graph": graph,
        "enrichment": enrich_result,
        "sketch": sketch_report,
        "mode": "claim",
        "claimModeEnabled": stage1_claim_mode_enabled(),
    }


def graph_to_snapshot_dict(graph: NarrativeGraph) -> dict[str, Any]:
    return graph.model_dump(mode="json")


__all__ = [
    "build_from_source_and_claims",
    "claim_json_schemas",
    "graph_to_snapshot_dict",
    "parse_bible_claim",
    "parse_story_claim",
]
