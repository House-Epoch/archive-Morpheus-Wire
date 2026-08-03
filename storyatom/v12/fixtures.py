"""Deterministic end-to-end v1.2 fixture builders (provider-independent).

These construct a complete lantern-handoff project through the same modules the
live pipeline uses: contract → evidence/canon → state checkpoints → coverage →
frames → REP → hermetic prompts → fail-closed package.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

from storyatom.graph.coalesce import coalesce
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxProject
from storyatom.v12.canon import decide_delta, freeze_pipeline_canon, install_frozen_canon, make_evidence, propose_delta, route_project_mode
from storyatom.v12.contracts import compile_creative_policy, compile_project_contract, stable_hash
from storyatom.v12.coverage import direct_scene, plan_coverage
from storyatom.v12.dialogue import frame_dialogue_binding, source_dialogue_turn
from storyatom.v12.prompts import canonical_prompt_input, project_prompt
from storyatom.v12.rep import PATCH_ALLOWLIST, build_coordination_graph, coordinate, rep_message
from storyatom.v12.scope import compile_narrative_selection
from storyatom.v12.state import initial_timeline, reduce_event, resolve_frame_state, scene_checkpoint
from storyatom.wiki.model import build_wiki_model
from storyatom.wiki.pdf_render import render_wiki_pdf

SOURCE_TEXT = (
    "Mara holds a lit lantern in the watch hall.\n"
    "Keep it lit until dawn.\n"
    "Mara transfers the lantern to Ivo, who accepts the duty.\n"
)
DIALOGUE_TEXT = "Keep it lit until dawn."


def _stamp(data: dict[str, Any], phase: str, *, canon_hash: str | None = None) -> dict[str, Any]:
    out = dict(data)
    out["schema_version"] = "1.2"
    out["producer_version"] = "storyatom-v1.2"
    out["wire_phase"] = phase
    if canon_hash:
        out["canon_hash"] = canon_hash
    return out


def lantern_world() -> dict[str, Any]:
    return {
        "world": {"era": "night watch", "advancements": "low", "species": {}},
        "cast": [
            {
                "id": "cast_mara",
                "name": "Mara",
                "genotype": {"species": "human"},
                "ages": [
                    {
                        "id": "age_mara_adult",
                        "label": "adult",
                        "states": [
                            {
                                "id": "state_mara_duty",
                                "wardrobe_state_id": "wardrobe_duty",
                                "condition_state_id": "condition_dry",
                                "grooming_state_id": "grooming_braid",
                                "transformation_state_id": None,
                                "appearance": "duty coat, braided hair",
                            }
                        ],
                    }
                ],
            },
            {
                "id": "cast_ivo",
                "name": "Ivo",
                "genotype": {"species": "human"},
                "ages": [
                    {
                        "id": "age_ivo_adult",
                        "label": "adult",
                        "states": [
                            {
                                "id": "state_ivo_watch",
                                "wardrobe_state_id": "wardrobe_watch",
                                "condition_state_id": "condition_dry",
                                "grooming_state_id": "grooming_short",
                                "transformation_state_id": None,
                                "appearance": "watch cloak, short hair",
                            }
                        ],
                    }
                ],
            },
        ],
        "locations": [
            {
                "id": "loc_watchhouse",
                "name": "Watchhouse",
                "description": "Stone watch hall",
                "interior": {
                    "sub_locations": [
                        {
                            "id": "subloc_hall",
                            "name": "hall",
                            "north_view": "north corridor",
                            "northeast_view": "northeast door",
                            "southeast_view": "southeast wall",
                            "south_view": "south arch",
                            "southwest_view": "southwest stair",
                            "northwest_view": "northwest window",
                        }
                    ]
                },
            }
        ],
        "props": [
            {
                "id": "prop_lantern",
                "name": "Lantern",
                "appearance": {"states": [{"id": "propstate_lit", "appearance": "amber flame"}]},
            }
        ],
        "factions": [],
    }


def lantern_story(*, evidence_id: str) -> dict[str, Any]:
    turn = source_dialogue_turn(
        "dlg_014",
        "cast_mara",
        ["cast_ivo"],
        DIALOGUE_TEXT,
        14,
        [evidence_id],
        source_span={"line_start": 2, "line_end": 2},
        delivery={"emotion": "guarded concern", "volume": "quiet", "pace": "measured", "interruption": None},
    )
    return {
        "logline": "Mara transfers a lit lantern and its duty to Ivo.",
        "time_span": "one minute before dawn",
        "narratives": [
            {
                "id": "nar_duty",
                "title": "Duty transfer",
                "synopsis": "Mara hands the lantern and its duty to Ivo.",
                "order": 1,
                "priority": 10,
                "entity_ids": ["cast_mara", "cast_ivo", "prop_lantern"],
                "structural_role": "climax",
                "is_resolution": False,
            },
            {
                "id": "nar_resolution",
                "title": "Resolution",
                "synopsis": "Ivo keeps the lantern lit.",
                "order": 2,
                "priority": 1,
                "entity_ids": ["cast_ivo", "prop_lantern"],
                "structural_role": "resolution",
                "is_resolution": True,
            },
        ],
        "dialogue_turns": [turn],
        "dialogue": [],
        "key_events": [
            {
                "id": "key_handoff",
                "order": 1,
                "priority": 10,
                "entity_ids": ["cast_mara", "cast_ivo", "prop_lantern"],
                "structural_role": "climax",
                "is_resolution": False,
            }
        ],
        "assumptions": [],
    }


def lantern_event(*, rain: bool = False) -> dict[str, Any]:
    mutations: list[dict[str, Any]] = []
    if rain:
        mutations.append(
            {
                "id": "transition_rain",
                "kind": "cast_axis",
                "trigger": "rain soaks Mara",
                "axis": "condition_state_id",
                "cast_id": "cast_mara",
                "value": "condition_rain_wet",
            }
        )
    mutations.append(
        {
            "id": "transition_lantern",
            "kind": "prop_transfer",
            "trigger": "Ivo grips the handle",
            "prop_id": "prop_lantern",
            "from_holder_id": "cast_mara",
            "to_holder_id": "cast_ivo",
            "from_sector": 0,
            "to_sector": 0,
        }
    )
    return {
        "id": "event_handoff",
        "order": 1,
        "description": "Mara transfers the lantern to Ivo.",
        "location_id": "loc_watchhouse",
        "sub_location_id": "subloc_hall",
        "relevant_sectors": [0],
        "participants": [{"cast_id": "cast_mara"}, {"cast_id": "cast_ivo"}],
        "preconditions": [
            {"kind": "prop_field", "prop_id": "prop_lantern", "field": "holder_id", "equals": "cast_mara"},
        ],
        "state_mutations": mutations,
        "postconditions": [
            {"kind": "prop_field", "prop_id": "prop_lantern", "field": "holder_id", "equals": "cast_ivo"},
        ],
        "dialogue_turn_ids": ["dlg_014"],
        "dialogue_phases": {"dlg_014": "before"},
        "visual_obligations": ["show lantern holder transfer", "show speaking and reaction"],
        "continuity_risk_tags": [],
        "evidence_ids": [],
        "entities": {
            "present": {
                "cast_age_state": [
                    {"cast_id": "cast_mara", "age_id": "age_mara_adult", "wardrobe_state_id": "wardrobe_duty"},
                    {"cast_id": "cast_ivo", "age_id": "age_ivo_adult", "wardrobe_state_id": "wardrobe_watch"},
                ],
                "prop_state": [
                    {
                        "prop_id": "prop_lantern",
                        "holder_id": "cast_mara",
                        "condition_state_id": "propstate_lit",
                        "location_id": "loc_watchhouse",
                        "container_id": None,
                        "visible": True,
                    }
                ],
            }
        },
    }


def _pointer_from_checkpoint(checkpoint: dict[str, Any], cast_ids: list[str], prop_ids: list[str]) -> dict[str, Any]:
    cast_rows = []
    for cast_id in cast_ids:
        row = checkpoint["cast"][cast_id]
        cast_rows.append(
            {
                "cast_id": cast_id,
                "age_id": row.get("age_id"),
                "wardrobe_state_id": row.get("wardrobe_state_id"),
                "condition_state_id": row.get("condition_state_id"),
                "grooming_state_id": row.get("grooming_state_id"),
                "transformation_state_id": row.get("transformation_state_id"),
            }
        )
    prop_rows = []
    for prop_id in prop_ids:
        row = checkpoint["props"][prop_id]
        prop_rows.append(
            {
                "prop_id": prop_id,
                "holder_id": row.get("holder_id"),
                "condition_state_id": row.get("condition_state_id"),
                "location_id": row.get("location_id"),
                "container_id": row.get("container_id"),
                "visible": row.get("visible", True),
            }
        )
    return {"cast_age_state": cast_rows, "prop_state": prop_rows}


def build_lantern_project(
    sandbox_root: Path,
    *,
    name: str = "lantern-fixture",
    project_mode: str = "extraction",
    creative_freedom: str = "balanced",
    deliverable: str = "short_film",
    creative_overrides: dict[str, str] | None = None,
    mandatory_anchor_ids: list[str] | None = None,
    rain: bool = False,
    inject: dict[str, Any] | None = None,
    package: bool = True,
    render_wiki: bool = True,
) -> tuple[SandboxProject, dict[str, Any] | None]:
    """Build the mandatory lantern handoff project and optionally package it."""
    project = SandboxProject.create(
        sandbox_root,
        name,
        creative_freedom=creative_freedom,
        scope=deliverable,
        project_mode=project_mode,
        advanced={
            "creative_overrides": creative_overrides or {},
            "mandatory_anchor_ids": mandatory_anchor_ids or ["nar_duty"],
            "locks": {"dialogue_turn_id": "dlg_014"},
            "scope": {"deliverable": deliverable, "dialogue_coverage": "speaker_and_reaction"},
        },
    )
    contract = project.read_json("graph/project_contract.json")
    # Source intake artifacts
    project.write_text("intake/raw/lantern.txt", SOURCE_TEXT)
    project.write_json(
        P.INTAKE_MANIFEST,
        {
            "files": [
                {
                    "original_name": "lantern.txt",
                    "sha256": stable_hash(SOURCE_TEXT),
                    "source_id": "source_lantern",
                    "rel": "intake/raw/lantern.txt",
                }
            ]
        },
    )
    lines = SOURCE_TEXT.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    project.write_json(
        P.SOURCE_GRID_JSON,
        {
            "format": "storyatom.source_grid/v1",
            "files": ["lantern.txt"],
            "line_count": len(lines),
            "lines": [
                {"line": i + 1, "indent": 0, "text": line, "file": "lantern.txt"}
                for i, line in enumerate(lines)
            ],
            "assets": [],
        },
    )
    project.write_text(P.SOURCE_GRID_TXT, SOURCE_TEXT)

    evidence = make_evidence(
        "source_lantern",
        "text",
        {"line_start": 2, "line_end": 2},
        DIALOGUE_TEXT,
    )
    world = lantern_world()
    story = lantern_story(evidence_id=evidence["id"])
    # Deliverable-bound narrative selection changes which moments freeze into canon.
    selection_rows = []
    for index, item in enumerate((story.get("narratives") or []) + (story.get("key_events") or [])):
        if isinstance(item, dict) and item.get("id"):
            selection_rows.append(
                {
                    "id": item["id"],
                    "order": item.get("order", index),
                    "priority": item.get("priority", 0),
                    "entity_ids": item.get("entity_ids") or [],
                    "is_resolution": bool(item.get("is_resolution")),
                    "structural_role": item.get("structural_role"),
                }
            )
    scope_plan = compile_narrative_selection(
        contract["scope_contract"],
        selection_rows,
        mandatory_anchor_ids=contract.get("mandatory_anchor_ids") or [],
    )
    project.write_json("graph/scope_plan.json", scope_plan)
    selected = set(scope_plan["selected_moment_ids"])
    story["narratives"] = [row for row in story.get("narratives") or [] if row.get("id") in selected]
    story["key_events"] = [row for row in story.get("key_events") or [] if row.get("id") in selected]
    if rain:
        world["cast"][0]["ages"][0]["states"][0]["condition_state_id"] = "condition_dry"
    event = lantern_event(rain=rain)
    scene = {
        "id": "scene_001",
        "order": 1,
        "title": "Watch hall transfer",
        "dramatic_purpose": "transfer the lantern duty",
        "narrative_ids": ["nar_duty"],
        "location_id": "loc_watchhouse",
        "sub_location_id": "subloc_hall",
        "participants": [{"cast_id": "cast_mara"}, {"cast_id": "cast_ivo"}],
        "ordered_action_summary": ["Mara speaks", "lantern handoff", "Ivo accepts"],
        "dialogue_turn_ids": ["dlg_014"],
        "visual_obligations": ["show lantern holder transfer"],
        "continuity_risks": [],
    }
    beat = {
        "id": "beat_handoff",
        "order": 1,
        "purpose": "handoff",
        "tension": {"emotional": "guarded"},
        "pace": "measured",
        "events": [event],
    }

    project.write_json(P.GRAPH_WORLD, _stamp(world, "world"))
    project.write_json(P.GRAPH_STORY, _stamp(story, "story"))
    project.write_json(P.GRAPH_ENTITIES, _stamp({"cast": {}, "locations": {}, "props": {}}, "enrich"))
    project.write_json(P.GRAPH_SCENES, _stamp({"scenes": [scene], "assumptions": [], "has_more": False}, "scenes"))
    beats_doc = {
        "by_scene": {
            "scene_001": {
                "parent_scene_id": "scene_001",
                "beats": [beat],
                "has_more": False,
            }
        }
    }
    project.write_json(P.GRAPH_BEATS, _stamp(beats_doc, "beats"))

    route = route_project_mode(project_mode, source_ids=["source_lantern"])
    route["evidence"] = [evidence]
    project.write_json("graph/mode_route.json", route)
    canon = freeze_pipeline_canon(route, world, story, creative_policy=contract["creative_policy"])
    install_frozen_canon(
        project,
        canon,
        {
            "canon": ["scenes", "beats", "state", "coverage", "frames", "rep", "prompts", "package"],
            "event_handoff": ["cov_*", "frame_*"],
        },
    )
    canon_hash = project.read_json("graph/canon.json")["canon_hash"]

    cast_initial = [
        {
            "cast_id": "cast_mara",
            "age_id": "age_mara_adult",
            "wardrobe_state_id": "wardrobe_duty",
            "condition_state_id": "condition_dry",
            "grooming_state_id": "grooming_braid",
            "transformation_state_id": None,
        },
        {
            "cast_id": "cast_ivo",
            "age_id": "age_ivo_adult",
            "wardrobe_state_id": "wardrobe_watch",
            "condition_state_id": "condition_dry",
            "grooming_state_id": "grooming_short",
            "transformation_state_id": None,
        },
    ]
    prop_initial = [
        {
            "prop_id": "prop_lantern",
            "holder_id": "cast_mara",
            "condition_state_id": "propstate_lit",
            "location_id": "loc_watchhouse",
            "container_id": None,
            "visible": True,
        }
    ]
    timeline = initial_timeline(timeline_id="main", cast=cast_initial, props=prop_initial)
    all_checkpoints = [scene_checkpoint(timeline, "scene_001", "scene_entry")]
    timeline, event_points = reduce_event(timeline, event)
    all_checkpoints.extend(event_points)
    all_checkpoints.append(scene_checkpoint(timeline, "scene_001", "scene_exit"))
    scene_plan = direct_scene(
        {"id": "scene_001", "beats": [{"events": [event]}]},
        [row for row in all_checkpoints if row.get("event_id") == "event_handoff"],
        six_sector_geography={"sectors": [0, 60, 120, 180, 240, 300], "establishing_sector": 0},
    )
    ledger = project.read_json("graph/budget_ledger.json")
    coverage, ledger = plan_coverage(
        scene_plan,
        [event],
        {"event_handoff": event_points},
        dialogue_coverage=contract["scope_contract"]["dialogue_coverage"],
        ledger=ledger,
        deliverable=deliverable,
    )
    project.write_json("graph/budget_ledger.json", ledger)
    project.write_json(
        "graph/state_timeline.json",
        {**timeline, "canon_hash": canon_hash},
    )
    project.write_json(
        "graph/state_checkpoints.json",
        {"schema_version": "1.2", "canon_hash": canon_hash, "checkpoints": all_checkpoints},
    )
    project.write_json(
        "graph/scene_shot_plans.json",
        {"schema_version": "1.2", "canon_hash": canon_hash, "scene_shot_plans": [scene_plan]},
    )
    project.write_json(
        "graph/coverage.json",
        {
            "schema_version": "1.2",
            "canon_hash": canon_hash,
            "sealed": True,
            "coverage_slots": coverage["coverage_slots"],
            "obligations": coverage["obligations"],
            "waivers": coverage["waivers"],
        },
    )

    checkpoint_by_id = {row["id"]: row for row in all_checkpoints}
    frames: list[dict[str, Any]] = []
    for slot in coverage["coverage_slots"]:
        before = checkpoint_by_id[slot["checkpoint_before_id"]]
        after = checkpoint_by_id[slot["checkpoint_after_id"]]
        transitions = set(slot.get("transition_ids") or [])
        if slot.get("moment_within_event") == "after":
            active = after
        elif transitions:
            active = next(
                (
                    row
                    for row in event_points
                    if row["moment"] == "during" and transitions.intersection(row.get("transition_ids") or [])
                ),
                after,
            )
        else:
            active = before
        visible = _pointer_from_checkpoint(active, ["cast_mara", "cast_ivo"], ["prop_lantern"])
        turn = story["dialogue_turns"][0]
        role = slot.get("dialogue_role") or "none"
        phase = "speaking" if role == "speaker" else "response" if role == "listener" else "aftermath"
        binding = frame_dialogue_binding(turn if role != "none" else None, role, phase)
        frame = {
            "id": f"frame_{slot['id']}",
            "event_id": "event_handoff",
            "parent_beat_id": "beat_handoff",
            "parent_scene_id": "scene_001",
            "coverage_slot_id": slot["id"],
            "shot_description": f"{slot['slot_type']} of Mara and Ivo at the lantern transfer.",
            "camera": {
                "angle": "eye level",
                "focus": "lantern",
                "focal_length": "50mm",
                "view_sector": slot["view_sector"],
                "shot_scale": "medium" if "dialogue" in slot["slot_type"] else "wide",
                "movement": "static",
            },
            "staging": {"screen_position": "center", "gaze": "lantern"},
            "performance": {},
            "pose": {},
            "visible": visible,
            "decision_summary": slot["slot_type"],
            "decision_confidence": 0.9,
            "sensitivities": [
                {
                    "coordination_variable": "camera.shot_scale",
                    "preferred_adjustment": "medium",
                    "affected_neighbor_ids": [],
                    "priority": 1,
                    "confidence": 0.7,
                }
            ],
            **binding,
        }
        frames.append(frame)

    adjacency = build_coordination_graph(frames)

    def message_builder(frame: dict[str, Any], neighbors: list[dict[str, Any]], round_number: int) -> dict[str, Any]:
        sensitivities = []
        for row in frame.get("sensitivities") or []:
            if row.get("coordination_variable") in PATCH_ALLOWLIST:
                sensitivities.append(
                    {
                        **row,
                        "affected_neighbor_ids": row.get("affected_neighbor_ids")
                        or [item["id"] for item in neighbors],
                    }
                )
        return rep_message(
            frame["id"],
            {"summary": frame.get("decision_summary", "")},
            sensitivities,
            confidence=float(frame.get("decision_confidence", 0)),
        )

    rep_state = coordinate(
        frames,
        adjacency,
        message_builder,
        locks_by_frame={frame["id"]: {"dialogue_turn_id": "dlg_014"} for frame in frames},
        max_rounds=4,
    )
    frames = [rep_state["state"][frame["id"]] for frame in frames]

    turn_by_id = {row["id"]: row for row in story["dialogue_turns"]}
    projections = []
    for frame in frames:
        slot = next(row for row in coverage["coverage_slots"] if row["id"] == frame["coverage_slot_id"])
        dialogue_turn = turn_by_id.get(frame.get("dialogue_turn_id"))
        cast_rows = [
            {
                "name": "Mara" if pointer["cast_id"] == "cast_mara" else "Ivo",
                "appearance": (
                    f"identity=human; age={pointer.get('age_id')}; wardrobe={pointer.get('wardrobe_state_id')}; "
                    f"condition={pointer.get('condition_state_id')}; grooming={pointer.get('grooming_state_id')}"
                ),
            }
            for pointer in (frame.get("visible") or {}).get("cast_age_state") or []
        ]
        prop_rows = [
            {
                "name": "Lantern",
                "state": pointer.get("condition_state_id"),
                "holder_id": pointer.get("holder_id"),
                "location_id": pointer.get("location_id"),
                "container_id": pointer.get("container_id"),
            }
            for pointer in (frame.get("visible") or {}).get("prop_state") or []
        ]
        medium = contract["scope_contract"]["medium"]
        if medium == "cinematic_storyboard":
            medium_for_dialogue = "cinematic_storyboard"
        else:
            medium_for_dialogue = medium
        lineage = {
            "canon_hash": canon_hash,
            "evidence_ids": [evidence["id"]],
            "coverage_slot_id": slot["id"],
            "checkpoint_before_id": slot["checkpoint_before_id"],
            "checkpoint_after_id": slot["checkpoint_after_id"],
            "context_packet_hash": stable_hash({"slot": slot["id"], "frame": frame["id"]}),
            "rep_coordination_hash": rep_state["coordination_hash"],
        }
        canonical = canonical_prompt_input(
            frame,
            medium=medium_for_dialogue,
            style="cinematic night watch",
            location={
                "name": "Watchhouse hall",
                "view_sector": frame["camera"]["view_sector"],
                "view_description": "north corridor",
            },
            time_weather_light={"time": "pre-dawn", "weather": "rain" if rain else "clear", "light": "lantern"},
            cast=cast_rows,
            props=prop_rows,
            continuity_carry=["lantern remains lit"],
            current_delta=[slot["slot_type"]],
            asset_refs=[],
            dialogue_turn=dialogue_turn,
            lineage=lineage,
        )
        projections.append(project_prompt(canonical, adapter="generic"))

    project.write_json("graph/rep_state.json", {**rep_state, "canon_hash": canon_hash})
    project.write_json(
        "graph/prompt_projections.json",
        {"schema_version": "1.2", "canon_hash": canon_hash, "prompt_projections": projections},
    )
    frames_doc = _stamp(
        {
            "frames": frames,
            "coverage_slots": coverage["coverage_slots"],
            "scene_shot_plans": [scene_plan],
            "rep_states": [rep_state],
            "prompt_projections": projections,
        },
        "frames",
        canon_hash=canon_hash,
    )
    # Stamp descendant artifacts that package validates for canon_hash.
    for path in (
        P.GRAPH_ENTITIES,
        P.GRAPH_SCENES,
        P.GRAPH_BEATS,
        "graph/state_timeline.json",
        "graph/state_checkpoints.json",
        "graph/scene_shot_plans.json",
        "graph/coverage.json",
        "graph/rep_state.json",
        "graph/prompt_projections.json",
    ):
        if project.exists(path):
            doc = project.read_json(path)
            if isinstance(doc, dict):
                doc["canon_hash"] = canon_hash
                project.write_json(path, doc)
    project.write_json(P.GRAPH_FRAMES, frames_doc)
    project.write_json(P.phase_output("frames"), frames_doc)

    inject = inject or {}
    if inject.get("dangling_id"):
        frames_doc = project.read_json(P.GRAPH_FRAMES)
        frames_doc["frames"][0]["event_id"] = "event_missing"
        project.write_json(P.GRAPH_FRAMES, frames_doc)
    if inject.get("invalid_state_transition"):
        cp = project.read_json("graph/state_checkpoints.json")
        for row in cp["checkpoints"]:
            if row.get("moment") == "after" and row.get("event_id") == "event_handoff":
                row["props"]["prop_lantern"]["holder_id"] = "cast_mara"
        project.write_json("graph/state_checkpoints.json", cp)
    if inject.get("missing_dialogue_coverage"):
        # Drop one frame while leaving its sealed coverage slot — package must hard-fail.
        frames_doc = project.read_json(P.GRAPH_FRAMES)
        dropped = frames_doc["frames"].pop(0)
        frames_doc["prompt_projections"] = [
            row for row in frames_doc["prompt_projections"] if row.get("frame_id") != dropped.get("id")
        ]
        project.write_json(P.GRAPH_FRAMES, frames_doc)
    if inject.get("wrong_prop_holder"):
        frames_doc = project.read_json(P.GRAPH_FRAMES)
        slot_by_id = {row["id"]: row for row in coverage["coverage_slots"]}
        onset = next(
            row
            for row in frames_doc["frames"]
            if (slot_by_id.get(row.get("coverage_slot_id")) or {}).get("slot_type") == "action_onset"
        )
        for pointer in (onset.get("visible") or {}).get("prop_state") or []:
            pointer["holder_id"] = "cast_ivo"
        project.write_json(P.GRAPH_FRAMES, frames_doc)
    if inject.get("prompt_contradiction"):
        frames_doc = project.read_json(P.GRAPH_FRAMES)
        frames_doc["prompt_projections"][0]["frame_hash"] = "0" * 64
        project.write_json(P.GRAPH_FRAMES, frames_doc)

    graph = None
    if package:
        graph = coalesce(project)
        if render_wiki and graph.get("package_acceptance", {}).get("package_allowed"):
            wiki_model = build_wiki_model(graph)
            project.write_json(P.WIKI_MODEL, wiki_model)
            render_wiki_pdf(wiki_model, project.resolve(P.PROJECT_WIKI_PDF))
    return project, graph


def rain_condition_project(sandbox_root: Path, **kwargs: Any) -> tuple[SandboxProject, dict[str, Any] | None]:
    return build_lantern_project(sandbox_root, name=kwargs.pop("name", "rain-fixture"), rain=True, **kwargs)
