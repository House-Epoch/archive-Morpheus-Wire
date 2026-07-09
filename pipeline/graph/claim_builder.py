"""S3 — Deterministic graph build from Bible + Story claims.

Claim path bypasses ``parser/core.py`` healing. Produces NarrativeGraph shells
+ frame shells + presence + threads + projection findings.

Default ontology for claim builds: ``graph_schema_version=1`` (beat-as-scene
with camera shells) so dual-read and STAGE1_BEAT_ONLY consumers stay stable.
Set ``ontology_v2=True`` for Scene→Beat→Frame layout.
"""

from __future__ import annotations

from typing import Any, Mapping, Optional

from pipeline.graph.claim_merge import merge_claims
from pipeline.graph.claim_schemas import (
    BibleClaim,
    FrameBulletClaim,
    StoryBeatClaim,
    StoryClaim,
    parse_bible_claim,
    parse_story_claim,
)
from pipeline.graph.dialogue_attachment import set_beat_dialogue_lines
from pipeline.graph.schema import (
    GRAPH_ONTOLOGY_VERSION_V1,
    GRAPH_ONTOLOGY_VERSION_V2,
    BeatNode,
    CastNode,
    FrameNode,
    LocationNode,
    NarrativeGraph,
    ProjectNode,
    PropNode,
    SceneNode,
    StorySpine,
    WorldContext,
)
from pipeline.graph.schema_support import Provenance
from pipeline.graph.story_projection import project_story
from pipeline.graph.thread_synthesis import materialize_presence, synthesize_threads


def _prov(agent: str = "claim_builder") -> Provenance:
    return Provenance(
        source_prose_chunk="(claim)",
        generated_by=agent,
        confidence=1.0,
    )


def _frame_id(beat_id: str, local_index: int) -> str:
    return f"{beat_id}__f{int(local_index):03d}"


def _dialogue_gist_text(beat: StoryBeatClaim) -> str:
    parts = []
    for g in beat.dialogue_gist or []:
        bit = str(g.gist or "").strip()
        if not bit:
            continue
        who = g.cast_id or ""
        tone = f" ({g.tone})" if g.tone else ""
        parts.append(f"{who}{tone}: {bit}" if who else bit)
    return " / ".join(parts)


def build_graph_from_claims(
    bible: Any,
    story: Any,
    *,
    project_id: str = "claim_project",
    title: str = "",
    creative_freedom: str = "balanced",
    census_ids: Optional[set[str]] = None,
    ontology_v2: bool = False,
    synthesize_missing_threads: bool = True,
) -> NarrativeGraph:
    """Materialize NarrativeGraph from claim JSON. Pure code — no LLM, no parser heal."""
    merged = merge_claims(bible, story, census_ids=census_ids)
    b: BibleClaim = merged["bible"]
    s: StoryClaim = merged["story"]

    version = GRAPH_ONTOLOGY_VERSION_V2 if ontology_v2 else GRAPH_ONTOLOGY_VERSION_V1
    world = WorldContext(
        era=b.world_rules.era or "",
        culture=b.world_rules.culture or "",
        technology_level=b.world_rules.technology_level or "",
        principles=b.world_rules.principles or b.world_rules.physics or "",
        architecture_style=b.world_rules.architecture_style or "",
    )
    spine = StorySpine(
        logline=s.story_spine.logline or "",
        arc=list(s.story_spine.arc or []),
        throughline=s.story_spine.throughline or "",
    )
    graph = NarrativeGraph(
        graph_schema_version=version,
        project=ProjectNode(
            project_id=project_id,
            title=title or project_id,
            creative_freedom=creative_freedom,
            story_spine=spine,
            provenance=_prov("claim:bible+story"),
        ),
        world=world,
        story_spine=spine,
        provisional_entity_ids=list(merged["provisional_ids"]),
        claim_tensions=list(merged["claim_tensions"]),
        continuity_chain=s.continuity_chain.model_dump(mode="json"),
        claim_meta={
            "mode": "claim",
            "generator": "pipeline.graph.claim_builder",
            "invention_sensitivities": list(s.invention_sensitivities or []),
            "unresolved_fixed": list(merged["unresolved_fixed"]),
        },
    )

    # ── Entity shells from bible ──────────────────────────────────────────
    ledger: dict[str, str] = {}
    for ent in b.entities:
        pid = f"claim:bible:{ent.id}"
        if ent.kind == "cast":
            graph.cast[ent.id] = CastNode(
                cast_id=ent.id,
                name=ent.display_name or ent.id,
                display_name=ent.display_name or ent.id,
                age=ent.age or "",
                summary=ent.narrative_function or ent.role or "",
                significance=ent.narrative_function or ent.role or "",
                sketch_status="provisional" if ent.provisional else "confirmed",
                sub_entry_categories=list(ent.fields_to_enrich or ["appearance", "wardrobe"]),
                provenance=_prov("claim:bible"),
            )
            for field in ent.fields_to_enrich or ["appearance", "wardrobe"]:
                ledger[f"cast.{ent.id}.{field}"] = "pending"
        elif ent.kind == "location":
            graph.locations[ent.id] = LocationNode(
                location_id=ent.id,
                name=ent.display_name or ent.id,
                summary=ent.narrative_function or "",
                significance=ent.narrative_function or "",
                sketch_status="provisional" if ent.provisional else "confirmed",
                sub_entry_categories=list(ent.fields_to_enrich or ["description", "atmosphere"]),
                provenance=_prov("claim:bible"),
            )
            for field in ent.fields_to_enrich or ["description", "atmosphere"]:
                ledger[f"loc.{ent.id}.{field}"] = "pending"
        elif ent.kind == "prop":
            graph.props[ent.id] = PropNode(
                prop_id=ent.id,
                name=ent.display_name or ent.id,
                summary=ent.narrative_function or "",
                associated_cast=[ent.owner_cast_id] if ent.owner_cast_id else [],
                significance=ent.narrative_function or "",
                sketch_status="provisional" if ent.provisional else "confirmed",
                sub_entry_categories=list(ent.fields_to_enrich or ["appearance", "use"]),
                provenance=_prov("claim:bible"),
            )
            for field in ent.fields_to_enrich or ["appearance", "use"]:
                ledger[f"prop.{ent.id}.{field}"] = "pending"
        if ent.provisional:
            ledger[f"entity.{ent.id}.provisional"] = "pending"

    # ── Beats + frames ────────────────────────────────────────────────────
    beat_order: list[str] = []
    frame_order: list[str] = []
    scene_order: list[str] = []

    for beat_claim in s.beats:
        if ontology_v2:
            _add_v2_scene_beat_frames(
                graph,
                beat_claim,
                beat_order=beat_order,
                frame_order=frame_order,
                scene_order=scene_order,
            )
        else:
            _add_v1_beat_frames(
                graph,
                beat_claim,
                beat_order=beat_order,
                frame_order=frame_order,
            )

    graph.beat_order = beat_order
    graph.frame_order = frame_order
    if ontology_v2:
        graph.scene_order_ids = scene_order or list(graph.scene_nodes.keys())

    # ── Threads + presence + projection ───────────────────────────────────
    if synthesize_missing_threads:
        threads = synthesize_threads(s)
    else:
        threads = [t.model_dump(mode="json") for t in (s.narrative_threads or [])]
    presence = materialize_presence(s)
    graph.narrative_threads = threads
    graph.beat_entity_presence = presence

    beat_rows = [
        {
            "id": b.beat_id,
            "entry_state": b.entry_state,
            "exit_state": b.exit_state,
            "beat_intent": b.beat_intent,
            "title": b.title,
        }
        for b in s.beats
    ]
    # Gapped fixture: if main thread only tags first beat, projection should fire
    findings = project_story(beats=beat_rows, threads=threads, presence=presence)
    graph.story_projection_findings = findings

    graph.enrichment_ledger = ledger
    graph.seeded_domains = {
        **graph.seeded_domains,
        "world_context": True,
        "story_spine": bool(spine.logline or spine.throughline or spine.arc),
        "cast_identity": bool(graph.cast),
        "locations": bool(graph.locations),
        "props": bool(graph.props),
        "scenes": bool(graph.beats or graph.scene_nodes),
        "frames": bool(graph.frames),
    }
    graph.build_log.append(
        f"claim_builder: cast={len(graph.cast)} loc={len(graph.locations)} "
        f"prop={len(graph.props)} beats={len(graph.beats)} frames={len(graph.frames)} "
        f"threads={len(threads)} presence={len(presence)} findings={len(findings)} "
        f"provisional={len(graph.provisional_entity_ids)}"
    )
    return graph


def _add_v1_beat_frames(
    graph: NarrativeGraph,
    beat_claim: StoryBeatClaim,
    *,
    beat_order: list[str],
    frame_order: list[str],
) -> None:
    bid = beat_claim.beat_id
    bullets = list(beat_claim.frame_bullets or [])
    if not bullets:
        bullets = [
            FrameBulletClaim(
                local_index=1,
                kind_hint="action",
                line=beat_claim.line or beat_claim.what_happens or beat_claim.title or bid,
                cast_hint=list(beat_claim.cast_present or []),
                prop_hint=list(beat_claim.props_present or []),
            )
        ]

    frame_ids: list[str] = []
    for bullet in bullets:
        fid = _frame_id(bid, bullet.local_index or (len(frame_ids) + 1))
        frame_ids.append(fid)
        frame_order.append(fid)
        cast_ids = list(bullet.cast_hint or beat_claim.cast_present or [])
        prop_ids = list(bullet.prop_hint or beat_claim.props_present or [])
        from pipeline.graph.frame_state import upsert_frame_node

        upsert_frame_node(
            graph,
            FrameNode(
                frame_id=fid,
                scene_id=bid,
                parent_beat_id=bid,
                sequence_index=len(frame_order) - 1,
                cast_ids=cast_ids,
                prop_ids=prop_ids,
                location_id=beat_claim.primary_location or None,
                narrative_beat=bullet.line or "",
                visual_flow_element=bullet.kind_hint or None,
                rank=1,
                is_hero_camera=True,
                include_in_video=True,
                is_dialogue=bool(bullet.has_dialogue),
                provenance=_prov("claim:story"),
            ),
            writer="claim_builder",
            sync_prompt_view=False,
        )

    gist_text = _dialogue_gist_text(beat_claim)
    beat = BeatNode(
        beat_id=bid,
        node_kind="scene",
        title=beat_claim.title or bid,
        time_of_day=beat_claim.time_of_day or "",
        cast_present=list(beat_claim.cast_present or []),
        primary_location=beat_claim.primary_location or "",
        props_present=list(beat_claim.props_present or []),
        frame_ids=frame_ids,
        beat_intent=beat_claim.beat_intent or "",
        scene_intent=beat_claim.beat_intent or "",
        entry_state=beat_claim.entry_state or "",
        exit_state=beat_claim.exit_state or "",
        arc_position=beat_claim.arc_position or "",
        what_happens=beat_claim.what_happens or "",
        line=beat_claim.what_happens or beat_claim.title or "",
        prose_span=(beat_claim.what_happens or beat_claim.title or "")[:4000],
        kind_hint=(bullets[0].kind_hint if bullets else ""),
        has_dialogue=bool(beat_claim.dialogue_gist) or any(b.has_dialogue for b in bullets),
        dialogue_gist=gist_text,
        visual_requirements=beat_claim.visual_requirements.model_dump(mode="json"),
        beat_origin="claim",
        breadcrumb=f"/story/{bid}",
        provenance=_prov("claim:story"),
    )
    # Structured dialogue lines for G-M1
    if beat_claim.dialogue_gist:
        set_beat_dialogue_lines(
            beat,
            [
                {
                    "dialogue_id": f"{bid}_dlg_{i+1:02d}",
                    "cast_id": g.cast_id,
                    "tone": g.tone,
                    "text": g.gist,
                }
                for i, g in enumerate(beat_claim.dialogue_gist)
            ],
        )
        # Sketch: mark beat origin for later attachment projection
        beat.beat_origin = beat.beat_origin or "claim"
        # Attach first line ids to first dialogue-ish frame
        for fid in frame_ids:
            fr = graph.frames.get(fid)
            if fr and (fr.is_dialogue or "dialogue" in (fr.visual_flow_element or "")):
                fr.dialogue_ids = [ln["dialogue_id"] for ln in beat.dialogue_lines]
                break
        else:
            if frame_ids and beat.dialogue_lines:
                graph.frames[frame_ids[0]].dialogue_ids = [
                    ln["dialogue_id"] for ln in beat.dialogue_lines
                ]
                graph.frames[frame_ids[0]].is_dialogue = True

    graph.beats[bid] = beat
    beat_order.append(bid)


def _add_v2_scene_beat_frames(
    graph: NarrativeGraph,
    beat_claim: StoryBeatClaim,
    *,
    beat_order: list[str],
    frame_order: list[str],
    scene_order: list[str],
) -> None:
    """Each story beat → SceneNode; each frame_bullet → true BeatNode + 1 camera Frame."""
    scene_id = beat_claim.beat_id
    if scene_id not in scene_order:
        scene_order.append(scene_id)
    bullets = list(beat_claim.frame_bullets or [])
    if not bullets:
        bullets = [
            FrameBulletClaim(
                local_index=1,
                kind_hint="action",
                line=beat_claim.what_happens or beat_claim.title or scene_id,
                cast_hint=list(beat_claim.cast_present or []),
            )
        ]
    true_beat_ids: list[str] = []
    for bullet in bullets:
        true_bid = f"{scene_id}__b{int(bullet.local_index):03d}"
        true_beat_ids.append(true_bid)
        beat_order.append(true_bid)
        fid = _frame_id(true_bid, 1)
        frame_order.append(fid)
        from pipeline.graph.frame_state import upsert_frame_node

        upsert_frame_node(
            graph,
            FrameNode(
                frame_id=fid,
                scene_id=scene_id,
                parent_beat_id=true_bid,
                sequence_index=len(frame_order) - 1,
                cast_ids=list(bullet.cast_hint or beat_claim.cast_present or []),
                prop_ids=list(bullet.prop_hint or beat_claim.props_present or []),
                location_id=beat_claim.primary_location or None,
                narrative_beat=bullet.line or "",
                visual_flow_element=bullet.kind_hint or None,
                rank=1,
                is_hero_camera=True,
                include_in_video=True,
                provenance=_prov("claim:story"),
            ),
            writer="claim_builder",
            sync_prompt_view=False,
        )
        graph.beats[true_bid] = BeatNode(
            beat_id=true_bid,
            node_kind="beat",
            parent_scene_id=scene_id,
            title=bullet.line or beat_claim.title or true_bid,
            time_of_day=beat_claim.time_of_day or "",
            cast_present=list(bullet.cast_hint or beat_claim.cast_present or []),
            primary_location=beat_claim.primary_location or "",
            props_present=list(bullet.prop_hint or beat_claim.props_present or []),
            frame_ids=[fid],
            beat_intent=beat_claim.beat_intent or "",
            entry_state=beat_claim.entry_state or "",
            exit_state=beat_claim.exit_state or "",
            arc_position=beat_claim.arc_position or "",
            what_happens=bullet.line or beat_claim.what_happens or "",
            line=bullet.line or "",
            kind_hint=bullet.kind_hint or "",
            has_dialogue=bool(bullet.has_dialogue),
            beat_origin="claim",
            breadcrumb=f"/story/{scene_id}/{true_bid}",
            provenance=_prov("claim:story"),
        )
    graph.scene_nodes[scene_id] = SceneNode(
        scene_id=scene_id,
        title=beat_claim.title or scene_id,
        time_of_day=beat_claim.time_of_day or "",
        primary_location=beat_claim.primary_location or "",
        cast_present=list(beat_claim.cast_present or []),
        props_present=list(beat_claim.props_present or []),
        beat_ids=true_beat_ids,
        scene_intent=beat_claim.beat_intent or "",
        entry_state=beat_claim.entry_state or "",
        exit_state=beat_claim.exit_state or "",
        arc_position=beat_claim.arc_position or "",
        breadcrumb=f"/story/{scene_id}",
        boundary_reason="claim",
        provenance=_prov("claim:story"),
    )


def build_graph_from_claim_dicts(
    bible_dict: Mapping[str, Any],
    story_dict: Mapping[str, Any],
    **kwargs: Any,
) -> NarrativeGraph:
    return build_graph_from_claims(bible_dict, story_dict, **kwargs)


__all__ = [
    "build_graph_from_claim_dicts",
    "build_graph_from_claims",
]
