"""Read-only Studio projection for the canonical graph-v5 pipeline state."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

from pipeline.ensemble.spec import PIPELINE_ENGINE, PIPELINE_ENGINE_ALIASES, uses_ensemble_engine
from pipeline.graph.v5.dirty import plan_dirty
from pipeline.graph.v5.invalidation import (
    SPATIAL_FIELD_CASCADE,
    emit_spatial_projection,
    emit_workspace_projection,
    merge_dirty,
)
from pipeline.graph.v5.models import (
    CastNode,
    LocationNode,
    NarrativeGraphV5,
    PropNode,
    stamp_content_hash,
)
from web.workspace_dialogue import dedupe_dialogue_records

LOGGER = logging.getLogger(__name__)


def _resolved_payload(value: dict[str, Any]) -> dict[str, Any]:
    """Apply agent injects to a raw graph payload, if it carries any.

    This is the read boundary the Studio and Morpheus's own read tools share,
    so an inject becomes visible to both at the same moment. Reading the
    authored values here is what would make an agent edit invisible in the UI
    and unverifiable by the agent — the exact pairing that produced a
    fabricated "I read it back and it's already there".

    The empty case returns the payload untouched. Nearly every project has no
    injects and this sits on a hot path, so it must not pay to validate a whole
    graph through pydantic to discover there was nothing to apply.
    """
    if not value.get("injects"):
        return value
    from pipeline.agent.graph_sdk import resolve_injects
    from pipeline.graph.v5.models import NarrativeGraphV5

    # A resolution failure used to be swallowed and the AUTHORED payload
    # returned — which is what the paragraph above calls the exact pairing that
    # produced a fabricated "I read it back and it's already there". Silently
    # serving pre-edit values as if they were current is the worst available
    # outcome: the user sees their change missing, the agent verifies against
    # the same wrong read, and nothing anywhere records that resolution failed.
    #
    # It stays non-fatal, because a malformed inject must not brick a
    # workspace, but it is now loud and it is labelled: readers can tell
    # "no override applies" from "the override could not be applied".
    try:
        resolved = resolve_injects(NarrativeGraphV5.model_validate(value))
    except Exception as exc:  # noqa: BLE001 - reported, then degraded
        LOGGER.error(
            "inject_resolution_failed injects=%d error=%s",
            len(value.get("injects") or []),
            exc,
            exc_info=True,
        )
        degraded = dict(value)
        degraded["inject_resolution_error"] = f"{type(exc).__name__}: {exc}"[:300]
        return degraded
    return resolved.model_dump(mode="json")


def load_graph_v5_authored(project_dir: Path) -> dict[str, Any]:
    """The graph exactly as Story Atom left it. Writers use this.

    Injects are NOT applied. A writer that read the resolved graph would save
    an agent override into the authored node and the override would stop being
    reversible.
    """
    return _load_graph_v5_payload(project_dir, resolve=False)


def load_graph_v5(project_dir: Path) -> dict[str, Any]:
    """What the project currently says: authored, with agent injects resolved.

    This is the reader default, shared by the Studio projection and Morpheus's
    own read tools, so an edit becomes visible to both at the same moment.
    """
    return _load_graph_v5_payload(project_dir, resolve=True)


def _load_graph_v5_payload(project_dir: Path, *, resolve: bool) -> dict[str, Any]:
    path = project_dir / "graph" / "narrative_graph.v5.json"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(value, dict) or value.get("schema_version") != 5:
        return {}
    if resolve:
        value = _resolved_payload(value)
    project = value.get("project") if isinstance(value.get("project"), dict) else {}
    if not project.get("pipeline_engine"):
        try:
            onboarding = json.loads(
                (project_dir / "source_files" / "onboarding_config.json").read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            onboarding = {}
        if uses_ensemble_engine(onboarding):
            project["pipeline_engine"] = PIPELINE_ENGINE
            value["project"] = project
    if is_direct_graph(value):
        project["pipeline_spec_version"] = project.get("pipeline_spec_version") or "0.2.1"
        gates = [item for item in project.get("gates") or [] if isinstance(item, dict)]
        if not any(item.get("name") == "script" for item in gates):
            references = next((item for item in gates if item.get("name") == "references"), {})
            timeline_index = next(
                (index for index, item in enumerate(gates) if item.get("name") == "timeline"),
                len(gates),
            )
            approved = bool(value.get("frames"))
            gates.insert(
                timeline_index,
                {
                    "name": "script",
                    "status": "approved" if approved else "pending",
                    "revision": 1,
                    "approved_by": "v0.2.1-read-migration" if approved else "",
                    "approved_at": "",
                    "evidence_hash": str(references.get("evidence_hash") or "") if approved else "",
                },
            )
            project["gates"] = gates
            if not approved and references.get("status") == "approved":
                project["current_gate"] = "script"
            value["project"] = project
    return value


def is_direct_graph(graph: dict[str, Any]) -> bool:
    project = graph.get("project") if isinstance(graph.get("project"), dict) else {}
    return str(project.get("pipeline_engine") or "").strip() in PIPELINE_ENGINE_ALIASES


def project_is_direct_graph(project_dir: Path) -> bool:
    """True for direct v0.2.1 ensemble projects, read straight off disk.

    The one-liner every legacy-graph caller needs before it reaches for
    `pipeline.graph.store.GraphStore`. On a direct project the canonical graph
    is `graph/narrative_graph.v5.json`, and `graph/narrative_graph.json` is a
    byte-for-byte mirror of it written by the snapshot dual-write
    (`persistence/runtime.py`, `persistence/graph_snapshots.py`) — so the legacy
    loader validates v5 lists against legacy dict registries and always raises
    `GraphSchemaDriftError`. Callers use this to take the v5 branch instead.
    """
    return is_direct_graph(load_graph_v5(project_dir))


def _project_state_row(item: dict[str, Any]) -> dict[str, Any]:
    """Project one EntityState onto the legacy Studio state-variant card shape."""
    row = dict(item)
    media = str(row.get("media_path") or row.get("image_path") or "").strip()
    if not media:
        for artifact in row.get("reference_artifact_ids") or []:
            candidate = str(artifact or "").strip()
            if candidate:
                media = candidate
                break
    if media:
        row.setdefault("media_path", media)
        row.setdefault("image_path", media)
        row.setdefault("storage_object_path", media)
    # Prefer human name/label for UI cards; keep machine state_id as tag.
    label = str(row.get("label") or row.get("name") or row.get("state_id") or "").strip()
    if label:
        row["label"] = label
        row["name"] = label
        row["summary"] = str(row.get("summary") or row.get("description") or label).strip()
    return row


def _states_by_id(value: Any) -> dict[str, dict[str, Any]]:
    """Index entity states by id for the legacy Studio read model.

    Graph-v5 stores rendered media on ``reference_artifact_ids``. Studio state
    cards read ``media_path`` / ``image_path``. Project the first artifact onto
    those keys so cast/prop state variants show as ready after cloud unlink.

    When states carry ``age_id``, keys are ``{age_id}:{state_id}`` so ages do
    not collide on pure state ids. Flat (no age) states keep the pure id key.
    """
    out: dict[str, dict[str, Any]] = {}
    for item in value or []:
        if not isinstance(item, dict) or not item.get("state_id"):
            continue
        row = _project_state_row(item)
        state_id = str(item.get("state_id")).strip()
        age_id = str(item.get("age_id") or "").strip()
        key = f"{age_id}:{state_id}" if age_id and age_id != "default" else state_id
        out[key] = row
    return out


def _age_variants_from_states(value: Any) -> dict[str, dict[str, Any]]:
    """Group cast EntityState rows into Studio ``age_variants[age].states[state]``."""
    ages: dict[str, dict[str, Any]] = {}
    for item in value or []:
        if not isinstance(item, dict) or not item.get("state_id"):
            continue
        age_id = str(item.get("age_id") or "").strip()
        if not age_id or age_id == "default":
            continue
        state_id = str(item.get("state_id")).strip()
        row = _project_state_row(item)
        bucket = ages.setdefault(
            age_id,
            {
                "tag": age_id,
                "label": age_id.replace("_", " "),
                "states": {},
            },
        )
        bucket["states"][state_id] = row
    return ages


def _registry(items: Any, id_key: str, convert: Any) -> dict[str, dict[str, Any]]:
    output: dict[str, dict[str, Any]] = {}
    for item in items or []:
        if not isinstance(item, dict):
            continue
        item_id = str(item.get(id_key) or "").strip()
        if item_id:
            output[item_id] = convert(item)
    return output


def _merge_registry(
    legacy: dict[str, Any],
    name: str,
    projected: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    existing = legacy.get(name) if isinstance(legacy.get(name), dict) else {}
    merged = {str(key): dict(value) for key, value in existing.items() if isinstance(value, dict)}
    for item_id, item in projected.items():
        merged[item_id] = {**merged.get(item_id, {}), **item}
    return merged


def dialogue_speaker_label(
    line: dict[str, Any],
    cast_names: dict[str, str],
    fallback: str = "",
) -> str:
    """Who to show as the speaker of one graph-v5 dialogue line.

    Cast name first, then the name the vendor wrote, then the caller's
    placeholder. The bare ``speaker_id`` is deliberately not in that chain: a
    speaker who never resolved to a cast node has no entry in ``cast_names``,
    and printing the raw id put "cast_17" in the script tab as though a
    character were called that. Story Atom names every speaker it writes —
    including the ones who are not cast, like a guard or a voice off-panel —
    so ``speaker_name`` is the answer for exactly those lines.
    """
    speaker_id = str(line.get("speaker_id") or "").strip()
    return (
        cast_names.get(speaker_id, "")
        or str(line.get("speaker_name") or "").strip()
        or fallback
    )


def _is_cast_shaped_id(entity_id: str) -> bool:
    """True when an id names a cast member by its namespace.

    Story Atom mints principals as ``cast_``, walk-ons as ``xtr_`` and group
    plates as ``crd_``; the graph keeps those prefixes verbatim (translate does
    not rewrite ``crd_`` to ``cast_crd_``). Used where a mixed entity list has
    to be split without consulting the cast registry — consulting it drops any
    cast the registry is missing, which is a display bug dressed as a filter.
    """
    return str(entity_id or "").startswith(("cast_", "crd_", "xtr_"))


def cast_projection_first_reference(item: dict[str, Any]) -> str:
    """The image a cast card shows, from the graph's own record of it.

    The tier-neutral ``base_reference_artifact_id`` comes first. Only it can
    answer for a crowd: a crowd has no states and no ages, so the states scan
    below (and the age fallback in ``cast_item``) found nothing, and the card
    sat blank at "pending" no matter how many times the plate was rendered.
    """
    base = str(item.get("base_reference_artifact_id") or "").strip()
    if base:
        return base
    for state in item.get("states") or []:
        if isinstance(state, dict):
            for artifact in state.get("reference_artifact_ids") or []:
                if str(artifact).strip():
                    return str(artifact)
    return ""


def project_graph_v5_for_workspace(
    graph: dict[str, Any],
    legacy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Project graph-v5 authored facts into the legacy read model used by Studio."""
    if not graph:
        return dict(legacy or {})
    output = dict(legacy or {})

    cast_names = {
        str(item.get("cast_id")): str(item.get("name") or item.get("cast_id") or "")
        for item in graph.get("cast") or []
        if isinstance(item, dict) and item.get("cast_id")
    }

    _first_reference = cast_projection_first_reference

    def cast_item(item: dict[str, Any]) -> dict[str, Any]:
        phenotype = item.get("phenotype") if isinstance(item.get("phenotype"), dict) else {}
        genotype = item.get("genotype") if isinstance(item.get("genotype"), dict) else {}
        # Role = dramatic function; station = shell summary (description).
        role = str(item.get("role") or genotype.get("role") or "").strip()
        station = str(
            item.get("station")
            or genotype.get("station")
            or item.get("description")
            or ""
        ).strip()
        description = station
        tier = str(item.get("tier") or "key").strip().lower() or "key"
        if tier not in {"key", "extra", "crowd"}:
            tier = "key"
        reference = _first_reference(item)
        states = item.get("states")
        # Prefer first-class graph.ages when present; fall back to flat states.
        # Crowds are group plates — skip age state trees in the studio rail.
        age_variants: dict[str, dict[str, Any]] = {}
        if tier != "crowd":
            for age in graph.get("ages") or []:
                if not isinstance(age, dict):
                    continue
                if str(age.get("cast_id") or "") != str(item.get("cast_id") or ""):
                    continue
                source_age = str(age.get("source_age_id") or age.get("age_id") or "").strip()
                if not source_age:
                    continue
                states_map: dict[str, dict[str, Any]] = {}
                for state in age.get("states") or []:
                    if isinstance(state, dict) and state.get("state_id"):
                        states_map[str(state["state_id"])] = _project_state_row(state)
                media = ""
                for artifact in age.get("reference_artifact_ids") or []:
                    if str(artifact).strip():
                        media = str(artifact)
                        break
                if not media:
                    for state_row in states_map.values():
                        media = str(
                            state_row.get("media_path")
                            or state_row.get("image_path")
                            or ""
                        ).strip()
                        if media:
                            break
                age_variants[source_age] = {
                    "tag": source_age,
                    "age_id": age.get("age_id") or source_age,
                    "source_age_id": source_age,
                    "label": age.get("label") or source_age.replace("_", " "),
                    "years": age.get("years") or "",
                    "physiological": age.get("physiological") or {},
                    "media_path": media,
                    "image_path": media,
                    "states": states_map,
                }
            if not age_variants:
                age_variants = _age_variants_from_states(states)
        if not reference:
            # cast[].states is the optional denormalized mirror, and Story Atom
            # v1.5 leaves it empty (its states hang off the age nodes), so
            # _first_reference found nothing and every cast card rendered blank
            # at "pending" while its own age card showed the very same picture.
            # The age media was already resolved just above -- use it.
            for age_raw in age_variants.values():
                candidate = str(age_raw.get("media_path") or "").strip()
                if candidate:
                    reference = candidate
                    break
        flat_states = _states_by_id(states) if tier != "crowd" else {}
        if age_variants:
            for age_id, age_raw in age_variants.items():
                for state_id in (age_raw.get("states") or {}):
                    flat_states.pop(f"{age_id}:{state_id}", None)
                    flat_states.pop(state_id, None)
        species = str(item.get("species") or genotype.get("species") or "").strip()
        return {
            **item,
            "display_name": item.get("name") or item.get("cast_id"),
            "description": description,
            "role": role,
            "station": station,
            "tier": tier,
            "story_summary": station,
            "species": species,
            "genotype": genotype,
            "state_variants": flat_states,
            "age_variants": age_variants,
            "age_ids": list(item.get("age_ids") or []) if tier != "crowd" else [],
            "composite_path": reference,
            "composite_status": "complete" if reference else "",
            "storage_object_path": reference,
        }

    def age_item(item: dict[str, Any]) -> dict[str, Any]:
        cast_id = str(item.get("cast_id") or "")
        parent_name = cast_names.get(cast_id, cast_id)
        label = str(item.get("label") or item.get("source_age_id") or item.get("age_id") or "")
        years = str(item.get("years") or "").strip()
        display = f"{parent_name} · {label}" + (f" ({years})" if years else "")
        states_map = _states_by_id(item.get("states"))
        media = ""
        for artifact in item.get("reference_artifact_ids") or []:
            if str(artifact).strip():
                media = str(artifact)
                break
        if not media:
            for state_row in states_map.values():
                media = str(
                    state_row.get("media_path") or state_row.get("image_path") or ""
                ).strip()
                if media:
                    break
        return {
            **item,
            "type": "cast_age",
            "parent_cast_id": cast_id,
            "parent_name": parent_name,
            "display_name": display,
            "name": display,
            "description": ", ".join(
                f"{k}: {v}"
                for k, v in (item.get("physiological") or {}).items()
                if v
            ),
            "state_variants": states_map,
            "media_path": media,
            "image_path": media,
            "storage_object_path": media,
        }

    def location_item(item: dict[str, Any]) -> dict[str, Any]:
        spatial = item.get("spatial") if isinstance(item.get("spatial"), dict) else {}
        grid_artifacts = [str(x) for x in spatial.get("grid_artifact_ids") or [] if str(x).strip()]
        location_id = str(item.get("location_id") or "")
        view_assets: list[str] = []
        # Legacy read-model shape: direction_variants keyed by grid-cell key
        # ("close_eye", "north", ...) with a media_path record per rendered
        # view. Cell keys are recovered from the canonical variant filename
        # variants/{location_id}_{cell_key}.png.
        direction_variants: dict[str, dict[str, Any]] = {}
        untagged_assets: list[str] = []
        for view in item.get("camera_views") or []:
            if not isinstance(view, dict):
                continue
            asset = str(view.get("asset_path") or "").strip()
            untagged = str(view.get("untagged_asset_path") or "").strip()
            if untagged:
                untagged_assets.append(untagged)
            if not asset:
                continue
            view_assets.append(asset)
            stem = Path(asset).name.rsplit(".", 1)[0]
            if location_id and stem.startswith(f"{location_id}_"):
                cell_key = stem[len(location_id) + 1 :]
                # Full composite stamps use "{id}_grid" — not a dissected cell.
                if cell_key and cell_key not in {"grid", "primary", "ref"} and cell_key not in direction_variants:
                    direction_variants[cell_key] = {"media_path": asset}
        primary = (
            str(item.get("uploaded_base_identity") or "").strip()
            or (grid_artifacts or view_assets or [""])[0]
        )
        return {
            **item,
            "state_variants": _states_by_id(item.get("states")),
            "structures": spatial.get("structures", []),
            "primary_image_path": primary,
            "image_status": "complete" if primary else "",
            "direction_variants": direction_variants,
            "untagged_asset_paths": list(dict.fromkeys(untagged_assets)),
            "storage_object_path": primary,
        }

    def prop_item(item: dict[str, Any]) -> dict[str, Any]:
        reference = _first_reference(item)
        return {
            **item,
            "description": item.get("appearance") or item.get("function") or "",
            "state_variants": _states_by_id(item.get("states")),
            "image_path": reference,
            "image_status": "complete" if reference else "",
            "storage_object_path": reference,
        }

    def scene_item(item: dict[str, Any]) -> dict[str, Any]:
        return {
            **item,
            "cast_present": list(item.get("cast_ids") or []),
            "locations": list(item.get("location_ids") or []),
            "props_present": list(item.get("prop_ids") or []),
        }

    beats = {
        str(item.get("beat_id")): item
        for item in graph.get("beats") or []
        if isinstance(item, dict) and item.get("beat_id")
    }
    scenes = {
        str(item.get("scene_id")): item
        for item in graph.get("scenes") or []
        if isinstance(item, dict) and item.get("scene_id")
    }
    video_clip_by_frame: dict[str, dict[str, Any]] = {}
    for clip in graph.get("video_clips") or []:
        if not isinstance(clip, dict):
            continue
        hero_frame_id = str(clip.get("hero_frame_id") or "").strip()
        artifact_id = str(clip.get("video_artifact_id") or "").strip()
        if not hero_frame_id or not artifact_id or clip.get("status") != "complete":
            continue
        video_clip_by_frame.setdefault(hero_frame_id, clip)

    def frame_item(item: dict[str, Any]) -> dict[str, Any]:
        beat_id = str(item.get("beat_id") or "")
        beat = beats.get(beat_id, {})
        scene = scenes.get(str(item.get("scene_id") or beat.get("scene_id") or ""), {})
        camera = item.get("camera") if isinstance(item.get("camera"), dict) else {}
        authored = (
            item.get("authored_camera")
            if isinstance(item.get("authored_camera"), dict)
            else {}
        )
        source_ordinal = int(item.get("source_ordinal") or 0)
        visible = list(item.get("visible_entity_ids") or [])
        cast_blocking = [
            entry
            for entry in (item.get("cast_blocking") or [])
            if isinstance(entry, dict) and entry.get("cast_id")
        ]
        prop_blocking = [
            entry
            for entry in (item.get("prop_blocking") or [])
            if isinstance(entry, dict) and entry.get("prop_id")
        ]
        bound = {
            str(entry.get("entity_id")): entry
            for entry in (item.get("bound_states") or [])
            if isinstance(entry, dict) and entry.get("entity_id")
        }
        if cast_blocking:
            cast_visible = [
                {
                    "cast_id": str(entry.get("cast_id")),
                    "age_id": str(entry.get("age_id") or ""),
                    "state_id": str(entry.get("state_id") or ""),
                    "action": str(entry.get("action") or ""),
                    "ground_depth": str(entry.get("ground_depth") or ""),
                    "facing": str(entry.get("facing") or ""),
                    "pose": str(entry.get("pose") or ""),
                    "appearance_note": str(entry.get("appearance_note") or ""),
                    "interaction_with": entry.get("interaction_with") or {},
                    "frame_role": "visible",
                    "name": cast_names.get(str(entry.get("cast_id")), str(entry.get("cast_id"))),
                }
                for entry in cast_blocking
            ]
        else:
            cast_visible = [
                {
                    "cast_id": entity_id,
                    "age_id": str((bound.get(entity_id) or {}).get("age_id") or ""),
                    "state_id": str((bound.get(entity_id) or {}).get("state_id") or ""),
                    "frame_role": "visible",
                    "name": cast_names.get(entity_id, entity_id),
                }
                for entity_id in visible
                # visible_entity_ids is a mixed bag that also names props and
                # locations, so it has to be filtered — but filtering on the
                # cast REGISTRY dropped any cast the graph had not registered,
                # silently emptying a frame's cast list. Filter on what the id
                # says it is instead; an unregistered one still comes through,
                # labelled with its own id.
                if entity_id in cast_names or _is_cast_shaped_id(entity_id)
            ]
        if prop_blocking:
            prop_visible = [
                {
                    "prop_id": str(entry.get("prop_id")),
                    "state_id": str(entry.get("state_id") or ""),
                    "note": str(entry.get("note") or ""),
                }
                for entry in prop_blocking
            ]
        else:
            prop_visible = [
                {
                    "prop_id": entity_id,
                    "state_id": str((bound.get(entity_id) or {}).get("state_id") or ""),
                }
                for entity_id in visible
                # Mirror of the cast filter above: an id that reads as cast is
                # cast even when it is unregistered, and must not fall through
                # to the prop list as well.
                if entity_id not in cast_names and not _is_cast_shaped_id(entity_id)
            ]
        camera_angle = (
            authored.get("angle")
            or camera.get("framing_notes")
            or camera.get("role")
            or ""
        )
        rendered_clip = video_clip_by_frame.get(str(item.get("frame_id") or ""), {})
        video_artifact_id = str(rendered_clip.get("video_artifact_id") or "").strip()
        return {
            **item,
            "parent_beat_id": beat_id,
            "sequence_index": (
                int(scene.get("ordinal") or 0) * 1_000_000
                + int(beat.get("ordinal") or 0) * 1_000
                + source_ordinal
            ),
            "scene_ordinal": int(scene.get("ordinal") or 0),
            "beat_ordinal": int(beat.get("ordinal") or 0),
            "camera_role": camera.get("role") or "",
            "camera_angle": camera_angle,
            "camera_focus": authored.get("focus") or "",
            "camera_focal_length": authored.get("focal_length") or "",
            "camera_ordinal": int(item.get("camera_ordinal") or 0),
            "source_ordinal": source_ordinal,
            "time_of_day": item.get("time_of_day_note") or beat.get("time_of_day") or "",
            "cast_visible": cast_visible,
            "prop_visible": prop_visible,
            "cast_blocking": cast_blocking,
            "prop_blocking": prop_blocking,
            # The lines THIS shot speaks, falling back to the beat's for a graph
            # whose frames carry no binding of their own. Handing every frame the
            # beat's whole list captions each shot with the entire beat: a
            # three-shot exchange showed all three lines three times, and the
            # timeline could not say which picture said which. Story Atom places
            # each line on the moment that speaks it, so the frame is the
            # narrower and correct answer wherever it has one.
            "dialogue_ids": list(item.get("dialogue_ids") or [])
            or list(beat.get("dialogue_ids") or []),
            "narrative_beat": beat.get("resolving_action") or beat.get("initial_action") or "",
            "action_summary": beat.get("resolving_action") or "",
            "shot_description": item.get("image_prompt")
            or camera.get("framing_notes", "")
            or camera_angle,
            "composed_image_path": item.get("image_artifact_id") or "",
            # Mirror cast/location: a non-empty artifact id is the cloud-first
            # readiness signal when the web pod has not hydrated the PNG yet.
            "storage_object_path": item.get("image_artifact_id")
            or item.get("storage_object_path")
            or "",
            # Film clips are first-class graph-v5 nodes rather than fields on
            # FrameNode. Join the completed clip back to its hero frame so the
            # workspace timeline can render video on a cold web replica using
            # the durable Storage pointer.
            "video_path": video_artifact_id,
            "video_storage_object_path": video_artifact_id,
        }

    projected = {
        "cast": _registry(graph.get("cast"), "cast_id", cast_item),
        # First-class age nodes edged from cast (states hang on age).
        "ages": _registry(graph.get("ages"), "age_id", age_item),
        "locations": _registry(graph.get("locations"), "location_id", location_item),
        "sublocations": _registry(graph.get("sublocations"), "location_id", location_item),
        "props": _registry(graph.get("props"), "prop_id", prop_item),
        "scenes": _registry(graph.get("scenes"), "scene_id", scene_item),
        "dialogue": _registry(
            graph.get("dialogue"),
            "dialogue_id",
            lambda item: {
                **item,
                "cast_id": item.get("speaker_id") or "",
                "speaker": dialogue_speaker_label(item, cast_names),
                "raw_line": item.get("text") or "",
                "line": item.get("text") or "",
                "performance_direction": item.get("delivery") or "",
            },
        ),
        "frames": _registry(graph.get("frames"), "frame_id", frame_item),
    }
    for name, registry in projected.items():
        output[name] = _merge_registry(output, name, registry)

    output["beats"] = beats
    # Sort frames by narrative order (scene.ordinal, beat.ordinal), not by id
    # strings — agent-authored ids carry no numeric prefix, so a lexicographic
    # sort would replay the alphabetical-scene-order bug fixed in the pipeline
    # (narrative_beat_order). Unknown scenes/beats sort last.
    scene_ordinals = {
        str(item.get("scene_id") or ""): int(item.get("ordinal") or 0)
        for item in graph.get("scenes") or []
        if isinstance(item, dict) and item.get("scene_id")
    }
    beat_ordinals = {
        beat_id: int(item.get("ordinal") or 0)
        for beat_id, item in beats.items()
    }
    _LAST = 1 << 30
    output["frame_order"] = [
        item["frame_id"]
        for item in sorted(
            (item for item in graph.get("frames") or [] if isinstance(item, dict)),
            key=lambda item: (
                scene_ordinals.get(str(item.get("scene_id") or ""), _LAST),
                str(item.get("scene_id") or ""),
                beat_ordinals.get(str(item.get("beat_id") or ""), _LAST),
                str(item.get("beat_id") or ""),
                int(item.get("source_ordinal") or item.get("camera_ordinal") or 0),
            ),
        )
        if item.get("frame_id")
    ]
    output["graph_v5"] = graph
    return output


def is_atom_outline_graph(graph: dict[str, Any]) -> bool:
    """True when graph-v5 holds Story Atom 1–4 / atom_outline scene structure.

    Accepts direct ensemble graphs and any schema-v5 graph with a scenes list
    so Story Atom translates hydrate Studio outline even if pipeline_engine is
    briefly missing on a partial snapshot.
    """
    if not isinstance(graph, dict) or not graph.get("scenes"):
        return False
    if is_direct_graph(graph):
        return True
    return int(graph.get("schema_version") or 0) == 5


def _chr_id_for_event(event: dict[str, Any], event_id: str) -> str:
    for key in ("chr_id", "chronicle_id", "source_id"):
        value = str(event.get(key) or "").strip()
        if value.startswith("chr_"):
            return value
    token = str(event_id or event.get("event_id") or event.get("id") or "").strip()
    if token.startswith("chr_"):
        return token
    if token.startswith("evt_chr_"):
        return f"chr_{token[8:]}"
    if token.startswith("evt_"):
        rest = token[4:]
        return rest if rest.startswith("chr_") else ""
    return ""


def _dialogue_record(
    line: dict[str, Any],
    dialogue_id: str,
    cast_names: dict[str, str],
) -> dict[str, str] | None:
    text = str(line.get("text") or line.get("line") or "").strip()
    if not text:
        return None
    return {
        "dialogueId": dialogue_id or str(line.get("dialogue_id") or ""),
        "speaker": dialogue_speaker_label(line, cast_names, "Dialogue"),
        "line": text,
        "text": text,
        "performanceDirection": str(
            line.get("delivery") or line.get("line_delivery") or line.get("tone") or ""
        ).strip(),
    }


def _collect_event_dialogue_ids(
    event: dict[str, Any],
    event_id: str,
    chr_id: str,
    dialogue: dict[str, dict[str, Any]],
) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()

    def add(raw: Any) -> None:
        token = str(raw or "").strip()
        if not token or token in seen:
            return
        if token.startswith(("spk_", "dlgx_", "dlg_")):
            seen.add(token)
            found.append(token)

    for key in ("dialogue_ids", "dialogue", "speech_ids"):
        value = event.get(key)
        if isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    add(item.get("dialogue_id") or item.get("id") or item.get("cid"))
                else:
                    add(item)
    for dialogue_id, line in dialogue.items():
        if str(line.get("event_id") or "") == event_id or str(line.get("chr_id") or "") == chr_id:
            add(dialogue_id)
    return found


def _outline_event_items(
    scene: dict[str, Any],
    story_events: dict[str, dict[str, Any]],
    dialogue: dict[str, dict[str, Any]],
    cast_names: dict[str, str],
) -> tuple[list[str], list[dict[str, Any]], list[dict[str, str]]]:
    """Canonical chr_ flow with dialogue attached to the event that speaks it."""
    texts: list[str] = []
    items: list[dict[str, Any]] = []
    rolled: list[dict[str, str]] = []
    seen_dialogue: set[str] = set()
    for raw_id in scene.get("event_ids") or []:
        event_id = str(raw_id or "").strip()
        if not event_id:
            continue
        event = story_events.get(event_id) or {}
        text = str(
            event.get("summary")
            or event.get("text")
            or event.get("line")
            or event.get("description")
            or ""
        ).strip()
        chr_id = _chr_id_for_event(event, event_id)
        event_dialogue: list[dict[str, str]] = []
        for dialogue_id in _collect_event_dialogue_ids(event, event_id, chr_id, dialogue):
            line = dialogue.get(dialogue_id)
            record = _dialogue_record(line, dialogue_id, cast_names) if line else None
            if record is None:
                continue
            event_dialogue.append(record)
            if record["dialogueId"] not in seen_dialogue:
                seen_dialogue.add(record["dialogueId"])
                rolled.append(record)
        if text:
            texts.append(text)
        items.append(
            {
                "chrId": chr_id or event_id,
                "eventId": event_id,
                "text": text,
                "dialogue": event_dialogue,
            }
        )
    if not items:
        # Pre-chronicle snapshots may still author scene.dialogue_ids. Keep
        # those lines on the scene roll-up; do not invent chr_ events or
        # substitute Beat flow.
        for raw in scene.get("dialogue_ids") or []:
            dialogue_id = (
                str(raw.get("dialogue_id") or raw.get("id") or "").strip()
                if isinstance(raw, dict)
                else str(raw or "").strip()
            )
            line = dialogue.get(dialogue_id)
            record = _dialogue_record(line, dialogue_id, cast_names) if line else None
            if record is None or record["dialogueId"] in seen_dialogue:
                continue
            seen_dialogue.add(record["dialogueId"])
            rolled.append(record)
    return texts, items, rolled


def direct_outline_scenes(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """Outline cards: one scene per Story Atom scene, always the chr_ chronology.

    Beats and frames never replace the chronicle. Dialogue is attached to the
    specific ``chr_`` / ``evt_`` that speaks it.
    """
    if not is_atom_outline_graph(graph):
        return []
    cast_names = {
        str(item.get("cast_id")): str(item.get("name") or item.get("cast_id") or "")
        for item in graph.get("cast") or []
        if isinstance(item, dict) and item.get("cast_id")
    }
    location_names = {
        str(item.get("location_id")): str(item.get("name") or item.get("location_id") or "")
        for item in graph.get("locations") or []
        if isinstance(item, dict) and item.get("location_id")
    }
    story = graph.get("story") if isinstance(graph.get("story"), dict) else {}
    narrative_descriptions = {
        str(item.get("narrative_id")): str(item.get("description") or "").strip()
        for item in story.get("narratives") or []
        if isinstance(item, dict) and item.get("narrative_id")
    }
    narrative_titles = {
        str(item.get("narrative_id")): str(item.get("title") or item.get("name") or item.get("narrative_id") or "").strip()
        for item in story.get("narratives") or []
        if isinstance(item, dict) and item.get("narrative_id")
    }
    dialogue = {
        str(item.get("dialogue_id")): item
        for item in graph.get("dialogue") or []
        if isinstance(item, dict) and item.get("dialogue_id")
    }
    # Story Atom chronicle rows (chr_ -> evt_chr_), the outline's own prose.
    story_events = {
        str(item.get("event_id") or item.get("id") or ""): item
        for item in graph.get("events") or []
        if isinstance(item, dict) and (item.get("event_id") or item.get("id"))
    }
    beats_by_scene: dict[str, list[dict[str, Any]]] = {}
    for beat in graph.get("beats") or []:
        if isinstance(beat, dict):
            beats_by_scene.setdefault(str(beat.get("scene_id") or ""), []).append(beat)
    frames_by_scene: dict[str, list[dict[str, Any]]] = {}
    for frame in graph.get("frames") or []:
        if isinstance(frame, dict) and frame.get("frame_id"):
            frames_by_scene.setdefault(str(frame.get("scene_id") or ""), []).append(frame)

    items: list[dict[str, Any]] = []
    scenes = sorted(
        (item for item in graph.get("scenes") or [] if isinstance(item, dict)),
        key=lambda item: int(item.get("ordinal") or 0),
    )
    for scene in scenes:
        scene_id = str(scene.get("scene_id") or "")
        beats = sorted(
            beats_by_scene.get(scene_id, []),
            key=lambda item: int(item.get("ordinal") or 0),
        )
        events, event_items, scene_dialogue_lines = _outline_event_items(
            scene,
            story_events,
            dialogue,
            cast_names,
        )
        scene_dialogue_lines = dedupe_dialogue_records(scene_dialogue_lines)
        excerpt = scene_dialogue_lines[0] if scene_dialogue_lines else None
        location_ids = [str(x) for x in scene.get("location_ids") or []]
        cast_ids = [str(x) for x in scene.get("cast_ids") or []]
        prop_ids = [str(x) for x in scene.get("prop_ids") or []]
        location_id = location_ids[0] if location_ids else ""
        time_of_day = str(beats[0].get("time_of_day") or "") if beats else ""
        start = str(scene.get("start") or "").strip()
        end = str(scene.get("end_fulfillment") or scene.get("end") or "").strip()
        synopsis = str(
            scene.get("synopsis")
            or scene.get("summary")
            or narrative_descriptions.get(str(scene.get("narrative_id") or ""))
            or start
        ).strip()
        items.append(
            {
                "id": scene_id,
                "beatId": scene_id,
                "sceneId": scene_id,
                "number": int(scene.get("ordinal") or len(items) + 1),
                "heading": scene.get("title") or scene_id,
                "title": scene.get("title") or "",
                "summary": synopsis,
                "description": synopsis,
                "synopsis": synopsis,
                "location": location_names.get(location_id, location_id),
                "locationId": location_id,
                "characters": cast_ids,
                "propsPresent": prop_ids,
                # Story Atom owns frame cardinality. Stage 3 intentionally has
                # beats without frames; Stage 4 adds the authored FrameNodes.
                # Do not synthesize the old six-camera budget here.
                "estimatedFrames": len(frames_by_scene.get(scene_id, [])),
                "timeOfDay": time_of_day or None,
                "intExt": "",
                "entryConditions": start or None,
                "exitConditions": end or None,
                "continuityNotes": None,
                "scenePack": None,
                "frames": [],
                "start": start or None,
                "events": events,
                "eventItems": event_items,
                "end": end or None,
                "presentEntityIds": list(dict.fromkeys([*cast_ids, *prop_ids, *location_ids])),
                "dialogueExcerpt": excerpt,
                "dialogueLines": scene_dialogue_lines,
            }
        )
    return items


def direct_script_scenes(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """Script cards: one scene of ordered ``frame_`` rows with authored dialogue."""
    if not is_atom_outline_graph(graph):
        return []
    cast_names = {
        str(item.get("cast_id")): str(item.get("name") or item.get("cast_id") or "")
        for item in graph.get("cast") or []
        if isinstance(item, dict) and item.get("cast_id")
    }
    location_names = {
        str(item.get("location_id")): str(item.get("name") or item.get("location_id") or "")
        for item in graph.get("locations") or []
        if isinstance(item, dict) and item.get("location_id")
    }
    dialogue = {
        str(item.get("dialogue_id")): item
        for item in graph.get("dialogue") or []
        if isinstance(item, dict) and item.get("dialogue_id")
    }
    events = {
        str(item.get("event_id") or item.get("id") or ""): item
        for item in graph.get("events") or []
        if isinstance(item, dict) and (item.get("event_id") or item.get("id"))
    }
    frames_by_scene: dict[str, list[dict[str, Any]]] = {}
    for frame in graph.get("frames") or []:
        if isinstance(frame, dict) and frame.get("frame_id"):
            frames_by_scene.setdefault(str(frame.get("scene_id") or ""), []).append(frame)

    items: list[dict[str, Any]] = []
    scenes = sorted(
        (item for item in graph.get("scenes") or [] if isinstance(item, dict)),
        key=lambda item: int(item.get("ordinal") or 0),
    )
    for scene in scenes:
        scene_id = str(scene.get("scene_id") or "")
        location_ids = [str(x) for x in scene.get("location_ids") or []]
        location_id = location_ids[0] if location_ids else ""
        scene_frames: list[dict[str, Any]] = []
        for index, frame in enumerate(
            sorted(
                frames_by_scene.get(scene_id, []),
                key=lambda item: int(
                    item.get("delivery_order")
                    or item.get("source_ordinal")
                    or item.get("camera_ordinal")
                    or 0
                ),
            ),
            start=1,
        ):
            frame_id = str(frame.get("frame_id") or "")
            evt_id = str(frame.get("evt_id") or frame.get("event_id") or "").strip()
            chr_id = str(frame.get("chr_id") or "").strip() or _chr_id_for_event(
                events.get(evt_id) or {},
                evt_id,
            )
            description = str(
                frame.get("action_summary")
                or frame.get("description")
                or frame.get("composition")
                or frame.get("narrative_beat")
                or ""
            ).strip()
            frame_dialogue: list[dict[str, str]] = []
            for raw in frame.get("dialogue_ids") or frame.get("dialogue") or []:
                dialogue_id = (
                    str(raw.get("dialogue_id") or raw.get("id") or "").strip()
                    if isinstance(raw, dict)
                    else str(raw or "").strip()
                )
                line = dialogue.get(dialogue_id)
                record = _dialogue_record(line, dialogue_id, cast_names) if line else None
                if record is not None:
                    frame_dialogue.append(record)
            scene_frames.append(
                {
                    "localFrame": index,
                    "frameId": frame_id,
                    "evtId": evt_id,
                    "chrId": chr_id,
                    "description": description,
                    "actionSummary": description,
                    "isBeat": False,
                    "locationId": str(frame.get("location_id") or location_id),
                    "hasDialogue": bool(frame_dialogue),
                    "dialogue": frame_dialogue[0]["line"] if frame_dialogue else "",
                    "dialogueLines": frame_dialogue,
                }
            )
        items.append(
            {
                "id": scene_id,
                "sceneId": scene_id,
                "number": int(scene.get("ordinal") or len(items) + 1),
                "heading": scene.get("title") or scene_id,
                "title": scene.get("title") or "",
                "location": location_names.get(location_id, location_id),
                "locationId": location_id,
                "frames": scene_frames,
            }
        )
    return items


def render_script_markdown(graph: dict[str, Any]) -> str:
    if not is_direct_graph(graph) or not graph.get("beats"):
        return ""
    dialogue = {
        str(item.get("dialogue_id")): item
        for item in graph.get("dialogue") or []
        if isinstance(item, dict) and item.get("dialogue_id")
    }
    cast_names = {
        str(item.get("cast_id")): str(item.get("name") or item.get("cast_id") or "")
        for item in graph.get("cast") or []
        if isinstance(item, dict) and item.get("cast_id")
    }
    beats_by_scene: dict[str, list[dict[str, Any]]] = {}
    for beat in graph.get("beats") or []:
        if isinstance(beat, dict):
            beats_by_scene.setdefault(str(beat.get("scene_id") or ""), []).append(beat)

    lines = ["# Script", ""]
    scenes = sorted(
        (item for item in graph.get("scenes") or [] if isinstance(item, dict)),
        key=lambda item: int(item.get("ordinal") or 0),
    )
    for scene in scenes:
        scene_id = str(scene.get("scene_id") or "")
        lines.extend([f"## Scene {scene.get('ordinal')}: {scene.get('title') or scene_id}", ""])
        # One paint per dialogue line per scene — re-linked beat copies stay
        # silent. Keyed on the dialogue id ALONE: a body-text key also silenced
        # a line a character legitimately says twice in a scene, and any short
        # line two characters share ("No." / "Wait."). The duplicate records
        # that key was really compensating for are now collapsed where they
        # were created, in pipeline.storyatom.translate._speaker_blocked_lines.
        seen_scene_dialogue: set[str] = set()
        for beat in sorted(beats_by_scene.get(scene_id, []), key=lambda item: int(item.get("ordinal") or 0)):
            lines.extend(
                [
                    f"### Beat {beat.get('ordinal')}",
                    "",
                    str(beat.get("initial_action") or "").strip(),
                    str(beat.get("resolving_action") or "").strip(),
                    "",
                ]
            )
            for dialogue_id in beat.get("dialogue_ids") or []:
                normalized_id = str(dialogue_id or "").strip()
                item = dialogue.get(normalized_id, {})
                if not item:
                    continue
                text = str(item.get("text") or "").strip()
                if not text:
                    continue
                if normalized_id and normalized_id in seen_scene_dialogue:
                    continue
                if normalized_id:
                    seen_scene_dialogue.add(normalized_id)
                speaker = dialogue_speaker_label(item, cast_names)
                # An unattributed line is still a spoken line: label it rather
                # than painting "**:** …" and leaving the reader to guess.
                lines.append(f"**{speaker or 'SPEAKER'}:** {text}")
            act_lines = (beat.get("act") or {}).get("lines") or []
            if act_lines:
                lines.extend(["", "```spatial", *[str(line) for line in act_lines], "```", ""])
    return "\n".join(line for line in lines if line is not None).strip() + "\n"


def direct_script_status(graph: dict[str, Any], approvals: dict[str, Any]) -> str | None:
    if not is_direct_graph(graph):
        return None
    gates = {
        str(item.get("name")): str(item.get("status"))
        for item in (graph.get("project") or {}).get("gates", [])
        if isinstance(item, dict)
    }
    if approvals:
        references_approved = bool(approvals.get("referencesApprovedAt"))
        script_approved = bool(approvals.get("scriptApprovedAt"))
    else:
        references_approved = gates.get("references") == "approved"
        script_approved = gates.get("script") == "approved"
    if not references_approved or script_approved:
        return None
    if any(
        isinstance(item, dict) and item.get("kind") in {"scene", "beat", "act"}
        for item in graph.get("dirty") or []
    ):
        return "generating_script"
    beats = [item for item in graph.get("beats") or [] if isinstance(item, dict)]
    spatial_degraded = str((graph.get("spatial_world") or {}).get("status") or "") == "failed"
    if beats and all(
        (item.get("act") or {}).get("status") == "compiled"
        or (spatial_degraded and (item.get("act") or {}).get("status") == "failed")
        for item in beats
    ):
        return "script_review"
    return "generating_script"


def _write_graph_v5(project_dir: Path, graph: NarrativeGraphV5) -> NarrativeGraphV5:
    from pipeline.storyatom.legacy_v5 import LegacyV5ReadOnlyError, story_atom_owns_project

    if story_atom_owns_project(project_dir):
        raise LegacyV5ReadOnlyError(
            "Story Atom owns this project; narrative_graph.v5.json is read-only debris"
        )
    stamped = stamp_content_hash(graph)
    path = project_dir / "graph" / "narrative_graph.v5.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=str(path.parent), prefix="graph_v5_", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(stamped.model_dump_json(indent=2))
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return stamped


def _direct_model(project_dir: Path) -> NarrativeGraphV5 | None:
    """The AUTHORED model — injects deliberately not applied.

    Every writer goes through here and saves what it returns. Handing it the
    resolved graph would write an agent's override into the authored node on
    the next unrelated patch, so the override would stop being an override and
    stop being reversible — the base would quietly absorb it.

    Readers that want what the project currently says use `load_graph_v5`,
    which resolves. Writers read authored, write authored, and let injects stay
    a separate layer on top.
    """
    payload = load_graph_v5_authored(project_dir)
    if not is_direct_graph(payload):
        return None
    return NarrativeGraphV5.model_validate(payload)


# Prose an author writes about how a cast member LOOKS. CastNode is _Strict
# and has no free-text field — physical detail lives in the `phenotype` dict
# alongside hair_length / height / stature — so without this every one of these
# keys was rejected with "no field in this update is writable on the graph-v5
# cast model". Live, that is the "model error on the cast node" that stopped
# "give Ines a burn scar on her right forearm" from ever applying.
#
# Folded into `phenotype` rather than dropped: patch_direct_graph_node merges
# dict values, so this adds the key without disturbing the descriptors already
# there. `personality` is deliberately NOT here — it is not physical, and
# filing it under phenotype would put it in the prompt path that renders a
# face.
_CAST_APPEARANCE_PROSE_KEYS = (
    "description",
    "appearance",
    "physical_description",
    "identity",
)


def _normalize_v5_updates(node_type: str, updates: dict[str, Any]) -> dict[str, Any]:
    aliases: dict[str, str] = {}
    normalized_type = str(node_type or "").strip().lower().rstrip("s")
    if normalized_type == "cast":
        aliases = {"display_name": "name", "state_variants": "states"}
        prose = [
            str(updates[key]).strip()
            for key in _CAST_APPEARANCE_PROSE_KEYS
            if str(updates.get(key) or "").strip()
        ]
        if prose:
            updates = {
                key: value
                for key, value in updates.items()
                if key not in _CAST_APPEARANCE_PROSE_KEYS
            }
            updates["phenotype"] = {
                **(updates.get("phenotype") if isinstance(updates.get("phenotype"), dict) else {}),
                "appearance": " ".join(prose),
            }
    elif normalized_type == "location":
        aliases = {"state_variants": "states"}
    elif normalized_type == "prop":
        aliases = {"description": "appearance", "state_variants": "states"}
    elif normalized_type == "scene":
        aliases = {
            "cast_present": "cast_ids",
            "locations": "location_ids",
            "props_present": "prop_ids",
            "events": "event_ids",
            "narrative": "narrative_id",
        }
    elif normalized_type == "dialogue":
        aliases = {
            "cast_id": "speaker_id",
            "raw_line": "text",
            "line": "text",
            "performance_direction": "delivery",
        }
    output = {aliases.get(key, key): value for key, value in updates.items()}
    if isinstance(output.get("states"), dict):
        projected_states: list[dict[str, Any]] = []
        for key, value in output["states"].items():
            if not isinstance(value, dict):
                continue
            key_text = str(key or "")
            age_from_key = ""
            state_from_key = key_text
            if ":" in key_text:
                age_from_key, state_from_key = key_text.split(":", 1)
            projected_states.append(
                {
                    "state_id": str(
                        value.get("state_id") or value.get("state_tag") or state_from_key or key
                    ),
                    "age_id": str(value.get("age_id") or age_from_key or ""),
                    "label": str(value.get("label") or value.get("name") or state_from_key or key),
                    "description": str(value.get("description") or value.get("summary") or ""),
                    "trigger": str(value.get("trigger") or value.get("trigger_frame") or ""),
                    "wardrobe": dict(value.get("wardrobe") or {}),
                    "appearance_delta": str(value.get("appearance_delta") or ""),
                    "reference_artifact_ids": list(value.get("reference_artifact_ids") or []),
                }
            )
        output["states"] = projected_states
    return output


def patch_direct_graph_node(
    project_dir: Path,
    node_type: str,
    node_id: str,
    updates: dict[str, Any],
    *,
    reason: str,
    source: str = "ui",
    emit_projection: bool = False,
) -> dict[str, Any] | None:
    graph = _direct_model(project_dir)
    if graph is None:
        return None
    collection_name = {
        "cast": "cast",
        "location": "locations",
        "prop": "props",
        "scene": "scenes",
        "frame": "frames",
        "dialogue": "dialogue",
    }.get(str(node_type or "").strip().lower().rstrip("s"))
    if collection_name is None:
        return None
    collection = list(getattr(graph, collection_name))
    id_field = {
        "cast": "cast_id",
        "locations": "location_id",
        "props": "prop_id",
        "scenes": "scene_id",
        "frames": "frame_id",
        "dialogue": "dialogue_id",
    }[collection_name]
    index = next((i for i, item in enumerate(collection) if getattr(item, id_field) == node_id), None)
    if index is None:
        return None
    existing = collection[index]
    permitted = set(existing.__class__.model_fields)
    authored_updates = {
        key: value
        for key, value in _normalize_v5_updates(node_type, updates).items()
        if key in permitted and key != id_field
    }
    if not authored_updates:
        return None
    merged = existing.model_dump(mode="json")
    for key, value in authored_updates.items():
        if isinstance(merged.get(key), dict) and isinstance(value, dict):
            merged[key] = {**merged[key], **value}
        else:
            merged[key] = value
    collection[index] = existing.__class__.model_validate(merged)
    updated_graph = graph.model_copy(update={collection_name: collection})
    if collection_name == "dialogue":
        root_kind = "scene"
        dirty = [
            record
            for scene in updated_graph.scenes
            if node_id in scene.dialogue_ids
            for record in plan_dirty(
                updated_graph,
                kind="scene",
                target_id=scene.scene_id,
                reason=reason,
            )
        ]
    else:
        root_kind = (
            "entity"
            if collection_name in {"cast", "locations", "props"}
            else collection_name.rstrip("s")
        )
        dirty = plan_dirty(updated_graph, kind=root_kind, target_id=node_id, reason=reason)
    updated_graph = merge_dirty(updated_graph, dirty)
    saved = _write_graph_v5(project_dir, NarrativeGraphV5.model_validate(updated_graph))
    if emit_projection:
        # Legacy reason strings kept verbatim so the phase-row consumers
        # (phase3_graph_builder, phase6_video_driver, sidecar catchup) see
        # exactly the rows patch_graph_node emitted before convergence.
        emit_workspace_projection(
            project_dir,
            kind=root_kind,
            reason="entity_graph_updated" if root_kind == "entity" else "graph_downstream_updated",
            source=source,
            subject_type=node_type,
            subject_id=node_id,
        )
    if collection_name == "scenes":
        before = existing.model_dump(mode="json")
        for field in sorted(set(authored_updates) & set(SPATIAL_FIELD_CASCADE)):
            emit_spatial_projection(
                project_dir,
                scene_id=node_id,
                field_hints=(field,),
                old_value=before.get(field),
                new_value=authored_updates.get(field),
                frame_ids=tuple(
                    frame.frame_id
                    for frame in updated_graph.frames
                    if frame.scene_id == node_id
                ),
            )
    saved_collection = getattr(saved, collection_name)
    return next(item for item in saved_collection if getattr(item, id_field) == node_id).model_dump(mode="json")


def attach_direct_entity_image(
    project_dir: Path,
    entity_type: str,
    entity_id: str,
    rel_path: str,
    *,
    reason: str = "user_reference_image_uploaded",
) -> dict[str, Any] | None:
    """Attach an uploaded reference to the native graph-v5 entity fields."""
    graph = _direct_model(project_dir)
    if graph is None:
        return None

    normalized_type = str(entity_type or "").strip().lower().rstrip("s")
    rel_path = str(rel_path or "").strip().replace("\\", "/")
    if not rel_path or normalized_type not in {"cast", "location", "prop"}:
        return None

    if normalized_type == "location":
        return patch_direct_graph_node(
            project_dir,
            "location",
            entity_id,
            {"uploaded_base_identity": rel_path},
            reason=reason,
        )

    collection = graph.cast if normalized_type == "cast" else graph.props
    id_field = "cast_id" if normalized_type == "cast" else "prop_id"
    node = next((item for item in collection if getattr(item, id_field) == entity_id), None)
    if node is None:
        return None

    states = [state.model_dump(mode="json") for state in node.states]
    if not states:
        states = [{"state_id": "base", "reference_artifact_ids": []}]
    base_state = next((state for state in states if state.get("state_id") == "base"), states[0])
    artifacts = [str(item) for item in base_state.get("reference_artifact_ids") or [] if str(item).strip()]
    if rel_path not in artifacts:
        artifacts.append(rel_path)
    base_state["reference_artifact_ids"] = artifacts
    base_state["user_uploaded_reference"] = True
    return patch_direct_graph_node(
        project_dir,
        normalized_type,
        entity_id,
        {"states": states, "uploaded_base_identity": rel_path},
        reason=reason,
    )


def _split_state_tag(state_tag: str) -> tuple[str, str]:
    """Split a Studio state tag (``age_id:state_id`` or ``state_id``)."""
    tag = str(state_tag or "").strip()
    age, sep, state = tag.rpartition(":")
    if sep:
        return age.strip(), state.strip()
    return "", state.strip()


def _age_key_matches(age: Any, age_part: str) -> bool:
    source = str(getattr(age, "source_age_id", "") or "").strip()
    aid = str(getattr(age, "age_id", "") or "").strip()
    if not age_part or age_part == "default":
        return (source or aid or "default") == "default" or aid in {"", "default"}
    return age_part in {source, aid}


def _state_row_age_matches(row: dict[str, Any], age_part: str) -> bool:
    """Exact age addressing: a bare tag matches default/age-less rows only,
    and an age-scoped tag matches that age's rows only. Age-less rows must
    NOT satisfy an explicit age tag — stamping the default mirror row for
    ``age_x:state`` would show the age-scoped upload on the wrong card."""
    row_age = str(row.get("age_id") or "").strip()
    if not age_part or age_part == "default":
        return row_age in {"", "default"}
    return row_age == age_part


def resolve_direct_entity_state_upload(
    project_dir: Path,
    entity_type: str,
    entity_id: str,
    state_tag: str,
) -> tuple[str, str] | None:
    """Resolve an entity state tag to its canonical reference artifact path.

    Returns ``(project_relative_path, display_label)`` for the exact path the
    reference renderer would write that state variant to, so an uploaded image
    landing there is honored by the renderer's exists/stamped skip guards.
    Returns None when the graph is not direct-v5 or the state does not exist.
    """
    from media.paths import cast_composite_path, cast_state_variant_rel, prop_image_path

    graph = _direct_model(project_dir)
    if graph is None:
        return None
    normalized_type = str(entity_type or "").strip().lower().rstrip("s")
    age_part, state_part = _split_state_tag(state_tag)
    if not state_part or "/" in state_part or "\\" in state_part or ".." in state_part:
        return None

    if normalized_type == "cast":
        cast = next((item for item in graph.cast if item.cast_id == entity_id), None)
        if cast is None:
            return None
        name = str(getattr(cast, "name", "") or entity_id).strip() or entity_id
        if state_part in {"base", "default"}:
            return cast_composite_path(entity_id), name
        # Prefer first-class age nodes (the renderer's source of truth).
        for age in list(getattr(graph, "ages", None) or []):
            if str(getattr(age, "cast_id", "") or "") != entity_id:
                continue
            # A bare (age-less) tag targets the default age only. Matching it
            # against every age would resolve one age's canonical path for a
            # state id that may exist under several ages.
            if not _age_key_matches(age, age_part):
                continue
            for state in list(getattr(age, "states", None) or []):
                if str(getattr(state, "state_id", "") or "") != state_part:
                    continue
                source_age = (
                    str(getattr(age, "source_age_id", "") or getattr(age, "age_id", "") or "").strip()
                    or "default"
                )
                rel = cast_state_variant_rel(
                    entity_id,
                    state,
                    age_id=source_age if source_age != "default" else "",
                )
                label = str(getattr(state, "label", "") or state_part).strip() or state_part
                return rel, f"{name} — {label}"
        # Legacy flat states (no first-class age nodes). A bare tag matches
        # default/age-less rows only, mirroring the attach-side stamping.
        for state in list(getattr(cast, "states", None) or []):
            if str(getattr(state, "state_id", "") or "") != state_part:
                continue
            row = state.model_dump(mode="json") if hasattr(state, "model_dump") else dict(state)
            if not _state_row_age_matches(row, age_part):
                continue
            state_age = str(row.get("age_id") or "").strip() or "default"
            rel = cast_state_variant_rel(
                entity_id,
                state,
                age_id=state_age if state_age != "default" else "",
            )
            label = str(row.get("label") or state_part).strip() or state_part
            return rel, f"{name} — {label}"
        return None

    if normalized_type == "prop":
        prop = next((item for item in graph.props if item.prop_id == entity_id), None)
        if prop is None:
            return None
        name = str(getattr(prop, "name", "") or entity_id).strip() or entity_id
        states = list(getattr(prop, "states", None) or [])
        for index, state in enumerate(states):
            if str(getattr(state, "state_id", "") or "") != state_part:
                continue
            if index == 0 or state_part in {"base", "default"}:
                # The renderer stamps the base prop image onto states[0].
                return prop_image_path(entity_id), name
            # Renderer path contract (media_runtime._render_prop_references):
            # props/variants/{prop_id}_{state_id}.png with the raw state id.
            rel = f"props/variants/{entity_id}_{state_part}.png"
            label = str(getattr(state, "label", "") or state_part).strip() or state_part
            return rel, f"{name} — {label}"
        return None

    return None


def clear_direct_entity_reference(
    project_dir: Path,
    entity_type: str,
    entity_id: str,
    state_tag: str | None = None,
    rel_path: str | None = None,
) -> bool:
    """Drop occupancy from graph-v5 so the card no longer shows the still."""
    graph = _direct_model(project_dir)
    if graph is None:
        return False
    normalized_type = str(entity_type or "").strip().lower().rstrip("s")
    want_rel = str(rel_path or "").strip().replace("\\", "/")
    age_part, state_part = _split_state_tag(state_tag or "")
    changed = False

    def _drop_refs(row: dict[str, Any]) -> bool:
        refs = [str(item) for item in row.get("reference_artifact_ids") or [] if str(item).strip()]
        if want_rel:
            next_refs = [item for item in refs if item != want_rel]
        else:
            next_refs = []
        touched = next_refs != refs or bool(row.get("user_uploaded_reference"))
        if not touched:
            return False
        row["reference_artifact_ids"] = next_refs
        row["user_uploaded_reference"] = False
        return True

    if normalized_type == "cast" and state_part:
        ages = []
        for age in list(getattr(graph, "ages", None) or []):
            if str(getattr(age, "cast_id", "") or "") != entity_id:
                ages.append(age)
                continue
            payload = age.model_dump(mode="json")
            age_changed = False
            for row in payload.get("states") or []:
                if str(row.get("state_id") or "") == state_part:
                    age_changed = _drop_refs(row) or age_changed
            ages.append(age.__class__.model_validate(payload) if age_changed else age)
            changed = changed or age_changed
        cast_index = next((i for i, item in enumerate(graph.cast) if item.cast_id == entity_id), None)
        update: dict[str, Any] = {"ages": ages}
        if cast_index is not None:
            payload = graph.cast[cast_index].model_dump(mode="json")
            for row in payload.get("states") or []:
                if str(row.get("state_id") or "") == state_part:
                    changed = _drop_refs(row) or changed
            collection = list(graph.cast)
            collection[cast_index] = graph.cast[cast_index].__class__.model_validate(payload)
            update["cast"] = collection
        if changed:
            _write_graph_v5(project_dir, NarrativeGraphV5.model_validate(graph.model_copy(update=update)))
        return changed

    if normalized_type in {"cast", "cast_age"} and not state_part:
        # Base / age plate: drop composite occupancy on the matching node.
        return False
    return False


def attach_direct_entity_state_image(
    project_dir: Path,
    entity_type: str,
    entity_id: str,
    state_tag: str,
    rel_path: str,
    *,
    reason: str = "user_reference_image_uploaded",
) -> dict[str, Any] | None:
    """Stamp an uploaded per-state reference onto the graph-v5 state records.

    Appends ``rel_path`` to the matching ``EntityState.reference_artifact_ids``
    on the first-class age nodes (the renderer's idempotency authority) and on
    the denormalized ``cast.states`` / ``prop.states`` mirrors the workspace
    read model consumes. Deliberately does NOT plan a dirty record: a stamp of
    already-rendered/uploaded media is not an authored content change, and a
    dirty entity would make a later dirty-scoped re-render force-regenerate
    over the user's upload.
    """
    graph = _direct_model(project_dir)
    if graph is None:
        return None
    normalized_type = str(entity_type or "").strip().lower().rstrip("s")
    rel_path = str(rel_path or "").strip().replace("\\", "/")
    age_part, state_part = _split_state_tag(state_tag)
    if not rel_path or not state_part or normalized_type not in {"cast", "prop"}:
        return None

    # `matched` (a state row the tag addresses exists) decides success;
    # `changed` (the rel path was newly appended) decides whether the graph
    # needs rewriting. A replacement upload overwrites the canonical file of
    # an already-stamped state, so it matches without changing the graph —
    # returning None for that case made the route 404 AFTER the new bytes
    # had landed, skipping tagging, asset sync, and downstream cancellation.
    matched = False
    changed = False
    update: dict[str, Any] = {}

    def _append_ref(row: dict[str, Any]) -> bool:
        nonlocal matched
        matched = True
        refs = [str(item) for item in row.get("reference_artifact_ids") or [] if str(item).strip()]
        changed = False
        if rel_path not in refs:
            refs.append(rel_path)
            row["reference_artifact_ids"] = refs
            changed = True
        if not row.get("user_uploaded_reference"):
            row["user_uploaded_reference"] = True
            changed = True
        return changed

    if normalized_type == "cast":
        cast_index = next(
            (i for i, item in enumerate(graph.cast) if item.cast_id == entity_id), None
        )
        if cast_index is None:
            return None
        ages = []
        for age in list(getattr(graph, "ages", None) or []):
            # Stamp only the age the tag addresses (default age for bare
            # tags). Stamping every age that happens to share the state id
            # would attach one age's artifact path to the other ages' state
            # records — wrong media on their cards and wrong per-state
            # reference bookkeeping downstream.
            if str(getattr(age, "cast_id", "") or "") != entity_id or not _age_key_matches(
                age, age_part
            ):
                ages.append(age)
                continue
            payload = age.model_dump(mode="json")
            age_changed = False
            for row in payload.get("states") or []:
                if str(row.get("state_id") or "") == state_part:
                    age_changed = _append_ref(row) or age_changed
            if age_changed:
                changed = True
                ages.append(age.__class__.model_validate(payload))
            else:
                ages.append(age)
        cast_node = graph.cast[cast_index]
        cast_payload = cast_node.model_dump(mode="json")
        for row in cast_payload.get("states") or []:
            if str(row.get("state_id") or "") == state_part and _state_row_age_matches(
                row, age_part
            ):
                changed = _append_ref(row) or changed
        if not matched:
            return None
        if not changed:
            return cast_node.model_dump(mode="json")
        collection = list(graph.cast)
        collection[cast_index] = cast_node.__class__.model_validate(cast_payload)
        update = {"ages": ages, "cast": collection}
        result_node = collection[cast_index]
    else:
        prop_index = next(
            (i for i, item in enumerate(graph.props) if item.prop_id == entity_id), None
        )
        if prop_index is None:
            return None
        prop_node = graph.props[prop_index]
        prop_payload = prop_node.model_dump(mode="json")
        for row in prop_payload.get("states") or []:
            if str(row.get("state_id") or "") == state_part:
                changed = _append_ref(row) or changed
        if not matched:
            return None
        if not changed:
            return prop_node.model_dump(mode="json")
        collection = list(graph.props)
        collection[prop_index] = prop_node.__class__.model_validate(prop_payload)
        update = {"props": collection}
        result_node = collection[prop_index]

    updated_graph = graph.model_copy(update=update)
    _write_graph_v5(project_dir, NarrativeGraphV5.model_validate(updated_graph))
    return result_node.model_dump(mode="json")


def attach_direct_frame_image(
    project_dir: Path,
    frame_id: str,
    rel_path: str,
    *,
    reason: str = "frame_reference_uploaded",
) -> dict[str, Any] | None:
    """Attach a committed frame image to the native graph-v5 frame node."""
    rel_path = str(rel_path or "").strip().replace("\\", "/")
    if not rel_path:
        return None
    return patch_direct_graph_node(
        project_dir,
        "frame",
        frame_id,
        {"image_artifact_id": rel_path},
        reason=reason,
    )


def create_direct_entity(
    project_dir: Path,
    node_type: str,
    payload: dict[str, Any],
) -> dict[str, Any] | None:
    graph = _direct_model(project_dir)
    if graph is None:
        return None
    normalized_type = str(node_type or "").strip().lower().rstrip("s")
    model_info = {
        "cast": ("cast", CastNode, "cast_id"),
        "location": ("locations", LocationNode, "location_id"),
        "prop": ("props", PropNode, "prop_id"),
    }.get(normalized_type)
    if model_info is None:
        return None
    collection_name, model_class, id_field = model_info
    normalized = _normalize_v5_updates(normalized_type, payload)
    normalized[id_field] = normalized.pop("id", normalized.get(id_field, ""))
    permitted = set(model_class.model_fields)
    node = model_class.model_validate({key: value for key, value in normalized.items() if key in permitted})
    collection = list(getattr(graph, collection_name))
    if any(getattr(item, id_field) == getattr(node, id_field) for item in collection):
        raise ValueError(f"duplicate graph node: {getattr(node, id_field)}")
    collection.append(node)
    updated = graph.model_copy(update={collection_name: collection})
    _write_graph_v5(project_dir, NarrativeGraphV5.model_validate(updated))
    return node.model_dump(mode="json")


def delete_direct_entity(project_dir: Path, node_type: str, node_id: str) -> bool:
    graph = _direct_model(project_dir)
    if graph is None:
        return False
    normalized_type = str(node_type or "").strip().lower().rstrip("s")
    info = {
        "cast": ("cast", "cast_id"),
        "location": ("locations", "location_id"),
        "prop": ("props", "prop_id"),
    }.get(normalized_type)
    if info is None:
        return False
    collection_name, id_field = info
    collection = [item for item in getattr(graph, collection_name) if getattr(item, id_field) != node_id]
    if len(collection) == len(getattr(graph, collection_name)):
        return False
    scenes = []
    for scene in graph.scenes:
        update: dict[str, Any] = {}
        if normalized_type == "cast":
            update["cast_ids"] = [value for value in scene.cast_ids if value != node_id]
        elif normalized_type == "location":
            update["location_ids"] = [value for value in scene.location_ids if value != node_id]
        else:
            update["prop_ids"] = [value for value in scene.prop_ids if value != node_id]
        scenes.append(scene.model_copy(update=update))
    beats = [
        beat.model_copy(
            update={
                "cast_states": [item for item in beat.cast_states if item.entity_id != node_id],
                "prop_states": [item for item in beat.prop_states if item.entity_id != node_id],
                "performance": [item for item in beat.performance if item.cast_id != node_id],
            }
        )
        for beat in graph.beats
        if normalized_type != "location" or beat.location_id != node_id
    ]
    frames = [
        frame.model_copy(
            update={
                "visible_entity_ids": [value for value in frame.visible_entity_ids if value != node_id],
                "bound_states": [item for item in frame.bound_states if item.entity_id != node_id],
            }
        )
        for frame in graph.frames
        if normalized_type != "location" or frame.location_id != node_id
    ]
    # Rows the deleted entity OWNS or is merely referenced from, which the
    # rewrite above does not reach. `_validate_graph` cross-checks both
    # (models.py:705 for ages, :727 for critical_prop_ids), so leaving them
    # made the model_validate below raise and turned a legitimate delete into
    # an opaque 409. Ages belong to their cast, so they go with it; a critical
    # prop reference is a pointer, so it is stripped the same way the scene and
    # frame pointers above are.
    ages = [item for item in graph.ages if normalized_type != "cast" or item.cast_id != node_id]
    locations = collection if collection_name == "locations" else list(graph.locations)
    if normalized_type == "prop":
        locations = [
            location.model_copy(
                update={
                    "critical_prop_ids": [
                        value for value in location.critical_prop_ids if value != node_id
                    ]
                }
            )
            for location in locations
        ]
    update_fields: dict[str, Any] = {
        collection_name: collection,
        "scenes": scenes,
        "beats": beats,
        "frames": frames,
        "ages": ages,
    }
    if collection_name != "locations":
        update_fields["locations"] = locations
    if normalized_type == "cast":
        # cast.age_ids is subset-validated against the surviving ages
        # (models.py:711), so a sibling cast holding an id we just dropped
        # would fail the write. Only this cast's ages are removed, so trim the
        # pointer lists to match rather than assume they cannot overlap.
        surviving_age_ids = {item.age_id for item in ages}
        update_fields[collection_name] = [
            item.model_copy(
                update={"age_ids": [value for value in item.age_ids if value in surviving_age_ids]}
            )
            for item in collection
        ]
    updated = graph.model_copy(update=update_fields)
    _write_graph_v5(project_dir, NarrativeGraphV5.model_validate(updated))
    return True


__all__ = [
    "direct_outline_scenes",
    "direct_script_status",
    "create_direct_entity",
    "delete_direct_entity",
    "is_atom_outline_graph",
    "is_direct_graph",
    "load_graph_v5",
    "patch_direct_graph_node",
    "project_graph_v5_for_workspace",
    "project_is_direct_graph",
    "render_script_markdown",
]
