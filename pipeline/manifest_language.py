"""Manifest-language normalization, contract gates, and repair helpers."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from core.morpheuswire_contracts import (
    creative_freedom_contract,
    creative_freedom_temperature,
)
from core.project_paths import default_projects_root
from core.visual_references import (
    MAX_VISUAL_REFERENCES,
    visual_reference_fingerprint,
    visual_reference_image_records,
)
from pipeline import project_runtime_config as _project_runtime_config
from pipeline import reporting as _pipeline_reporting
from pipeline.llm.xai_client import (
    PROVIDER_SUPPORTS_JSON_SCHEMA,
    SyncXAIClient,
    build_prompt_cache_key,
    image_path_to_data_url,
    resolve_model_alias,
)

_MANIFEST_LOGGER = logging.getLogger("morpheuswire-pipeline")

APP_DIR = Path(os.getenv("MORPHEUSWIRE_APP_ROOT", Path(__file__).resolve().parents[1])).resolve()
PROJECTS_DIR = Path(os.getenv("MORPHEUSWIRE_PROJECTS_ROOT", default_projects_root())).resolve()
PROMPTS_DIR = APP_DIR / "agent_prompts"
PROJECT_DIR: Path | None = None
MANIFEST_DOC_REL = Path("creative_output") / "manifest.md"
# Room-intent sidecar: per-location floorplan JSON carried OUTSIDE the text
# manifest DSL (the marker serializer drops structured coords). Keyed by
# location_id; consumed in phase3 graph build to populate LocationNode.floorplan.
ROOM_INTENT_SIDECAR_REL = Path("creative_output") / "room_intent.json"
# Frame-intent sidecar: per-frame cast/camera placement (FrameSceneIntent JSON)
# carried OUTSIDE the text manifest DSL. Keyed by frame_id; consumed in the
# phase-3 graph build to populate FrameNode.scene_intent. Mirrors the
# room_intent.json floorplan sidecar pattern exactly.
FRAME_INTENT_SIDECAR_REL = Path("creative_output") / "frame_intent.json"
# Scene-identity sidecar: the per-project entity identity/color registry
# (node_id -> {name, type, color{name,hex}, rationale}) carried OUTSIDE the
# text manifest DSL. Consumed in later phases for blocking color keys + stamps.
SCENE_IDENTITY_SIDECAR_REL = Path("creative_output") / "scene_identity.json"

PHASE_1_MANIFEST_MODEL = resolve_model_alias(
    os.getenv("MORPHEUSWIRE_MANIFEST_AGENT_MODEL", "grok-latest"),
    task_hint="manifest_agent",
)
PHASE_1_MANIFEST_TEMPERATURE = float(os.getenv("MORPHEUSWIRE_MANIFEST_TEMPERATURE", "0.6"))
PHASE_1_MANIFEST_CLEANUP_ENABLED = str(
    os.getenv("MORPHEUSWIRE_MANIFEST_CLEANUP_ENABLED") or "1"
).strip().lower() not in {"0", "false", "no", "off"}
PHASE_1_MANIFEST_CLEANUP_MODEL = os.getenv(
    "MORPHEUSWIRE_MANIFEST_CLEANUP_MODEL",
    os.getenv("MORPHEUSWIRE_STAGE1_HEALER_MODEL", "grok-latest"),
)
PHASE_1_MANIFEST_CLEANUP_MODEL = resolve_model_alias(
    PHASE_1_MANIFEST_CLEANUP_MODEL,
    task_hint="manifest_cleanup",
)
PHASE_1_MANIFEST_CLEANUP_WORKERS = max(
    1, int(os.getenv("MORPHEUSWIRE_MANIFEST_CLEANUP_WORKERS", "6"))
)
PHASE_1_MANIFEST_CLEANUP_MAX_OUTPUT_TOKENS = int(
    os.getenv("MORPHEUSWIRE_MANIFEST_CLEANUP_MAX_OUTPUT_TOKENS", "6000")
)


def log(message: str, *_args: Any) -> None:
    return None


def log_warn(message: str) -> None:
    return None


def _expand_includes(text: str, base_dir: Path) -> str:
    return _pipeline_reporting.expand_includes(text, base_dir, warn_fn=log_warn)


# ─── Phase 1 manifest construction blocks: JSON schema + serializer ──────────
#
# The skeleton and frame-layer LLM calls go through grok-latest's
# response_format=json_schema surface. The model-authored artifact is the JSON
# construction block; the marker manifest is a deterministic compatibility
# projection for the current parser and review UI.

_MANIFEST_CAST_STATE_SCHEMA = {
    "type": "object",
    "additionalProperties": True,
    "required": ["summary"],
    "properties": {
        "parent_cast_id": {"type": "string"},
        "parent_age_id": {"type": "string"},
        "id": {"type": "string"},
        "name": {"type": "string"},
        "summary": {"type": "string"},
        "description": {"type": "string"},
        "clothing": {"type": "object", "additionalProperties": True},
        "top": {"type": "string"},
        "bottom": {"type": "string"},
        "headwear": {"type": "string"},
        "footwear": {"type": "string"},
        "accessory": {"type": "string"},
        "condition": {"type": "string"},
    },
}

_MANIFEST_CAST_AGE_SCHEMA = {
    "type": "object",
    "additionalProperties": True,
    "required": ["id", "states"],
    "properties": {
        "parent_cast_id": {"type": "string"},
        "id": {"type": "string"},
        "summary": {"type": "string"},
        "owner": {"type": "string"},
        "height": {"type": "string"},
        "build": {"type": "string"},
        "hair_length": {"type": "string"},
        "hair_color": {"type": "string"},
        "states": {"type": "array", "minItems": 1, "items": _MANIFEST_CAST_STATE_SCHEMA},
    },
}

_MANIFEST_LANDMARK_SCHEMA = {
    "type": "object",
    "additionalProperties": True,
    "properties": {
        "parent_location_id": {"type": "string"},
        "parent_sublocation_id": {"type": "string"},
        "id": {"type": "string"},
        "visual_description": {"type": "string"},
        "summary": {"type": "string"},
        "wall_or_floor": {"type": "string"},
        "fixed_or_movable": {"type": "string"},
    },
}

_MANIFEST_SUBLOCATION_SCHEMA = {
    "type": "object",
    "additionalProperties": True,
    "required": ["summary"],
    "properties": {
        "parent_location_id": {"type": "string"},
        "id": {"type": "string"},
        "name": {"type": "string"},
        "summary": {"type": "string"},
        "description": {"type": "string"},
        "size": {"type": "string"},
        "structures": {"type": "string"},
        "appearance": {"type": "string"},
        "north_facing": {"type": "string"},
        "south_facing": {"type": "string"},
        "east_facing": {"type": "string"},
        "west_facing": {"type": "string"},
        "landmarks": {"type": "array", "items": _MANIFEST_LANDMARK_SCHEMA},
    },
}

# Room-intent: the LLM blocks out the location as a top-down floorplan (walls +
# openings + objects on a normalized -1..1 grid). The directional engine renders
# the rough directional grid and solves all screen geometry from this — structured
# geometry, carried as JSON (not the text manifest DSL).
_MANIFEST_FLOORPLAN_SCHEMA = {
    "type": "object",
    "additionalProperties": True,
    "properties": {
        "grid_width": {"type": "number"},
        "grid_depth": {"type": "number"},
        "walls": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": True,
                "properties": {
                    "side": {"type": "string", "enum": ["north", "south", "east", "west"]},
                    "desc": {"type": "string"},
                    # Typed openings carry a SHAPE (door|window|arch|passage) plus a
                    # position (offset -1..1 along the wall) so each opening sits where
                    # it belongs — mirrors the Phase-2 set-designer schema and the
                    # updated manifest_hermetic_skeleton prompt. (The old schema forced
                    # bare strings under strict json_schema mode, contradicting the
                    # prompt and dropping the authored offset.) FloorplanWall.
                    # _coerce_openings still accepts bare strings, so legacy graphs load.
                    "openings": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": True,
                            "properties": {
                                "type": {"type": "string",
                                         "enum": ["door", "window", "arch", "passage"]},
                                "desc": {"type": "string"},
                                "offset": {"type": "number",
                                           "minimum": -1.0, "maximum": 1.0},
                            },
                        },
                    },
                },
            },
        },
        "objects": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": True,
                "properties": {
                    "object_id": {"type": "string"},
                    "desc": {"type": "string"},
                    "x": {"type": "number"},
                    "z": {"type": "number"},
                    "landmark": {"type": "boolean"},
                },
            },
        },
    },
}

MANIFEST_SKELETON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": True,
    "properties": {
        "project": {
            "type": "object",
            "additionalProperties": True,
            "properties": {
                "id": {"type": "string"},
                "title": {"type": "string"},
                "pipeline": {"type": "string"},
                "creative_freedom": {"type": "string"},
                "dialogue_policy": {"type": "string"},
                "frame_budget": {"type": "string"},
                "output_size": {"type": "string"},
                "media_style": {"type": "string"},
                "aspect_ratio": {"type": "string"},
            },
        },
        # Q1 whole-piece narrative spine (mandated by hermetic skeleton prompts)
        "story_spine": {
            "type": "object",
            "additionalProperties": True,
            "properties": {
                "logline": {"type": "string"},
                "arc": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 0,
                },
                "throughline": {"type": "string"},
            },
        },
        "world": {
            "type": "object",
            "additionalProperties": True,
            "properties": {
                "era": {"type": "string"},
                "description": {"type": "string"},
                "culture": {"type": "string"},
                "technology_level": {"type": "string"},
                "architecture_style": {"type": "string"},
                "visuals": {"type": "string"},
                "principles": {"type": "array", "items": {
                    "type": "object",
                    "additionalProperties": True,
                    "properties": {
                        "id": {"type": "string"},
                        "description": {"type": "string"},
                        "visuals": {"type": "string"},
                        "capabilities": {"type": "string"},
                    },
                }},
                "species": {"type": "array", "items": {
                    "type": "object",
                    "additionalProperties": True,
                    "properties": {
                        "id": {"type": "string"},
                        "anatomy": {"type": "string"},
                    },
                }},
            },
        },
        "visual": {
            "type": "object",
            "additionalProperties": True,
            "properties": {
                "media_style": {"type": "string"},
                "style_prefix": {"type": "string"},
            },
        },
        "cast": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": True,
                "required": ["summary"],
                "properties": {
                    "id": {"type": "string"},
                    "name": {"type": "string"},
                    "species": {"type": "string"},
                    "age": {"type": "string"},
                    "gender": {"type": "string"},
                    "ethnicity": {"type": "string"},
                    "summary": {"type": "string"},
                    "description": {"type": "string"},
                    "head": {"type": "object", "additionalProperties": True},
                    "build": {"type": "object", "additionalProperties": True},
                    "ages": {"type": "array", "minItems": 1, "items": _MANIFEST_CAST_AGE_SCHEMA},
                    # Compatibility alias. Canonical prompt/schema examples use
                    # `ages`; runtime still accepts older `age_variants` input
                    # and projects it into the same cast -> age -> state graph.
                    "age_variants": {"type": "array", "minItems": 1, "items": _MANIFEST_CAST_AGE_SCHEMA},
                },
            },
        },
        "locations": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": True,
                "required": ["summary"],
                "properties": {
                    "id": {"type": "string"},
                    "name": {"type": "string"},
                    "summary": {"type": "string"},
                    "description": {"type": "string"},
                    "size": {"type": "string"},
                    "structures": {"type": "string"},
                    "appearance": {"type": "string"},
                    "north_facing": {"type": "string"},
                    "south_facing": {"type": "string"},
                    "east_facing": {"type": "string"},
                    "west_facing": {"type": "string"},
                    "sub_locations": {"type": "array", "minItems": 1, "items": _MANIFEST_SUBLOCATION_SCHEMA},
                    "floorplan": _MANIFEST_FLOORPLAN_SCHEMA,
                },
            },
        },
        "props": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": True,
                "properties": {
                    "id": {"type": "string"},
                    "name": {"type": "string"},
                    "summary": {"type": "string"},
                    "description": {"type": "string"},
                    "appearance": {"type": "string"},
                    "use": {"type": "string"},
                    "states": {"type": "array", "items": {
                        "type": "object",
                        "additionalProperties": True,
                        "required": ["summary"],
                        "properties": {
                            "parent_prop_id": {"type": "string"},
                            "id": {"type": "string"},
                            "name": {"type": "string"},
                            "summary": {"type": "string"},
                            "description": {"type": "string"},
                            "appearance": {"type": "string"},
                        },
                    }},
                },
            },
        },
        "beats": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": True,
                "properties": {
                    "id": {"type": "string"},
                    "title": {"type": "string"},
                    "time_of_day": {"type": "string"},
                    "cast_present": {"type": "array", "items": {"type": "string"}},
                    "primary_location": {"type": "string"},
                    "props_present": {"type": "array", "items": {"type": "string"}},
                    "source_anchor": {"type": "string"},
                    # Q1 mandated narrative fields (scene-unit under dual-read v1)
                    "beat_intent": {"type": "string"},
                    "scene_intent": {"type": "string"},
                    "entry_state": {"type": "string"},
                    "exit_state": {"type": "string"},
                    "arc_position": {"type": "string"},
                    # Story atom fields (O1b / G-C2 — was frame-bullet content)
                    "kind_hint": {"type": "string"},
                    "line": {"type": "string"},
                    "what_happens": {"type": "string"},
                    "has_dialogue": {"type": ["boolean", "string"]},
                    "dialogue_gist": {"type": "string"},
                    "visual_requirements": {
                        "type": "object",
                        "additionalProperties": True,
                    },
                    "cast_hint": {"type": "array", "items": {"type": "string"}},
                    "prop_hint": {"type": "array", "items": {"type": "string"}},
                    # Camera density for shells / legacy frame wave (not story atoms)
                    "frame_count_hint": {"type": ["integer", "number", "string"]},
                    "camera_count_hint": {"type": ["integer", "number", "string"]},
                },
            },
        },
    },
}


def _kv(value: Any) -> str:
    """Coerce arbitrary JSON values to the manifest-marker scalar shape."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (list, tuple, set)):
        return ", ".join(_kv(item) for item in value if _kv(item))
    if isinstance(value, dict):
        return "; ".join(f"{k}={_kv(v)}" for k, v in value.items() if _kv(v))
    return str(value).strip()


def _manifest_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return default


def _emit_field(out: list[str], key: str, value: Any) -> None:
    rendered = _kv(value)
    if rendered:
        out.append(f"/:{key}={rendered}")


def _emit_compound(out: list[str], key: str, payload: dict[str, Any]) -> None:
    parts = [f"::{sub}={_kv(v)}" for sub, v in (payload or {}).items() if _kv(v)]
    if parts:
        out.append(f"/:{key}" + "".join(parts))


def _onboarding_value(config: dict[str, Any], *keys: str, default: Any = "") -> Any:
    for key in keys:
        value = config.get(key)
        if value not in (None, ""):
            return value
    return default


def _apply_onboarding_runtime_fields(
    data: dict[str, Any],
    project_dir: Path | None,
) -> dict[str, Any]:
    """Overlay runtime-owned manifest fields from onboarding, not the LLM."""
    if project_dir is None:
        return data

    config = _project_runtime_config.read_onboarding_config(project_dir)
    frame_budget = _onboarding_value(config, "frameBudget", "frame_budget", default="auto")
    creative_freedom = str(
        _onboarding_value(config, "creativeFreedom", "creative_freedom", default="balanced")
    ).strip() or "balanced"
    dialogue_policy = _onboarding_value(config, "dialoguePolicy", "dialogue_policy", default="")
    if not str(dialogue_policy).strip():
        dialogue_policy = creative_freedom_contract(creative_freedom)["dialogue_policy"]
    media_style = _onboarding_value(config, "mediaStyle", "media_style", default="live_clear")
    style_prefix = _onboarding_value(config, "mediaStylePrefix", "media_style_prefix", "stylePrefix", default="")

    normalized = dict(data)
    normalized["project"] = {
        "id": _onboarding_value(config, "projectId", "project_id", default=project_dir.name),
        "title": _onboarding_value(config, "projectName", "project_name", "name", default=project_dir.name),
        "pipeline": _onboarding_value(config, "pipeline", default="story_upload"),
        "creative_freedom": creative_freedom,
        "dialogue_policy": dialogue_policy,
        "frame_budget": frame_budget,
        "output_size": _project_runtime_config.project_output_size(project_dir),
        "media_style": media_style,
        "aspect_ratio": _onboarding_value(config, "aspectRatio", "aspect_ratio", default="16:9"),
    }
    normalized["visual"] = {
        **({"style_prefix": style_prefix} if style_prefix else {}),
        "media_style": media_style,
    }
    return normalized


def _manifest_cast_age_items(cast: dict[str, Any]) -> list[dict[str, Any]]:
    """Return canonical cast age tiers for JSON skeleton projection.

    Forward JSON uses `cast[].ages[]`: cast identity owns age tiers, and each
    age tier owns its states. Older callers may still send `age_variants[]` or
    top-level `states[]`; project them into the same age-owned shape instead of
    emitting direct cast-owned states.
    """
    raw_ages = cast.get("ages")
    if not isinstance(raw_ages, list) or not raw_ages:
        raw_ages = cast.get("age_variants")
    ages = [dict(item) for item in raw_ages or [] if isinstance(item, dict)]

    legacy_states = [dict(item) for item in cast.get("states") or [] if isinstance(item, dict)]
    if legacy_states:
        default_age: dict[str, Any] | None = None
        for age in ages:
            age_id = str(age.get("id") or age.get("tag") or "").strip()
            if not age_id or age_id == "default":
                default_age = age
                break
        if default_age is None:
            default_age = {
                "id": "default",
                "summary": cast.get("age") or cast.get("description") or "default age identity",
                "states": [],
            }
            ages.insert(0, default_age)
        existing_states = default_age.get("states") if isinstance(default_age.get("states"), list) else []
        default_age["states"] = [*existing_states, *legacy_states]

    if not ages:
        ages.append({"id": "default", "summary": cast.get("age") or "default age", "states": []})

    normalized: list[dict[str, Any]] = []
    for index, age in enumerate(ages):
        item = dict(age)
        age_id = str(item.get("id") or item.get("tag") or "").strip()
        item["id"] = age_id or ("default" if index == 0 else f"age_{index + 1}")
        normalized.append(item)
    return normalized


def _floorplan_sidecar_payload(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Extract `{location_id: floorplan-dict}` from a skeleton JSON payload.

    The floorplan carries structured top-down coords (walls/openings/objects on a
    -1..1 grid). The marker serializer drops those, so they are carried out-of-band
    as a JSON sidecar instead of being forced through the text manifest DSL. Keyed
    by the verbatim `loc.id` the marker round-trips, so the phase-3 graph builder
    can match it back to `LocationNode.location_id`. Pure read; never raises.
    """
    sidecar: dict[str, dict[str, Any]] = {}
    for loc in data.get("locations") or []:
        if not isinstance(loc, dict):
            continue
        loc_id = str(loc.get("id") or "").strip()
        floorplan = loc.get("floorplan")
        if not loc_id or not isinstance(floorplan, dict) or not floorplan:
            continue
        sidecar[loc_id] = floorplan
    return sidecar


def _write_floorplan_sidecar(
    sidecar: dict[str, dict[str, Any]],
    project_dir: Path | None,
) -> None:
    """Write a pre-built `{location_id: floorplan-dict}` map to room_intent.json.

    The single writer shared by both producers (the Phase-1 skeleton path and the
    Phase-2 set-design reconciliation). Fail-safe and additive: no project dir or
    no usable entries -> no-op, legacy path unchanged. Drops non-dict/empty entries
    so a half-built map can never blank a good sidecar. Any write error is swallowed.
    """
    if project_dir is None:
        return
    clean = {
        str(k): v
        for k, v in (sidecar or {}).items()
        if str(k).strip() and isinstance(v, dict) and v
    }
    if not clean:
        return
    try:
        path = Path(project_dir) / ROOM_INTENT_SIDECAR_REL
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(clean, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: bare-except-ok — observability/sidecar must never break a run
        return


def _persist_floorplan_sidecar(
    data: dict[str, Any],
    project_dir: Path | None,
) -> None:
    """Write the per-location floorplan sidecar from a SKELETON payload.

    Extracts `{location_id: floorplan}` from `data["locations"][].floorplan` and
    persists it. Used by Phase-1 marker emission, where the floorplans are nested
    in the skeleton. Fail-safe / additive.
    """
    _write_floorplan_sidecar(_floorplan_sidecar_payload(data), project_dir)


def write_floorplan_sidecar_map(
    sidecar: dict[str, dict[str, Any]],
    project_dir: Path | None,
) -> None:
    """Write a sidecar from a map ALREADY keyed by location_id (not a skeleton).

    Used by the Phase-2 set-design reconciliation, where the merged floorplans are
    `{location_id: floorplan-dict}` — NOT the `{"locations": [...]}` shape that
    `_persist_floorplan_sidecar` expects. Routing such a map through the skeleton
    extractor finds no `"locations"` key and silently writes nothing; this is the
    correct entry point for a pre-keyed map. Fail-safe / additive.
    """
    _write_floorplan_sidecar(sidecar, project_dir)


def load_floorplan_sidecar(project_dir: Path) -> dict[str, dict[str, Any]]:
    """Read the per-location floorplan sidecar. Missing/unreadable -> {} (legacy path)."""
    try:
        path = Path(project_dir) / ROOM_INTENT_SIDECAR_REL
        if not path.exists():
            return {}
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            return {}
        return {str(k): v for k, v in loaded.items() if isinstance(v, dict) and v}
    except Exception:  # noqa: bare-except-ok — fail-safe read
        return {}


def _persist_frame_intent_sidecar(
    project_dir: Path | None,
    frame_intents: dict[str, dict[str, Any]],
) -> None:
    """Write the per-frame scene-intent sidecar to creative_output/frame_intent.json.

    Keyed by frame_id; each value is a FrameSceneIntent-shaped dict (placements +
    camera). Fail-safe and additive: no frame intents (or no project dir) -> nothing
    written and the legacy LLM screen-space path is unchanged. Any write error is
    swallowed so emission never breaks a run. Mirrors _persist_floorplan_sidecar.
    """
    if project_dir is None:
        return
    try:
        sidecar = {
            str(fid): payload
            for fid, payload in (frame_intents or {}).items()
            if str(fid) and isinstance(payload, dict) and payload
        }
        if not sidecar:
            return
        path = Path(project_dir) / FRAME_INTENT_SIDECAR_REL
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(sidecar, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: bare-except-ok — observability/sidecar must never break a run
        return


def manifest_frame_batch_room_intents(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Per-frame FrameSceneIntent payloads, in batch order, from a frame-batch JSON.

    Extracts the Phase-1 authored room intent (`camera_intent` +
    `cast_placements`) that the marker serializer drops (the text DSL has no
    channel for structured coords). One entry per frame; an entry is `{}` when
    that frame authored no usable intent. Key names match
    `schema_support.FrameSceneIntent` (`camera` / `placements`) so the parser's
    sidecar attach constructs the model directly.
    """
    intents: list[dict[str, Any]] = []
    for frame in (data or {}).get("frames") or []:
        payload: dict[str, Any] = {}
        cam = frame.get("camera_intent") if isinstance(frame, dict) else None
        if isinstance(cam, dict) and str(cam.get("mode") or "").strip():
            camera = {
                key: cam[key]
                for key in ("mode", "x", "z", "facing", "on", "ots")
                if cam.get(key) not in (None, "")
            }
            if camera.get("mode"):
                payload["camera"] = camera
        placements: list[dict[str, Any]] = []
        for placement in (frame.get("cast_placements") or []) if isinstance(frame, dict) else []:
            if not isinstance(placement, dict):
                continue
            if not str(placement.get("entity_id") or "").strip():
                continue
            placements.append({
                key: placement[key]
                for key in ("entity_id", "x", "z", "facing", "looking_at")
                if placement.get(key) not in (None, "")
            })
        if placements:
            payload["placements"] = placements
        intents.append(payload)
    return intents


def manifest_frame_intent_sidecar(
    beat_order: list[str],
    block_counts: dict[str, int],
    intents_by_beat: dict[str, list[dict[str, Any]] | None],
) -> dict[str, dict[str, Any]]:
    """Key per-beat room intents by the FINAL renumbered graph frame ids.

    `_manifest_renumber_frames` renames frame blocks sequentially in document
    order (beats in document order, frames in batch order within each beat),
    and the parser assigns graph ids `f_{i:03d}` in that same order — so the
    j-th frame of beat k maps to `f_{global:03d}` where global is the running
    document index (1-based). A beat whose intents list is None or whose
    length disagrees with its stitched block count contributes nothing (order
    alignment would be unsafe); its frames still consume global indices.
    """
    sidecar: dict[str, dict[str, Any]] = {}
    global_index = 0
    for beat_id in beat_order:
        count = int(block_counts.get(beat_id, 0) or 0)
        intents = intents_by_beat.get(beat_id)
        aligned = isinstance(intents, list) and len(intents) == count
        for local in range(count):
            global_index += 1
            if not aligned:
                continue
            payload = intents[local]
            if isinstance(payload, dict) and payload:
                sidecar[f"f_{global_index:03d}"] = payload
    return sidecar


def load_frame_intent_sidecar(project_dir: Path) -> dict[str, dict[str, Any]]:
    """Read the per-frame scene-intent sidecar. Missing/unreadable -> {} (legacy path)."""
    try:
        path = Path(project_dir) / FRAME_INTENT_SIDECAR_REL
        if not path.exists():
            return {}
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            return {}
        return {str(k): v for k, v in loaded.items() if isinstance(v, dict) and v}
    except Exception:  # noqa: bare-except-ok — fail-safe read
        return {}


def _persist_scene_identity_sidecar(
    project_dir: Path | None,
    registry: dict[str, dict[str, Any]],
) -> None:
    """Write the entity identity/color registry to creative_output/scene_identity.json.

    Keyed by node_id; each value is {name, type, color{name,hex}, rationale}. Fail-safe
    and additive: empty registry (or no project dir) -> nothing written. Any write error
    is swallowed. Mirrors _persist_floorplan_sidecar.
    """
    if project_dir is None:
        return
    try:
        sidecar = {
            str(node_id): payload
            for node_id, payload in (registry or {}).items()
            if str(node_id) and isinstance(payload, dict) and payload
        }
        if not sidecar:
            return
        path = Path(project_dir) / SCENE_IDENTITY_SIDECAR_REL
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(sidecar, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: bare-except-ok — observability/sidecar must never break a run
        return


def load_scene_identity_sidecar(project_dir: Path) -> dict[str, dict[str, Any]]:
    """Read the entity identity/color registry sidecar. Missing/unreadable -> {} (legacy path)."""
    try:
        path = Path(project_dir) / SCENE_IDENTITY_SIDECAR_REL
        if not path.exists():
            return {}
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            return {}
        return {str(k): v for k, v in loaded.items() if isinstance(v, dict) and v}
    except Exception:  # noqa: bare-except-ok — fail-safe read
        return {}


def manifest_skeleton_json_to_marker(
    data: dict[str, Any],
    *,
    project_dir: Path | None = None,
) -> str:
    """Convert a JSON manifest skeleton (matching MANIFEST_SKELETON_SCHEMA)
    into the canonical on-disk marker text the rest of Phase 1 expects.

    The serializer is forgiving: missing optional fields drop out, extra
    fields the schema doesn't mention pass through under any matching
    key. The downstream `_canonicalize_manifest_language` repairs minor
    casing / spacing drift before the contract gate evaluates the doc.

    The structured room-intent floorplan is NOT routed through the text DSL
    (which drops its coords); it is persisted out-of-band to a JSON sidecar
    (`creative_output/room_intent.json`) so the phase-3 graph builder can
    attach it to `LocationNode.floorplan`.
    """
    _persist_floorplan_sidecar(data, project_dir)
    data = _apply_onboarding_runtime_fields(data, project_dir)
    out: list[str] = []

    # ── Project header ──────────────────────────────────────────────
    project = data.get("project") or {}
    out.append("///Project")
    for key in ("id", "title", "pipeline", "creative_freedom", "dialogue_policy",
                "frame_budget", "output_size", "media_style", "aspect_ratio"):
        _emit_field(out, key, project.get(key))

    # ── Story spine (Q1) ────────────────────────────────────────────
    spine = data.get("story_spine") or {}
    if isinstance(spine, dict) and any(
        str(spine.get(k) or "").strip() or (k == "arc" and spine.get("arc"))
        for k in ("logline", "arc", "throughline")
    ):
        out.append("///StorySpine")
        _emit_field(out, "logline", spine.get("logline"))
        arc_items = spine.get("arc") or []
        if isinstance(arc_items, str) and arc_items.strip():
            arc_items = [arc_items]
        if isinstance(arc_items, list):
            for item in arc_items:
                _emit_field(out, "arc", item)
        _emit_field(out, "throughline", spine.get("throughline"))

    # ── World ──────────────────────────────────────────────────────
    world = data.get("world") or {}
    out.append("///World")
    for key in ("era", "description", "culture", "technology_level",
                "architecture_style", "visuals"):
        _emit_field(out, key, world.get(key))
    for principle in world.get("principles") or []:
        out.append("//:Principles")
        for key in ("id", "description", "visuals", "capabilities"):
            _emit_field(out, key, principle.get(key))
    for species in world.get("species") or []:
        out.append("//:Species")
        _emit_field(out, "id", species.get("id"))
        _emit_field(out, "anatomy", species.get("anatomy"))

    # ── Visual direction ───────────────────────────────────────────
    visual = data.get("visual") or {}
    out.append("///VisualDirection")
    _emit_field(out, "media_style", visual.get("media_style"))
    _emit_field(out, "style_prefix", visual.get("style_prefix"))

    # ── Cast ───────────────────────────────────────────────────────
    for cast in data.get("cast") or []:
        out.append("///Cast")
        for key in ("id", "name", "species", "age", "gender", "ethnicity", "summary", "description"):
            _emit_field(out, key, cast.get(key))
        head = cast.get("head") or {}
        if isinstance(head, dict):
            _emit_compound(out, "head", head)
        else:
            _emit_field(out, "head", head)
        build = cast.get("build") or {}
        if isinstance(build, dict):
            _emit_compound(out, "build", build)
        else:
            _emit_field(out, "build", build)
        for age_variant in _manifest_cast_age_items(cast):
            out.append("//:Age")
            _emit_field(out, "parent_cast_id", age_variant.get("parent_cast_id") or cast.get("id"))
            for key in ("id", "summary", "owner", "height", "build", "hair_length", "hair_color"):
                _emit_field(out, key, age_variant.get(key))
            for nested_state in age_variant.get("states") or []:
                out.append("//:State")
                _emit_field(out, "parent_cast_id", nested_state.get("parent_cast_id") or cast.get("id"))
                _emit_field(out, "parent_age_id", nested_state.get("parent_age_id") or age_variant.get("id") or "default")
                for key in ("id", "name", "summary", "description"):
                    _emit_field(out, key, nested_state.get(key))
                clothing = nested_state.get("clothing") if isinstance(nested_state.get("clothing"), dict) else None
                if clothing:
                    _emit_compound(out, "clothing", clothing)
                else:
                    _emit_compound(out, "clothing", {
                        "top": nested_state.get("top"),
                        "bottom": nested_state.get("bottom"),
                        "headwear": nested_state.get("headwear"),
                        "footwear": nested_state.get("footwear"),
                        "accessory": nested_state.get("accessory"),
                        "condition": nested_state.get("condition"),
                    })

    # ── Locations + sub-locations + landmarks ─────────────────────
    for loc in data.get("locations") or []:
        out.append("///Locations")
        for key in ("id", "name", "summary", "description", "size", "structures", "appearance"):
            _emit_field(out, key, loc.get(key))
        views = {
            "north_facing": loc.get("north_facing"),
            "south_facing": loc.get("south_facing"),
            "east_facing": loc.get("east_facing"),
            "west_facing": loc.get("west_facing"),
        }
        if any(_kv(v) for v in views.values()):
            _emit_compound(out, "views", views)
        for sub in loc.get("sub_locations") or []:
            out.append("//:Sub_Locations")
            _emit_field(out, "parent_location_id", sub.get("parent_location_id") or loc.get("id"))
            for key in ("id", "name", "summary", "description", "size", "structures", "appearance"):
                _emit_field(out, key, sub.get(key))
            sub_views = {
                "north_facing": sub.get("north_facing"),
                "south_facing": sub.get("south_facing"),
                "east_facing": sub.get("east_facing"),
                "west_facing": sub.get("west_facing"),
            }
            if any(_kv(v) for v in sub_views.values()):
                _emit_compound(out, "views", sub_views)
            for landmark in sub.get("landmarks") or []:
                out.append("//:Landmark")
                _emit_field(out, "parent_location_id", landmark.get("parent_location_id") or loc.get("id"))
                _emit_field(out, "parent_sublocation_id", landmark.get("parent_sublocation_id") or sub.get("id"))
                for key in ("id", "visual_description", "summary", "wall_or_floor", "fixed_or_movable"):
                    _emit_field(out, key, landmark.get(key))

    # ── Props ──────────────────────────────────────────────────────
    for prop in data.get("props") or []:
        out.append("///Props")
        for key in ("id", "name", "summary", "description", "appearance", "use"):
            _emit_field(out, key, prop.get(key))
        for state in prop.get("states") or []:
            out.append("//:State")
            _emit_field(out, "parent_prop_id", state.get("parent_prop_id") or prop.get("id"))
            for key in ("id", "name", "summary", "description", "appearance"):
                _emit_field(out, key, state.get(key))

    # ── Beats ──────────────────────────────────────────────────────
    for beat in data.get("beats") or []:
        out.append("///Beats")
        _emit_field(out, "id", beat.get("id"))
        _emit_field(out, "title", beat.get("title"))
        _emit_field(out, "time_of_day", beat.get("time_of_day"))
        cast_present = beat.get("cast_present") or []
        if isinstance(cast_present, list) and cast_present:
            out.append("/:cast_present" + "".join(f"::{cid}" for cid in cast_present if cid))
        else:
            out.append("/:cast_present")
        primary = beat.get("primary_location") or ""
        if primary:
            out.append(f"/:primary_location::{primary}")
        else:
            out.append("/:primary_location")
        props_present = beat.get("props_present") or []
        if isinstance(props_present, list) and props_present:
            out.append("/:props_present" + "".join(f"::{pid}" for pid in props_present if pid))
        else:
            out.append("/:props_present")
        _emit_field(out, "source_anchor", beat.get("source_anchor"))
        # Q1 narrative fields (scene-unit + beat event under dual-read)
        intent = beat.get("beat_intent") or beat.get("scene_intent")
        _emit_field(out, "beat_intent", intent)
        _emit_field(out, "entry_state", beat.get("entry_state"))
        _emit_field(out, "exit_state", beat.get("exit_state"))
        _emit_field(out, "arc_position", beat.get("arc_position"))
        # O1b story-atom fields (kind/line/dialogue) — skeleton owns topology
        _emit_field(out, "kind_hint", beat.get("kind_hint"))
        _emit_field(out, "line", beat.get("line") or beat.get("what_happens"))
        _emit_field(
            out,
            "what_happens",
            beat.get("what_happens")
            if beat.get("what_happens") and beat.get("what_happens") != beat.get("line")
            else None,
        )
        has_dialogue = beat.get("has_dialogue")
        if has_dialogue is not None and str(has_dialogue).strip() != "":
            if isinstance(has_dialogue, bool):
                _emit_field(out, "has_dialogue", "true" if has_dialogue else "false")
            else:
                _emit_field(out, "has_dialogue", has_dialogue)
        _emit_field(out, "dialogue_gist", beat.get("dialogue_gist"))
        vr = beat.get("visual_requirements")
        if isinstance(vr, dict) and vr:
            pacing = vr.get("pacing")
            env_kw = vr.get("environment_keywords") or vr.get("mood_keywords")
            if pacing:
                _emit_field(out, "pacing", pacing)
            if env_kw:
                _emit_field(out, "environment_keywords", env_kw)
        cast_hint = beat.get("cast_hint") or []
        if isinstance(cast_hint, list) and cast_hint:
            out.append("/:cast_hint" + "".join(f"::{cid}" for cid in cast_hint if cid))
        prop_hint = beat.get("prop_hint") or []
        if isinstance(prop_hint, list) and prop_hint:
            out.append("/:prop_hint" + "".join(f"::{pid}" for pid in prop_hint if pid))
        camera_hint = (
            beat.get("camera_count_hint")
            or beat.get("frame_count_hint")
            or beat.get("estimated_frames")
        )
        _emit_field(out, "frame_count_hint", camera_hint)

    return "\n".join(out).rstrip() + "\n"


# ─── Phase 1 frame layer: JSON schema + serializer ───────────────────────────
#
# Mirrors the skeleton migration above — the per-beat frame-layer worker
# emits a JSON batch of frames; the serializer converts to the on-disk
# `//:Frames` marker format the rest of Phase 1 expects.

_MANIFEST_CAST_VISIBLE_SCHEMA = {
    "type": "object",
    "additionalProperties": True,
    "required": [
        "cast_id",
        "screen_position",
        "depth",
        "head_facing",
        "body_facing",
        "state",
        "interaction",
        "frame_role",
        "posture",
        "eye_direction",
        "looking_at",
        "emotion",
        "emotion_intensity",
        "action",
        "movement",
        "acting_cue",
    ],
    "properties": {
        "cast_id": {"type": "string"},
        "active_age": {"type": "string"},
        "screen_position": {"type": "string"},
        "depth": {"type": "string"},
        "head_facing": {"type": "string"},
        "body_facing": {"type": "string"},
        "state": {"type": "string"},
        "interaction": {"type": "string"},
        "frame_role": {
            "type": "string",
            "enum": ["subject", "object", "background", "partial", "referenced"],
        },
        "posture": {
            "type": "string",
            "enum": [
                "standing",
                "sitting",
                "crouching",
                "kneeling",
                "lying",
                "walking",
                "running",
                "leaning",
                "hunched",
                "falling",
                "striking",
                "lunging",
            ],
        },
        "eye_direction": {
            "type": "string",
            "enum": [
                "forward",
                "at_camera",
                "closed",
                "glancing_left",
                "glancing_right",
                "glancing_up",
                "glancing_down",
                "at_target",
            ],
        },
        "looking_at": {"type": "string"},
        "emotion": {"type": "string"},
        "emotion_intensity": {"type": ["number", "string"]},
        "action": {"type": "string"},
        "movement": {"type": "string"},
        "acting_cue": {"type": "string"},
    },
}

_MANIFEST_CAST_FRAME_STATE_FIELDS = (
    "frame_role",
    "posture",
    "eye_direction",
    "looking_at",
    "emotion",
    "emotion_intensity",
    "action",
    "movement",
    "acting_cue",
)

_MANIFEST_PROP_VISIBLE_SCHEMA = {
    "type": "object",
    "additionalProperties": True,
    "properties": {
        "prop_id": {"type": "string"},
        "holder_cast_id": {"type": "string"},  # cast_id or literal "none"
        "state": {"type": "string"},
        "active_state_tag": {"type": "string"},
        "condition_or_action": {"type": "string"},
    },
}

_MANIFEST_DIALOGUE_SCHEMA = {
    "type": "object",
    "additionalProperties": True,
    "properties": {
        "cast_id": {"type": "string"},
        "delivery": {"type": "string"},
        "text": {"type": "string"},
    },
}

_MANIFEST_FRAME_SCHEMA = {
    "type": "object",
    "additionalProperties": True,
    "properties": {
        "id": {"type": "string"},  # frame_NNN
        "location": {"type": "string"},  # loc_id or sublocation_id
        "cast_visible": {"type": "array", "items": _MANIFEST_CAST_VISIBLE_SCHEMA},
        "props": {"type": "array", "items": _MANIFEST_PROP_VISIBLE_SCHEMA},
        "dialogue": {"type": "array", "items": _MANIFEST_DIALOGUE_SCHEMA},
        "background_visual_description": {"type": "string"},
        "sfx_description": {"type": "string"},
        "atmospheric_sound_description": {"type": "string"},
        "shot_description": {"type": "string"},
        # ── Per-frame room-intent (OPTIONAL, additive) ──────────────────────────
        # The deterministic directional engine solves camera_facing + per-entity
        # blocking from this + the location floorplan. Absent -> legacy LLM
        # screen-space path applies. Mirrors schema_support.CameraIntent /
        # EntityPlacement. Carried out-of-band to frame_intent.json (the text DSL
        # drops structured coords), keyed by frame id, re-attached in the parser.
        "camera_intent": {
            "type": "object",
            "additionalProperties": True,
            "properties": {
                "mode": {"type": "string", "enum": ["global", "focus"]},
                "x": {"type": "number"},
                "z": {"type": "number"},
                "facing": {"type": "string"},
                "on": {"type": "string"},
                "ots": {"type": "string"},
            },
        },
        "cast_placements": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": True,
                "properties": {
                    "entity_id": {"type": "string"},
                    "x": {"type": "number"},
                    "z": {"type": "number"},
                    "facing": {"type": "string"},
                    "looking_at": {"type": "string"},
                },
            },
        },
    },
}

MANIFEST_FRAME_BATCH_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": True,
    "properties": {
        "frames": {"type": "array", "items": _MANIFEST_FRAME_SCHEMA},
    },
}


def _emit_compound_tags(out: list[str], key: str, *segments: Any, trailing_value: Any = None) -> None:
    """Emit a `/:key::seg1::seg2::...=trailing_value` line.

    Empty trailing segments collapse cleanly. When ``trailing_value`` is
    None, the line ends after the last `::tag` (no `=...`).
    """
    parts: list[str] = []
    for segment in segments:
        rendered = _kv(segment)
        if rendered:
            parts.append(rendered)
    if not parts:
        return
    line = f"/:{key}" + "".join(f"::{p}" for p in parts)
    if trailing_value is not None:
        rendered_value = _kv(trailing_value)
        if rendered_value:
            line = f"{line}={rendered_value}"
    out.append(line)


def manifest_frame_batch_json_to_marker(data: dict[str, Any]) -> str:
    """Convert a JSON frame batch (matching MANIFEST_FRAME_BATCH_SCHEMA)
    into the per-beat `//:Frames` marker text the rest of Phase 1
    expects.

    Each frame becomes one `//:Frames` block. Cast / prop / dialogue
    arrays expand to one line per entry per the wire format. Missing
    optional fields drop out; the canonicalization layer downstream
    repairs minor casing / spacing drift before the contract gate sees
    the doc.
    """
    out: list[str] = []
    for frame in data.get("frames") or []:
        out.append("//:Frames")
        _emit_field(out, "id", frame.get("id"))

        for cv in frame.get("cast_visible") or []:
            _emit_compound_tags(
                out, "cast_visible",
                cv.get("cast_id"),
                cv.get("screen_position"),
                cv.get("depth"),
                cv.get("head_facing"),
                cv.get("body_facing"),
                cv.get("state") or "base",
                trailing_value=cv.get("interaction"),
            )
            active_age = _kv(cv.get("active_age") or cv.get("age_id") or cv.get("age"))
            if active_age:
                _emit_compound_tags(out, "cast_active_age", cv.get("cast_id"), active_age)
            cast_id = _kv(cv.get("cast_id"))
            for field in _MANIFEST_CAST_FRAME_STATE_FIELDS:
                value = _kv(cv.get(field))
                if cast_id and value:
                    _emit_compound_tags(out, "cast_frame_state", cast_id, field, trailing_value=value)

        location = (frame.get("location") or "").strip()
        if location:
            out.append(f"/:location::{location}")

        for prop in frame.get("props") or []:
            holder = (prop.get("holder_cast_id") or "").strip() or "none"
            state = _kv(prop.get("state") or prop.get("active_state_tag"))
            if state:
                _emit_compound_tags(
                    out, "props",
                    prop.get("prop_id"),
                    holder,
                    state,
                    trailing_value=prop.get("condition_or_action"),
                )
            else:
                _emit_compound_tags(
                    out, "props",
                    prop.get("prop_id"),
                    holder,
                    prop.get("condition_or_action"),
                )

        for dlg in frame.get("dialogue") or []:
            _emit_compound_tags(
                out, "dialogue",
                dlg.get("cast_id"),
                dlg.get("delivery") or "neutral",
                trailing_value=dlg.get("text"),
            )

        _emit_field(out, "background_visual_description", frame.get("background_visual_description"))
        _emit_field(out, "sfx_description", frame.get("sfx_description"))
        _emit_field(out, "atmospheric_sound_description", frame.get("atmospheric_sound_description"))
        _emit_field(out, "shot_description", frame.get("shot_description"))

    return "\n".join(out).rstrip() + ("\n" if out else "")


def _phase1_manifest_temperature(project_dir: Path | None) -> float:
    """Phase 1 manifest sampling warmth, derived from the project's
    creative-freedom tier.

    Warms ``creative``/``unbounded`` projects and cools ``strict`` ones instead
    of using one flat temperature for every tier. Falls back to
    ``PHASE_1_MANIFEST_TEMPERATURE`` (the env-configured default) when the tier
    cannot be resolved (no project dir, missing/empty onboarding).
    """
    if project_dir is None:
        return PHASE_1_MANIFEST_TEMPERATURE
    try:
        config = _project_runtime_config.read_onboarding_config(project_dir)
    except Exception:
        return PHASE_1_MANIFEST_TEMPERATURE
    tier = config.get("creativeFreedom") or config.get("creative_freedom")
    if not tier:
        return PHASE_1_MANIFEST_TEMPERATURE
    return creative_freedom_temperature(tier)


def _manifest_authoring_format() -> str:
    """Phase-1 manifest authoring format, derived from provider capability.

    ``"dsl"`` — the model authors the tolerant marker DSL directly (the
    pre-grok-4.3 approach); the regex parser reads it. Best for non-schema-
    enforced providers (DeepSeek) that omit fields under strict json_schema.
    ``"json"`` — the model emits strict json_schema and the serializer projects
    it to the marker.

    The DEFAULT now DERIVES from the active provider profile's json_schema
    support so the two flags are coupled: a provider that enforces strict
    json_schema (xAI/grok) defaults to ``json``; a json_object-only provider
    (DeepSeek) defaults to ``dsl``. This stops the dangerous pairing — weak-JSON
    provider + json (drops required fields), or strong provider + dsl — from
    shipping by accident. An explicit MORPHEUSWIRE_MANIFEST_AUTHORING_FORMAT
    still overrides for experiments; unset it to restore the derived default.
    The DSL path stays as the weak-provider fallback either way.
    """
    override = (os.getenv("MORPHEUSWIRE_MANIFEST_AUTHORING_FORMAT") or "").strip().lower()
    if override:
        return override
    # TODO(out-of-scope: eval harness): validate this provider->format coupling
    # empirically by measuring json-vs-dsl skeleton fidelity per provider, rather
    # than assuming supports_json_schema is the right split point.
    return "json" if PROVIDER_SUPPORTS_JSON_SCHEMA else "dsl"


def _manifest_marker_has_core_sections(marker: str) -> bool:
    """True when DSL output carries the mandatory top-level sections."""
    text = marker or ""
    return all(
        re.search(r"^" + re.escape(sec), text, re.MULTILINE)
        for sec in ("///World", "///Cast", "///Beats")
    )


def _generate_skeleton_dsl(
    client: "SyncXAIClient",
    *,
    prompt: str,
    system_prompt: str,
    messages: list[dict[str, Any]] | None,
    model: str,
    cache_key: str,
    max_output_tokens: int,
    temperature: float,
) -> str:
    """Author the manifest skeleton as marker DSL (raw-text mode).

    response_format={"type":"text"} bypasses the structured-text JSON wrapper so
    the model returns the marker DSL directly; the tolerant canonicalizer +
    regex parser then read it. Geometry (floorplans) is NOT authored here — it is
    owned by the Phase-2 set-designer, which writes room_intent.json.
    """
    text_kwargs: dict[str, Any] = {
        "model": model,
        "cache_key": cache_key,
        "max_tokens": max_output_tokens,
        "temperature": temperature,
        "response_format": {"type": "text"},
    }
    if messages is not None:
        raw = client.generate_text(messages=messages, **text_kwargs)
    else:
        raw = client.generate_text(prompt=prompt, system_prompt=system_prompt, **text_kwargs)
    marker = _canonicalize_manifest_language(_strip_manifest_response_fences(raw))
    if not _manifest_marker_has_core_sections(marker):
        raise RuntimeError(
            f"manifest_skeleton DSL output missing required sections (got {len(marker)} chars)"
        )
    return marker


def _manifest_agent_generate(
    *,
    prompt: str,
    system_prompt: str,
    cache_key: str,
    max_output_tokens: int,
    kind: str = "skeleton",
    project_dir: Path | None = None,
    visual_references: list[dict[str, Any]] | None = None,
) -> tuple[str, str | None]:
    """Call the Phase 1 manifest agent.

    The ``kind`` argument routes between the two Phase 1 JSON construction
    block shapes; both ride ``response_format=json_schema`` on
    ``grok-latest``:

    * ``"skeleton"`` (default) — the model emits a JSON manifest skeleton
      conforming to :data:`MANIFEST_SKELETON_SCHEMA`. The returned JSON is
      authoritative and is serialized via
      :func:`manifest_skeleton_json_to_marker` to the compatibility manifest
      text the current parser reads.

    * ``"frame_layer"`` — the per-beat frame-layer worker emits a JSON
      frame batch conforming to :data:`MANIFEST_FRAME_BATCH_SCHEMA`.
      The returned JSON is authoritative and is serialized via
      :func:`manifest_frame_batch_json_to_marker` to compatibility frame text.

    There is deliberately no fallback to model-authored marker text here. If
    Grok does not return the expected schema JSON, the caller fails the attempt
    and retries/corrects at the JSON construction-block layer.
    """
    client = SyncXAIClient()
    manifest_temperature = _phase1_manifest_temperature(project_dir)
    model = resolve_model_alias(PHASE_1_MANIFEST_MODEL, task_hint="manifest_agent")
    messages = _manifest_agent_messages_with_visual_references(
        prompt=prompt,
        system_prompt=system_prompt,
        visual_references=visual_references or [],
    )
    if kind == "skeleton":
        if _manifest_authoring_format() == "dsl":
            return _generate_skeleton_dsl(
                client,
                prompt=prompt,
                system_prompt=system_prompt,
                messages=messages,
                model=model,
                cache_key=cache_key,
                max_output_tokens=max_output_tokens,
                temperature=manifest_temperature,
            ), None
        request: dict[str, Any] = {
            "schema": MANIFEST_SKELETON_SCHEMA,
            "model": model,
            "cache_key": cache_key,
            "max_tokens": max_output_tokens,
            "temperature": manifest_temperature,
            "schema_name": "manifest_skeleton",
        }
        if messages is not None:
            request["messages"] = messages
        else:
            request["prompt"] = prompt
            request["system_prompt"] = system_prompt
        data = client.generate_json(
            **request,
        )
        if isinstance(data, dict) and any(
            data.get(k) for k in ("cast", "locations", "world", "beats")
        ):
            return manifest_skeleton_json_to_marker(data, project_dir=project_dir), None
        raise RuntimeError("manifest_skeleton JSON construction block was empty or malformed")
    elif kind == "frame_layer":
        request = {
            "schema": MANIFEST_FRAME_BATCH_SCHEMA,
            "model": model,
            "cache_key": cache_key,
            "max_tokens": max_output_tokens,
            "temperature": manifest_temperature,
            "schema_name": "manifest_frame_batch",
        }
        if messages is not None:
            request["messages"] = messages
        else:
            request["prompt"] = prompt
            request["system_prompt"] = system_prompt
        data = client.generate_json(
            **request,
        )
        if isinstance(data, dict) and isinstance(data.get("frames"), list):
            # Second element: per-frame room intents (camera_intent /
            # cast_placements) the marker projection drops — the caller keys
            # them by final frame id and persists to frame_intent.json.
            return manifest_frame_batch_json_to_marker(data), manifest_frame_batch_room_intents(data)
        raise RuntimeError("manifest_frame_batch JSON construction block was empty or malformed")

    raise ValueError(f"unknown manifest agent construction block kind: {kind!r}")


def _manifest_visual_reference_inputs(project_dir: Path) -> list[dict[str, Any]]:
    return visual_reference_image_records(project_dir)[:MAX_VISUAL_REFERENCES]


def _manifest_visual_reference_fingerprint(
    project_dir: Path,
    refs: list[dict[str, Any]] | None = None,
) -> str:
    return visual_reference_fingerprint(project_dir, refs)


def _manifest_agent_messages_with_visual_references(
    *,
    prompt: str,
    system_prompt: str,
    visual_references: list[dict[str, Any]],
) -> list[dict[str, Any]] | None:
    records = [record for record in visual_references[:MAX_VISUAL_REFERENCES] if record.get("abs_path")]
    if not records:
        return None

    content: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": (
                "VISUAL REFERENCE IMAGE INPUTS\n"
                "The following images are user-provided soft seed references. "
                "Their namebox and type are hints, not forced ids. Align them "
                "with source text and normalize into cast, location, prop, "
                "aesthetic, world visual, or frame-detail schema only when coherent."
            ),
        }
    ]
    attached = 0
    for idx, record in enumerate(records, start=1):
        try:
            data_url = image_path_to_data_url(record["abs_path"])
        except OSError as exc:
            log_warn(
                "visual reference image skipped for manifest agent "
                f"({record.get('path')}: {type(exc).__name__}: {exc})"
            )
            continue
        attached += 1
        content.extend(
            [
                {
                    "type": "text",
                    "text": (
                        f"Visual reference {idx}: "
                        f"id={record.get('id') or f'visual_ref_{idx:03d}'}; "
                        f"type_hint={record.get('type') or 'none'}; "
                        f"namebox={record.get('label') or 'unlabeled'}; "
                        f"project_path={record.get('path') or ''}; "
                        "use_as=soft visual seed."
                    ),
                },
                {"type": "image_url", "image_url": {"url": data_url}},
            ]
        )
    if not attached:
        return None
    content.append({"type": "text", "text": prompt})
    messages: list[dict[str, Any]] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": content})
    return messages


def _xai_generate_with_model(
    *,
    model: str,
    prompt: str,
    system_prompt: str,
    cache_key: str,
    max_output_tokens: int,
    temperature: float,
) -> str:
    """Call xAI through the single grok-latest structured-output surface."""
    client = SyncXAIClient()
    return client.generate_text(
        prompt=prompt,
        system_prompt=system_prompt,
        model=resolve_model_alias(model, task_hint="manifest_language"),
        cache_key=cache_key,
        max_tokens=max_output_tokens,
        temperature=temperature,
    )

def _dedupe_issues(items: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in items:
        normalized = str(item).strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        ordered.append(normalized)
    return ordered

def _single_manifest_mode_enabled() -> bool:
    # The legacy outline/prose Stage 1 path has been retired. Stage 1 now
    # always writes the single stitched manifest through the hermetic
    # skeleton -> frame-wave pipeline.
    return True


def _manifest_doc_path(project_dir: Path) -> Path:
    return project_dir / MANIFEST_DOC_REL


_MANIFEST_CANONICAL_MAIN_NODES = {
    "project": "Project",
    "world": "World",
    "visual": "VisualDirection",
    "visualdirection": "VisualDirection",
    "visual_direction": "VisualDirection",
    "cast": "Cast",
    "locations": "Locations",
    "location": "Locations",
    "props": "Props",
    "prop": "Props",
    "beats": "Beats",
    "beat": "Beats",
}


_MANIFEST_CANONICAL_CHILD_NODES = {
    "state": "State",
    "states": "State",
    "age": "Age",
    "ages": "Age",
    "sub_location": "Sub_Locations",
    "sub_locations": "Sub_Locations",
    "sublocation": "Sub_Locations",
    "sublocations": "Sub_Locations",
    "landmark": "Landmark",
    "landmarks": "Landmark",
    "principle": "Principles",
    "principles": "Principles",
    "species": "Species",
    "frame": "Frames",
    "frames": "Frames",
}


_MANIFEST_CANONICAL_FIELDS = {
    "id": "id",
    "project_id": "project_id",
    "name": "name",
    "title": "title",
    "age": "age",
    "gender": "gender",
    "description": "description",
    "world_description": "description",
    "world_descriptions": "description",
    "visuals": "visuals",
    "culture": "culture",
    "rules": "rules",
    "capabilities": "capabilities",
    "capabilites": "capabilities",
    "head": "head",
    "eyes": "eyes",
    "hair": "hair",
    "face": "face",
    "skin": "skin",
    "build": "build",
    "stature": "stature",
    "upperbody": "upperbody",
    "upper_body": "upperbody",
    "lowerbody": "lowerbody",
    "lower_body": "lowerbody",
    "clothing": "clothing",
    "top": "top",
    "bottom": "bottom",
    "headwear": "headwear",
    "head_ware": "headwear",
    "footwear": "footwear",
    "foot_ware": "footwear",
    "accessory": "accessory",
    "accessories": "accessory",
    "condition": "condition",
    "size": "size",
    "structures": "structures",
    "structure": "structure",
    "appearance": "appearance",
    "views": "views",
    "directional_views": "views",
    "use": "use",
    "operation": "operation",
    "time_of_day": "time_of_day",
    "cast_present": "cast_present",
    "primary_location": "primary_location",
    "props_present": "props_present",
    "frame_count_hint": "frame_count_hint",
    "cast_visible": "cast_visible",
    "cast_active_age": "cast_active_age",
    "cast_frame_state": "cast_frame_state",
    "active_age": "active_age",
    "parent_cast_id": "parent_cast_id",
    "parent_age_id": "parent_age_id",
    "parent_location_id": "parent_location_id",
    "parent_sublocation_id": "parent_sublocation_id",
    "parent_prop_id": "parent_prop_id",
    "location": "location",
    "props": "props",
    "prop": "props",
    "dialogue": "dialogue",
    "dialog": "dialogue",
    "background": "background_visual_description",
    "background_visual": "background_visual_description",
    "background_visual_description": "background_visual_description",
    "sfx": "sfx_description",
    "sfx_description": "sfx_description",
    "atmosphere": "atmospheric_sound_description",
    "atmospheric_sound": "atmospheric_sound_description",
    "atmospheric_sound_description": "atmospheric_sound_description",
    "shot": "shot_description",
    "shot_description": "shot_description",
    "lighting": "lighting",
    "emotion": "emotion",
    "ethnicity": "ethnicity",
    "frame_budget": "frame_budget",
    "output_size": "output_size",
    "media_style": "media_style",
    "style_prefix": "style_prefix",
    "aspect_ratio": "aspect_ratio",
    "dialogue_policy": "dialogue_policy",
    "creative_freedom": "creative_freedom",
    "source_anchor": "source_anchor",
    "era": "era",
}


def _manifest_gate_norm_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (value or "").strip().lower()).strip("_")


def _manifest_canonical_key(value: str, mapping: dict[str, str]) -> str:
    normalized = _manifest_gate_norm_key(value)
    return mapping.get(normalized, normalized)


def _manifest_tolerant_marker_line(stripped: str) -> str:
    # Model drift: LLM sometimes emits /:beats instead of ///Beats after the first beat
    if re.match(r"^/:beats?\b", stripped, flags=re.IGNORECASE):
        return "///Beats"
    if stripped.startswith("///:"):
        # If the model wrote ///:beats, convert directly to ///Beats instead of /:beats
        body = stripped[4:].strip()
        if re.match(r"beats?\b", body, flags=re.IGNORECASE):
            return "///Beats"
        return "/:" + stripped[4:]
    if stripped.startswith("|:") or stripped.startswith("#:"):
        return "/:" + stripped[2:]
    if stripped.startswith("//:") and "=" in stripped:
        head = stripped[3 : stripped.index("=")].split("::", 1)[0].strip()
        if head and head[0].islower() and _manifest_gate_norm_key(head) not in _MANIFEST_CANONICAL_CHILD_NODES:
            return "/:" + stripped[3:]
    return stripped


def _canonicalize_manifest_language(text: str) -> str:
    """Normalize manifest-language spelling before syntax gates parse it.

    The parser remains case-tolerant, but the authored `manifest.md` should be
    stable enough for humans, UI review, and model training. Main/embedded
    nodes keep the user-facing Pascal_Snake form; fields are lower_snake_case.
    """
    lines: list[str] = []
    for raw_line in (text or "").splitlines():
        stripped = raw_line.lstrip()
        indent = raw_line[: len(raw_line) - len(stripped)]
        stripped = _manifest_tolerant_marker_line(stripped)

        if stripped.startswith("///"):
            body = stripped[3:].strip()
            match = re.match(r"([A-Za-z][A-Za-z0-9_\-\s]*?)(\s+/:.*|:.*|\s.*|$)", body)
            if match:
                node = match.group(1).strip()
                rest = match.group(2) or ""
                canonical = _MANIFEST_CANONICAL_MAIN_NODES.get(_manifest_gate_norm_key(node))
                if canonical:
                    lines.append(f"{indent}///{canonical}{rest.rstrip()}")
                    continue

        if stripped.startswith("//:"):
            body = stripped[3:].strip()
            match = re.match(r"([A-Za-z][A-Za-z0-9_\-\s]*?)(\s+/:.*|:.*|\s.*|$)", body)
            if match:
                node = match.group(1).strip()
                rest = match.group(2) or ""
                canonical = _MANIFEST_CANONICAL_CHILD_NODES.get(_manifest_gate_norm_key(node))
                if canonical:
                    lines.append(f"{indent}//:{canonical}{rest.rstrip()}")
                    continue

        if stripped.startswith("/:"):
            body = stripped[2:].strip()
            left, sep, value = body.partition("=")
            if not sep and "::" not in left:
                normalized_left = _manifest_gate_norm_key(left)
                for open_field in (
                    "appearance",
                    "description",
                    "structures",
                    "structure",
                    "size",
                    "use",
                    "operation",
                    "emotion",
                    "shot_description",
                    "sfx_description",
                    "atmospheric_sound_description",
                    "background_visual_description",
                ):
                    if normalized_left.startswith(open_field + "_"):
                        left = _manifest_canonical_key(open_field, _MANIFEST_CANONICAL_FIELDS)
                        value = normalized_left.removeprefix(open_field + "_")
                        sep = "="
                        break
            parts = [part.strip() for part in left.split("::")]
            if parts and parts[0]:
                field = _manifest_canonical_key(parts[0], _MANIFEST_CANONICAL_FIELDS)
                left = "::".join([field, *parts[1:]])
                lines.append(f"{indent}/:{left}{sep}{value}" if sep else f"{indent}/:{left}")
                continue

        lines.append(raw_line.rstrip())

    output = _manifest_expand_mode_b_sections("\n".join(lines)).strip()
    return output + ("\n" if output else "")


def _manifest_gate_entity_id(value: str, prefix: str) -> str:
    normalized = _manifest_gate_norm_key(value)
    if not normalized:
        return ""
    return normalized if normalized.startswith(prefix + "_") else f"{prefix}_{normalized}"


def _manifest_gate_field(line: str) -> tuple[str, list[str], str]:
    body = line.strip()[2:].strip() if line.strip().startswith("/:") else line.strip()
    left, sep, value = body.partition("=")
    parts = [part.strip() for part in left.split("::") if part.strip()]
    key = _manifest_gate_norm_key(parts[0] if parts else "")
    tags = parts[1:]
    return key, tags, value.strip() if sep else ""


def _manifest_expand_mode_b_sections(text: str) -> str:
    """Expand one-header multi-entity Cast/Locations/Props emissions.

    The hermetic prompt requires Mode-A (`///Cast` before every entity), but
    Grok sometimes emits Mode-B: one section header followed by multiple
    entity `/:id=` blocks. The research prototype tolerates that shape, so the
    runtime normalizer expands it before gates and parser passes inspect ids.
    """
    out: list[str] = []
    section_kind: str | None = None
    in_child = False
    child_name = ""
    canonical_header_by_kind = {"cast": "Cast", "locations": "Locations", "props": "Props"}
    prefix_by_kind = {"cast": "cast_", "locations": "loc_", "props": "prop_"}

    for raw_line in (text or "").splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("///"):
            body = stripped[3:].strip().split("/:", 1)[0].strip()
            node_name = body.split()[0] if body else ""
            canonical = _MANIFEST_CANONICAL_MAIN_NODES.get(_manifest_gate_norm_key(node_name))
            section_kind = None
            if canonical == "Cast":
                section_kind = "cast"
            elif canonical == "Locations":
                section_kind = "locations"
            elif canonical == "Props":
                section_kind = "props"
            in_child = False
            child_name = ""
            out.append(raw_line.rstrip())
            continue

        if stripped.startswith("//:"):
            body = stripped[3:].strip().split("=", 1)[0].split("::", 1)[0].strip()
            child_name = _manifest_gate_norm_key(body)
            in_child = True
            out.append(raw_line.rstrip())
            continue

        if section_kind and stripped.startswith("/:"):
            key, _tags, value = _manifest_gate_field(stripped)
            if key == "id" and value:
                prefix = prefix_by_kind.get(section_kind, "")
                looks_like_new_entity = not in_child or (
                    child_name == "state" and prefix and _manifest_gate_norm_key(value).startswith(prefix)
                )
                if looks_like_new_entity:
                    previous = ""
                    for candidate in reversed(out):
                        if candidate.strip():
                            previous = candidate.strip()
                            break
                    expected_header = "///" + canonical_header_by_kind[section_kind]
                    if previous != expected_header:
                        out.append(expected_header)
                    in_child = False
                    child_name = ""
        out.append(raw_line.rstrip())

    return "\n".join(out)


def _manifest_contract_issues(text: str) -> list[str]:
    """Strict manifest-language gate for Stage 1 single-document output.

    The parser can sometimes recover from malformed manifest language by
    auto-creating referenced nodes or inferring variants later. That recovery is
    useful operationally, but Stage 1 training should reject those patterns so
    the Manifest Agent learns the contract directly.
    """
    issues: list[str] = []
    declared_cast: set[str] = set()
    root_locations: set[str] = set()
    declared_locations: set[str] = set()
    location_sublocations: dict[str, set[str]] = {}
    declared_props: set[str] = set()
    cast_states: dict[str, set[str]] = {}
    cast_ages: dict[str, set[str]] = {}
    cast_age_states: dict[str, dict[str, set[str]]] = {}
    cast_summaries: set[str] = set()
    cast_state_summaries: dict[str, dict[str, set[str]]] = {}
    location_summaries: set[str] = set()
    sublocation_summaries: set[str] = set()
    prop_states: dict[str, set[str]] = {}
    prop_state_summaries: dict[str, set[str]] = {}
    removed_manifest_fields = {
        "entry",
        "exit",
        "cultural_grounding",
        "material_palette",
        "architecture_keywords",
        "flora",
        "time_of_day_variants",
        "scene_staging",
        "emotional_arc",
        "tension_delta",
        "prompt_metadata",
        "storage_metadata",
        "generated_media_paths",
        "image_path",
        "reference_image_path",
        "media_path",
        "status",
    }

    current_main = ""
    current_child = ""
    current_cast_id = ""
    current_cast_age_id = ""
    current_state_parent_age_id = ""
    current_cast_state_id = ""
    current_location_id = ""
    current_sublocation_parent_id = ""
    current_sublocation_id = ""
    current_prop_id = ""
    current_prop_state_id = ""

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue

        if re.match(r"^/:\s*(?:Principles|State|States|Sub[_\s-]*Locations?)\b", line, flags=re.IGNORECASE):
            issues.append(
                f"line {line_no}: embedded node '{line}' uses /:; use //: for embedded nodes"
            )

        if line.startswith("///"):
            body = line[3:].strip()
            body = body.split("/:", 1)[0].strip()
            kind = _manifest_gate_norm_key(body.split()[0] if body else "")
            if kind.startswith("cast"):
                current_main = "cast"
            elif kind.startswith("location"):
                current_main = "location"
            elif kind.startswith("prop"):
                current_main = "prop"
            else:
                current_main = kind
            current_child = ""
            current_cast_id = ""
            current_cast_age_id = ""
            current_state_parent_age_id = ""
            current_cast_state_id = ""
            current_location_id = ""
            current_sublocation_parent_id = ""
            current_sublocation_id = ""
            current_prop_id = ""
            current_prop_state_id = ""
            continue

        if line.startswith("//:"):
            current_child = _manifest_gate_norm_key(line[3:].strip())
            if current_main == "cast" and current_child in {"age", "ages"}:
                current_cast_age_id = ""
                current_state_parent_age_id = ""
                current_cast_state_id = ""
            elif current_main == "cast" and current_child == "state":
                current_state_parent_age_id = current_cast_age_id or "default"
                current_cast_state_id = ""
            elif current_main == "location" and current_child in {"sub_locations", "sub_location", "sublocations"}:
                current_sublocation_id = ""
            elif current_main == "prop" and current_child == "state":
                current_prop_state_id = ""
            current_sublocation_parent_id = ""
            continue

        if not line.startswith("/:"):
            continue

        key, _tags, value = _manifest_gate_field(line)
        if key in removed_manifest_fields or key.startswith("directing"):
            issues.append(f"line {line_no}: /:{key} is not part of the simplified manifest contract")
        if key == "era" and current_main in {"cast", "location", "prop"}:
            issues.append(f"line {line_no}: per-entity /:era is not part of the simplified manifest contract")
        if key == "summary" and value:
            if current_main == "cast" and not current_child and current_cast_id:
                cast_summaries.add(current_cast_id)
            elif current_main == "cast" and current_child == "state" and current_cast_id and current_cast_state_id:
                age_id = current_state_parent_age_id or current_cast_age_id or "default"
                cast_state_summaries.setdefault(current_cast_id, {}).setdefault(age_id, set()).add(current_cast_state_id)
            elif current_main == "location" and not current_child and current_location_id:
                location_summaries.add(current_location_id)
            elif current_main == "location" and current_child in {"sub_locations", "sub_location", "sublocations"} and current_sublocation_id:
                sublocation_summaries.add(current_sublocation_id)
            elif current_main == "prop" and current_child == "state" and current_prop_id and current_prop_state_id:
                prop_state_summaries.setdefault(current_prop_id, set()).add(current_prop_state_id)
        if (
            current_main == "cast"
            and current_child == "state"
            and key == "parent_age_id"
            and value
            and current_cast_id
        ):
            current_state_parent_age_id = _manifest_gate_norm_key(value) or "default"
            cast_ages.setdefault(current_cast_id, set()).add(current_state_parent_age_id)
        if (
            current_main == "location"
            and current_child in {"sub_locations", "sub_location", "sublocations"}
            and key == "parent_location_id"
            and value
        ):
            current_sublocation_parent_id = _manifest_gate_entity_id(value, "loc")
        if key != "id" or not value:
            continue
        if current_main == "cast" and not current_child:
            current_cast_id = _manifest_gate_entity_id(value, "cast")
            declared_cast.add(current_cast_id)
            cast_states.setdefault(current_cast_id, set()).add("base")
        elif current_main == "cast" and current_child in {"age", "ages"} and current_cast_id:
            current_cast_age_id = _manifest_gate_norm_key(value) or "default"
            cast_ages.setdefault(current_cast_id, set()).add(current_cast_age_id)
            cast_age_states.setdefault(current_cast_id, {}).setdefault(current_cast_age_id, set())
        elif current_main == "cast" and current_child == "state" and current_cast_id:
            state_id = _manifest_gate_norm_key(value)
            current_cast_state_id = state_id
            age_id = current_state_parent_age_id or current_cast_age_id or "default"
            cast_ages.setdefault(current_cast_id, set()).add(age_id)
            cast_age_states.setdefault(current_cast_id, {}).setdefault(age_id, set()).add(state_id)
            cast_states.setdefault(current_cast_id, set()).add(state_id)
        elif current_main == "location" and not current_child:
            current_location_id = _manifest_gate_entity_id(value, "loc")
            root_locations.add(current_location_id)
            declared_locations.add(current_location_id)
        elif current_main == "location" and current_child in {"sub_locations", "sub_location", "sublocations"}:
            sublocation_id = _manifest_gate_entity_id(value, "loc")
            current_sublocation_id = sublocation_id
            parent_id = current_sublocation_parent_id or current_location_id
            declared_locations.add(sublocation_id)
            if parent_id:
                location_sublocations.setdefault(parent_id, set()).add(sublocation_id)
        elif current_main == "prop" and not current_child:
            current_prop_id = _manifest_gate_entity_id(value, "prop")
            declared_props.add(current_prop_id)
        elif current_main == "prop" and current_child == "state" and current_prop_id:
            current_prop_state_id = _manifest_gate_norm_key(value)
            prop_states.setdefault(current_prop_id, set()).add(current_prop_state_id)

    in_frame = False
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        if re.match(r"^(?:---)?Frame\b|^//:\s*Frames?\b", line, flags=re.IGNORECASE):
            in_frame = True
            continue
        if line.startswith("///") or re.match(r"^(?:--)?Beat\b", line, flags=re.IGNORECASE):
            in_frame = False
            continue
        if not line.startswith("/:"):
            continue

        key, tags, _value = _manifest_gate_field(line)
        if key == "cast_present" and not tags:
            continue

        if key in {"cast_present", "cast_visible", "cast_frame_state", "dialogue"}:
            if not tags:
                issues.append(f"line {line_no}: /:{key} missing cast id tag")
                continue
            cast_id = _manifest_gate_entity_id(tags[0], "cast")
            if tags[0] != cast_id:
                issues.append(f"line {line_no}: /:{key} must use canonical cast id, got '{tags[0]}'")
            if cast_id not in declared_cast:
                issues.append(f"line {line_no}: /:{key} references undeclared cast '{cast_id}'")

        if key == "cast_present":
            for tag in tags:
                cast_id = _manifest_gate_entity_id(tag, "cast")
                if cast_id not in declared_cast:
                    issues.append(f"line {line_no}: /:cast_present references undeclared cast '{cast_id}'")

        if key == "cast_visible":
            if len(tags) > 1 and _manifest_gate_norm_key(tags[1]).startswith("cast_"):
                issues.append(
                    f"line {line_no}: /:cast_visible groups multiple cast ids; write one /:cast_visible line per cast"
                )
            if len(tags) < 6:
                issues.append(f"line {line_no}: /:cast_visible has {len(tags)} tag(s); expected 6 ordered tags")
            else:
                cast_id = _manifest_gate_entity_id(tags[0], "cast")
                state_id = _manifest_gate_norm_key(tags[5])
                if state_id and state_id != "base" and state_id not in cast_states.get(cast_id, set()):
                    issues.append(
                        f"line {line_no}: /:cast_visible uses undeclared state '{state_id}' for '{cast_id}'"
                    )

        if key == "cast_frame_state":
            if len(tags) < 2:
                issues.append(f"line {line_no}: /:cast_frame_state requires cast id and field tags")
            elif _manifest_gate_norm_key(tags[1]) not in set(_MANIFEST_CAST_FRAME_STATE_FIELDS):
                issues.append(f"line {line_no}: /:cast_frame_state field '{tags[1]}' is not supported")

        if key in {"primary_location", "location"}:
            if not tags:
                issues.append(f"line {line_no}: /:{key} missing location id tag")
                continue
            location_id = _manifest_gate_entity_id(tags[0], "loc")
            if len(tags) != 1:
                chained_location_id = _manifest_gate_entity_id(tags[-1], "loc")
                chain_is_declared = chained_location_id in declared_locations and all(
                    _manifest_gate_entity_id(tag, "loc") in declared_locations for tag in tags[:-1]
                )
                if chain_is_declared:
                    location_id = chained_location_id
                else:
                    issues.append(
                        f"line {line_no}: /:{key} must use exactly one declared location id, got {len(tags)} tags"
                    )
            if location_id not in declared_locations:
                issues.append(
                    f"line {line_no}: /:{key} references undeclared location '{location_id}'"
                )
            elif location_id in root_locations and location_sublocations.get(location_id):
                issues.append(
                    f"line {line_no}: /:{key} references root location '{location_id}'; use a declared sublocation for frame/beat placement"
                )

        if key == "props_present":
            if in_frame:
                issues.append(f"line {line_no}: /:props_present is beat-level only; use /:props inside frames")
            for tag in tags:
                prop_id = _manifest_gate_entity_id(tag, "prop")
                if prop_id not in declared_props:
                    issues.append(f"line {line_no}: /:props_present references undeclared prop '{prop_id}'")

        if key in {"props", "prop"}:
            if not tags:
                continue
            prop_id = _manifest_gate_entity_id(tags[0], "prop")
            if prop_id not in declared_props:
                issues.append(f"line {line_no}: /:props references undeclared prop '{prop_id}'")

    for cast_id in sorted(declared_cast):
        if cast_id not in cast_summaries:
            issues.append(
                f"cast '{cast_id}' declares no summary; cast identity summary is required"
            )
        if not cast_ages.get(cast_id):
            issues.append(
                f"cast '{cast_id}' declares no age tier; every cast must declare at least one age object owning its states"
            )
        for age_id in sorted(cast_ages.get(cast_id, set())):
            if not cast_age_states.get(cast_id, {}).get(age_id):
                issues.append(
                    f"cast '{cast_id}' age '{age_id}' declares no states; every cast age must own at least one state"
                )
            for state_id in sorted(cast_age_states.get(cast_id, {}).get(age_id, set())):
                if state_id not in cast_state_summaries.get(cast_id, {}).get(age_id, set()):
                    issues.append(
                        f"cast '{cast_id}' age '{age_id}' state '{state_id}' declares no summary; state summary is required"
                    )
        non_base_states = {
            state
            for state in cast_states.get(cast_id, set())
            if state and state != "base"
        }
        if not non_base_states:
            issues.append(
                f"cast '{cast_id}' declares no non-base cast state; every cast must declare at least one state beyond base"
            )

    for location_id in sorted(root_locations):
        if location_id not in location_summaries:
            issues.append(
                f"location '{location_id}' declares no summary; location summary is required"
            )
        if not location_sublocations.get(location_id):
            issues.append(
                f"location '{location_id}' declares no sublocations; every surfaced location must declare at least one concrete sublocation"
            )
        for sublocation_id in sorted(location_sublocations.get(location_id, set())):
            if sublocation_id not in sublocation_summaries:
                issues.append(
                    f"sublocation '{sublocation_id}' declares no summary; sublocation summary is required"
                )

    for prop_id, states in sorted(prop_states.items()):
        for state_id in sorted(states):
            if state_id not in prop_state_summaries.get(prop_id, set()):
                issues.append(
                    f"prop '{prop_id}' state '{state_id}' declares no summary; prop state summary is required"
                )

    return _dedupe_issues(issues)


def _manifest_document_issues(project_dir: Path) -> list[str]:
    path = _manifest_doc_path(project_dir)
    issues: list[str] = []
    if not path.exists():
        return ["creative_output/manifest.md missing"]
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return [f"creative_output/manifest.md unreadable: {exc}"]

    stripped = text.strip()
    if len(stripped) < 1000:
        issues.append(f"creative_output/manifest.md too small ({path.stat().st_size} bytes)")
    if not re.search(r"^///\s*World\b|^///SETTING:", text, flags=re.MULTILINE | re.IGNORECASE):
        issues.append("creative_output/manifest.md missing ///World")
    if not re.search(r"^///\s*Cast(?:\b|_)|^///CAST:", text, flags=re.MULTILINE | re.IGNORECASE):
        issues.append("creative_output/manifest.md missing ///Cast nodes")
    if not re.search(r"^///\s*Locations?(?:\b|_)|^///LOCATION:", text, flags=re.MULTILINE | re.IGNORECASE):
        issues.append("creative_output/manifest.md missing ///Location nodes")
    # Props are a mandatory plan-level record (parity with the worker's
    # post-success skeleton contract). Flagging it here lets the Phase 1
    # retry/correction loop repair a missing props record in-loop instead of
    # passing Phase 1 and then hard-failing the worker contract.
    if not re.search(r"^///\s*Props?(?:\b|_)|^///PROP:", text, flags=re.MULTILINE | re.IGNORECASE):
        issues.append("creative_output/manifest.md missing ///Props nodes")
    if not re.search(r"^///\s*Beats?\b|^--Beat\b|^///BEAT:|^///SCENE:", text, flags=re.MULTILINE | re.IGNORECASE):
        issues.append("creative_output/manifest.md missing ///Beats sections")
    if not re.search(r"^---Frame\b|^//:\s*Frames?\b|^///\s+", text, flags=re.MULTILINE | re.IGNORECASE):
        issues.append("creative_output/manifest.md missing frame sections")
    if "/:" not in text:
        issues.append("creative_output/manifest.md missing /: field syntax")
    expected_frame_budget = _project_runtime_config.project_frame_budget(project_dir)
    authored_frame_count = len(
        re.findall(r"^(?:---Frame\b|//:\s*Frames?\b)", text, flags=re.MULTILINE | re.IGNORECASE)
    )
    if expected_frame_budget is not None and authored_frame_count != expected_frame_budget:
        issues.append(
            "creative_output/manifest.md frame count "
            f"{authored_frame_count} does not match frameBudget {expected_frame_budget}"
        )
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        if (
            line.startswith(("///", "//:", "/:"))
            or re.match(r"^(?:--)?Beat\b", line, flags=re.IGNORECASE)
            or re.match(r"^(?:---)?Frame\b", line, flags=re.IGNORECASE)
            or line.startswith("```")
        ):
            continue
        issues.append(
            f"line {line_no}: non-manifest prose is not allowed; write a complete //:Frames block instead"
        )
    issues.extend(_manifest_contract_issues(_canonicalize_manifest_language(text)))
    # Q1 narrative mandate is enforced on the hermetic skeleton correction loop
    # (phase_1_outline via _manifest_narrative_issues), not as a hard structural
    # gate here — incomplete legacy/fixture manifests still parse. Advisory log:
    narrative_advisory = _manifest_narrative_issues(text)
    if narrative_advisory:
        _MANIFEST_LOGGER.info(
            "manifest narrative completeness advisory (%d): %s",
            len(narrative_advisory),
            "; ".join(narrative_advisory[:6]),
        )
    deduped = _dedupe_issues(issues)
    # Tolerance restore: demote completeness/descriptive gaps (missing summaries,
    # single-state cast, no sublocations) from blocking to advisory at the source
    # so every consumer (the Phase-1 gate, quality_gates, phase_reuse, Phase 2)
    # is tolerant of DeepSeek's non-schema-enforced output. Structural breaks
    # (undeclared id references, missing sections, bad /: syntax) still block.
    blocking = [issue for issue in deduped if not _manifest_issue_is_advisory(issue)]
    advisory = [issue for issue in deduped if _manifest_issue_is_advisory(issue)]
    if advisory:
        _MANIFEST_LOGGER.info(
            "manifest gate demoted %d completeness issue(s) to advisory (non-blocking): %s",
            len(advisory),
            "; ".join(advisory[:6]),
        )
    return blocking


# Manifest-gate issues that are completeness/specificity concerns rather than
# structural breaks (the graph still builds + frames still resolve). These are
# DEMOTED to advisory by the Phase-1 gate (warn + continue) instead of hard-
# failing the run — mirrors the Phase-3 structural-vs-declaration split. Match on
# the stable message stems emitted above.
_MANIFEST_ADVISORY_ISSUE_STEMS: tuple[str, ...] = (
    "references root location",   # frame/beat on a root that has sublocations —
                                  # still resolves to the root (valid, keeps
                                  # landmark collection); repointing is UNSAFE
                                  # (breaks root-keyed landmark anchoring), so we
                                  # only nudge via warning, never auto-repoint.
    # Descriptive-completeness gaps (non-structural). DeepSeek's json_object mode
    # is not schema-enforced, so it omits optional descriptive fields that grok's
    # strict json_schema always emitted. These lower richness but do NOT break
    # referential integrity (ids still resolve) or downstream parsing
    # (parser/core.py falls back to name/description), so the gate warns and
    # continues instead of hard-failing — restoring the pre-grok-4.3 tolerance.
    "declares no summary",              # cast / location / sublocation / prop state summaries
    "declares no non-base cast state",  # single-state ("one-look") cast is legitimate
    "declares no sublocations",         # frames fall back to the root location (see above)
)


def _manifest_issue_is_advisory(issue: str) -> bool:
    """True when a manifest-gate issue is advisory (non-blocking) rather than fatal."""
    text = str(issue or "")
    return any(stem in text for stem in _MANIFEST_ADVISORY_ISSUE_STEMS)


def _manifest_heal_document(project_dir: Path) -> tuple[str, list[str]]:
    """Surgically self-heal mechanically-repairable manifest gaps in place.

    Currently heals: a missing ``///Props`` section. A props-light story (e.g. a
    pure dialogue scene) legitimately declares no props, and the parser tracks
    props only when a frame actually references one (``prop_required`` in
    ``parser/core.py``); so an absent ``///Props`` section is valid. We inject a
    minimal header so every "section exists" check (this gate + the worker
    post-success skeleton contract) is satisfied without fabricating a phantom
    prop. Idempotent + additive: a manifest that already has ``///Props`` (or no
    beats anchor to place it before) is returned unchanged.

    Returns ``(text, actions)`` — the (possibly rewritten) manifest text and a
    list of human-readable heal actions (empty when nothing was healed).
    """
    path = _manifest_doc_path(project_dir)
    actions: list[str] = []
    if not path.exists():
        return "", actions
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "", actions

    has_props = bool(
        re.search(r"^///\s*Props?(?:\b|_)|^///PROP:", text, flags=re.MULTILINE | re.IGNORECASE)
    )
    if not has_props:
        beats = re.search(
            r"^///\s*Beats?\b|^--Beat\b|^///BEAT:|^///SCENE:",
            text,
            flags=re.MULTILINE | re.IGNORECASE,
        )
        # A header-only section: the parser reads ///Props, finds no /:id, and
        # records zero props — valid for a props-light story.
        block = "///Props\n"
        if beats:
            text = text[: beats.start()] + block + "\n" + text[beats.start():]
        else:
            text = text.rstrip() + "\n\n" + block
        actions.append("synthesized minimal ///Props section (story declares no props)")

    if actions:
        try:
            path.write_text(text, encoding="utf-8")
        except OSError:
            return text, []
    return text, actions


def _manifest_issue_line_number(issue: str) -> int | None:
    match = re.match(r"line\s+(\d+)\s*:", str(issue or "").strip(), flags=re.IGNORECASE)
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def _manifest_block_spans(text: str) -> list[dict[str, Any]]:
    """Return independently cleanable manifest blocks with 1-based line spans."""
    lines = (text or "").splitlines()
    if not lines:
        return []

    starts = [
        index
        for index, raw_line in enumerate(lines)
        if raw_line.strip().startswith("///")
    ]
    if not starts:
        return [{"index": 0, "start": 1, "end": len(lines), "text": "\n".join(lines)}]

    blocks: list[dict[str, Any]] = []
    if starts[0] > 0:
        blocks.append(
            {
                "index": len(blocks),
                "start": 1,
                "end": starts[0],
                "text": "\n".join(lines[: starts[0]]),
            }
        )

    for offset, start in enumerate(starts):
        end = starts[offset + 1] if offset + 1 < len(starts) else len(lines)
        blocks.append(
            {
                "index": len(blocks),
                "start": start + 1,
                "end": end,
                "text": "\n".join(lines[start:end]),
            }
        )

    return blocks


def _manifest_cleanup_ledger_text(text: str) -> str:
    declared_cast, cast_states = _manifest_cast_state_index(text)
    declared_locations: set[str] = set()
    declared_props: set[str] = set()
    current_main = ""
    current_child = ""

    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("///"):
            body = line[3:].strip().split("/:", 1)[0].strip()
            kind = _manifest_gate_norm_key(body.split()[0] if body else "")
            if kind.startswith("location"):
                current_main = "location"
            elif kind.startswith("prop"):
                current_main = "prop"
            elif kind.startswith("cast"):
                current_main = "cast"
            else:
                current_main = kind
            current_child = ""
            continue
        if line.startswith("//:"):
            current_child = _manifest_gate_norm_key(line[3:].strip().split("=", 1)[0])
            continue
        if not line.startswith("/:"):
            continue
        key, _tags, value = _manifest_gate_field(line)
        if key != "id" or not value:
            continue
        if current_main == "location":
            declared_locations.add(_manifest_gate_entity_id(value, "loc"))
        elif current_main == "prop":
            declared_props.add(_manifest_gate_entity_id(value, "prop"))
        elif current_main == "cast" and current_child == "state":
            # Cast states are already captured by _manifest_cast_state_index.
            continue

    lines = ["Canonical ids already declared in the document:"]
    if declared_cast:
        lines.append("- Cast: " + ", ".join(sorted(declared_cast)))
    if cast_states:
        state_bits = [
            f"{cast_id} states={','.join(sorted(states))}"
            for cast_id, states in sorted(cast_states.items())
        ]
        lines.append("- Cast states: " + "; ".join(state_bits))
    if declared_locations:
        lines.append("- Locations: " + ", ".join(sorted(declared_locations)))
    if declared_props:
        lines.append("- Props: " + ", ".join(sorted(declared_props)))
    if len(lines) == 1:
        lines.append("- No ids could be read yet; preserve authored ids and canonicalize prefixes only.")
    return "\n".join(lines)


def _manifest_cleanup_agent_generate(
    *,
    block_text: str,
    issues: list[str],
    ledger_text: str,
    attempt: str,
    block_index: int,
    system_prompt: str,
) -> str:
    prompt = (
        "Repair only the manifest-language syntax and canonical casing in this block.\n"
        "Do not add story content. Do not change the frame count.\n\n"
        + ledger_text
        + "\n\nISSUES REPORTED BY THE DETERMINISTIC GATE:\n"
        + "\n".join(f"- {issue}" for issue in issues[:30])
        + "\n\n---BEGIN MANIFEST BLOCK---\n"
        + block_text.strip()
        + "\n---END MANIFEST BLOCK---\n"
        + "\nReturn only the corrected manifest block."
    )
    return _xai_generate_with_model(
        model=PHASE_1_MANIFEST_CLEANUP_MODEL,
        prompt=prompt,
        system_prompt=system_prompt,
        cache_key=build_prompt_cache_key(
            "manifest-canonical-cleanup",
            PROJECT_DIR.name if PROJECT_DIR else "project",
            attempt,
            str(block_index),
            PHASE_1_MANIFEST_CLEANUP_MODEL,
            hashlib.sha256(system_prompt.encode("utf-8")).hexdigest(),
            hashlib.sha256(block_text.encode("utf-8")).hexdigest(),
            hashlib.sha256("\n".join(issues).encode("utf-8")).hexdigest(),
        ),
        max_output_tokens=PHASE_1_MANIFEST_CLEANUP_MAX_OUTPUT_TOKENS,
        temperature=0.1,
    )


def _manifest_validate_cleanup_block(original: str, cleaned: str) -> tuple[bool, str]:
    normalized = _canonicalize_manifest_language(_strip_manifest_response_fences(cleaned)).strip()
    if not normalized:
        return False, "empty_cleanup_output"
    if original.strip().startswith("///") and not normalized.startswith("///"):
        return False, "missing_main_node_header"
    original_frames = _manifest_frame_block_count(original)
    cleaned_frames = _manifest_frame_block_count(normalized)
    if cleaned_frames != original_frames:
        return False, f"frame_count_changed:{original_frames}->{cleaned_frames}"
    return True, normalized + "\n"


def _manifest_run_canonical_cleanup_wave(
    project_dir: Path,
    text: str,
    issues: list[str],
    *,
    attempt: str,
) -> tuple[str, dict[str, Any]]:
    """Run issue-scoped cleanup agents over malformed manifest blocks.

    This is not enrichment. The wave only rewrites blocks that the deterministic
    syntax gate already flagged, and each cleaned block must preserve its local
    frame count before being accepted.
    """
    global PROJECT_DIR
    PROJECT_DIR = project_dir

    if not PHASE_1_MANIFEST_CLEANUP_ENABLED or not issues:
        return text, {"changed": 0, "rejected": 0, "targeted": 0}

    prompt_path = PROMPTS_DIR / "manifest_canonical_cleanup.md"
    if not prompt_path.exists():
        log_warn(f"Canonical cleanup prompt missing at {prompt_path}; skipping cleanup wave")
        return text, {"changed": 0, "rejected": 0, "targeted": 0}

    line_issues: dict[int, list[str]] = {}
    for issue in issues:
        line_no = _manifest_issue_line_number(issue)
        if line_no is not None:
            line_issues.setdefault(line_no, []).append(issue)
    if not line_issues:
        return text, {"changed": 0, "rejected": 0, "targeted": 0}

    blocks = _manifest_block_spans(text)
    if not blocks:
        return text, {"changed": 0, "rejected": 0, "targeted": 0}

    dirty: list[dict[str, Any]] = []
    for block in blocks:
        block_issues: list[str] = []
        for line_no, issue_list in line_issues.items():
            if int(block["start"]) <= line_no <= int(block["end"]):
                block_issues.extend(issue_list)
        if block_issues:
            block = dict(block)
            block["issues"] = _dedupe_issues(block_issues)
            dirty.append(block)

    if not dirty:
        return text, {"changed": 0, "rejected": 0, "targeted": 0}

    system_prompt = _expand_includes(
        prompt_path.read_text(encoding="utf-8"),
        prompt_path.parent,
    )
    ledger_text = _manifest_cleanup_ledger_text(text)
    cleaned_blocks: dict[int, str] = {}
    rejections: list[str] = []

    log(
        "Running canonical cleanup wave on "
        f"{len(dirty)} manifest block(s) with {PHASE_1_MANIFEST_CLEANUP_MODEL}"
    )
    with ThreadPoolExecutor(max_workers=min(PHASE_1_MANIFEST_CLEANUP_WORKERS, len(dirty))) as executor:
        futures = {
            executor.submit(
                _manifest_cleanup_agent_generate,
                block_text=str(block["text"]),
                issues=list(block["issues"]),
                ledger_text=ledger_text,
                attempt=attempt,
                block_index=int(block["index"]),
                system_prompt=system_prompt,
            ): block
            for block in dirty
        }
        for future in as_completed(futures):
            block = futures[future]
            try:
                raw_cleaned = future.result()
            except Exception as exc:
                rejections.append(
                    f"block {block['index']}: cleanup agent failed ({type(exc).__name__}: {exc})"
                )
                continue
            ok, cleaned_or_reason = _manifest_validate_cleanup_block(
                str(block["text"]),
                raw_cleaned,
            )
            if not ok:
                rejections.append(f"block {block['index']}: {cleaned_or_reason}")
                continue
            if cleaned_or_reason.strip() != str(block["text"]).strip():
                cleaned_blocks[int(block["index"])] = cleaned_or_reason.rstrip()

    if not cleaned_blocks:
        return text, {
            "changed": 0,
            "rejected": len(rejections),
            "targeted": len(dirty),
            "rejections": rejections,
        }

    output_blocks: list[str] = []
    for block in blocks:
        output_blocks.append(cleaned_blocks.get(int(block["index"]), str(block["text"]).rstrip()))
    cleaned_text = _canonicalize_manifest_language("\n".join(output_blocks).strip() + "\n")
    return cleaned_text, {
        "changed": len(cleaned_blocks),
        "rejected": len(rejections),
        "targeted": len(dirty),
        "rejections": rejections,
    }


def _manifest_repair_display_name(entity_id: str, prefix: str) -> str:
    raw = _manifest_gate_norm_key(entity_id).removeprefix(prefix + "_")
    return " ".join(part.capitalize() for part in raw.split("_") if part) or entity_id


def _manifest_repair_context_snippets(text: str, entity_id: str) -> list[str]:
    """Collect nearby frame language for a referenced id before closure repair."""
    snippets: list[str] = []
    frame_blocks = re.split(r"(?=^//:\s*Frames?\b)", text or "", flags=re.MULTILINE | re.IGNORECASE)
    contextual_fields = {
        "cast_visible",
        "dialogue",
        "background_visual_description",
        "shot_description",
        "lighting",
        "location",
        "props",
        "props_present",
        "primary_location",
    }
    for block in frame_blocks:
        if entity_id not in block:
            continue
        for raw_line in block.splitlines():
            line = raw_line.strip()
            if not line.startswith("/:"):
                continue
            key, tags, value = _manifest_gate_field(line)
            if key not in contextual_fields:
                continue
            if entity_id not in line and key not in {"background_visual_description", "shot_description", "lighting"}:
                continue
            label = key.replace("_", " ")
            tag_text = " ".join(tag.replace("_", " ") for tag in tags if tag and tag != entity_id)
            value_text = (value or "").replace("_", " ")
            snippet = re.sub(r"\s+", " ", f"{label}: {tag_text} {value_text}").strip(" ;")
            if snippet and snippet not in snippets:
                snippets.append(snippet)
            if len(snippets) >= 8:
                return snippets
    return snippets


def _manifest_repair_summary(snippets: list[str], fallback: str) -> str:
    if not snippets:
        return fallback
    summary = "; ".join(snippets[:3])
    return summary[:500].rstrip(" ;") or fallback


def _manifest_repair_closure(project_dir: Path, issues: list[str]) -> dict[str, int]:
    """Add minimal declarations for referenced-but-undeclared manifest ids.

    This is a last-mile graph closure repair, not a creative rewrite. It only
    handles ids that are already referenced by valid beat/frame fields and that
    the gate reports as undeclared.
    """
    missing_cast: set[str] = set()
    missing_locations: set[str] = set()
    missing_props: set[str] = set()
    for issue in issues:
        match = re.search(r"undeclared cast '([^']+)'", issue)
        if match:
            missing_cast.add(_manifest_gate_entity_id(match.group(1), "cast"))
            continue
        match = re.search(r"undeclared location '([^']+)'", issue)
        if match:
            missing_locations.add(_manifest_gate_entity_id(match.group(1), "loc"))
            continue
        match = re.search(r"undeclared prop '([^']+)'", issue)
        if match:
            missing_props.add(_manifest_gate_entity_id(match.group(1), "prop"))

    manifest_path = _manifest_doc_path(project_dir)
    if not manifest_path.exists() or not (missing_cast or missing_locations or missing_props):
        return {"cast": 0, "locations": 0, "props": 0}

    text = manifest_path.read_text(encoding="utf-8", errors="replace")
    existing = set(re.findall(r"^/:id=([a-z0-9_]+)\s*$", text, flags=re.MULTILINE))
    missing_cast.difference_update(existing)
    missing_locations.difference_update(existing)
    missing_props.difference_update(existing)
    if not (missing_cast or missing_locations or missing_props):
        return {"cast": 0, "locations": 0, "props": 0}

    blocks: list[str] = []
    for cast_id in sorted(missing_cast):
        name = _manifest_repair_display_name(cast_id, "cast")
        snippets = _manifest_repair_context_snippets(text, cast_id)
        context = _manifest_repair_summary(
            snippets,
            f"{name} appears in the referenced frame action and must remain visually consistent with the source context.",
        )
        blocks.extend(
            [
                "///Cast",
                f"/:id={cast_id}",
                f"/:name={name}",
                "/:age=source_implied",
                "/:gender=source_implied",
                f"/:description={context}",
                f"/:head::eyes=source consistent eyes for {name} ::hair=source consistent hair for {name} ::face=face continuity drawn from referenced frame context",
                f"/:build::stature=source consistent stature for {name} ::upperbody=role appropriate upper-body silhouette ::lowerbody=role appropriate lower-body stance",
                "//:State",
                "/:id=base",
                f"/:description={name}'s base appearance follows the same referenced frame context: {context}",
                "/:clothing::top=source consistent top ::bottom=source consistent bottom ::accessory=source consistent accessory ::condition=continuity consistent",
                "",
            ]
        )

    for loc_id in sorted(missing_locations):
        name = _manifest_repair_display_name(loc_id, "loc")
        snippets = _manifest_repair_context_snippets(text, loc_id)
        context = _manifest_repair_summary(
            snippets,
            f"{name} is the declared environment for the referenced frame action.",
        )
        blocks.extend(
            [
                "///Locations",
                f"/:id={loc_id}",
                f"/:name={name}",
                f"/:size=scale implied by frame action in {name}",
                f"/:structures=visible structures inferred from referenced frame context: {context}",
                f"/:appearance={context}",
                f"/:views::north_facing=primary approach into {name} ::south_facing=deep view through {name} action space ::east_facing=active subject side of {name} ::west_facing=reaction side of {name}",
                "",
            ]
        )

    for prop_id in sorted(missing_props):
        name = _manifest_repair_display_name(prop_id, "prop")
        snippets = _manifest_repair_context_snippets(text, prop_id)
        context = _manifest_repair_summary(
            snippets,
            f"{name} is visible or used in the referenced frame action.",
        )
        blocks.extend(
            [
                "///Props",
                f"/:id={prop_id}",
                f"/:name={name}",
                f"/:appearance={context}",
                f"/:use={name} participates in the referenced frame action: {context}",
                "//:State",
                "/:id=base",
                f"/:appearance={name} in the visible state implied by frame context.",
                f"/:use={name} follows the referenced frame action.",
                "",
            ]
        )

    insertion = "\n".join(blocks).strip() + "\n\n"
    match = re.search(r"^///\s*Beats?\b", text, flags=re.MULTILINE | re.IGNORECASE)
    if match:
        repaired = text[: match.start()].rstrip() + "\n\n" + insertion + text[match.start():].lstrip()
    else:
        repaired = text.rstrip() + "\n\n" + insertion
    manifest_path.write_text(_canonicalize_manifest_language(repaired), encoding="utf-8")
    return {
        "cast": len(missing_cast),
        "locations": len(missing_locations),
        "props": len(missing_props),
    }


def _manifest_doc_ready(project_dir: Path) -> bool:
    return not _manifest_document_issues(project_dir)


def _strip_manifest_response_fences(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    first_indices = [
        idx
        for token in ("///Project", "///World", "///SETTING:", "///Cast", "///CAST:", "///Beats", "//:Frames", "--Beat")
        if (idx := text.find(token)) >= 0
    ]
    if first_indices:
        text = text[min(first_indices):].strip()
    return text + ("\n" if text and not text.endswith("\n") else "")


def _manifest_strip_source_anchor_lines(text: str) -> str:
    lines: list[str] = []
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if line.startswith("/:"):
            key, _tags, _value = _manifest_gate_field(line)
            if key == "source_anchor":
                continue
        lines.append(raw_line.rstrip())
    output = "\n".join(lines).strip()
    return output + ("\n" if output else "")


def _manifest_remove_frame_blocks(text: str) -> str:
    """Drop accidental frame blocks from the skeleton layer before stitching."""
    lines: list[str] = []
    skipping = False
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if re.match(r"^//:\s*Frames?\b", line, flags=re.IGNORECASE):
            skipping = True
            continue
        if skipping and line.startswith("///"):
            skipping = False
        elif skipping:
            continue
        lines.append(raw_line.rstrip())
    output = "\n".join(lines).strip()
    return output + ("\n" if output else "")


def _manifest_extract_story_spine(text: str) -> dict[str, Any]:
    """Extract ``///StorySpine`` logline / arc[] / throughline from marker text."""
    lines = (text or "").splitlines()
    in_spine = False
    logline = ""
    throughline = ""
    arc: list[str] = []
    for raw_line in lines:
        line = raw_line.strip()
        if re.match(r"^///\s*StorySpine\b", line, flags=re.IGNORECASE):
            in_spine = True
            continue
        if line.startswith("///") and in_spine:
            break
        if not in_spine or not line.startswith("/:"):
            continue
        key, _tags, value = _manifest_gate_field(line)
        if key == "logline" and value:
            logline = value.strip()
        elif key == "throughline" and value:
            throughline = value.strip()
        elif key == "arc" and value:
            arc.append(value.strip())
    return {"logline": logline, "arc": arc, "throughline": throughline}


def _manifest_narrative_issues(text: str) -> list[str]:
    """Q1: require non-empty story_spine + per-beat intent/entry/exit/story atom.

    Used by the Phase 1 correction loop (pattern 750cf66a). Issues are
    structural narrative gaps — demoted to advisory only when the story is
    still empty of beats (incomplete skeleton); once beats exist, spine and
    entry/exit are blocking so the retry path can fill them.
    """
    issues: list[str] = []
    spine = _manifest_extract_story_spine(text)
    if not str(spine.get("logline") or "").strip():
        issues.append("story_spine missing non-empty logline")
    arc = spine.get("arc") or []
    if not isinstance(arc, list) or len([a for a in arc if str(a).strip()]) < 3:
        issues.append("story_spine.arc must have at least 3 non-empty movements")
    if not str(spine.get("throughline") or "").strip():
        issues.append("story_spine missing non-empty throughline")

    beats = _manifest_extract_beat_blocks(text)
    if not beats:
        # No beats yet — spine issues still surface; skip per-beat noise.
        return issues
    for beat in beats:
        bid = str(beat.get("id") or "?")
        if not str(beat.get("title") or "").strip():
            issues.append(f"beat '{bid}' missing title")
        intent = str(beat.get("beat_intent") or beat.get("scene_intent") or "").strip()
        if not intent:
            issues.append(f"beat '{bid}' missing beat_intent")
        if not str(beat.get("entry_state") or "").strip():
            issues.append(f"beat '{bid}' missing entry_state")
        if not str(beat.get("exit_state") or "").strip():
            issues.append(f"beat '{bid}' missing exit_state")
        atom = str(beat.get("line") or beat.get("what_happens") or "").strip()
        if not atom:
            issues.append(f"beat '{bid}' missing line/what_happens story atom")
        if not str(beat.get("kind_hint") or "").strip():
            issues.append(f"beat '{bid}' missing kind_hint")
    return issues


def _manifest_extract_beat_blocks(skeleton_text: str) -> list[dict[str, Any]]:
    """Extract hermetic skeleton beat spans for source slicing and stitching."""
    lines = (skeleton_text or "").splitlines()
    beats: list[dict[str, Any]] = []

    in_beat_region = False
    start: int | None = None
    beat_id = ""
    anchor = ""
    frame_count_hint = 0
    kind_hint = ""
    line_text = ""
    what_happens = ""
    has_dialogue = False
    dialogue_gist = ""
    primary_location = ""
    cast_present: list[str] = []
    props_present: list[str] = []
    cast_hint: list[str] = []
    prop_hint: list[str] = []
    title = ""
    time_of_day = ""
    beat_intent = ""
    entry_state = ""
    exit_state = ""
    arc_position = ""
    pacing = ""
    environment_keywords = ""

    def _reset_fields() -> None:
        nonlocal beat_id, anchor, frame_count_hint, kind_hint, line_text, what_happens
        nonlocal has_dialogue, dialogue_gist, primary_location, cast_present, props_present
        nonlocal cast_hint, prop_hint, title, time_of_day
        nonlocal beat_intent, entry_state, exit_state, arc_position, pacing, environment_keywords
        beat_id = ""
        anchor = ""
        frame_count_hint = 0
        kind_hint = ""
        line_text = ""
        what_happens = ""
        has_dialogue = False
        dialogue_gist = ""
        primary_location = ""
        cast_present = []
        props_present = []
        cast_hint = []
        prop_hint = []
        title = ""
        time_of_day = ""
        beat_intent = ""
        entry_state = ""
        exit_state = ""
        arc_position = ""
        pacing = ""
        environment_keywords = ""

    def finish(end: int) -> None:
        nonlocal start
        if start is None:
            return
        block_lines = lines[start:end]
        resolved_id = beat_id or f"scene_{len(beats) + 1:02d}"
        visual_requirements: dict[str, Any] = {}
        if pacing:
            visual_requirements["pacing"] = pacing
        if environment_keywords:
            visual_requirements["environment_keywords"] = [
                part.strip()
                for part in re.split(r"[,;]", environment_keywords)
                if part.strip()
            ]
        beats.append(
            {
                "id": resolved_id,
                "source_anchor": anchor,
                "start": start,
                "end": end,
                "frame_count_hint": frame_count_hint,
                "kind_hint": kind_hint,
                "line": line_text or what_happens,
                "what_happens": what_happens or line_text,
                "has_dialogue": has_dialogue,
                "dialogue_gist": dialogue_gist,
                "primary_location": primary_location,
                "cast_present": list(cast_present),
                "props_present": list(props_present),
                "cast_hint": list(cast_hint),
                "prop_hint": list(prop_hint),
                "title": title,
                "time_of_day": time_of_day,
                "beat_intent": beat_intent,
                "scene_intent": beat_intent,
                "entry_state": entry_state,
                "exit_state": exit_state,
                "arc_position": arc_position,
                "visual_requirements": visual_requirements,
                "header_text": "\n".join(block_lines).strip(),
            }
        )
        start = None
        _reset_fields()

    for index, raw_line in enumerate(lines):
        line = raw_line.strip()
        is_beat_marker = bool(
            re.match(r"^///\s*Beats?\b", line, flags=re.IGNORECASE)
            or re.match(r"^/:beats?\b", line, flags=re.IGNORECASE)
        )
        is_top_level_marker = line.startswith("///")
        is_frame_section = bool(re.match(r"^//:\s*Frames?\b", line, flags=re.IGNORECASE))

        if is_beat_marker:
            finish(index)
            in_beat_region = True
            start = index
            continue

        if (is_top_level_marker or is_frame_section) and in_beat_region:
            finish(index)
            in_beat_region = False
            continue

        if not in_beat_region or not line.startswith("/:"):
            continue

        key, tags, value = _manifest_gate_field(line)
        if key == "id" and value:
            if start is not None and beat_id:
                finish(index)
                start = index
            elif start is None:
                start = index
            beat_id = _manifest_gate_norm_key(value)
        elif key == "source_anchor" and value and not anchor:
            anchor = value.strip()
        elif key in {"frame_count_hint", "camera_count_hint"} and value:
            frame_count_hint = max(0, _manifest_int(value, frame_count_hint))
        elif key == "kind_hint" and value:
            kind_hint = value.strip()
        elif key == "line" and value:
            line_text = value.strip()
        elif key == "what_happens" and value:
            what_happens = value.strip()
        elif key == "has_dialogue" and value:
            has_dialogue = str(value).strip().lower() in {"1", "true", "yes", "y"}
        elif key == "dialogue_gist" and value:
            dialogue_gist = value.strip()
        elif key == "title" and value:
            title = value.strip()
        elif key == "time_of_day" and value:
            time_of_day = value.strip()
        elif key in {"beat_intent", "scene_intent"} and value:
            beat_intent = value.strip()
        elif key == "entry_state" and value:
            entry_state = value.strip()
        elif key == "exit_state" and value:
            exit_state = value.strip()
        elif key == "arc_position" and value:
            arc_position = value.strip()
        elif key == "pacing" and value:
            pacing = value.strip()
        elif key == "environment_keywords" and value:
            environment_keywords = value.strip()
        elif key == "primary_location":
            if tags:
                primary_location = _manifest_gate_norm_key(tags[0]) if tags[0] else primary_location
            elif value:
                primary_location = _manifest_gate_norm_key(value)
        elif key == "cast_present" and tags:
            cast_present = [_manifest_gate_entity_id(t, "cast") for t in tags if t]
        elif key == "props_present" and tags:
            props_present = [_manifest_gate_entity_id(t, "prop") for t in tags if t]
        elif key == "cast_hint" and tags:
            cast_hint = [_manifest_gate_entity_id(t, "cast") for t in tags if t]
        elif key == "prop_hint" and tags:
            prop_hint = [_manifest_gate_entity_id(t, "prop") for t in tags if t]

    finish(len(lines))
    return beats


def synthesize_stage1_camera_shells(
    beat: dict[str, Any],
    *,
    target_count: int,
) -> str:
    """Build empty camera-shell ``//:Frames`` markers for STAGE1_BEAT_ONLY.

    Story lives on the beat (kind_hint/line/dialogue). Shells are generation
    placeholders (rank=1 primary + optional coverage ranks) with empty
    ``shot_description`` — Stage 2 / FCW / MapCog fill camera detail later.
    """
    count = max(0, int(target_count or 0))
    if count <= 0:
        return ""

    location = str(beat.get("primary_location") or "").strip()
    cast_ids = list(beat.get("cast_present") or beat.get("cast_hint") or [])
    cast_ids = [str(c).strip() for c in cast_ids if str(c).strip()]
    prop_ids = list(beat.get("props_present") or beat.get("prop_hint") or [])
    prop_ids = [str(p).strip() for p in prop_ids if str(p).strip()]

    # Fall back to header parse when structured fields were not extracted.
    header = str(beat.get("header_text") or "")
    if (not location or not cast_ids) and header:
        for raw_line in header.splitlines():
            line = raw_line.strip()
            if not line.startswith("/:"):
                continue
            key, tags, value = _manifest_gate_field(line)
            if key == "primary_location" and not location:
                if tags:
                    location = _manifest_gate_norm_key(tags[0])
                elif value:
                    location = _manifest_gate_norm_key(value)
            elif key == "cast_present" and not cast_ids and tags:
                cast_ids = [_manifest_gate_entity_id(t, "cast") for t in tags if t]
            elif key == "props_present" and not prop_ids and tags:
                prop_ids = [_manifest_gate_entity_id(t, "prop") for t in tags if t]

    frames: list[dict[str, Any]] = []
    for index in range(count):
        rank = index + 1
        cast_visible: list[dict[str, Any]] = []
        for cast_rank, cast_id in enumerate(cast_ids):
            cast_visible.append(
                {
                    "cast_id": cast_id,
                    "active_age": "default",
                    "screen_position": "center" if cast_rank == 0 else "frame_right",
                    "depth": "midground",
                    "head_facing": "head_facing_camera",
                    "body_facing": "body_facing_forward",
                    "state": "base",
                    "interaction": "",
                    "frame_role": "subject" if cast_rank == 0 else "background",
                    "posture": "standing",
                    "eye_direction": "forward",
                    "looking_at": "camera",
                    "emotion": "",
                    "emotion_intensity": 0.0,
                    "action": "",
                    "movement": "static",
                    "acting_cue": "",
                }
            )
        props: list[dict[str, Any]] = []
        for prop_id in prop_ids:
            props.append(
                {
                    "prop_id": prop_id,
                    "holder_cast_id": "none",
                    "state": "base",
                    "condition_or_action": "",
                }
            )
        frames.append(
            {
                "id": f"frame_shell_{rank:03d}",
                "location": location,
                "cast_visible": cast_visible,
                "props": props,
                # No dialogue on shells — dialogue lives on the beat under beat-only.
                "dialogue": [],
                "background_visual_description": "",
                "sfx_description": "",
                "atmospheric_sound_description": "",
                # Intentionally empty: Stage 1 camera shell, not story invent.
                "shot_description": "",
                "camera_rank": rank,
            }
        )
    return manifest_frame_batch_json_to_marker({"frames": frames})


# ─── Beat-scoped skeleton ledger (frame-wave token reduction) ────────────────
#
# The per-beat frame calls used to embed the ENTIRE canonicalized skeleton in
# every prompt; with N beats plus repair waves the full text was re-sent N+
# times. The frame agent only needs full visual detail for the TARGET beat's
# entities — every other declared entity just has to stay id-resolvable so the
# fixed-ledger contract ("use these ids exactly") holds. These tables define
# the reduced projection applied to non-beat entities.

_MANIFEST_LEDGER_REDUCED_TOP_FIELDS: dict[str, frozenset[str]] = {
    "Cast": frozenset({"id", "name", "summary"}),
    "Props": frozenset({"id", "name", "summary"}),
    "Locations": frozenset({"id", "name", "summary"}),
}

_MANIFEST_LEDGER_REDUCED_CHILD_FIELDS: dict[str, dict[str, frozenset[str]]] = {
    "Cast": {
        "Age": frozenset({"parent_cast_id", "id"}),
        "State": frozenset({"parent_cast_id", "parent_age_id", "id", "name"}),
    },
    "Props": {
        "State": frozenset({"parent_prop_id", "id", "name"}),
    },
    "Locations": {
        # //:Landmark records (and views/descriptions) drop entirely for
        # non-beat locations; sublocation ids stay resolvable.
        "Sub_Locations": frozenset({"parent_location_id", "id", "name"}),
    },
}


def _manifest_ledger_section_kind(header_line: str) -> str | None:
    """Canonical section name for a `///Header` line, or None when unknown."""
    body = header_line.strip()[3:].strip().split("/:", 1)[0].strip()
    kind = _manifest_gate_norm_key(body.split()[0] if body else "")
    return _MANIFEST_CANONICAL_MAIN_NODES.get(kind)


def _manifest_ledger_child_kind(child_line: str) -> str:
    """Canonical child-record name for a `//:Header` line ('' when unknown)."""
    body = child_line.strip()[3:].strip().split("=", 1)[0].split("::", 1)[0].strip()
    return _MANIFEST_CANONICAL_CHILD_NODES.get(_manifest_gate_norm_key(body), "")


def _manifest_ledger_beat_scope(beat: dict[str, Any]) -> tuple[set[str], set[str], str]:
    """Normalized (cast_present ids, props_present ids, primary_location) for a beat.

    Accepts both beat shapes the pipeline carries: JSON-schema beats with
    explicit list/str fields, and `_manifest_extract_beat_blocks` records whose
    references live in `header_text` marker lines
    (`/:cast_present::id1::id2`, `/:primary_location::loc_x`, ...).
    """
    header_refs: dict[str, tuple[list[str], str]] = {}
    for raw_line in str(beat.get("header_text") or "").splitlines():
        line = raw_line.strip()
        if not line.startswith("/:"):
            continue
        key, tags, value = _manifest_gate_field(line)
        if key in {"cast_present", "props_present", "primary_location"} and key not in header_refs:
            header_refs[key] = (tags, value)

    def _reference_values(field: str) -> list[str]:
        explicit = beat.get(field)
        if isinstance(explicit, (list, tuple, set)):
            return [str(item) for item in explicit]
        if isinstance(explicit, str):
            return [explicit]
        tags, value = header_refs.get(field, ([], ""))
        return list(tags) if tags else ([value] if value else [])

    cast_ids = {
        _manifest_gate_entity_id(item, "cast")
        for item in _reference_values("cast_present")
        if str(item or "").strip()
    }
    prop_ids = {
        _manifest_gate_entity_id(item, "prop")
        for item in _reference_values("props_present")
        if str(item or "").strip()
    }
    location_refs = [item for item in _reference_values("primary_location") if str(item or "").strip()]
    # Chained forms (`/:primary_location::loc_root::loc_sub`) resolve to the
    # most specific (last) id, mirroring the contract gate.
    primary_location = _manifest_gate_entity_id(location_refs[-1], "loc") if location_refs else ""
    return cast_ids, prop_ids, primary_location


def _manifest_ledger_block_ids(
    block_lines: list[str],
    prefix: str,
    child_kinds: frozenset[str],
) -> tuple[str, set[str]]:
    """Root `/:id` plus matching child-record ids declared inside one block."""
    root_id = ""
    child_ids: set[str] = set()
    context = "top"
    for raw_line in block_lines[1:]:
        line = raw_line.strip()
        if line.startswith("//:"):
            context = _manifest_ledger_child_kind(line)
            continue
        if not line.startswith("/:"):
            continue
        key, _tags, value = _manifest_gate_field(line)
        if key != "id" or not value:
            continue
        if context == "top":
            if not root_id:
                root_id = _manifest_gate_entity_id(value, prefix)
        elif context in child_kinds:
            child_ids.add(_manifest_gate_entity_id(value, prefix))
    return root_id, child_ids


def manifest_skeleton_beat_ledger(skeleton_text: str, beat: dict[str, Any]) -> str:
    """Project the full skeleton marker into a beat-scoped entity ledger.

    Token-volume reduction for the Phase-1 per-beat frame waves. Kept FULL:
    ///Project, ///World (incl //:Principles + //:Species), ///VisualDirection,
    every ///Beats block (small; carries story ordering), the ///Cast blocks
    named in the beat's cast_present, the ///Props blocks named in
    props_present, and the ///Locations block that owns the beat's
    primary_location — matched against its root id or any of its declared
    //:Sub_Locations ids. Every OTHER cast/prop/location block reduces to
    id/name/summary plus id-resolvable child stubs (age ids, state ids,
    sublocation ids) so the fixed-ledger contract — every declared id stays
    referenceable — holds while clothing/description/landmark detail drops.

    Deterministic and whitespace-clean. Unknown top-level sections and any
    preamble before the first `///` pass through untouched (safety); malformed
    lines pass through inside kept-full blocks and drop inside reduced blocks.
    An empty or unresolvable primary_location keeps ALL locations reduced and
    warns once.
    """
    text = skeleton_text or ""
    if not text.strip():
        return ""

    cast_keep, prop_keep, primary_location = _manifest_ledger_beat_scope(beat)

    # Split into top-level blocks (`///Header` .. next `///Header`).
    blocks: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for raw_line in text.splitlines():
        if raw_line.strip().startswith("///"):
            current = {"section": _manifest_ledger_section_kind(raw_line), "lines": [raw_line]}
            blocks.append(current)
            continue
        if current is None:
            current = {"section": None, "lines": []}  # preamble: pass through
            blocks.append(current)
        current["lines"].append(raw_line)

    # Resolve which ///Locations block owns the beat's primary location: the
    # root block whose own id — or one of its declared sublocation ids —
    # matches. That whole block (all //:Sub_Locations + //:Landmark children)
    # is kept full.
    owner_index: int | None = None
    has_location_blocks = any(block["section"] == "Locations" for block in blocks)
    if primary_location:
        for index, block in enumerate(blocks):
            if block["section"] != "Locations":
                continue
            root_id, sub_ids = _manifest_ledger_block_ids(
                block["lines"], "loc", frozenset({"Sub_Locations"})
            )
            if primary_location == root_id or primary_location in sub_ids:
                owner_index = index
                break
    if owner_index is None and (primary_location or has_location_blocks):
        beat_id = str(beat.get("id") or "").strip() or "unknown"
        log_warn(
            f"frame ledger: beat '{beat_id}' primary_location "
            f"'{primary_location or '(empty)'}' does not match a declared location; "
            "keeping all locations reduced"
        )

    def _emit_full(block_lines: list[str], out: list[str]) -> None:
        for raw_line in block_lines:
            line = raw_line.rstrip()
            if line.strip():
                out.append(line)

    def _emit_reduced(block_lines: list[str], section: str, out: list[str]) -> None:
        top_keep = _MANIFEST_LEDGER_REDUCED_TOP_FIELDS[section]
        child_keeps = _MANIFEST_LEDGER_REDUCED_CHILD_FIELDS[section]
        out.append(block_lines[0].strip())
        context: str | None = "top"
        for raw_line in block_lines[1:]:
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("//:"):
                child = _manifest_ledger_child_kind(line)
                if child in child_keeps:
                    context = child
                    out.append(line)
                else:
                    context = None  # dropped child record (e.g. //:Landmark)
                continue
            if context is None or not line.startswith("/:"):
                continue  # off-ledger / malformed lines drop in reduced blocks
            keep = top_keep if context == "top" else child_keeps[context]
            key, _tags, _value = _manifest_gate_field(line)
            if key in keep:
                out.append(line)

    out_lines: list[str] = []
    for index, block in enumerate(blocks):
        section = block["section"]
        block_lines = block["lines"]
        if section in _MANIFEST_LEDGER_REDUCED_TOP_FIELDS:
            if section == "Locations":
                keep_full = index == owner_index
            else:
                prefix = "cast" if section == "Cast" else "prop"
                keep_ids = cast_keep if section == "Cast" else prop_keep
                root_id, _child_ids = _manifest_ledger_block_ids(block_lines, prefix, frozenset())
                keep_full = bool(root_id) and root_id in keep_ids
            if keep_full:
                _emit_full(block_lines, out_lines)
            else:
                _emit_reduced(block_lines, section, out_lines)
            continue
        # ///Project, ///World, ///VisualDirection, ///Beats, preamble text,
        # and unknown sections pass through untouched.
        _emit_full(block_lines, out_lines)

    output = "\n".join(out_lines).strip()
    return output + ("\n" if output else "")


def _manifest_find_anchor_position(source: str, anchor: str) -> int:
    anchor = (anchor or "").strip()
    if not source or not anchor:
        return -1
    exact = source.find(anchor)
    if exact >= 0:
        return exact
    tokens = [re.escape(token) for token in anchor.split() if token.strip()]
    if not tokens:
        return -1
    try:
        match = re.search(r"\s+".join(tokens), source, flags=re.IGNORECASE)
    except re.error:
        return -1
    return match.start() if match else -1


def _manifest_source_slices_for_beats(
    source_inputs: str,
    beats: list[dict[str, Any]],
    *,
    pad: int = 1200,
) -> dict[str, str]:
    if not beats:
        return {}
    source = source_inputs or ""
    fallback_span = max(1, len(source) // max(1, len(beats)))
    starts: list[int] = []
    for index, beat in enumerate(beats):
        pos = _manifest_find_anchor_position(source, str(beat.get("source_anchor") or ""))
        if pos < 0:
            pos = min(len(source), index * fallback_span)
        starts.append(pos)

    slices: dict[str, str] = {}
    for index, beat in enumerate(beats):
        start = max(0, starts[index] - pad)
        next_start = starts[index + 1] if index + 1 < len(starts) else len(source)
        if next_start <= starts[index]:
            next_start = min(len(source), starts[index] + fallback_span)
        end = min(len(source), next_start + pad)
        slices[str(beat["id"])] = source[start:end].strip()
    return slices


def _manifest_allocate_frame_targets(
    beats: list[dict[str, Any]],
    slices: dict[str, str],
    frame_budget: int | None,
) -> dict[str, int]:
    if not beats:
        return {}
    if frame_budget is None:
        targets: dict[str, int] = {}
        for beat in beats:
            hinted = _manifest_int(beat.get("frame_count_hint"), 0)
            if hinted > 0:
                targets[str(beat["id"])] = min(12, max(1, hinted))
                continue
            length = len((slices.get(str(beat["id"])) or "").strip())
            if length >= 7000:
                target = 6
            elif length >= 3500:
                target = 5
            elif length >= 1500:
                target = 4
            else:
                target = 3
            targets[str(beat["id"])] = target
        return targets

    total = max(0, int(frame_budget))
    n = len(beats)
    if total == 0:
        return {str(beat["id"]): 0 for beat in beats}
    if total < n:
        selected: set[int] = set()
        if total == 1:
            selected.add(0)
        else:
            for k in range(total):
                selected.add(round(k * (n - 1) / max(1, total - 1)))
        targets = {str(beat["id"]): (1 if index in selected else 0) for index, beat in enumerate(beats)}
        while sum(targets.values()) < total:
            for beat in beats:
                beat_id = str(beat["id"])
                if targets[beat_id] == 0:
                    targets[beat_id] = 1
                    break
        return targets

    targets = {str(beat["id"]): 1 for beat in beats}
    remaining = total - n
    if remaining <= 0:
        return targets

    weights = [max(1, len((slices.get(str(beat["id"])) or "").strip())) for beat in beats]
    weight_total = sum(weights) or len(weights)
    raw_alloc = [(remaining * weight / weight_total) for weight in weights]
    floors = [int(math.floor(value)) for value in raw_alloc]
    for beat, add_count in zip(beats, floors):
        targets[str(beat["id"])] += add_count
    leftover = remaining - sum(floors)
    remainders = sorted(
        enumerate(raw_alloc),
        key=lambda item: (item[1] - math.floor(item[1]), weights[item[0]]),
        reverse=True,
    )
    for index, _value in remainders[:leftover]:
        targets[str(beats[index]["id"])] += 1
    return targets


def _manifest_sanitize_frame_output(raw: str) -> str:
    text = _canonicalize_manifest_language(_strip_manifest_response_fences(raw))
    lines: list[str] = []
    in_frame = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if re.match(r"^//:\s*Frames?\b", line, flags=re.IGNORECASE):
            lines.append("//:Frames")
            in_frame = True
            continue
        if line.startswith("///"):
            continue
        if line.startswith("/:") and in_frame:
            key, _tags, _value = _manifest_gate_field(line)
            if key == "source_anchor":
                continue
            lines.append(line)
    output = "\n".join(lines).strip()
    return output + ("\n" if output else "")


def _manifest_frame_block_count(text: str) -> int:
    return len(re.findall(r"^//:\s*Frames?\b", text or "", flags=re.MULTILINE | re.IGNORECASE))


def _manifest_cast_state_index(text: str) -> tuple[set[str], dict[str, set[str]]]:
    declared_cast: set[str] = set()
    cast_states: dict[str, set[str]] = {}
    current_main = ""
    current_child = ""
    current_cast_id = ""

    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("///"):
            body = line[3:].strip().split("/:", 1)[0].strip()
            kind = _manifest_gate_norm_key(body.split()[0] if body else "")
            current_main = "cast" if kind.startswith("cast") else kind
            current_child = ""
            current_cast_id = ""
            continue
        if line.startswith("//:"):
            current_child = _manifest_gate_norm_key(line[3:].strip())
            continue
        if not line.startswith("/:"):
            continue
        key, _tags, value = _manifest_gate_field(line)
        if key != "id" or not value:
            continue
        if current_main == "cast" and not current_child:
            current_cast_id = _manifest_gate_entity_id(value, "cast")
            declared_cast.add(current_cast_id)
            cast_states.setdefault(current_cast_id, set()).add("base")
        elif current_main == "cast" and current_child == "state" and current_cast_id:
            cast_states.setdefault(current_cast_id, set()).add(_manifest_gate_norm_key(value))

    return declared_cast, cast_states


def _manifest_resolve_cast_reference(
    raw: str,
    declared_cast: set[str],
    cast_states: dict[str, set[str]],
) -> str:
    """Resolve a cast reference to a DECLARED cast id, or '' when unresolved.

    Never fabricates a canonical id: when a state alias is ambiguous (owned by
    multiple cast members) or the reference matches nothing declared, this
    returns '' so the caller keeps the authored token in place. The manifest
    gate (`_manifest_contract_issues`) then reports the undeclared/non-
    canonical reference through the normal issue path and the healer wave
    repairs it — instead of a phantom `cast_<alias>` entering cast_present/
    dialogue with no identity sheet, composite, or wardrobe.
    """
    token = _manifest_gate_norm_key(raw)
    if not token:
        return ""

    canonical = _manifest_gate_entity_id(token, "cast")
    if canonical in declared_cast:
        return canonical

    # Variant aliases are common in frame waves: the model writes
    # `batman` as the cast id even though the skeleton declared
    # cast_bruce_wayne with a `batman` state. Prefer the unique state owner
    # over creating a duplicate cast_batman closure node.
    alias = token.removeprefix("cast_")
    state_matches = [
        cast_id
        for cast_id, states in cast_states.items()
        if alias in states and alias != "base"
    ]
    if len(state_matches) == 1:
        return state_matches[0]
    if len(state_matches) > 1:
        _MANIFEST_LOGGER.warning(
            "manifest_cast_reference_ambiguous token=%s owners=%s",
            token,
            ",".join(sorted(state_matches)),
            extra={
                "event": "manifest_cast_reference_ambiguous",
                "fields": {"token": token, "owners": sorted(state_matches)},
            },
        )
        return ""

    _MANIFEST_LOGGER.warning(
        "manifest_cast_reference_unknown token=%s",
        token,
        extra={
            "event": "manifest_cast_reference_unknown",
            "fields": {"token": token},
        },
    )
    return ""


def _manifest_rewrite_cast_field_line(
    key: str,
    tags: list[str],
    value: str,
    declared_cast: set[str],
    cast_states: dict[str, set[str]],
) -> str:
    if key == "cast_present":
        # Keep unresolved tokens verbatim: the manifest gate flags them as
        # undeclared/non-canonical so the healer wave can repair them —
        # never fabricate a canonical id or silently drop the reference.
        rewritten = [
            _manifest_resolve_cast_reference(tag, declared_cast, cast_states) or tag
            for tag in tags
            if str(tag).strip()
        ]
        return "/:cast_present" + "".join(f"::{tag}" for tag in dict.fromkeys(rewritten))

    if key == "dialogue":
        if not tags:
            return f"/:dialogue={value}" if value else "/:dialogue"
        rewritten = list(tags)
        rewritten[0] = _manifest_resolve_cast_reference(tags[0], declared_cast, cast_states) or tags[0]
        return "/:dialogue" + "".join(f"::{tag}" for tag in rewritten) + (f"={value}" if value else "")

    if key == "cast_frame_state":
        if not tags:
            return f"/:cast_frame_state={value}" if value else "/:cast_frame_state"
        rewritten = list(tags)
        rewritten[0] = _manifest_resolve_cast_reference(tags[0], declared_cast, cast_states) or tags[0]
        return "/:cast_frame_state" + "".join(f"::{tag}" for tag in rewritten) + (f"={value}" if value else "")

    if key != "cast_visible" or not tags:
        return "/:" + key + "".join(f"::{tag}" for tag in tags) + (f"={value}" if value else "")

    rewritten = list(tags)
    rewritten[0] = _manifest_resolve_cast_reference(tags[0], declared_cast, cast_states) or tags[0]
    cast_id = rewritten[0]
    states = cast_states.get(cast_id, {"base"})

    # Required slots:
    # cast_id, screen_position, depth, head_facing, body_facing, state_id.
    if len(rewritten) == 1:
        rewritten.extend(["center_frame", "midground", "toward_camera", "toward_camera", "base"])
    elif len(rewritten) == 2:
        rewritten.extend(["midground", "toward_camera", "toward_camera", "base"])
    elif len(rewritten) == 3:
        rewritten.extend(["toward_camera", "toward_camera", "base"])
    elif len(rewritten) == 4:
        rewritten.extend([rewritten[3] or "toward_camera", "base"])
    elif len(rewritten) == 5:
        last = _manifest_gate_norm_key(rewritten[4])
        if last == "base" or last in states:
            # Missing body_facing; mirror head_facing and keep the authored state.
            rewritten.insert(4, rewritten[3] or "toward_camera")
        else:
            # Missing state; keep the authored body_facing and append base.
            rewritten.append("base")

    if len(rewritten) > 6:
        extras = [tag.replace("_", " ") for tag in rewritten[6:] if tag.strip()]
        if extras:
            value = " ".join([*extras, value]).strip()
        rewritten = rewritten[:6]

    state_id = _manifest_gate_norm_key(rewritten[5])
    if state_id not in states:
        rewritten[5] = "base"
    else:
        rewritten[5] = state_id

    return "/:cast_visible" + "".join(f"::{tag}" for tag in rewritten) + (f"={value}" if value else "")


def _manifest_sanitize_contextual_fields(text: str) -> str:
    """Normalize model drift that is deterministic to repair.

    The hermetic skeleton can occasionally leak frame-only fields into beat
    headers, and frame workers sometimes use source names or state aliases as
    cast ids. Both shapes are recoverable from the skeleton ledger, so repair
    them before the syntax gate instead of spending another full model wave.
    """
    declared_cast, cast_states = _manifest_cast_state_index(text)
    frame_only_fields = {
        "cast_visible",
        "cast_frame_state",
        "dialogue",
        "location",
        "props",
        "background_visual_description",
        "sfx_description",
        "atmospheric_sound_description",
        "shot_description",
        "lighting",
        "emotion",
    }
    out: list[str] = []
    in_frame = False

    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            out.append(raw_line.rstrip())
            continue
        if re.match(r"^//:\s*Frames?\b", line, flags=re.IGNORECASE):
            in_frame = True
            out.append("//:Frames")
            continue
        if line.startswith("///") or re.match(r"^(?:--)?Beat\b", line, flags=re.IGNORECASE):
            in_frame = False
            out.append(raw_line.rstrip())
            continue
        if not line.startswith("/:"):
            out.append(raw_line.rstrip())
            continue

        key, tags, value = _manifest_gate_field(line)
        if not in_frame and key in frame_only_fields:
            continue
        if key in {"cast_present", "cast_visible", "cast_frame_state", "dialogue"}:
            if key == "cast_visible" and not in_frame:
                continue
            out.append(
                _manifest_rewrite_cast_field_line(
                    key,
                    tags,
                    value,
                    declared_cast,
                    cast_states,
                )
            )
            continue
        out.append(raw_line.rstrip())

    output = "\n".join(out).strip()
    return _canonicalize_manifest_language(output + ("\n" if output else ""))


def _manifest_stitch_frame_outputs(
    skeleton_text: str,
    beats: list[dict[str, Any]],
    frame_outputs: dict[str, str],
) -> str:
    lines = (skeleton_text or "").splitlines()
    frames_by_end: dict[int, list[str]] = {}
    for beat in beats:
        frame_text = _manifest_sanitize_frame_output(frame_outputs.get(str(beat["id"]), ""))
        if frame_text.strip():
            frames_by_end.setdefault(int(beat["end"]) - 1, []).append(frame_text.strip())

    stitched: list[str] = []
    for index, raw_line in enumerate(lines):
        line = raw_line.strip()
        if line.startswith("/:"):
            key, _tags, _value = _manifest_gate_field(line)
            if key == "source_anchor":
                if index in frames_by_end:
                    stitched.extend(frames_by_end[index])
                continue
        stitched.append(raw_line.rstrip())
        if index in frames_by_end:
            stitched.extend(frames_by_end[index])

    output = "\n".join(stitched).strip()
    return _canonicalize_manifest_language(output + ("\n" if output else ""))


def _manifest_renumber_frames(text: str) -> str:
    lines = (text or "").splitlines()
    out: list[str] = []
    frame_index = 0
    awaiting_id = False

    def _insert_frame_id() -> None:
        nonlocal awaiting_id
        if awaiting_id:
            out.append(f"/:id=frame_{frame_index:03d}")
            awaiting_id = False

    for raw_line in lines:
        line = raw_line.strip()
        if re.match(r"^//:\s*Frames?\b", line, flags=re.IGNORECASE):
            _insert_frame_id()
            frame_index += 1
            awaiting_id = True
            out.append("//:Frames")
            continue
        if awaiting_id and line.startswith("/:"):
            key, _tags, _value = _manifest_gate_field(line)
            if key == "id":
                out.append(f"/:id=frame_{frame_index:03d}")
                awaiting_id = False
                continue
            _insert_frame_id()
        out.append(raw_line.rstrip())
    _insert_frame_id()
    output = "\n".join(out).strip()
    return _canonicalize_manifest_language(output + ("\n" if output else ""))


def _read_manifest_agent_source_inputs(project_dir: Path) -> str:
    source_dir = project_dir / "source_files"
    onboarding = _project_runtime_config.read_onboarding_config(project_dir)
    sections: list[str] = []

    onboarding_path = source_dir / "onboarding_config.json"
    if onboarding_path.exists():
        sections.append(
            "## source_files/onboarding_config.json\n"
            + json.dumps(onboarding, indent=2, ensure_ascii=False)
        )

    declared_sources = onboarding.get("sourceFiles") or []
    ordered_names: list[str] = []
    if isinstance(declared_sources, list):
        ordered_names.extend(
            str(item).replace("source_files/", "").strip()
            for item in declared_sources
            if str(item).strip()
        )

    if source_dir.exists():
        for candidate in sorted(source_dir.iterdir()):
            if candidate.is_file() and candidate.name not in ordered_names:
                ordered_names.append(candidate.name)

    excluded_names = {"onboarding_config.json"}
    text_suffixes = {
        ".txt",
        ".md",
        ".markdown",
        ".csv",
        ".json",
        ".yaml",
        ".yml",
        ".rtf",
    }
    seen: set[str] = set()
    for name in ordered_names:
        if not name or name in excluded_names or name in seen:
            continue
        seen.add(name)
        path = source_dir / name
        if not path.exists() or not path.is_file():
            continue
        if path.suffix.lower() not in text_suffixes:
            continue
        if path.name.endswith(".cache.json"):
            continue
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if not content.strip():
            continue
        sections.append(f"## source_files/{path.name}\n{content}")

    context_review = source_dir / "context_review.md"
    if context_review.exists() and "context_review.md" not in seen:
        try:
            sections.append(f"## source_files/context_review.md\n{context_review.read_text(encoding='utf-8', errors='replace')}")
        except OSError:
            pass

    return "\n\n---\n\n".join(sections).strip()
