"""Split director transport into cacheable prefix layers and a live call.

The durable task JSON still holds the complete Story Atom graph so compilers
and audits can read one object. The provider messages do not: they send the
graph once as a revision-bound prefix, the look once per scene, and a narrow
TARGET_SLICE so the model knows which chr_ coordinates it is directing.

Do not replace the cached graph with a bespoke per-frame CHR_CONTEXT object.
The slice is an attention handle, not a second copy of the library.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from pipeline.directing.sequential_contract import CACHE_LAYOUT

GRAPH_READING_RULES = """GRAPH READING RULES

chr_ is canonical story-time.

A node attached to chr_ by:
- chr_id
- chr_events
- applies
- source_events
- events
- from_chr/to_chr

is temporally relevant at those points.

chr_.participants identifies entities participating in that event.

Derived reverse edges are indexes of authored facts, not new story truth.

Persistent entities may appear globally but are not present in a shot
unless the target chr_ or its applicable temporal nodes establish presence.

Do not use future Viewer disclosures to reveal information early.

START WITH the TARGET_SLICE chr_ ids. Follow their authored and derived
relationships to determine who, where, what is happening, how they look now,
what they are doing, what is spoken, what the audience may see or know, which
objects matter, and which continuity must survive. Use the cached whole graph
for dramatic and continuity meaning. Preserve the exact order of chr_.
"""

# Preserve historical paid transport text; new graph authority has no Viewer lens.
LEGACY_GRAPH_READING_RULES = GRAPH_READING_RULES
GRAPH_READING_RULES = LEGACY_GRAPH_READING_RULES.replace(
    'Do not use future Viewer disclosures to reveal information early.',
    'Use canonical chronology to preserve the order in which story facts become apparent. '
    'Any optional audience context is derived interpretation; canonical graph truth wins.')

STABLE_STORY_KEYS = (
    "format",
    "graph_contract",
    "scope",
    "source_reference",
    "source_sha256",
    "source_text",
    "source_grid",
    "graph_reference",
    "authored_sources",
    "utterances",
    "authored_edges",
    "complete_chronology_ids",
    "required_ids",
    "accepted_clip_plan",
    "authoring_revision",
    "graph_sha256",
    "graph_reading_contract",
)

LIVE_SECTIONS = (
    "CALL",
    "TARGET_FRAME",
    "TARGET_CLIP",
    "CONTINUITY",
    "MEDIA",
    "BOARDS",
    "EXECUTION",
    "USER_NOTES",
)


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _sha(value: object) -> str:
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _intent(task: dict) -> dict:
    target = task.get("TARGET_FRAME") or task.get("TARGET_CLIP") or {}
    intent = target.get("intent")
    return intent if isinstance(intent, dict) else {}


def graph_fingerprint(body: dict) -> str:
    return _sha({
        "authored_sources": body.get("authored_sources"),
        "authored_edges": body.get("authored_edges"),
        "complete_chronology_ids": body.get("complete_chronology_ids"),
        "source_sha256": body.get("source_sha256"),
        "graph_reference": body.get("graph_reference"),
    })


def cached_story_body(task: dict) -> dict:
    slice_ = task.get("STORY_SLICE") if isinstance(task.get("STORY_SLICE"), dict) else {}
    nested = slice_.get("cached_story_context")
    if isinstance(nested, dict) and nested:
        body = dict(nested)
    else:
        body = {key: slice_[key] for key in STABLE_STORY_KEYS if key in slice_}
    revision = (
        body.get("authoring_revision")
        or ((task.get("CALL") or {}).get("context_manifest") or {}).get("revision", {}).get("story_revision")
    )
    body.setdefault("authoring_revision", revision)
    body.setdefault("graph_sha256", graph_fingerprint(body))
    body.setdefault("graph_reading_contract", "chr_spine_v1")
    return {
        "graph_reading_rules": (GRAPH_READING_RULES if body.get("graph_contract") == "storyatom.graph/v2"
                                else LEGACY_GRAPH_READING_RULES),
        "prompt_release": (task.get("CALL") or {}).get("prompt_release") or "",
        "PROJECT": task.get("PROJECT") or {},
        "story_graph_cache": {
            "project": (task.get("PROJECT") or {}).get("project_id") or "",
            "authoring_revision": body.get("authoring_revision") or "",
            "graph_sha256": body.get("graph_sha256"),
            "scope": body.get("scope") or "",
            "prompt_release": (task.get("CALL") or {}).get("prompt_release") or "",
        },
        "story": body,
        "CATALOG": task.get("CATALOG") or {},
    }


def cached_scene_body(task: dict) -> dict:
    look = task.get("LOOK") or {}
    snapshot = look.get("snapshot") if isinstance(look, dict) else {}
    return {
        "scene_id": _intent(task).get("scene_id"),
        "look_snapshot_id": (snapshot or {}).get("snapshot_id") or _intent(task).get("look_snapshot_id"),
        "look_revision": (snapshot or {}).get("look_revision"),
        "LOOK": look,
    }


def target_slice_body(task: dict) -> dict:
    slice_ = task.get("STORY_SLICE") if isinstance(task.get("STORY_SLICE"), dict) else {}
    nested = slice_.get("target_slice")
    if isinstance(nested, dict) and nested:
        return nested
    intent = _intent(task)
    return {
        "chr_ids": list(slice_.get("target_chr_ids") or intent.get("chr_ids") or []),
        "scene_id": intent.get("scene_id"),
        "beat_ids": list(intent.get("beat_ids") or []),
        "focus": {
            "required_entities": [],
            "required_dialogue": list(intent.get("dialogue_ids") or []),
            "required_motion": [],
            "required_variant_ids": list(intent.get("required_variant_ids") or []),
        },
    }


def live_director_call(task: dict) -> dict:
    live = {key: task[key] for key in LIVE_SECTIONS if key in task}
    live["TARGET_SLICE"] = target_slice_body(task)
    return live


def director_user_text_parts(task: dict) -> tuple[dict[str, Any], ...]:
    """Ordered labeled prefixes. Identical story/scene bytes cache across frames."""
    # Layout is frozen on the request, never inferred from the installed code
    # or a mutable default. No selection preserves historical transport bytes.
    layout = (task.get("CALL") or {}).get("context_layout")
    if layout is None:
        return (
            {"CACHED_STORY_CONTEXT": cached_story_body(task)},
            {"CACHED_SCENE_CONTEXT": cached_scene_body(task)},
            {"LIVE_DIRECTOR_CALL": live_director_call(task)},
        )
    if layout != CACHE_LAYOUT:
        raise ValueError("Unsupported saved Director context layout")
    story = cached_story_body(task)
    catalog = story.pop("CATALOG")
    project = story.pop("PROJECT")
    # A growing asset catalog used to sort before the story inside the first
    # JSON block. New references then invalidated the whole semantic prefix.
    # Keep every catalog field, but place it after the stable story/look blocks.
    return (
        {"CACHED_STORY_CONTEXT": story},
        {"CACHED_SCENE_CONTEXT": cached_scene_body(task)},
        # Full project metadata is retained, but progress/status must not
        # invalidate the preceding whole-story semantic prefix.
        {"CACHED_PROJECT_CONTEXT": project},
        {"CACHED_MEDIA_CATALOG": catalog},
        {"LIVE_DIRECTOR_CALL": live_director_call(task)},
    )


def director_user_content(task: dict) -> list[dict]:
    return [{"type": "text", "text": _json(part)} for part in director_user_text_parts(task)]


def live_call_from_user_content(content: list[dict]) -> dict:
    for part in content:
        if part.get("type") != "text":
            continue
        value = json.loads(part["text"])
        if isinstance(value, dict) and "LIVE_DIRECTOR_CALL" in value:
            return value["LIVE_DIRECTOR_CALL"]
    raise KeyError("LIVE_DIRECTOR_CALL is absent from director user content")


def image_parts(content: list[dict]) -> list[dict]:
    return [part for part in content if part.get("type") in {"image_url", "input_image"}]
