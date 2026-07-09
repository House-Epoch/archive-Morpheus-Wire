"""End-schema field usage catalog for graph-edit agents.

Each entry answers: where the field lives, who may write it, when it is used
downstream, and what the editor should consider. Agents receive this catalog
so they add luxurious detail *without* inventing topology or gen-only noise.
"""

from __future__ import annotations

from typing import Any, Literal

WriterPhase = Literal[
    "lucid_sketch",
    "graph_edit",
    "stage1_approve",
    "field_enrich",
    "mapcog",
    "stage2",
    "phase4",
    "phase5",
    "phase6",
]

FIELD_USAGE: list[dict[str, Any]] = [
    # ── Topology (frozen at Stage 1 approve) ─────────────────────────────
    {
        "path": "cast.*.cast_id / locations.*.location_id / props.*.prop_id",
        "layer": "topology",
        "writers": ["lucid_sketch", "graph_edit"],
        "downstream": "All phases address entities by id; re-minting breaks joins.",
        "consider": "Prefer extract/census ids. Merge aliases instead of new ids.",
        "stage1_editable": True,
        "after_freeze": False,
    },
    {
        "path": "beats.*.beat_id / frame_ids / frame_order / beat_order",
        "layer": "topology",
        "writers": ["lucid_sketch", "graph_edit"],
        "downstream": (
            "Each TRUE BEAT is the MapCog input unit; MapCog returns multi-camera angles. "
            "Stage 2/5 stills and Phase 6 video order consume those angles."
        ),
        "consider": (
            "One hero FrameNode per true beat at Stage 1. Do not invent multi-cam ranks — "
            "MapCog multiplies angles from the beat. No parallel topology vs extract counts."
        ),
        "stage1_editable": True,
        "after_freeze": False,
    },
    {
        "path": "beats.*.cast_present / frames.*.cast_ids",
        "layer": "topology",
        "writers": ["lucid_sketch", "graph_edit"],
        "downstream": "Presence, MapCog place/roster, ref collection, prompt assembly.",
        "consider": "On-stage only; confirmed cast ids; hero frame cast_ids match beat after fixes.",
        "stage1_editable": True,
        "after_freeze": False,
    },
    # ── Story strings (graph_edit luxury) ────────────────────────────────
    {
        "path": "story_spine.logline|arc|throughline",
        "layer": "narrative",
        "writers": ["graph_edit"],
        "downstream": "Stage 1 UI, spine packets, field enrich context, Story agent quality bar.",
        "consider": (
            "One true logline with stakes; arc 3–7 causal movements; throughline = dramatic question. "
            "Thin/empty spine is an OPEN finding for Story."
        ),
        "stage1_editable": True,
        "after_freeze": True,
    },
    {
        "path": "beats.*.beat_intent|entry_state|exit_state|what_happens|line|title",
        "layer": "narrative",
        "writers": ["graph_edit", "field_enrich"],
        "downstream": (
            "Stage 1 Script UI; continuity; MapCog beat input (what_happens + intent seed the "
            "story unit MapCog fans into multi-cam)."
        ),
        "consider": (
            "Craft every true beat: intent=why; entry/exit=hand-off chain; what_happens=2–4 stageable "
            "sentences from SOURCE_SPAN (not chapter headings). entry_N+1 from exit_N. "
            "Thin fields are OPEN findings for Story."
        ),
        "stage1_editable": True,
        "after_freeze": True,
    },
    {
        "path": "beats.*.shorthand_line|item_*|verb_*|object_*|attachments",
        "layer": "sketch",
        "writers": ["lucid_sketch", "graph_edit"],
        "downstream": "Corrector context, thread intensity, dialogue inventory.",
        "consider": "Mechanical machine form; keep attachments inventory complete.",
        "stage1_editable": True,
        "after_freeze": False,
    },
    {
        "path": "frames.*.narrative_beat|visual_flow_element",
        "layer": "narrative",
        "writers": ["graph_edit", "stage2"],
        "downstream": (
            "Hero-shell story seed; MapCog multi-angle expansion; Stage 2/Phase 5 before shot_description."
        ),
        "consider": (
            "One imageable story moment per hero shell (environment + subject). "
            "No FOV/lens/lighting language — MapCog owns multi-cam angles."
        ),
        "stage1_editable": True,
        "after_freeze": True,
    },
    # ── Entity identity (structural vs prose) ────────────────────────────
    {
        "path": "cast.*.name|display_name|age|summary|significance|sketch_status",
        "layer": "entity_shell",
        "writers": ["lucid_sketch", "graph_edit"],
        "downstream": "Bible arbitration, UI entity cards, MapCog roster attach, enrich focus.",
        "consider": (
            "Bible: significance=dramatic function in THIS story; summary=one breath identity. "
            "Not wardrobe. Thin significance/summary are OPEN findings for Bible."
        ),
        "stage1_editable": True,
        "after_freeze": True,
    },
    {
        "path": "cast.*.identity.* / state_variants / age_variants",
        "layer": "appearance",
        "writers": ["field_enrich", "stage2"],
        "downstream": "Phase 4 cast refs, Phase 5 cast_visible composites.",
        "consider": "Do NOT fill at topology edit. Use fields_to_enrich / ledger instead.",
        "stage1_editable": False,
        "after_freeze": True,
    },
    {
        "path": "locations.*.description|appearance|floorplan",
        "layer": "environment",
        "writers": ["field_enrich", "stage2", "mapcog"],
        "downstream": "Location refs, directional engine, MapCog world.",
        "consider": "Stage 1: name + significance only. Floorplan after Stage 1 / MapCog.",
        "stage1_editable": False,
        "after_freeze": True,
    },
    # ── Spatial / gen (never Stage 1 invent) ─────────────────────────────
    {
        "path": "frames.*.act_frame|camera_facing|scene_intent|spatial_grounding",
        "layer": "spatial",
        "writers": ["mapcog", "stage2"],
        "downstream": "Phase 5 load act_frame; directional blocking.",
        "consider": "Never invent in graph_edit. Empty until MapCog/Stage 2.",
        "stage1_editable": False,
        "after_freeze": True,
    },
    {
        "path": "frames.*.shot_description|lighting|emotion|background_visual_description",
        "layer": "prompt",
        "writers": ["stage2"],
        "downstream": "Phase 5 image prompt assembly.",
        "consider": "Stage 2 only. Stage 1 may seed narrative_beat only.",
        "stage1_editable": False,
        "after_freeze": True,
    },
    {
        "path": "frames.*.composed_image_path|video_path|storage_*",
        "layer": "media",
        "writers": ["phase4", "phase5", "phase6"],
        "downstream": "Studio media, export.",
        "consider": "Never write in graph_edit.",
        "stage1_editable": False,
        "after_freeze": False,
    },
    {
        "path": "culled_items|sketch_meta|correction_ledger|entity_presence",
        "layer": "meta",
        "writers": ["lucid_sketch", "graph_edit"],
        "downstream": "Corrector context, audit.",
        "consider": "Keep culled history; append correction_ledger on every edit.",
        "stage1_editable": True,
        "after_freeze": True,
    },
    {
        "path": "claim_meta.topology_frozen",
        "layer": "gate",
        "writers": ["stage1_approve"],
        "downstream": "Blocks topology mutations; allows enrich/MapCog.",
        "consider": "Set only on Stage 1 (skeleton) approve.",
        "stage1_editable": False,
        "after_freeze": False,
    },
]


def field_usage_for_prompt(*, stage1_only: bool = True, max_chars: int = 6000) -> str:
    """Render catalog as compact prompt text for graph-edit agents."""
    lines = [
        "FIELD USAGE (end schema — edit with intent):",
        "layer | path | downstream | consider | stage1_editable",
    ]
    for row in FIELD_USAGE:
        if stage1_only and not row.get("stage1_editable") and row.get("layer") not in {
            "appearance",
            "environment",
            "spatial",
            "prompt",
            "media",
        }:
            # Still show non-editable as bans
            pass
        editable = "yes" if row.get("stage1_editable") else "NO"
        lines.append(
            f"- [{row['layer']}] {row['path']}\n"
            f"  writers={','.join(row['writers'])} stage1_edit={editable}\n"
            f"  used_by: {row['downstream']}\n"
            f"  consider: {row['consider']}"
        )
    text = "\n".join(lines)
    if len(text) > max_chars:
        return text[: max_chars - 20] + "\n… [truncated]\n"
    return text


def banned_stage1_field_prefixes() -> tuple[str, ...]:
    return (
        "shot_description",
        "background_visual",
        "camera_facing",
        "act_frame",
        "spatial_grounding",
        "composed_image",
        "video_path",
        "storage_object",
        "floorplan",
        "age_variants",
        "state_variants",
        "identity.",
    )


__all__ = [
    "FIELD_USAGE",
    "banned_stage1_field_prefixes",
    "field_usage_for_prompt",
]
