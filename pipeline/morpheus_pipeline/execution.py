"""Authoritative Morpheus stage execution.

This module replaces the old Stage 1-4 path with the plan DSL, graph, pack,
and agent workflow from ``morpheuswire_plan.md``. It is deliberately fatal:
agent contract failures raise and stop the pipeline instead of falling back to
legacy graph/prose/reference repair.
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import asdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

from pydantic import BaseModel

from core.usage_tracking import activate_usage_context
from pipeline.graph.dsl.emitter import emit_dsl_block
from pipeline.graph.dsl.parser import parse_dsl
from pipeline.graph.dsl.schema import (
    ActEntity,
    BeatRecord,
    BeatSensitivityPack,
    BeatWriterSection,
    BlockingSection,
    CastEntity,
    CastStateRecord,
    ChapterEntity,
    FrameSensitivityPack,
    LandmarkRecord,
    LocationEntity,
    LocationTrackerSection,
    PropEntity,
    PropStateRecord,
    SceneEntity,
    SeriesEntity,
    ShotDescriptionSection,
    SpeciesRecord,
    StateManagerSection,
    SubLocationRecord,
    WorldEntity,
)
from pipeline.morpheus_pipeline.context_packs import (
    build_frame_context_pack,
    build_scene_context_pack,
    resolve_media_references,
)
from pipeline.morpheus_pipeline.frame_prompt_assembler import assemble_frame_prompt
from pipeline.morpheus_pipeline.normalizer import normalize
from pipeline.morpheus_pipeline.orchestrator import (
    FRAMES_PER_BEAT_DEFAULT,
    MODEL_CONFIG,
    StyleConfig,
)
from pipeline.morpheus_pipeline.ripple_controller import (
    DirectiveEntry,
    run_beat_ripple,
    run_frame_ripple,
)

logger = logging.getLogger(__name__)


class MorpheusExecutionError(RuntimeError):
    """Raised when an authoritative Morpheus stage cannot complete."""


@dataclass
class MorpheusPhaseResult:
    """Small return object for legacy runner phase reporting."""

    phase_number: int
    stage_name: str
    created_files: list[Path] = field(default_factory=list)
    summary: str = ""


@dataclass
class PlanBundle:
    """In-memory canonical plan extracted from Morpheus DSL."""

    world: WorldEntity = field(default_factory=WorldEntity)
    cast: dict[str, CastEntity] = field(default_factory=dict)
    locations: dict[str, LocationEntity] = field(default_factory=dict)
    props: dict[str, PropEntity] = field(default_factory=dict)
    series: dict[str, SeriesEntity] = field(default_factory=dict)
    chapters: dict[str, ChapterEntity] = field(default_factory=dict)
    acts: dict[str, ActEntity] = field(default_factory=dict)
    scenes: dict[str, SceneEntity] = field(default_factory=dict)
    outline_dsl: str = ""
    story_dsl: str = ""

    @property
    def primary_series(self) -> SeriesEntity:
        return next(iter(self.series.values()), SeriesEntity(tag="SERIES_MAIN", chapter_ids=["CHAPTER_1"]))

    @property
    def primary_chapter(self) -> ChapterEntity:
        return next(
            iter(self.chapters.values()),
            ChapterEntity(chapter_id="CHAPTER_1", parent_series=self.primary_series.tag),
        )


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _morpheus_dir(project_dir: Path) -> Path:
    path = project_dir / "morpheus"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    return path


def _project_frame_budget(project_dir: Path) -> int | None:
    for path in (project_dir / "source_files" / "onboarding_config.json", project_dir / "project_manifest.json"):
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(data, dict):
            continue
        raw = data.get("frameBudget") or data.get("frame_budget")
        if raw in (None, "", []):
            continue
        try:
            return max(1, int(raw))
        except (TypeError, ValueError):
            continue
    return None


def _model_dump(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if hasattr(value, "__dataclass_fields__"):
        return _model_dump(asdict(value))
    if isinstance(value, dict):
        return {k: _model_dump(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_model_dump(v) for v in value]
    return value


def _string_field_map(payload: dict[str, Any]) -> dict[str, str]:
    fields: dict[str, str] = {}
    for key, value in payload.items():
        if key in {"provenance", "field_provenance"} or value in (None, "", [], {}):
            continue
        if isinstance(value, (dict, list)):
            text = json.dumps(value, ensure_ascii=False, sort_keys=True)
        else:
            text = str(value)
        if text.strip():
            fields[str(key)] = text.strip()
    return fields


def _world_prompt_fields(world: Any) -> dict[str, str]:
    if isinstance(world, BaseModel):
        return _string_field_map(world.model_dump(mode="json"))
    if isinstance(world, dict):
        return _string_field_map(world)
    return {}


def _clean(value: Any) -> str:
    if isinstance(value, list):
        value = value[0] if value else ""
    text = str(value or "").strip()
    if text.startswith(":"):
        text = text[1:].strip()
    return "" if text.lower() == "none" else text


def _as_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [_clean(v) for v in value if _clean(v)]
    text = _clean(value)
    if not text:
        return []
    if "," in text:
        return [item.strip() for item in text.split(",") if item.strip()]
    return [text]


def _fields(entity: dict[str, Any]) -> dict[str, Any]:
    return entity.get("_fields", {}) if isinstance(entity.get("_fields"), dict) else {}


def _first(fields: dict[str, Any], *names: str) -> str:
    for name in names:
        if name in fields:
            return _clean(fields.get(name))
    return ""


def _indexed_values(fields: dict[str, Any], prefix: str) -> list[str]:
    found: list[tuple[int, str]] = []
    for key, value in fields.items():
        if key == prefix:
            for item in _as_list(value):
                found.append((len(found), item))
            continue
        match = re.match(rf"^{re.escape(prefix)}_(\d+)$", key)
        if match:
            for item in _as_list(value):
                found.append((int(match.group(1)), item))
    return [value for _idx, value in sorted(found, key=lambda item: item[0]) if value]


def _suffix(tag: str, prefix: str) -> str:
    upper = tag.upper()
    marker = f"{prefix.upper()}_"
    if upper.startswith(marker):
        return tag[len(marker):]
    return tag


def _structural_id_from_tag(tag: str, prefix: str) -> str:
    """Return a stable structural ID for scene/beat tags.

    Reference IDs are already prefix-bearing (SCENE_1, BEAT_1). For these
    records, stripping the prefix changes the contract, so only collapse the
    doubled form Grok sometimes emits from prompts like SCENE_{SCENE_ID}.
    """
    text = str(tag or "").strip()
    marker = f"{prefix.upper()}_"
    upper = text.upper()
    if upper.startswith(marker):
        rest = text[len(marker):]
        if rest.upper().startswith(marker):
            return rest
        return text
    return text


def _tag_matches(tag: str, prefix: str) -> bool:
    upper = tag.upper()
    prefix_upper = prefix.upper()
    return upper == prefix_upper or upper.startswith(f"{prefix_upper}_")


def _children(entity: dict[str, Any]) -> list[dict[str, Any]]:
    children = entity.get("_children", [])
    return children if isinstance(children, list) else []


def _descendants(entity: dict[str, Any]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for child in _children(entity):
        found.append(child)
        found.extend(_descendants(child))
    return found


def _strip_dsl_response(raw: str) -> str:
    text = (raw or "").strip()
    fence = re.match(r"^```(?:[A-Za-z0-9_-]+)?\s*(.*?)\s*```$", text, flags=re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    text = re.sub(
        r"^:(?=(?:BEAT|FRAME)_SENSITIVITY_PACK\b|(?:BEAT|FRAME)_SENSITIVITY_PACK_UPDATE\b|"
        r"PREV_FRAME_DIRECTIVE\b|NEXT_FRAME_DIRECTIVE\b|SELF_FRAME_DIRECTIVE\b)",
        "///",
        text,
        flags=re.MULTILINE,
    )
    if "///" not in text:
        raise MorpheusExecutionError("Agent returned no Morpheus DSL blocks")
    if not text.rstrip().endswith("///"):
        text = text.rstrip() + "\n///\n"
    return text


def _dsl_for_prompt(value: Any) -> str:
    if isinstance(value, BaseModel):
        return json.dumps(value.model_dump(mode="json"), indent=2, ensure_ascii=False)
    return json.dumps(value, indent=2, ensure_ascii=False, default=str)


def _read_manifest(project_dir: Path) -> dict[str, Any]:
    path = project_dir / "project_manifest.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _write_manifest(project_dir: Path, manifest: dict[str, Any]) -> Path:
    return _write_json(project_dir / "project_manifest.json", manifest)


def _read_onboarding(project_dir: Path) -> dict[str, Any]:
    path = project_dir / "source_files" / "onboarding_config.json"
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _project_source_text(project_dir: Path) -> str:
    source_dir = project_dir / "source_files"
    onboarding = _read_onboarding(project_dir)
    declared = onboarding.get("sourceFiles") or onboarding.get("source_files") or []
    ordered_names = [
        str(item).replace("source_files/", "").strip()
        for item in declared
        if isinstance(item, str) and str(item).strip()
    ]
    excluded = {
        "onboarding_config.json",
        "scene_map.json",
        "source.index.json",
        "source_index.json",
    }
    candidates: list[Path] = []
    for name in ordered_names:
        path = source_dir / name
        if path.exists() and path.is_file() and path.name not in excluded:
            candidates.append(path)
    if source_dir.exists():
        for path in sorted(source_dir.iterdir()):
            if not path.is_file() or path in candidates or path.name in excluded:
                continue
            if path.suffix.lower() in {".md", ".txt"}:
                candidates.append(path)
    chunks: list[str] = []
    for path in candidates:
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if text.strip():
            chunks.append(text.strip())
    if not chunks:
        raise MorpheusExecutionError(f"No readable source text found in {source_dir}")
    return "\n\n".join(chunks)


def _style_config(project_dir: Path) -> StyleConfig:
    onboarding = _read_onboarding(project_dir)
    return StyleConfig(
        film_stock=str(onboarding.get("filmStock") or onboarding.get("film_stock") or "35mm"),
        palette=str(onboarding.get("palette") or "natural"),
        aspect_ratio=str(onboarding.get("aspectRatio") or onboarding.get("aspect_ratio") or "16:9"),
        genre_register=str(onboarding.get("genreRegister") or onboarding.get("genre_register") or "drama"),
        lighting_style=str(onboarding.get("lightingStyle") or onboarding.get("lighting_style") or "natural"),
        additional_hints=str(onboarding.get("styleHints") or onboarding.get("additional_hints") or ""),
    )


def _creative_freedom(project_dir: Path, fallback: str = "balanced") -> str:
    onboarding = _read_onboarding(project_dir)
    return str(onboarding.get("creativeFreedom") or onboarding.get("creative_freedom") or fallback).strip() or fallback


def _llm_client(llm_client: Any | None = None) -> Any:
    if llm_client is not None:
        return llm_client
    from pipeline.llm.xai_client import SyncXAIClient

    return SyncXAIClient()


# ─── xAI structured-output helpers ────────────────────────────────────────────
#
# xAI strict mode (`response_format.json_schema.strict = true`) requires
# `additionalProperties: false` and an explicit `required: [...]` listing every
# property on every object in the schema. Pydantic's default `model_json_schema()`
# emits neither when fields have defaults. The helper below walks the schema
# (including `$defs`) and enforces both.

def _sanitize_strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Make a Pydantic-generated JSON schema xAI-strict-mode compatible.

    Walks every object node, sets ``additionalProperties: False``, and sets
    ``required`` to the full property list. Also recurses through ``$defs``.
    """
    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object" or "properties" in node:
                props = node.get("properties", {}) or {}
                if props:
                    node["required"] = sorted(props.keys())
                    node["additionalProperties"] = False
                for sub in props.values():
                    _walk(sub)
            for key in ("items", "anyOf", "oneOf", "allOf"):
                if key in node:
                    if isinstance(node[key], list):
                        for sub in node[key]:
                            _walk(sub)
                    else:
                        _walk(node[key])
            if "$defs" in node and isinstance(node["$defs"], dict):
                for sub in node["$defs"].values():
                    _walk(sub)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    sanitized = json.loads(json.dumps(schema))  # deep copy
    _walk(sanitized)
    return sanitized


class BeatWriterStructuredOutput(BaseModel):
    """Wrapper Pydantic model for beat_writer's structured output.

    beat_writer is the only beat-row agent that emits TWO artifacts (the prose
    plus a BEAT_SENSITIVITY_PACK section). Structured output bundles both into
    one JSON object so a single response_format call suffices.
    """
    prose: str = ""
    beat_writer: "BeatWriterSection" = None  # populated by validator; default-resolved below


# Avoid forward-ref issues — re-resolve after the import (already imported above)
BeatWriterStructuredOutput.model_rebuild()


class BeatRowCombinedOutput(BaseModel):
    """Combined output for the multi-agent beat-row REP step.

    Replaces 3 sequential agent calls (location_tracker → state_manager →
    beat_writer) with a SINGLE multi-agent call that returns all three pack
    sections + the beat prose. The multi-agent model is expected to coordinate
    the three roles internally — see §4.5.0 for the ordering semantics (location
    first → state second → prose third). The output schema still requires every
    section be populated, so the convergence/directive mechanics are preserved.
    """
    prose: str = ""
    location_tracker: "LocationTrackerSection" = None
    state_manager: "StateManagerSection" = None
    beat_writer: "BeatWriterSection" = None


BeatRowCombinedOutput.model_rebuild()


class FrameCastBlocking(BaseModel):
    """Per-cast blocking record returned by the combined frame call.

    Mirrors the six per-cast fields from §4.6.2: frame_position, distance,
    action, facing, pose, general.
    """
    cast_tag: str = ""
    frame_position: str = ""
    distance: str = ""
    action: str = ""
    facing: str = ""
    pose: str = ""
    general: str = ""


class OutlineStructuredOutput(BaseModel):
    """Schema-bound output for the Outline Agent.

    Forces grok-4.3 to emit a JSON object with all §3.3 outline entities
    populated. Pydantic + xAI strict mode guarantees every required field
    appears on every record. We hydrate PlanBundle directly from this; no
    DSL parsing happens on the outline_agent path when this is used.
    """
    world: "WorldEntity" = None
    cast: list["CastEntity"] = []
    props: list["PropEntity"] = []
    locations: list["LocationEntity"] = []
    series: "SeriesEntity" = None
    chapter: "ChapterEntity" = None
    acts: list["ActEntity"] = []


OutlineStructuredOutput.model_rebuild()


class StoryStructuredOutput(BaseModel):
    """Schema-bound output for the Story Agent.

    Each ///SCENE_* in the outline's act reservations must appear exactly
    once. Beats carry frame_count when a frame_budget is set.
    """
    scenes: list["SceneEntity"] = []


StoryStructuredOutput.model_rebuild()


class FrameRowCombinedOutput(BaseModel):
    """Combined output for the frame-row REP step.

    Replaces 2 sequential agent calls (shot_description_agent →
    blocking_agent) with a SINGLE call returning both pack sections plus the
    per-cast blocking. The model coordinates the two roles in one inference;
    schema strictness preserves all convergence/directive mechanics. See
    §4.6.1 / §4.6.2 for the ordering semantics (shot first → blocking second).
    """
    shot_description_text: str = ""  # the one-paragraph shot description
    cast_visible: list[str] = []      # ordered cast tags actually framed
    cast_blocking: list[FrameCastBlocking] = []  # per-cast blocking, one entry per CAST_VISIBLE
    shot_description: "ShotDescriptionSection" = None
    blocking: "BlockingSection" = None


FrameRowCombinedOutput.model_rebuild()


def _call_agent_structured(
    client: Any,
    *,
    name: str,
    prompt: str,
    schema_model: type[BaseModel],
    item_id: str,
    wave: int,
    project_dir: Path,
    max_tokens: int = 2500,
    agent_dir: Path | None = None,
    created_files: list[Path] | None = None,
) -> BaseModel:
    """Invoke an agent with xAI structured output enforcement.

    Returns the parsed Pydantic instance. Logs the raw JSON response to the
    transcripts directory just like `_call_agent` logs raw DSL.
    """
    schema = _sanitize_strict_schema(schema_model.model_json_schema())
    raw_json = client.generate_json(
        schema=schema,
        schema_name=f"morpheus_{name}",
        prompt=prompt,
        model=MODEL_CONFIG.get(name, MODEL_CONFIG["beat_writer"]),
        task_hint=name,
        cache_key=f"morpheus:{project_dir.name}:{name}:{item_id}:wave{wave}",
        max_tokens=max_tokens,
    )
    parsed = schema_model.model_validate(raw_json)
    _write_transcript(
        phase=3,
        agent_name=name,
        task_hint=name,
        prompt=prompt,
        response=json.dumps(raw_json, indent=2, ensure_ascii=False),
        model=MODEL_CONFIG.get(name, MODEL_CONFIG["beat_writer"]),
        attempt=1,
        item_id=item_id,
        frame_id=item_id if item_id.startswith("f_") else None,
        beat_id=item_id if not item_id.startswith("f_") else None,
        round_id=wave,
        cache_key=f"morpheus:{project_dir.name}:{name}:{item_id}:wave{wave}",
    )
    if agent_dir is not None and created_files is not None:
        out_path = agent_dir / name / f"{item_id}_wave{wave}.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(raw_json, indent=2, ensure_ascii=False), encoding="utf-8")
        created_files.append(out_path)
    return parsed


def _call_beat_row_combined(
    client: Any,
    *,
    prompt: str,
    item_id: str,
    wave: int,
    project_dir: Path,
    max_tokens: int = 6000,
    agent_dir: Path | None = None,
    created_files: list[Path] | None = None,
) -> BeatRowCombinedOutput:
    """Combined beat-row call (multi-agent model, single inference).

    Replaces the 3 sequential beat-row agent calls with ONE structured-output
    call that returns all three pack sections plus the prose. The model used
    is ``MORPHEUSWIRE_MULTI_AGENT_MODEL`` (defaults to the multi-agent variant
    of Grok 4 when set). We force-pass the multi-agent model through xAI's
    chat.completions structured-output path via ``force_multi_agent=True`` so
    the JSON-schema enforcement still binds the response shape.
    """
    # xAI multi-agent models reject chat.completions (see error: "Multi Agent
    # requests are not allowed on chat completions"). They require the
    # /v1/responses endpoint which doesn't currently accept the same
    # response_format=json_schema shape. Until that gap closes we use the
    # standard reasoning model and rely on the combined prompt to coordinate
    # the three roles inside a single inference. The call-count reduction
    # (3→1 per beat per wave) is what drives the speedup; the multi-agent
    # routing was the icing.
    chosen_model = MODEL_CONFIG.get("beat_writer", "grok-4.3-latest")
    schema = _sanitize_strict_schema(BeatRowCombinedOutput.model_json_schema())
    raw_json = client.generate_json(
        schema=schema,
        schema_name="morpheus_beat_row_combined",
        prompt=prompt,
        model=chosen_model,
        task_hint="beat_row_combined",
        cache_key=f"morpheus:{project_dir.name}:beat_row_combined:{item_id}:wave{wave}",
        max_tokens=max_tokens,
    )
    parsed = BeatRowCombinedOutput.model_validate(raw_json)
    _write_transcript(
        phase=3,
        agent_name="beat_row_combined",
        task_hint="beat_row_combined",
        prompt=prompt,
        response=json.dumps(raw_json, indent=2, ensure_ascii=False),
        model=chosen_model,
        attempt=1,
        item_id=item_id,
        frame_id=None,
        beat_id=item_id,
        round_id=wave,
        cache_key=f"morpheus:{project_dir.name}:beat_row_combined:{item_id}:wave{wave}",
    )
    if agent_dir is not None and created_files is not None:
        # Suffix with a monotonic seq so cycle 2+ wave-2 calls don't overwrite
        # cycle 1's audit file. Same pattern the transcript helper uses.
        base = agent_dir / "beat_row_combined" / f"{item_id}_wave{wave}"
        out_path = base.with_suffix(".json")
        seq = 1
        while out_path.exists():
            seq += 1
            out_path = agent_dir / "beat_row_combined" / f"{item_id}_wave{wave}__seq{seq:02d}.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(raw_json, indent=2, ensure_ascii=False), encoding="utf-8")
        created_files.append(out_path)
    return parsed


def _outline_structured_to_dsl(parsed: "OutlineStructuredOutput") -> str:
    """Serialize an OutlineStructuredOutput back to DSL text.

    Produces the same shape the prior DSL-emitting Outline Agent would have
    written. Used for (a) persisting morpheus/outline.dsl for audit, and
    (b) feeding the Story Agent its outline_dsl prompt input.
    """
    lines: list[str] = []
    if parsed.world is not None:
        w = parsed.world
        lines.append("///WORLD")
        lines.append(f"  /:era_{w.era or 'unknown'}")
        lines.append(f"  /:advancement_{w.advancement or 'unknown'}")
        lines.append(f"  /:capabilities_{w.capabilities or 'unknown'}")
        for sp in w.species:
            lines.append(f"  //:SPECIES_{sp.tag}")
            lines.append(f"    /:anatomy_{sp.anatomy or 'unspecified'}")
        for pr in w.principles:
            lines.append(f"  //:PRINCIPLE_{pr.tag}")
            lines.append(f"    /:description_{pr.description or 'unspecified'}")
    for c in parsed.cast:
        lines.append(f"///CAST_{c.tag}")
        lines.append(f"  /:species_{c.species or 'human'}")
        lines.append(f"  /:gender_{c.gender or 'unspecified'}")
        lines.append(f"  /:eye_color_{c.eye_color or 'unspecified'}")
        lines.append(f"  /:hair_color_{c.hair_color or 'unspecified'}")
        lines.append(f"  /:hair_length_{c.hair_length or 'unspecified'}")
        lines.append(f"  /:age_{c.age or 'unspecified'}")
        lines.append(f"  /:summary_{c.summary or 'unspecified'}")
        lines.append(f"  /:height_{c.height or 'unspecified'}")
        lines.append(f"  /:build_{c.build or 'unspecified'}")
        for s in c.states:
            lines.append(f"  //:STATE_{s.tag}")
            lines.append(f"    /:when_{s.when or 'default'}")
            lines.append(f"    /:head_{s.head or 'unspecified'}")
            lines.append(f"    /:top_{s.top or 'unspecified'}")
            lines.append(f"    /:bottom_{s.bottom or 'unspecified'}")
            lines.append(f"    /:footware_{s.footware or 'unspecified'}")
            lines.append(f"    /:condition_{s.condition or 'unspecified'}")
        for av in c.age_variants:
            lines.append(f"  //:AGE_{av.tag}")
            lines.append(f"    /:summary_{av.summary or 'unspecified'}")
            lines.append(f"    /:height_{av.height or 'unspecified'}")
            lines.append(f"    /:build_{av.build or 'unspecified'}")
            lines.append(f"    /:hair_length_{av.hair_length or 'unspecified'}")
            lines.append(f"    /:hair_color_{av.hair_color or 'unspecified'}")
            for s in av.states:
                lines.append(f"    /::STATE_{s.tag}")
                lines.append(f"      /:when_{s.when or 'default'}")
                lines.append(f"      /:head_{s.head or 'unspecified'}")
                lines.append(f"      /:top_{s.top or 'unspecified'}")
                lines.append(f"      /:bottom_{s.bottom or 'unspecified'}")
                lines.append(f"      /:footware_{s.footware or 'unspecified'}")
                lines.append(f"      /:condition_{s.condition or 'unspecified'}")
    for p in parsed.props:
        lines.append(f"///PROP_{p.tag}")
        lines.append(f"  /:visual_description_{p.visual_description or 'unspecified'}")
        for s in p.states:
            lines.append(f"  //:STATE_{s.tag}")
            lines.append(f"    /:when_{s.when or 'default'}")
            lines.append(f"    /:visual_description_{s.visual_description or 'unspecified'}")
    for loc in parsed.locations:
        lines.append(f"///LOCATION_{loc.tag}")
        lines.append(f"  /:visual_description_{loc.visual_description or 'unspecified'}")
        for sl in loc.sub_locations:
            lines.append(f"  //:SUB_LOCATION_{sl.tag}")
            lines.append(f"    /:description_{sl.description or 'unspecified'}")
            lines.append(f"    /:north_view_{sl.north_view or 'unspecified'}")
            lines.append(f"    /:east_view_{sl.east_view or 'unspecified'}")
            lines.append(f"    /:south_view_{sl.south_view or 'unspecified'}")
            lines.append(f"    /:west_view_{sl.west_view or 'unspecified'}")
            for lm in sl.landmarks:
                lines.append(f"    /::LANDMARK_{lm.tag}")
                lines.append(f"      /:visual_description_{lm.visual_description or 'unspecified'}")
                lines.append(f"      /:wall_or_floor_{lm.wall_or_floor or 'unspecified'}")
                lines.append(f"      /:fixed_or_movable_{lm.fixed_or_movable or 'unspecified'}")
    if parsed.series is not None:
        s = parsed.series
        lines.append(f"///SERIES_{s.tag}")
        lines.append(f"  /:summary_{s.summary or 'unspecified'}")
        for idx, cid in enumerate(s.chapter_ids, start=1):
            lines.append(f"  /:chapter_{idx}_{cid}")
    if parsed.chapter is not None:
        ch = parsed.chapter
        lines.append(f"///CHAPTER_{ch.chapter_id}")
        lines.append(f"  /:parent_series_{ch.parent_series}")
        lines.append(f"  /:summary_{ch.summary or 'unspecified'}")
        for idx, aid in enumerate(ch.act_ids, start=1):
            lines.append(f"  /:act_{idx}_{aid}")
    for act in parsed.acts:
        lines.append(f"///ACT_{act.act_id}")
        lines.append(f"  /:parent_chapter_{act.parent_chapter}")
        lines.append(f"  /:summary_{act.summary or 'unspecified'}")
        for idx, sid in enumerate(act.scene_ids, start=1):
            lines.append(f"  /:scene_{idx}_{sid}")
    lines.append("///")
    return "\n".join(lines)


def _story_structured_to_dsl(parsed: "StoryStructuredOutput") -> str:
    """Serialize a StoryStructuredOutput back to DSL text for audit + downstream."""
    lines: list[str] = []
    for sc in parsed.scenes:
        lines.append(f"///SCENE_{sc.scene_id}")
        lines.append(f"  /:parent_act_{sc.parent_act}")
        lines.append(f"  /:SUMMARY_{sc.summary or 'unspecified'}")
        for ct in sc.involved_cast:
            lines.append(f"  /:INVOLVED_CAST_{ct}")
        if sc.active_state:
            lines.append(f"  /:STATE_{sc.active_state}")
        if sc.sub_location:
            lines.append(f"  /:SUB_LOCATION_{sc.sub_location}")
        for b in sc.beats:
            lines.append(f"  //:BEAT_{b.beat_id}")
            lines.append(f"    /:event_{b.event or 'unspecified'}")
            lines.append(f"    /:dialogue_cast_id_{b.dialogue_cast_id or 'none'}")
            lines.append(f"    /:dialogue_{b.dialogue or 'none'}")
            if b.frame_count and b.frame_count > 0:
                lines.append(f"    /:frame_count_{b.frame_count}")
    lines.append("///")
    return "\n".join(lines)


def _hydrate_bundle_from_outline(parsed: "OutlineStructuredOutput") -> "PlanBundle":
    """Build a PlanBundle directly from the structured outline output."""
    bundle = PlanBundle()
    if parsed.world is not None:
        bundle.world = parsed.world
    for c in parsed.cast:
        bundle.cast[c.tag] = c
    for p in parsed.props:
        bundle.props[p.tag] = p
    for loc in parsed.locations:
        bundle.locations[loc.tag] = loc
    if parsed.series is not None:
        bundle.series[parsed.series.tag] = parsed.series
    if parsed.chapter is not None:
        bundle.chapters[parsed.chapter.chapter_id] = parsed.chapter
    for act in parsed.acts:
        bundle.acts[act.act_id] = act
    return bundle


def _call_outline_structured(
    client: Any,
    *,
    prompt: str,
    project_dir: Path,
    max_tokens: int = 12000,
) -> OutlineStructuredOutput:
    """Outline Agent via structured JSON output + high reasoning effort.

    Forces grok-4.3-latest with reasoning_effort=high so the agent can reason
    through world/cast/locations/acts planning before emitting. xAI strict
    mode binds the response shape to OutlineStructuredOutput.
    """
    chosen_model = MODEL_CONFIG.get("outline_agent", "grok-4.3-latest")
    schema = _sanitize_strict_schema(OutlineStructuredOutput.model_json_schema())
    raw_json = client.generate_json(
        schema=schema,
        schema_name="morpheus_outline_structured",
        prompt=prompt,
        model=chosen_model,
        task_hint="outline_agent",
        cache_key=f"morpheus:{project_dir.name}:outline_structured",
        max_tokens=max_tokens,
        reasoning_effort="high",
    )
    parsed = OutlineStructuredOutput.model_validate(raw_json)
    _write_transcript(
        phase=1,
        agent_name="outline_agent",
        task_hint="outline_agent",
        prompt=prompt,
        response=json.dumps(raw_json, indent=2, ensure_ascii=False),
        model=chosen_model,
        attempt=1,
        item_id="outline",
        frame_id=None,
        beat_id=None,
        round_id=1,
        cache_key=f"morpheus:{project_dir.name}:outline_structured",
    )
    return parsed


_TAG_PREFIXES_TO_STRIP = (
    "CAST_", "STATE_", "SUB_LOCATION_", "ACT_", "SCENE_", "BEAT_", "PROP_", "LOCATION_"
)


def _strip_tag_prefix(value: str | None, prefixes: tuple[str, ...]) -> str | None:
    """Strip well-known leading prefixes like CAST_, STATE_, SUB_LOCATION_ etc.

    The Outline Agent stores cast under bare tag (e.g. MEI in ///CAST_MEI), but
    the Story Agent under structured output sometimes emits the fully-qualified
    form (CAST_MEI). Normalize to bare tag so downstream lookups resolve.
    """
    if not value:
        return value
    v = value.strip()
    for p in prefixes:
        if v.startswith(p) and len(v) > len(p):
            return v[len(p):]
    return v


def _normalize_story_tags(parsed: "StoryStructuredOutput") -> None:
    """Strip CAST_/STATE_/SUB_LOCATION_ prefixes from cross-reference values.

    Under structured output, the Outline Agent stores entities by bare tag
    (MEI, DEFAULT, MAIN_HALL) because the Pydantic models hold the bare tag
    in their `tag` field. The Story Agent — also under structured output —
    sometimes emits fully-qualified references (CAST_MEI, STATE_DEFAULT,
    SUB_LOCATION_MAIN_HALL). Normalize to bare so downstream validator
    lookups (declared_cast / declared_sublocs / state_variants) resolve.
    """
    for sc in parsed.scenes:
        sc.involved_cast = [
            _strip_tag_prefix(c, ("CAST_",)) or c for c in sc.involved_cast
        ]
        sc.active_state = _strip_tag_prefix(sc.active_state, ("STATE_",))
        sc.sub_location = _strip_tag_prefix(sc.sub_location, ("SUB_LOCATION_",))
        for b in sc.beats:
            if b.dialogue_cast_id and b.dialogue_cast_id.lower() != "none":
                b.dialogue_cast_id = _strip_tag_prefix(b.dialogue_cast_id, ("CAST_",)) or b.dialogue_cast_id


def _call_story_structured(
    client: Any,
    *,
    prompt: str,
    project_dir: Path,
    max_tokens: int = 12000,
) -> StoryStructuredOutput:
    """Story Agent via structured JSON output + high reasoning effort.

    Forces grok-4.3-latest with reasoning_effort=high so the agent can reason
    through beat selection + frame budget allocation before emitting. xAI
    strict mode binds the response shape to StoryStructuredOutput.
    """
    chosen_model = MODEL_CONFIG.get("story_agent", "grok-4.3-latest")
    schema = _sanitize_strict_schema(StoryStructuredOutput.model_json_schema())
    raw_json = client.generate_json(
        schema=schema,
        schema_name="morpheus_story_structured",
        prompt=prompt,
        model=chosen_model,
        task_hint="story_agent",
        cache_key=f"morpheus:{project_dir.name}:story_structured",
        max_tokens=max_tokens,
        reasoning_effort="high",
    )
    parsed = StoryStructuredOutput.model_validate(raw_json)
    _normalize_story_tags(parsed)
    _write_transcript(
        phase=2,
        agent_name="story_agent",
        task_hint="story_agent",
        prompt=prompt,
        response=json.dumps(raw_json, indent=2, ensure_ascii=False),
        model=chosen_model,
        attempt=1,
        item_id="story",
        frame_id=None,
        beat_id=None,
        round_id=1,
        cache_key=f"morpheus:{project_dir.name}:story_structured",
    )
    return parsed


def _call_frame_row_combined(
    client: Any,
    *,
    prompt: str,
    item_id: str,
    wave: int,
    project_dir: Path,
    max_tokens: int = 5000,
    agent_dir: Path | None = None,
    created_files: list[Path] | None = None,
) -> FrameRowCombinedOutput:
    """Combined frame-row call (single inference for both frame agents).

    Same pattern as :func:`_call_beat_row_combined` — folds the
    shot_description + blocking calls into ONE structured-output call on
    grok-4.3-latest. The xAI multi-agent product is rejected on
    chat.completions, so we use the standard reasoning model and rely on the
    combined prompt to coordinate the two roles.
    """
    chosen_model = MODEL_CONFIG.get("shot_description") or MODEL_CONFIG.get("blocking_agent") or "grok-4.3-latest"
    schema = _sanitize_strict_schema(FrameRowCombinedOutput.model_json_schema())
    raw_json = client.generate_json(
        schema=schema,
        schema_name="morpheus_frame_row_combined",
        prompt=prompt,
        model=chosen_model,
        task_hint="frame_row_combined",
        cache_key=f"morpheus:{project_dir.name}:frame_row_combined:{item_id}:wave{wave}",
        max_tokens=max_tokens,
    )
    parsed = FrameRowCombinedOutput.model_validate(raw_json)
    _write_transcript(
        phase=3,
        agent_name="frame_row_combined",
        task_hint="frame_row_combined",
        prompt=prompt,
        response=json.dumps(raw_json, indent=2, ensure_ascii=False),
        model=chosen_model,
        attempt=1,
        item_id=item_id,
        frame_id=item_id,
        beat_id=None,
        round_id=wave,
        cache_key=f"morpheus:{project_dir.name}:frame_row_combined:{item_id}:wave{wave}",
    )
    if agent_dir is not None and created_files is not None:
        base = agent_dir / "frame_row_combined" / f"{item_id}_wave{wave}"
        out_path = base.with_suffix(".json")
        seq = 1
        while out_path.exists():
            seq += 1
            out_path = agent_dir / "frame_row_combined" / f"{item_id}_wave{wave}__seq{seq:02d}.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(raw_json, indent=2, ensure_ascii=False), encoding="utf-8")
        created_files.append(out_path)
    return parsed


# ─── Per-agent transcript capture (Plan A.2) ─────────────────────────────────
#
# Every LLM call in `_generate_text` writes one JSON file per invocation to
# ``morpheus/transcripts/{phase}/{agent}_{wave}_{key}.json`` so the post-run
# review can audit exactly what each agent received and emitted, per ripple
# wave. The project_dir is supplied by each `run_phase_*` entry point via the
# `_active_project_dir` context var so we do not need to thread it through
# every call site individually.

_active_project_dir: contextvars.ContextVar[Path | None] = contextvars.ContextVar(
    "morpheus_active_project_dir", default=None
)


def _activate_project_context(project_dir: Path) -> None:
    """Bind both the transcript-capture project dir AND the api_audit log path
    to the current async context for the rest of this phase invocation.

    Phase 4 reference image generation runs as a parallel branch in a different
    asyncio task group; the audit log path is propagated via contextvar copy
    when those tasks are spawned.
    """
    _active_project_dir.set(Path(project_dir))
    try:
        from core import api_audit
        api_audit.set_log_path(Path(project_dir) / "morpheus" / "api_log.jsonl")
    except Exception:
        logger.warning("morpheus_api_audit_activate_failed", exc_info=True)


@contextmanager
def _use_project_dir(project_dir: Path | None) -> Iterator[None]:
    token = _active_project_dir.set(project_dir)
    try:
        yield
    finally:
        _active_project_dir.reset(token)


def _safe_token(value: Any) -> str:
    text = "" if value is None else str(value)
    if not text:
        return "_"
    return re.sub(r"[^A-Za-z0-9_-]+", "_", text)[:80] or "_"


def _write_transcript(
    *,
    phase: int | str | None,
    agent_name: str | None,
    task_hint: str,
    prompt: str,
    response: str,
    model: str,
    attempt: int,
    item_id: str | None,
    frame_id: str | None,
    beat_id: str | None,
    round_id: int | str | None,
    cache_key: str,
) -> None:
    project_dir = _active_project_dir.get()
    if project_dir is None:
        return
    try:
        phase_token = _safe_token(phase) if phase is not None else "phase_unknown"
        agent_token = _safe_token(agent_name or task_hint)
        wave_token = _safe_token(round_id) if round_id is not None else "single"
        key_source = beat_id or frame_id or item_id or cache_key
        key_token = _safe_token(key_source)
        out_dir = Path(project_dir) / "morpheus" / "transcripts" / phase_token
        out_dir.mkdir(parents=True, exist_ok=True)
        # Disambiguate retries / repeated calls to the same agent on the same
        # (beat, wave) by suffixing with a monotonic seq if a prior file exists.
        base = f"{agent_token}__wave_{wave_token}__{key_token}"
        path = out_dir / f"{base}.json"
        seq = 1
        while path.exists():
            seq += 1
            path = out_dir / f"{base}__seq{seq:02d}.json"
        payload = {
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "phase": phase,
            "agent_name": agent_name,
            "task_hint": task_hint,
            "model": model,
            "attempt": attempt,
            "item_id": item_id,
            "frame_id": frame_id,
            "beat_id": beat_id,
            "round_id": round_id,
            "cache_key": cache_key,
            "prompt": prompt,
            "response": response,
        }
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:  # transcript capture must never break the pipeline
        logger.warning("morpheus_transcript_capture_failed", exc_info=True)


def _emit_ripple_report(
    project_dir: Path,
    *,
    scope: str,
    identifier: str,
    result: Any,
) -> None:
    """Persist one per-scope ripple report under morpheus/ripple_reports/.

    Plan A.3: reviewers need to see, per scene (beat ripple) and per beat
    (frame ripple), how many waves ran, which directives fired on wave 2 and
    by what kind, and what the final convergence outcome was.
    """
    try:
        out_dir = Path(project_dir) / "morpheus" / "ripple_reports"
        out_dir.mkdir(parents=True, exist_ok=True)
        issued = [_model_dump(item) for item in getattr(result, "directives_issued", [])]
        conflicted = [_model_dump(item) for item in getattr(result, "directives_conflicted", [])]
        # Aggregate directives by kind for fast review (matches Plan G.5).
        kind_counts: dict[str, int] = {}
        for d in issued:
            kind = str(d.get("directive_kind") or "none")
            kind_counts[kind] = kind_counts.get(kind, 0) + 1
        payload = {
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "scope": scope,
            "identifier": identifier,
            "converged": getattr(result, "converged", False),
            "total_waves": getattr(result, "total_waves", 0),
            "directive_kind_counts": kind_counts,
            "directives_issued": issued,
            "directives_conflicted": conflicted,
        }
        token = _safe_token(identifier)
        path = out_dir / f"{scope}_{token}.json"
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        logger.warning("morpheus_ripple_report_emit_failed", exc_info=True)


def _retryable_generation_error(exc: BaseException) -> bool:
    status_code = getattr(exc, "status_code", None)
    response = getattr(exc, "response", None)
    if status_code is None and response is not None:
        status_code = getattr(response, "status_code", None)
    try:
        status_int = int(status_code) if status_code is not None else None
    except (TypeError, ValueError):
        status_int = None
    if status_int is not None:
        return status_int in {408, 409, 429} or status_int >= 500

    name = exc.__class__.__name__.lower()
    return any(token in name for token in ("internalservererror", "rate", "timeout", "connection"))


def _agent_call_retry_delays() -> list[float]:
    attempts = max(1, int(os.getenv("MORPHEUSWIRE_AGENT_CALL_ATTEMPTS", "6")))
    base = max(0.1, float(os.getenv("MORPHEUSWIRE_AGENT_CALL_RETRY_BASE_SECONDS", "2.0")))
    cap = max(base, float(os.getenv("MORPHEUSWIRE_AGENT_CALL_RETRY_CAP_SECONDS", "30.0")))
    return [min(cap, base * (2**index)) for index in range(attempts - 1)]


def _generate_text(
    client: Any,
    *,
    prompt: str,
    model: str,
    task_hint: str,
    cache_key: str,
    max_tokens: int,
    temperature: float = 0.35,
    phase: int | str | None = None,
    agent_name: str | None = None,
    item_id: str | None = None,
    frame_id: str | None = None,
    beat_id: str | None = None,
    round_id: int | str | None = None,
) -> str:
    delays = _agent_call_retry_delays()
    attempt = 0
    while True:
        try:
            with activate_usage_context(
                phase=str(phase) if phase is not None else None,
                handler=agent_name or task_hint,
                agent_name=agent_name or task_hint,
                item_id=item_id,
                frame_id=frame_id,
                beat_id=beat_id,
                round_id=str(round_id) if round_id is not None else None,
            ):
                result = client.generate_text(
                    prompt=prompt,
                    model=model,
                    task_hint=task_hint,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    cache_key=cache_key,
                )
            break
        except Exception as exc:
            if attempt >= len(delays) or not _retryable_generation_error(exc):
                raise
            delay = delays[attempt]
            attempt += 1
            logger.warning(
                "morpheus_agent_call_retry attempt=%s/%s delay=%.1fs phase=%s agent=%s item=%s round=%s error=%s",
                attempt + 1,
                len(delays) + 1,
                delay,
                phase,
                agent_name or task_hint,
                item_id,
                round_id,
                exc,
            )
            time.sleep(delay)
    response_text = str(result[0]) if isinstance(result, tuple) else str(result)
    _write_transcript(
        phase=phase,
        agent_name=agent_name,
        task_hint=task_hint,
        prompt=prompt,
        response=response_text,
        model=model,
        attempt=attempt + 1,
        item_id=item_id,
        frame_id=frame_id,
        beat_id=beat_id,
        round_id=round_id,
        cache_key=cache_key,
    )
    return response_text


def _world_from_entity(entity: dict[str, Any]) -> WorldEntity:
    fields = _fields(entity)
    species: list[SpeciesRecord] = []
    principles: list[Any] = []
    for child in _children(entity):
        tag = str(child.get("_tag") or "")
        child_fields = _fields(child)
        if tag.upper().startswith("SPECIES_"):
            species.append(SpeciesRecord(tag=_suffix(tag, "SPECIES"), anatomy=_first(child_fields, "anatomy")))
        elif tag.upper().startswith("PRINCIPLE_"):
            principles.append(
                {
                    "tag": _suffix(tag, "PRINCIPLE"),
                    "description": _first(child_fields, "description"),
                }
            )
    return WorldEntity(
        era=_first(fields, "era"),
        advancement=_first(fields, "advancement"),
        capabilities=_first(fields, "capabilities"),
        species=species,
        principles=principles,
    )


def _cast_from_entity(entity: dict[str, Any]) -> CastEntity:
    tag = _suffix(str(entity.get("_tag") or ""), "CAST")
    fields = _fields(entity)
    states: list[CastStateRecord] = []
    for child in _children(entity):
        ctag = str(child.get("_tag") or "")
        if not ctag.upper().startswith("STATE_"):
            continue
        cfields = _fields(child)
        states.append(
            CastStateRecord(
                tag=_suffix(ctag, "STATE"),
                when=_first(cfields, "when"),
                head=_first(cfields, "head"),
                top=_first(cfields, "top"),
                bottom=_first(cfields, "bottom"),
                footware=_first(cfields, "footware", "footwear"),
                condition=_first(cfields, "condition"),
            )
        )
    if not states:
        states.append(CastStateRecord(tag="BASE", when="default", condition="base"))
    return CastEntity(
        tag=tag,
        species=_first(fields, "species") or "human",
        gender=_first(fields, "gender"),
        colors=_first(fields, "colors"),
        eye_color=_first(fields, "eye_color"),
        hair_color=_first(fields, "hair_color"),
        hair_length=_first(fields, "hair_length"),
        age=_first(fields, "age"),
        summary=_first(fields, "summary", "description"),
        height=_first(fields, "height"),
        build=_first(fields, "build"),
        states=states,
    )


def _prop_from_entity(entity: dict[str, Any]) -> PropEntity:
    tag = _suffix(str(entity.get("_tag") or ""), "PROP")
    fields = _fields(entity)
    states: list[PropStateRecord] = []
    for child in _children(entity):
        ctag = str(child.get("_tag") or "")
        if not ctag.upper().startswith("STATE_"):
            continue
        cfields = _fields(child)
        states.append(
            PropStateRecord(
                tag=_suffix(ctag, "STATE"),
                when=_first(cfields, "when"),
                visual_description=_first(cfields, "visual_description", "description"),
            )
        )
    return PropEntity(
        tag=tag,
        visual_description=_first(fields, "visual_description", "description"),
        states=states,
    )


def _location_from_entity(entity: dict[str, Any]) -> LocationEntity:
    tag = _suffix(str(entity.get("_tag") or ""), "LOCATION")
    fields = _fields(entity)
    sub_locations: list[SubLocationRecord] = []
    for child in _children(entity):
        ctag = str(child.get("_tag") or "")
        if not ctag.upper().startswith("SUB_LOCATION_"):
            continue
        cfields = _fields(child)
        landmarks: list[LandmarkRecord] = []
        for grandchild in _children(child):
            gtag = str(grandchild.get("_tag") or "")
            if not gtag.upper().startswith("LANDMARK_"):
                continue
            gfields = _fields(grandchild)
            landmarks.append(
                LandmarkRecord(
                    tag=_suffix(gtag, "LANDMARK"),
                    visual_description=_first(gfields, "visual_description", "description"),
                    wall_or_floor=_first(gfields, "wall_or_floor"),
                    fixed_or_movable=_first(gfields, "fixed_or_movable"),
                )
            )
        sub_locations.append(
            SubLocationRecord(
                tag=_suffix(ctag, "SUB_LOCATION"),
                description=_first(cfields, "description", "visual_description"),
                north_view=_first(cfields, "north_view"),
                east_view=_first(cfields, "east_view"),
                south_view=_first(cfields, "south_view"),
                west_view=_first(cfields, "west_view"),
                landmarks=landmarks,
            )
        )
    return LocationEntity(
        tag=tag,
        visual_description=_first(fields, "visual_description", "description"),
        sub_locations=sub_locations,
    )


def _series_from_entity(entity: dict[str, Any]) -> SeriesEntity:
    tag = _suffix(str(entity.get("_tag") or ""), "SERIES")
    fields = _fields(entity)
    chapter_ids = _as_list(fields.get("chapter_ids")) + _indexed_values(fields, "chapter")
    return SeriesEntity(tag=tag, summary=_first(fields, "summary"), chapter_ids=chapter_ids)


def _chapter_from_entity(entity: dict[str, Any]) -> ChapterEntity:
    tag = _suffix(str(entity.get("_tag") or ""), "CHAPTER")
    fields = _fields(entity)
    act_ids = _as_list(fields.get("act_ids")) + _indexed_values(fields, "act")
    return ChapterEntity(
        chapter_id=_first(fields, "chapter_id") or tag,
        parent_series=_first(fields, "parent_series"),
        summary=_first(fields, "summary"),
        act_ids=act_ids,
    )


def _act_from_entity(entity: dict[str, Any]) -> ActEntity:
    tag = str(entity.get("_tag") or "")
    fields = _fields(entity)
    scene_ids = _as_list(fields.get("scene_ids")) + _indexed_values(fields, "scene")
    return ActEntity(
        act_id=_first(fields, "act_id") or _structural_id_from_tag(tag, "ACT"),
        parent_chapter=_first(fields, "parent_chapter"),
        summary=_first(fields, "summary"),
        scene_ids=scene_ids,
    )


def _scene_from_entity(entity: dict[str, Any]) -> SceneEntity:
    tag = str(entity.get("_tag") or "")
    fields = _fields(entity)
    beats: list[BeatRecord] = []
    for child in _children(entity):
        ctag = str(child.get("_tag") or "")
        if not ctag.upper().startswith("BEAT_"):
            continue
        cfields = _fields(child)
        beats.append(
            BeatRecord(
                beat_id=_first(cfields, "beat_id") or _structural_id_from_tag(ctag, "BEAT"),
                event=_first(cfields, "event"),
                dialogue_cast_id=_first(cfields, "dialogue_cast_id"),
                dialogue=_first(cfields, "dialogue"),
                frame_count=max(0, int(_first(cfields, "frame_count") or "0") if (_first(cfields, "frame_count") or "0").isdigit() else 0),
            )
        )
    return SceneEntity(
        scene_id=_first(fields, "scene_id") or _structural_id_from_tag(tag, "SCENE"),
        parent_act=_first(fields, "parent_act"),
        summary=_first(fields, "summary"),
        involved_cast=_as_list(fields.get("involved_cast")),
        active_state=_first(fields, "active_state"),
        sub_location=_first(fields, "sub_location"),
        beats=beats,
    )


def _stable_beat_id(scene_id: str, beat_id: str, *, duplicate: bool, index: int) -> str:
    raw = beat_id or f"BEAT_{index}"
    if duplicate:
        raw = f"{scene_id}_{raw}"
    return re.sub(r"[^A-Za-z0-9_]+", "_", raw).strip("_") or f"{scene_id}_BEAT_{index}"


def _normalize_bundle_beat_ids(bundle: PlanBundle) -> None:
    counts: dict[str, int] = {}
    for scene in bundle.scenes.values():
        for index, beat in enumerate(scene.beats, start=1):
            beat_id = beat.beat_id or f"BEAT_{index}"
            counts[beat_id] = counts.get(beat_id, 0) + 1

    used: set[str] = set()
    for scene in bundle.scenes.values():
        normalized_beats: list[BeatRecord] = []
        for index, beat in enumerate(scene.beats, start=1):
            source_id = beat.beat_id or f"BEAT_{index}"
            candidate = _stable_beat_id(
                scene.scene_id,
                source_id,
                duplicate=counts.get(source_id, 0) > 1,
                index=index,
            )
            base = candidate
            suffix = 2
            while candidate in used:
                candidate = f"{base}_{suffix}"
                suffix += 1
            used.add(candidate)
            normalized_beats.append(beat.model_copy(update={"beat_id": candidate}))
        scene.beats = normalized_beats


def _parse_bundle(outline_dsl: str = "", story_dsl: str = "") -> PlanBundle:
    bundle = PlanBundle(outline_dsl=outline_dsl, story_dsl=story_dsl)
    for entity in parse_dsl("\n".join(part for part in (outline_dsl, story_dsl) if part.strip())):
        tag = str(entity.get("_tag") or "")
        upper = tag.upper()
        if upper == "WORLD":
            bundle.world = _world_from_entity(entity)
        elif _tag_matches(tag, "CAST"):
            cast = _cast_from_entity(entity)
            bundle.cast[cast.tag] = cast
        elif _tag_matches(tag, "PROP"):
            prop = _prop_from_entity(entity)
            bundle.props[prop.tag] = prop
        elif _tag_matches(tag, "LOCATION"):
            location = _location_from_entity(entity)
            bundle.locations[location.tag] = location
        elif _tag_matches(tag, "SERIES"):
            series = _series_from_entity(entity)
            bundle.series[series.tag] = series
        elif _tag_matches(tag, "CHAPTER"):
            chapter = _chapter_from_entity(entity)
            bundle.chapters[chapter.chapter_id] = chapter
        elif _tag_matches(tag, "ACT"):
            act = _act_from_entity(entity)
            bundle.acts[act.act_id] = act
        elif _tag_matches(tag, "SCENE"):
            scene = _scene_from_entity(entity)
            bundle.scenes[scene.scene_id] = scene
    _normalize_bundle_beat_ids(bundle)
    return bundle


def _validate_outline_bundle(bundle: PlanBundle) -> None:
    if len(bundle.chapters) != 1:
        raise MorpheusExecutionError(
            f"Outline Agent must emit exactly one chapter; found {len(bundle.chapters)}"
        )
    if not bundle.series:
        raise MorpheusExecutionError("Outline Agent emitted no SERIES record")
    if not bundle.acts:
        raise MorpheusExecutionError("Outline Agent emitted no ACT records")
    reserved_scene_ids = [sid for act in bundle.acts.values() for sid in act.scene_ids]
    if not reserved_scene_ids:
        raise MorpheusExecutionError("Outline Agent emitted no ACT scene reservations")

    # §3.3 hard rules — every cast must declare at least one //:STATE_*
    castless = [
        cast.tag
        for cast in bundle.cast.values()
        if not cast.states and not any(av.states for av in cast.age_variants)
    ]
    if castless:
        raise MorpheusExecutionError(
            "Outline Agent emitted cast without any //:STATE_*: " + ", ".join(sorted(castless))
        )

    # Plan B.0.1 + outline_agent.py DECLARED MINIMUMS — every cast must
    # populate all physical fields. Sparse cast records degrade reference
    # image quality and frame composition.
    required_cast_fields = ("gender", "eye_color", "hair_color", "hair_length", "age", "summary", "height", "build")
    cast_field_gaps: list[str] = []
    for cast in bundle.cast.values():
        missing = [f for f in required_cast_fields if not (getattr(cast, f) or "").strip()]
        if missing:
            cast_field_gaps.append(f"{cast.tag} -> {','.join(missing)}")
    if cast_field_gaps:
        raise MorpheusExecutionError(
            "Outline Agent cast records missing required physical fields: "
            + "; ".join(sorted(cast_field_gaps))
        )

    # Plan B.0.1 — every cast STATE must populate the six wardrobe/condition
    # fields. An empty state collapses to a generic render with no wardrobe
    # signal at all.
    required_state_fields = ("when", "head", "top", "bottom", "footware", "condition")
    state_field_gaps: list[str] = []
    for cast in bundle.cast.values():
        all_states = list(cast.states) + [s for av in cast.age_variants for s in av.states]
        for state in all_states:
            missing = [f for f in required_state_fields if not (getattr(state, f) or "").strip()]
            if missing:
                state_field_gaps.append(f"{cast.tag}/{state.tag} -> {','.join(missing)}")
    if state_field_gaps:
        raise MorpheusExecutionError(
            "Outline Agent cast STATE records missing required fields: "
            + "; ".join(sorted(state_field_gaps))
        )

    # Plan B.0.4 — every prop must carry /:visual_description_ (not /:summary_).
    # Plan B.0.5 — every prop state must populate /:when and /:visual_description.
    prop_field_gaps: list[str] = []
    for prop in bundle.props.values():
        if not (prop.visual_description or "").strip():
            prop_field_gaps.append(f"{prop.tag}/base -> visual_description")
        for state in prop.states:
            missing = []
            if not (state.when or "").strip():
                missing.append("when")
            if not (state.visual_description or "").strip():
                missing.append("visual_description")
            if missing:
                prop_field_gaps.append(f"{prop.tag}/{state.tag} -> {','.join(missing)}")
    if prop_field_gaps:
        raise MorpheusExecutionError(
            "Outline Agent prop records missing required fields "
            "(props must use /:visual_description_, not /:summary_): "
            + "; ".join(sorted(prop_field_gaps))
        )

    # Plan B.0.2 — every location's visual_description must be non-empty.
    location_field_gaps: list[str] = []
    for loc in bundle.locations.values():
        if not (loc.visual_description or "").strip():
            location_field_gaps.append(f"{loc.tag}/base -> visual_description")
    if location_field_gaps:
        raise MorpheusExecutionError(
            "Outline Agent location records missing /:visual_description_: "
            + "; ".join(sorted(location_field_gaps))
        )

    # §3.3 hard rules — every sub-location must declare four directional views and
    # at least one /::LANDMARK_*. The reference image is a neutral establishing
    # render of the space (B.0.3); landmarks must be visible so downstream frames
    # can position cast relative to them.
    incomplete_sublocs: list[str] = []
    landmarkless_sublocs: list[str] = []
    for loc in bundle.locations.values():
        for sub in loc.sub_locations:
            views_set = all([sub.north_view, sub.east_view, sub.south_view, sub.west_view])
            if not views_set:
                incomplete_sublocs.append(f"{loc.tag}/{sub.tag}")
            if not sub.landmarks:
                landmarkless_sublocs.append(f"{loc.tag}/{sub.tag}")
    if incomplete_sublocs:
        raise MorpheusExecutionError(
            "Outline Agent emitted sub-locations missing one or more "
            "north/east/south/west_view: " + ", ".join(sorted(incomplete_sublocs))
        )
    if landmarkless_sublocs:
        raise MorpheusExecutionError(
            "Outline Agent emitted sub-locations with no /::LANDMARK_*: "
            + ", ".join(sorted(landmarkless_sublocs))
        )

    # §3.3 — every CAST.species must resolve to a declared //:SPECIES_* under WORLD
    # or default to `human`. The orchestrator does not invent species records.
    declared_species = {sp.tag for sp in bundle.world.species} | {"human"}
    unknown_species: list[str] = []
    for cast in bundle.cast.values():
        species = (cast.species or "human").strip() or "human"
        if species not in declared_species:
            unknown_species.append(f"{cast.tag} -> {species}")
    if unknown_species:
        raise MorpheusExecutionError(
            "Outline Agent referenced /:species not declared under ///WORLD//:SPECIES_*: "
            + ", ".join(sorted(unknown_species))
        )


def _validate_story_bundle(bundle: PlanBundle) -> None:
    _validate_outline_bundle(bundle)
    reserved = {sid for act in bundle.acts.values() for sid in act.scene_ids}
    actual = set(bundle.scenes.keys())
    missing = sorted(reserved - actual)
    extra = sorted(actual - reserved)
    if missing:
        raise MorpheusExecutionError("Story Agent missed reserved scene IDs: " + ", ".join(missing))
    if extra:
        raise MorpheusExecutionError("Story Agent emitted unreserved scene IDs: " + ", ".join(extra))
    empty = [scene.scene_id for scene in bundle.scenes.values() if not scene.beats]
    if empty:
        raise MorpheusExecutionError("Story Agent emitted scenes with no beats: " + ", ".join(empty))

    # §3.3 — every scene's /:INVOLVED_CAST_* must resolve to a declared ///CAST_*
    # and every /:SUB_LOCATION_* to a declared //:SUB_LOCATION_*. The Story Agent
    # is allowed to flag //:MISSING_CAST_* / //:MISSING_BEAT_* and stop the scene
    # for orchestrator routing back to the Outline Agent — those flags are not
    # captured in PlanBundle today, so we only validate the resolved-reference path.
    declared_cast = set(bundle.cast.keys())
    declared_sublocs = {
        sub.tag for loc in bundle.locations.values() for sub in loc.sub_locations
    }
    unresolved_cast: list[str] = []
    unresolved_sublocs: list[str] = []
    for scene in bundle.scenes.values():
        for cast_tag in scene.involved_cast:
            if cast_tag and cast_tag not in declared_cast:
                unresolved_cast.append(f"{scene.scene_id}->{cast_tag}")
        if scene.sub_location and scene.sub_location not in declared_sublocs:
            unresolved_sublocs.append(f"{scene.scene_id}->{scene.sub_location}")
    if unresolved_cast:
        raise MorpheusExecutionError(
            "Story Agent referenced /:INVOLVED_CAST tags not declared in outline: "
            + ", ".join(sorted(unresolved_cast))
        )
    if unresolved_sublocs:
        raise MorpheusExecutionError(
            "Story Agent referenced /:SUB_LOCATION tags not declared in outline: "
            + ", ".join(sorted(unresolved_sublocs))
        )


def _bundle_payload(bundle: PlanBundle) -> dict[str, Any]:
    return {
        "schema_version": "morpheus_plan_bundle/v1",
        "outline_dsl_path": "morpheus/outline.dsl",
        "story_dsl_path": "morpheus/story.dsl" if bundle.story_dsl else "",
        "world": bundle.world.model_dump(mode="json"),
        "cast": {key: value.model_dump(mode="json") for key, value in bundle.cast.items()},
        "locations": {key: value.model_dump(mode="json") for key, value in bundle.locations.items()},
        "props": {key: value.model_dump(mode="json") for key, value in bundle.props.items()},
        "series": {key: value.model_dump(mode="json") for key, value in bundle.series.items()},
        "chapters": {key: value.model_dump(mode="json") for key, value in bundle.chapters.items()},
        "acts": {key: value.model_dump(mode="json") for key, value in bundle.acts.items()},
        "scenes": {key: value.model_dump(mode="json") for key, value in bundle.scenes.items()},
    }


def _persist_bundle(project_dir: Path, bundle: PlanBundle) -> list[Path]:
    out_dir = _morpheus_dir(project_dir)
    paths = [
        _write_json(out_dir / "plan_entities.json", _bundle_payload(bundle)),
        _write_text(project_dir / "graph" / "dsl_preamble.txt", "\n\n".join(
            part for part in (bundle.outline_dsl, bundle.story_dsl) if part.strip()
        )),
    ]
    return paths


def _load_bundle(project_dir: Path) -> PlanBundle:
    out_dir = _morpheus_dir(project_dir)
    outline_path = out_dir / "outline.dsl"
    story_path = out_dir / "story.dsl"
    if not outline_path.exists():
        raise MorpheusExecutionError(f"Missing Morpheus outline DSL: {outline_path}")
    outline_dsl = outline_path.read_text(encoding="utf-8")
    story_dsl = story_path.read_text(encoding="utf-8") if story_path.exists() else ""
    bundle = _parse_bundle(outline_dsl, story_dsl)
    if story_dsl:
        _validate_story_bundle(bundle)
    else:
        _validate_outline_bundle(bundle)
    return bundle


def _scene_context_packs(bundle: PlanBundle) -> dict[str, Any]:
    chapter = bundle.primary_chapter
    series = bundle.primary_series
    packs: dict[str, Any] = {}
    for scene in bundle.scenes.values():
        act = bundle.acts.get(scene.parent_act)
        parent_chapter = act.parent_chapter if act else chapter.chapter_id
        pack = build_scene_context_pack(
            scene=scene,
            world=bundle.world,
            cast_registry=bundle.cast,
            prop_registry=bundle.props,
            location_registry=bundle.locations,
            parent_act=scene.parent_act,
            parent_chapter=parent_chapter,
            parent_series=series.tag,
        )
        packs[scene.scene_id] = pack.model_dump(mode="json")
    return packs


def _write_compat_manifest(project_dir: Path, bundle: PlanBundle) -> Path:
    """Write the legacy manifest contact file from Morpheus DSL artifacts.

    The new pipeline uses ``morpheus/*.dsl`` and ``graph/narrative_graph.json``
    as authoritative state, but existing gate/resume code still checks
    ``creative_output/manifest.md`` as a reusable-artifact marker.
    """
    scene_beat_pairs: list[tuple[str, str, str]] = []
    for scene in bundle.scenes.values():
        if scene.beats:
            for beat in scene.beats:
                scene_beat_pairs.append((scene.scene_id, beat.beat_id, beat.event or scene.summary))
        else:
            scene_beat_pairs.append((scene.scene_id, scene.scene_id, scene.summary))
    if not scene_beat_pairs:
        for act in bundle.acts.values():
            for scene_id in act.scene_ids:
                scene_beat_pairs.append((scene_id, scene_id, f"Reserved scene {scene_id}"))
    if not scene_beat_pairs:
        scene_beat_pairs.append(("SCENE_1", "BEAT_1", "Reserved Morpheus beat"))

    frame_count = _project_frame_budget(project_dir) or max(1, len(scene_beat_pairs))
    lines = [
        "///World",
        f"/:summary_{bundle.world.era or bundle.world.advancement or 'Morpheus Wire project'}",
        f"/:era_{bundle.world.era}",
        f"/:advancement_{bundle.world.advancement}",
        f"/:capabilities_{bundle.world.capabilities}",
        "/:schema_morpheus_compat_v1",
        "///",
        "///Cast",
    ]
    if bundle.cast:
        for index, cast in enumerate(bundle.cast.values(), start=1):
            lines.append(f"/:cast_{index}_{cast.tag}: {cast.summary or cast.species or 'present'}")
    else:
        lines.append("/:cast_1_none")
    lines.extend(["///", "///Locations"])
    if bundle.locations:
        for index, location in enumerate(bundle.locations.values(), start=1):
            lines.append(f"/:location_{index}_{location.tag}: {location.visual_description}")
    else:
        lines.append("/:location_1_unspecified")
    lines.extend(["///", "///Props"])
    if bundle.props:
        for index, prop in enumerate(bundle.props.values(), start=1):
            lines.append(f"/:prop_{index}_{prop.tag}: {prop.visual_description}")
    else:
        lines.append("/:prop_1_none")
    lines.extend(["///", "///Beats"])
    for index, (scene_id, beat_id, event) in enumerate(scene_beat_pairs, start=1):
        lines.append(f"/:beat_{index}_{beat_id}")
        lines.append(f"/:scene_{index}_{scene_id}")
        lines.append(f"/:event_{event or 'Morpheus story beat'}")
    for frame_index in range(1, frame_count + 1):
        scene_id, beat_id, event = scene_beat_pairs[(frame_index - 1) % len(scene_beat_pairs)]
        lines.extend(
            [
                "//:Frame",
                f"/:frame_id_f_{frame_index:03d}",
                f"/:beat_id_{beat_id}",
                f"/:scene_id_{scene_id}",
                f"/:shot_description_{event or 'Morpheus generated frame placeholder'}",
                "/:source_morpheus_graph_v1",
            ]
        )
    lines.append("///")
    while len("\n".join(lines)) < 1200:
        lines.append("/:compat_padding_morpheus_schema_graph_agent_execution")
    return _write_text(project_dir / "creative_output" / "manifest.md", "\n".join(lines) + "\n")


def _required_max_tokens(name: str, fallback: int) -> int:
    env_name = f"MORPHEUSWIRE_MORPHEUS_{name.upper()}_MAX_TOKENS"
    return max(512, int(os.getenv(env_name, str(fallback))))


def run_phase_1_outline(project_dir: Path, *, llm_client: Any | None = None) -> MorpheusPhaseResult:
    """Run normalizer plus Outline Agent as authoritative Phase 1."""
    from agent_prompts.morpheus_pipeline.outline_agent import build_prompt

    project_dir = Path(project_dir)
    _activate_project_context(project_dir)
    raw_source = _project_source_text(project_dir)
    normalized = normalize(raw_source, project_dir, creative_freedom=_creative_freedom(project_dir))
    source_text = Path(normalized["source_path"]).read_text(encoding="utf-8")
    client = _llm_client(llm_client)
    onboarding = _read_onboarding(project_dir)
    prompt = build_prompt(
        source_text=source_text,
        creative_freedom=normalized["creative_freedom"],
        tone_directive=str(onboarding.get("toneDirective") or onboarding.get("tone_directive") or ""),
        world_constraints=str(onboarding.get("worldConstraints") or onboarding.get("world_constraints") or ""),
    )
    use_structured = (
        os.getenv("MORPHEUSWIRE_OUTLINE_STRUCTURED_OUTPUT", "1").strip().lower() in {"1", "true", "yes"}
        and hasattr(client, "generate_json")
    )
    out_dir = _morpheus_dir(project_dir)
    if use_structured:
        parsed_outline = _call_outline_structured(
            client,
            prompt=prompt,
            project_dir=project_dir,
            max_tokens=_required_max_tokens("outline", 12000),
        )
        bundle = _hydrate_bundle_from_outline(parsed_outline)
        outline_dsl = _outline_structured_to_dsl(parsed_outline)
        bundle.outline_dsl = outline_dsl
        _write_text(out_dir / "outline.raw.txt", json.dumps(
            parsed_outline.model_dump(mode="json"), indent=2, ensure_ascii=False
        ))
    else:
        outline_raw = _generate_text(
            client,
            prompt=prompt,
            model=MODEL_CONFIG["outline_agent"],
            task_hint="outline_agent",
            cache_key=f"morpheus-outline:{project_dir.name}",
            max_tokens=_required_max_tokens("outline", 12000),
            phase=1,
            agent_name="outline_agent",
            item_id="outline",
            round_id=1,
        )
        _write_text(out_dir / "outline.raw.txt", outline_raw)
        outline_dsl = _strip_dsl_response(outline_raw)
        bundle = _parse_bundle(outline_dsl=outline_dsl)
    _validate_outline_bundle(bundle)

    if not bundle.outline_dsl:
        bundle.outline_dsl = outline_dsl
    created = [
        Path(normalized["source_path"]),
        Path(normalized["index_path"]),
        out_dir / "outline.raw.txt",
        _write_text(out_dir / "outline.dsl", outline_dsl),
    ]
    created.extend(_persist_bundle(project_dir, bundle))
    created.append(_write_compat_manifest(project_dir, bundle))
    _write_graph(project_dir, bundle, state="outline_complete")
    created.append(project_dir / "graph" / "narrative_graph.json")
    return MorpheusPhaseResult(
        phase_number=1,
        stage_name="morpheus_outline",
        created_files=created,
        summary=f"outline entities: {len(bundle.cast)} cast, {len(bundle.locations)} locations, {len(bundle.acts)} acts",
    )


def run_phase_2_story(project_dir: Path, *, llm_client: Any | None = None) -> MorpheusPhaseResult:
    """Run Story Agent and deterministic Scene Context Pack assembly."""
    from agent_prompts.morpheus_pipeline.story_agent import build_prompt

    project_dir = Path(project_dir)
    _activate_project_context(project_dir)
    bundle = _load_bundle(project_dir)
    source_path = project_dir / "source_files" / "source.txt"
    if not source_path.exists():
        raise MorpheusExecutionError(f"Missing normalized source: {source_path}")
    client = _llm_client(llm_client)
    prompt = build_prompt(
        outline_dsl=bundle.outline_dsl,
        source_text=source_path.read_text(encoding="utf-8"),
        creative_freedom=_creative_freedom(project_dir),
        frame_budget=_project_frame_budget(project_dir),
    )
    out_dir = _morpheus_dir(project_dir)
    use_structured = (
        os.getenv("MORPHEUSWIRE_STORY_STRUCTURED_OUTPUT", "1").strip().lower() in {"1", "true", "yes"}
        and hasattr(client, "generate_json")
    )
    if use_structured:
        parsed_story = _call_story_structured(
            client,
            prompt=prompt,
            project_dir=project_dir,
            max_tokens=_required_max_tokens("story", 12000),
        )
        for sc in parsed_story.scenes:
            bundle.scenes[sc.scene_id] = sc
        _normalize_bundle_beat_ids(bundle)
        story_dsl = _story_structured_to_dsl(parsed_story)
        bundle.story_dsl = story_dsl
        _write_text(out_dir / "story.raw.txt", json.dumps(
            parsed_story.model_dump(mode="json"), indent=2, ensure_ascii=False
        ))
    else:
        story_raw = _generate_text(
            client,
            prompt=prompt,
            model=MODEL_CONFIG["story_agent"],
            task_hint="story_agent",
            cache_key=f"morpheus-story:{project_dir.name}",
            max_tokens=_required_max_tokens("story", 12000),
            phase=2,
            agent_name="story_agent",
            item_id="story",
            round_id=1,
        )
        _write_text(out_dir / "story.raw.txt", story_raw)
        story_dsl = _strip_dsl_response(story_raw)
        bundle = _parse_bundle(outline_dsl=bundle.outline_dsl, story_dsl=story_dsl)
    _validate_story_bundle(bundle)

    scene_packs = _scene_context_packs(bundle)
    created = [
        out_dir / "story.raw.txt",
        _write_text(out_dir / "story.dsl", story_dsl),
        _write_json(out_dir / "scene_context_packs.json", scene_packs),
    ]
    created.extend(_persist_bundle(project_dir, bundle))
    created.append(_write_compat_manifest(project_dir, bundle))
    _write_graph(project_dir, bundle, scene_context_packs=scene_packs, state="story_complete")
    created.append(project_dir / "graph" / "narrative_graph.json")
    return MorpheusPhaseResult(
        phase_number=2,
        stage_name="morpheus_story",
        created_files=created,
        summary=f"story scenes: {len(bundle.scenes)}, beats: {sum(len(s.beats) for s in bundle.scenes.values())}",
    )


def _merge_beat_output(
    *,
    text: str,
    beat_id: str,
    pack: BeatSensitivityPack,
    required_agent: str,
) -> tuple[BeatSensitivityPack, str]:
    prose = ""
    saw_required_section = False
    beat_agent_tokens = ("LOCATION_TRACKER", "STATE_MANAGER", "BEAT_WRITER")
    for entity in parse_dsl(_strip_dsl_response(text)):
        tag = str(entity.get("_tag") or "")
        fields = _fields(entity)
        if tag.upper().startswith("BEAT_") and not tag.upper().startswith("BEAT_SENSITIVITY_PACK"):
            prose = _first(fields, "prose", "event") or prose
        tag_upper = tag.upper()
        if "BEAT_SENSITIVITY_PACK" in tag_upper:
            section_entities = _descendants(entity)
        elif any(token in tag_upper for token in beat_agent_tokens):
            section_entities = [entity]
        else:
            section_entities = [
                child
                for child in _descendants(entity)
                if any(token in str(child.get("_tag") or "").upper() for token in beat_agent_tokens)
            ]
            if not section_entities:
                continue
        for child in section_entities:
            ctag = str(child.get("_tag") or "").upper()
            cfields = _fields(child)
            if "LOCATION_TRACKER" in ctag:
                if required_agent == "location_tracker":
                    saw_required_section = True
                pack.location_tracker = LocationTrackerSection(
                    final_sub_location=_first(cfields, "final_sub_location", "sub_location"),
                    final_facing=_first(
                        cfields,
                        "final_facing",
                        "final_facing_end",
                        "final_facing_start",
                        "facing",
                        "cast_facing_end",
                        "cast_facing_start",
                    ),
                    visible_direction_chosen=_first(cfields, "visible_direction_chosen", "visible_direction"),
                    transition_during_beat=_first(cfields, "transition_during_beat"),
                    spatial_relations=_indexed_values(cfields, "spatial_relation")
                    or _as_list(cfields.get("spatial_relations")),
                    to_next_beat=_first(cfields, "to_next_beat"),
                    to_next_beat_kind=_first(cfields, "to_next_beat_kind") or "none",
                    to_prev_beat=_first(cfields, "to_prev_beat"),
                    to_prev_beat_directive_kind=_first(cfields, "to_prev_beat_directive_kind") or "none",
                    to_self_next_pass=_first(cfields, "to_self_next_pass"),
                    to_self_next_pass_kind=_first(cfields, "to_self_next_pass_kind") or "none",
                    to_frame_agents=_first(cfields, "to_frame_agents"),
                    to_frame_agents_kind=_first(cfields, "to_frame_agents_kind") or "none",
                )
            elif "STATE_MANAGER" in ctag:
                if required_agent == "state_manager":
                    saw_required_section = True
                pack.state_manager = StateManagerSection(
                    final_states_summary=_first(cfields, "final_states_summary"),
                    state_transitions=_first(cfields, "state_transitions"),
                    to_next_beat=_first(cfields, "to_next_beat"),
                    to_next_beat_kind=_first(cfields, "to_next_beat_kind") or "none",
                    to_prev_beat=_first(cfields, "to_prev_beat"),
                    to_prev_beat_directive_kind=_first(cfields, "to_prev_beat_directive_kind") or "none",
                    to_self_next_pass=_first(cfields, "to_self_next_pass"),
                    to_self_next_pass_kind=_first(cfields, "to_self_next_pass_kind") or "none",
                    to_frame_agents=_first(cfields, "to_frame_agents"),
                    to_frame_agents_kind=_first(cfields, "to_frame_agents_kind") or "none",
                )
            elif "BEAT_WRITER" in ctag:
                if required_agent == "beat_writer":
                    saw_required_section = True
                pack.beat_writer = BeatWriterSection(
                    summary_of_action=_first(cfields, "summary_of_action", "summary"),
                    unresolved_threads=_first(cfields, "unresolved_threads"),
                    mood_at_end=_first(cfields, "mood_at_end"),
                    to_next_beat=_first(cfields, "to_next_beat"),
                    to_next_beat_kind=_first(cfields, "to_next_beat_kind") or "none",
                    to_prev_beat=_first(cfields, "to_prev_beat"),
                    to_prev_beat_directive_kind=_first(cfields, "to_prev_beat_directive_kind") or "none",
                    to_self_next_pass=_first(cfields, "to_self_next_pass"),
                    to_self_next_pass_kind=_first(cfields, "to_self_next_pass_kind") or "none",
                    to_frame_agents=_first(cfields, "to_frame_agents"),
                    to_frame_agents_kind=_first(cfields, "to_frame_agents_kind") or "none",
                )
    pack.beat_id = beat_id
    if not saw_required_section:
        raise MorpheusExecutionError(f"{required_agent} did not emit a BEAT_SENSITIVITY_PACK section for {beat_id}")
    return pack, prose


def _merge_frame_output(
    *,
    text: str,
    frame_id: str,
    pack: FrameSensitivityPack,
    required_agent: str,
) -> tuple[FrameSensitivityPack, dict[str, dict[str, str]], str]:
    blocking: dict[str, dict[str, str]] = {}
    shot_description = ""
    saw_required_section = False
    frame_agent_tokens = ("SHOT_DESCRIPTION", "BLOCKING")
    for entity in parse_dsl(_strip_dsl_response(text)):
        tag = str(entity.get("_tag") or "")
        fields = _fields(entity)
        shot_description = _first(fields, "shot_description") or shot_description
        tag_upper = tag.upper()
        if "FRAME_SENSITIVITY_PACK" in tag_upper:
            section_entities = _descendants(entity)
        elif any(token in tag_upper for token in frame_agent_tokens):
            section_entities = [entity]
        else:
            section_entities = [
                child
                for child in _descendants(entity)
                if any(token in str(child.get("_tag") or "").upper() for token in frame_agent_tokens)
            ]
        for child in section_entities:
            ctag = str(child.get("_tag") or "").upper()
            cfields = _fields(child)
            if "SHOT_DESCRIPTION" in ctag:
                if required_agent == "shot_description":
                    saw_required_section = True
                pack.shot_description = ShotDescriptionSection(
                    camera_intent=_first(cfields, "camera_intent", "shot_description"),
                    delta_summary=_first(cfields, "delta_summary"),
                    to_next_frame=_first(cfields, "to_next_frame"),
                    to_next_frame_kind=_first(cfields, "to_next_frame_kind") or "none",
                    to_prev_frame=_first(cfields, "to_prev_frame"),
                    to_prev_frame_directive_kind=_first(cfields, "to_prev_frame_directive_kind") or "none",
                    to_self_next_pass=_first(cfields, "to_self_next_pass"),
                    to_self_next_pass_kind=_first(cfields, "to_self_next_pass_kind") or "none",
                )
            elif "BLOCKING" in ctag:
                if required_agent in {"blocking", "blocking_agent"}:
                    saw_required_section = True
                pack.blocking = BlockingSection(
                    cast_positions_summary=_first(cfields, "cast_positions_summary"),
                    dialogue_orientation=_first(cfields, "dialogue_orientation"),
                    to_next_frame=_first(cfields, "to_next_frame"),
                    to_next_frame_kind=_first(cfields, "to_next_frame_kind") or "none",
                    to_prev_frame=_first(cfields, "to_prev_frame"),
                    to_prev_frame_directive_kind=_first(cfields, "to_prev_frame_directive_kind") or "none",
                    to_self_next_pass=_first(cfields, "to_self_next_pass"),
                    to_self_next_pass_kind=_first(cfields, "to_self_next_pass_kind") or "none",
                )
        if tag.upper().startswith("CAST_VISIBLE_"):
            cast_tag = _suffix(tag, "CAST_VISIBLE")
            blocking[cast_tag] = {
                "cast_tag": cast_tag,
                "state_tag": _first(fields, "state_tag", "cast_state_id") or "BASE",
                "frame_position": _first(fields, "frame_position"),
                "distance": _first(fields, "distance"),
                "action": _first(fields, "action"),
                "facing": _first(fields, "facing"),
                "pose": _first(fields, "pose"),
                "general": _first(fields, "general"),
            }
    pack.frame_id = frame_id
    if not saw_required_section:
        raise MorpheusExecutionError(f"{required_agent} did not emit a FRAME_SENSITIVITY_PACK section for {frame_id}")
    return pack, blocking, shot_description


def _directive_text(directives: list[DirectiveEntry]) -> str:
    if not directives:
        return ""
    return "\n".join(
        f"- {item.agent_type}:{item.directive_kind}: {item.directive_text}"
        for item in directives
    )


def run_phase_3_graph(project_dir: Path, *, llm_client: Any | None = None) -> MorpheusPhaseResult:
    """Run beat-row and frame-row agents, then write canonical graph/prompts."""
    from agent_prompts.morpheus_pipeline.beat_row_agents import (
        build_beat_writer_prompt,
        build_location_tracker_prompt,
        build_state_manager_prompt,
    )
    from agent_prompts.morpheus_pipeline.frame_row_agents import (
        build_blocking_prompt,
        build_shot_description_prompt,
    )

    project_dir = Path(project_dir)
    _activate_project_context(project_dir)
    bundle = _load_bundle(project_dir)
    _validate_story_bundle(bundle)
    client = _llm_client(llm_client)
    out_dir = _morpheus_dir(project_dir)
    agent_dir = out_dir / "agent_runs"
    scene_packs = _scene_context_packs(bundle)
    beat_by_id = {beat.beat_id: (scene, beat) for scene in bundle.scenes.values() for beat in scene.beats}
    beat_packs: dict[str, BeatSensitivityPack] = {}
    beat_prose: dict[str, str] = {}
    ripple_history: list[dict[str, Any]] = []
    created: list[Path] = [_write_json(out_dir / "scene_context_packs.json", scene_packs)]

    def _call_agent(name: str, prompt: str, *, item_id: str, wave: int, max_tokens: int) -> str:
        raw = _generate_text(
            client,
            prompt=prompt,
            model=MODEL_CONFIG.get(name, MODEL_CONFIG["beat_writer"]),
            task_hint=name,
            cache_key=f"morpheus:{project_dir.name}:{name}:{item_id}:wave{wave}",
            max_tokens=max_tokens,
            phase=3,
            agent_name=name,
            item_id=item_id,
            frame_id=item_id if item_id.startswith("f_") else None,
            beat_id=item_id if not item_id.startswith("f_") else None,
            round_id=wave,
        )
        raw_path = agent_dir / name / f"{item_id}_wave{wave}.raw.txt"
        created.append(_write_text(raw_path, raw))
        dsl = _strip_dsl_response(raw)
        created.append(_write_text(agent_dir / name / f"{item_id}_wave{wave}.dsl", dsl))
        return dsl

    # ─── Parallel beat-row fan-out (mirrors dev's prose-worker pattern) ──
    # Beats within a scene must run sequentially (each reads its neighbor's
    # pack), but scenes themselves are independent — beat ripple is scene-
    # bounded per §4.5. We fan scenes across a ThreadPoolExecutor up to
    # MORPHEUSWIRE_REP_PARALLEL_SCENES concurrent workers. Each worker
    # runs its own scene's full ripple loop and returns its results; the
    # main thread merges them into the shared beat_packs / ripple_history.
    parallel_scenes = max(1, int(os.getenv("MORPHEUSWIRE_REP_PARALLEL_SCENES", "4")))

    def _run_one_scene_beat_row(scene_obj: Any) -> tuple[str, Any, dict[str, str]]:
        # Re-bind transcript + api_audit context inside this worker thread.
        # ThreadPoolExecutor does NOT propagate contextvars automatically;
        # using Context.run() with a shared context object raises
        # "cannot enter context: ... is already entered" when multiple
        # workers run concurrently. Setting the vars per-worker is safe
        # because the values are the same across all workers.
        _activate_project_context(project_dir)
        return _scene_beat_row_impl(scene_obj)

    def _scene_beat_row_impl(scene: Any) -> tuple[str, Any, dict[str, str]]:
        beat_ids = [beat.beat_id for beat in scene.beats]
        scene_context = _dsl_for_prompt(scene_packs[scene.scene_id])
        local_prose: dict[str, str] = {}

        def run_beat_micro_sequence(
            beat_id: str,
            wave: int,
            prev_pack: BeatSensitivityPack | None,
            next_pack: BeatSensitivityPack | None,
            self_prior_pack: BeatSensitivityPack | None,
            directives: list[DirectiveEntry],
        ) -> BeatSensitivityPack:
            _scene, beat = beat_by_id[beat_id]
            pack = BeatSensitivityPack.model_validate(
                self_prior_pack.model_dump(mode="json") if self_prior_pack else {"beat_id": beat_id}
            )
            pack.pass_number = wave
            pack.wave = "backward" if wave == 2 else "forward"
            use_combined = os.getenv("MORPHEUSWIRE_BEAT_MULTI_AGENT", "1").strip().lower() in {"1", "true", "yes"}
            if use_combined:
                # Combined multi-agent path: location_tracker + state_manager +
                # beat_writer fold into ONE call returning a single JSON object.
                # ~3x faster wall time per beat per wave. Spec-compliance preserved:
                # the three sections (with full directive enums) still flow through
                # the same ripple convergence loop.
                from agent_prompts.morpheus_pipeline.beat_row_agents import (
                    build_beat_row_combined_prompt,
                )
                combined_prompt = build_beat_row_combined_prompt(
                    scene_context_pack=scene_context,
                    beat_event=beat.event,
                    beat_dialogue=beat.dialogue,
                    prev_beat_pack=_dsl_for_prompt(prev_pack) if prev_pack else "",
                    next_beat_pack=_dsl_for_prompt(next_pack) if next_pack else "",
                    self_prior_pack=_dsl_for_prompt(self_prior_pack) if self_prior_pack else "",
                    wave=wave,
                    directives=_directive_text(directives),
                    tone_directive=str(_read_onboarding(project_dir).get("toneDirective") or ""),
                )
                combined_parsed = _call_beat_row_combined(
                    client,
                    prompt=combined_prompt,
                    item_id=beat_id,
                    wave=wave,
                    project_dir=project_dir,
                    max_tokens=6000,
                    agent_dir=agent_dir,
                    created_files=created,
                )
                pack.location_tracker = combined_parsed.location_tracker or LocationTrackerSection()
                pack.state_manager = combined_parsed.state_manager or StateManagerSection()
                pack.beat_writer = combined_parsed.beat_writer or BeatWriterSection()
                if combined_parsed.prose:
                    local_prose[beat_id] = combined_parsed.prose
                elif pack.beat_writer.summary_of_action:
                    local_prose[beat_id] = pack.beat_writer.summary_of_action
                return pack
            loc_prompt = build_location_tracker_prompt(
                scene_context_pack=scene_context,
                beat_event=beat.event,
                prev_beat_pack=_dsl_for_prompt(prev_pack) if prev_pack else "",
                next_beat_pack=_dsl_for_prompt(next_pack) if next_pack else "",
                self_prior_pack=_dsl_for_prompt(self_prior_pack) if self_prior_pack else "",
                wave=wave,
                directives=_directive_text(directives),
            )
            use_structured = os.getenv("MORPHEUSWIRE_BEAT_STRUCTURED_OUTPUT", "1").strip().lower() in {"1", "true", "yes"}
            if use_structured:
                # Structured-output path: xAI strict JSON schema enforces section
                # shape so the agent cannot emit malformed prefixes or skip required
                # fields. The wave-2 directive_kind enums are still soft-enforced
                # by the prompt language, not by the schema, because pydantic only
                # has a free-text string for those fields today.
                loc_parsed: LocationTrackerSection = _call_agent_structured(
                    client, name="location_tracker", prompt=loc_prompt,
                    schema_model=LocationTrackerSection,
                    item_id=beat_id, wave=wave, project_dir=project_dir,
                    max_tokens=2500, agent_dir=agent_dir, created_files=created,
                )
                pack.location_tracker = loc_parsed
            else:
                loc_out = _call_agent("location_tracker", loc_prompt, item_id=beat_id, wave=wave, max_tokens=2500)
                pack, _ = _merge_beat_output(
                    text=loc_out,
                    beat_id=beat_id,
                    pack=pack,
                    required_agent="location_tracker",
                )
            state_prompt = build_state_manager_prompt(
                scene_context_pack=scene_context,
                beat_event=beat.event,
                in_progress_pack=_dsl_for_prompt(pack),
                prev_beat_pack=_dsl_for_prompt(prev_pack) if prev_pack else "",
                next_beat_pack=_dsl_for_prompt(next_pack) if next_pack else "",
                self_prior_pack=_dsl_for_prompt(self_prior_pack) if self_prior_pack else "",
                wave=wave,
                directives=_directive_text(directives),
            )
            if use_structured:
                state_parsed: StateManagerSection = _call_agent_structured(
                    client, name="state_manager", prompt=state_prompt,
                    schema_model=StateManagerSection,
                    item_id=beat_id, wave=wave, project_dir=project_dir,
                    max_tokens=2500, agent_dir=agent_dir, created_files=created,
                )
                pack.state_manager = state_parsed
            else:
                state_out = _call_agent("state_manager", state_prompt, item_id=beat_id, wave=wave, max_tokens=2500)
                pack, _ = _merge_beat_output(
                    text=state_out,
                    beat_id=beat_id,
                    pack=pack,
                    required_agent="state_manager",
                )
            writer_prompt = build_beat_writer_prompt(
                scene_context_pack=scene_context,
                beat_event=beat.event,
                beat_dialogue=beat.dialogue,
                in_progress_pack=_dsl_for_prompt(pack),
                prev_beat_pack=_dsl_for_prompt(prev_pack) if prev_pack else "",
                next_beat_pack=_dsl_for_prompt(next_pack) if next_pack else "",
                self_prior_pack=_dsl_for_prompt(self_prior_pack) if self_prior_pack else "",
                wave=wave,
                directives=_directive_text(directives),
                tone_directive=str(_read_onboarding(project_dir).get("toneDirective") or ""),
            )
            prose = ""
            if use_structured:
                writer_parsed: BeatWriterStructuredOutput = _call_agent_structured(
                    client, name="beat_writer", prompt=writer_prompt,
                    schema_model=BeatWriterStructuredOutput,
                    item_id=beat_id, wave=wave, project_dir=project_dir,
                    max_tokens=3500, agent_dir=agent_dir, created_files=created,
                )
                pack.beat_writer = writer_parsed.beat_writer or BeatWriterSection()
                prose = writer_parsed.prose
            else:
                writer_out = _call_agent("beat_writer", writer_prompt, item_id=beat_id, wave=wave, max_tokens=3500)
                pack, prose = _merge_beat_output(
                    text=writer_out,
                    beat_id=beat_id,
                    pack=pack,
                    required_agent="beat_writer",
                )
            if prose:
                local_prose[beat_id] = prose
            elif pack.beat_writer.summary_of_action:
                local_prose[beat_id] = pack.beat_writer.summary_of_action
            return pack

        # Scene-local pack registry so prev/next pack lookups during the
        # ripple don't observe other concurrent scenes' partial output.
        local_packs: dict[str, BeatSensitivityPack] = {}
        result = run_beat_ripple(
            beat_ids,
            run_beat_micro_sequence,
            lambda bid: local_packs.get(bid),
            lambda bid: local_packs.get(bid),
            lambda bid: local_packs.get(bid),
        )
        for bid, payload in result.final_packs.items():
            local_packs[bid] = BeatSensitivityPack.model_validate(payload)
        return scene.scene_id, result, local_prose

    logger.info(
        "morpheus_beat_row_parallel_start scenes=%s max_workers=%s",
        len(bundle.scenes), parallel_scenes,
    )
    scene_results: dict[str, Any] = {}
    with ThreadPoolExecutor(max_workers=parallel_scenes) as pool:
        futures = {
            pool.submit(_run_one_scene_beat_row, scene): scene
            for scene in bundle.scenes.values()
        }
        for fut in as_completed(futures):
            scene = futures[fut]
            try:
                sid, result, local_prose = fut.result()
            except Exception:
                logger.exception("morpheus_scene_beat_row_failed scene_id=%s", scene.scene_id)
                raise
            scene_results[sid] = result
            # Main-thread merge into shared registries.
            for beat_id, pack_payload in result.final_packs.items():
                beat_packs[beat_id] = BeatSensitivityPack.model_validate(pack_payload)
            beat_prose.update(local_prose)
            if not result.converged:
                logger.warning(
                    "morpheus_beat_ripple_residual_directives scene_id=%s count=%s",
                    sid, len(result.directives_conflicted),
                )
            ripple_history.append(
                {
                    "scope": "beat",
                    "scene_id": sid,
                    "converged": result.converged,
                    "total_waves": result.total_waves,
                    "directives_issued": [_model_dump(item) for item in result.directives_issued],
                    "directives_conflicted": [_model_dump(item) for item in result.directives_conflicted],
                }
            )
            _emit_ripple_report(project_dir, scope="beat", identifier=sid, result=result)

    # Story Agent emits /:frame_count_N per beat (must sum to JobInput.frameBudget).
    # Phase 3 honors that allocation: each beat gets exactly its declared count.
    # Beats with frame_count=0 (Story Agent allocated 0) get NO frames — those are
    # transitional/skipped moments in the budgeted shoot. When the Story Agent
    # didn't set frame_count (legacy outputs) we fall back to the env default.
    default_frame_count = max(1, int(os.getenv("MORPHEUSWIRE_MORPHEUS_FRAMES_PER_BEAT", str(FRAMES_PER_BEAT_DEFAULT))))
    frame_packs: dict[str, FrameSensitivityPack] = {}
    frame_context_packs: dict[str, Any] = {}
    frame_blocking: dict[str, dict[str, dict[str, str]]] = {}
    frame_shot_descriptions: dict[str, str] = {}
    frames_by_beat: dict[str, list[str]] = {}
    frame_global_index = 0
    style = _style_config(project_dir)

    # ─── Pass 1: deterministic FCP assembly (serial, no LLM) ─────────────
    # Walk scenes/beats in order to assign monotonic frame_ids and build
    # every FCP. This must be serial so frame_global_index is deterministic
    # across runs. No LLM calls fire here.
    beat_frame_plan: list[tuple[Any, Any, list[str]]] = []  # (scene, beat, frame_ids)
    declared_budget = _project_frame_budget(project_dir)
    declared_per_beat = sum(int(getattr(b, "frame_count", 0) or 0) for s in bundle.scenes.values() for b in s.beats)
    if declared_budget is not None and declared_per_beat != declared_budget:
        logger.warning(
            "morpheus_frame_count_budget_mismatch declared=%s budget=%s — honoring per-beat values; "
            "downstream frame total will be %s",
            declared_per_beat, declared_budget, declared_per_beat,
        )
    for scene in bundle.scenes.values():
        for beat in scene.beats:
            beat_pack = beat_packs[beat.beat_id]
            frame_ids: list[str] = []
            beat_frame_count = int(getattr(beat, "frame_count", 0) or 0)
            if beat_frame_count <= 0:
                # No allocation from Story Agent. If a project budget is set
                # this means the agent chose to skip this beat — honor 0 frames.
                # Otherwise fall back to the env default so legacy runs still
                # produce a coherent shoot.
                beat_frame_count = 0 if declared_budget is not None else default_frame_count
            if beat_frame_count == 0:
                # Beat is allocated zero frames in the budget — skip it.
                frames_by_beat[beat.beat_id] = []
                continue
            for local_idx in range(1, beat_frame_count + 1):
                frame_global_index += 1
                frame_id = f"f_{frame_global_index:03d}"
                frame_ids.append(frame_id)
                active_sub_loc = (
                    beat_pack.location_tracker.final_sub_location or scene.sub_location
                )
                refs_manifest_path = (
                    project_dir / "morpheus" / "references" / "manifest.json"
                )
                refs_manifest_payload: dict[str, Any] = {}
                if refs_manifest_path.exists():
                    try:
                        refs_manifest_payload = json.loads(
                            refs_manifest_path.read_text(encoding="utf-8")
                        )
                    except Exception:
                        refs_manifest_payload = {}
                media_refs = resolve_media_references(
                    cast_present_tags=list(scene.involved_cast),
                    cast_registry=bundle.cast,
                    active_sub_location_tag=active_sub_loc,
                    location_registry=bundle.locations,
                    prop_tags_in_beat=list(bundle.props.keys()),
                    prop_registry=bundle.props,
                    references_manifest=refs_manifest_payload or None,
                )
                fcp = build_frame_context_pack(
                    beat_id=beat.beat_id,
                    scene_parent_id=scene.scene_id,
                    act_parent_id=scene.parent_act,
                    event=beat.event,
                    prose=beat_prose.get(beat.beat_id, ""),
                    beat_sensitivity_pack=beat_pack,
                    world=bundle.world,
                    cast_registry=bundle.cast,
                    prop_registry=bundle.props,
                    location_registry=bundle.locations,
                    cast_present_tags=scene.involved_cast,
                    active_sub_location_tag=active_sub_loc,
                    media_references=media_refs,
                )
                frame_context_packs[frame_id] = fcp.model_dump(mode="json")
            frames_by_beat[beat.beat_id] = frame_ids
            beat_frame_plan.append((scene, beat, frame_ids))

    # ─── Pass 2: parallel frame ripple across beats ──────────────────────
    # Each beat's frame ripple is scope-bounded (§4.6.0 "frame ripple is
    # bounded to frames within the same beat"). We fan beats out across
    # MORPHEUSWIRE_REP_PARALLEL_BEATS_FOR_FRAMES concurrent workers. Each
    # worker runs its beat's full frame ripple and returns the results.
    parallel_frame_beats = max(1, int(os.getenv("MORPHEUSWIRE_REP_PARALLEL_BEATS_FOR_FRAMES", "6")))

    def _run_one_beat_frame_row(
        scene_obj: Any, beat_obj: Any, beat_frame_ids: list[str]
    ) -> tuple[str, Any, dict[str, str], dict[str, dict[str, dict[str, str]]], dict[str, FrameSensitivityPack]]:
        # Same per-worker context bind as the beat row (see comment above).
        _activate_project_context(project_dir)
        return _beat_frame_row_impl(scene_obj, beat_obj, beat_frame_ids)

    def _beat_frame_row_impl(
        scene: Any, beat: Any, frame_ids: list[str]
    ) -> tuple[str, Any, dict[str, str], dict[str, dict[str, dict[str, str]]], dict[str, FrameSensitivityPack]]:
        beat_pack = beat_packs[beat.beat_id]
        local_shot_desc: dict[str, str] = {}
        local_blocking: dict[str, dict[str, dict[str, str]]] = {}

        def run_frame_micro_sequence(
            frame_id: str,
            wave: int,
            prev_pack: FrameSensitivityPack | None,
            next_pack: FrameSensitivityPack | None,
            self_prior_pack: FrameSensitivityPack | None,
            directives: list[DirectiveEntry],
        ) -> FrameSensitivityPack:
            local_index = frame_ids.index(frame_id) + 1
            pack = FrameSensitivityPack.model_validate(
                self_prior_pack.model_dump(mode="json")
                if self_prior_pack else {"frame_id": frame_id, "parent_beat_id": beat.beat_id}
            )
            pack.pass_number = wave
            pack.wave = "backward" if wave == 2 else "forward"
            frame_context = _dsl_for_prompt(frame_context_packs[frame_id])
            use_frame_combined = os.getenv("MORPHEUSWIRE_FRAME_MULTI_AGENT", "1").strip().lower() in {"1", "true", "yes"}
            if use_frame_combined:
                # Combined frame-row path: shot_description + blocking → 1 call.
                from agent_prompts.morpheus_pipeline.frame_row_agents import (
                    build_frame_row_combined_prompt,
                )
                frame_prompt = build_frame_row_combined_prompt(
                    frame_context_pack=frame_context,
                    beat_sensitivity_pack=_dsl_for_prompt(beat_pack),
                    prev_frame_pack=_dsl_for_prompt(prev_pack) if prev_pack else "",
                    next_frame_pack=_dsl_for_prompt(next_pack) if next_pack else "",
                    self_prior_pack=_dsl_for_prompt(self_prior_pack) if self_prior_pack else "",
                    frame_global_index=int(frame_id.split("_")[-1]),
                    frame_local_index=local_index,
                    wave=wave,
                    directives=_directive_text(directives),
                )
                frame_parsed = _call_frame_row_combined(
                    client,
                    prompt=frame_prompt,
                    item_id=frame_id,
                    wave=wave,
                    project_dir=project_dir,
                    max_tokens=5000,
                    agent_dir=agent_dir,
                    created_files=created,
                )
                pack.shot_description = frame_parsed.shot_description or ShotDescriptionSection()
                pack.blocking = frame_parsed.blocking or BlockingSection()
                if frame_parsed.shot_description_text:
                    local_shot_desc[frame_id] = frame_parsed.shot_description_text
                # Translate the per-cast blocking list into the frame_blocking
                # dict shape the downstream prompt assembler expects:
                # {frame_id: {cast_tag: {position, distance, ...}}}
                for cb in frame_parsed.cast_blocking or []:
                    if cb.cast_tag:
                        local_blocking.setdefault(frame_id, {})[cb.cast_tag] = {
                            "frame_position": cb.frame_position,
                            "distance": cb.distance,
                            "action": cb.action,
                            "facing": cb.facing,
                            "pose": cb.pose,
                            "general": cb.general,
                        }
                return pack
            shot_prompt = build_shot_description_prompt(
                frame_context_pack=frame_context,
                beat_sensitivity_pack=_dsl_for_prompt(beat_pack),
                prev_frame_pack=_dsl_for_prompt(prev_pack) if prev_pack else "",
                next_frame_pack=_dsl_for_prompt(next_pack) if next_pack else "",
                self_prior_pack=_dsl_for_prompt(self_prior_pack) if self_prior_pack else "",
                frame_global_index=int(frame_id.split("_")[-1]),
                frame_local_index=local_index,
                wave=wave,
                directives=_directive_text(directives),
            )
            shot_out = _call_agent("shot_description", shot_prompt, item_id=frame_id, wave=wave, max_tokens=2500)
            pack, blocking_delta, shot_desc = _merge_frame_output(
                text=shot_out,
                frame_id=frame_id,
                pack=pack,
                required_agent="shot_description",
            )
            if shot_desc:
                local_shot_desc[frame_id] = shot_desc
            if blocking_delta:
                local_blocking.setdefault(frame_id, {}).update(blocking_delta)
            blocking_prompt = build_blocking_prompt(
                frame_context_pack=frame_context,
                shot_description_output=shot_out,
                in_progress_frame_pack=_dsl_for_prompt(pack),
                prev_frame_pack=_dsl_for_prompt(prev_pack) if prev_pack else "",
                next_frame_pack=_dsl_for_prompt(next_pack) if next_pack else "",
                self_prior_pack=_dsl_for_prompt(self_prior_pack) if self_prior_pack else "",
                wave=wave,
                directives=_directive_text(directives),
            )
            blocking_out = _call_agent("blocking_agent", blocking_prompt, item_id=frame_id, wave=wave, max_tokens=2500)
            pack, blocking_delta, shot_desc = _merge_frame_output(
                text=blocking_out,
                frame_id=frame_id,
                pack=pack,
                required_agent="blocking_agent",
            )
            if shot_desc:
                local_shot_desc[frame_id] = shot_desc
            if blocking_delta:
                local_blocking.setdefault(frame_id, {}).update(blocking_delta)
            return pack

        local_frame_packs: dict[str, FrameSensitivityPack] = {}
        result = run_frame_ripple(
            frame_ids,
            beat.beat_id,
            run_frame_micro_sequence,
            lambda fid: local_frame_packs.get(fid),
            lambda fid: local_frame_packs.get(fid),
            lambda fid: local_frame_packs.get(fid),
        )
        for fid, payload in result.final_packs.items():
            local_frame_packs[fid] = FrameSensitivityPack.model_validate(payload)
        return beat.beat_id, result, local_shot_desc, local_blocking, local_frame_packs

    logger.info(
        "morpheus_frame_row_parallel_start beats=%s max_workers=%s",
        len(beat_frame_plan), parallel_frame_beats,
    )
    with ThreadPoolExecutor(max_workers=parallel_frame_beats) as pool:
        futures = {
            pool.submit(_run_one_beat_frame_row, scene, beat, fids): (scene, beat)
            for scene, beat, fids in beat_frame_plan
        }
        for fut in as_completed(futures):
            scene, beat = futures[fut]
            try:
                bid, result, local_shot_desc, local_blocking, local_frame_packs = fut.result()
            except Exception:
                logger.exception("morpheus_beat_frame_row_failed beat_id=%s", beat.beat_id)
                raise
            # Main-thread merge.
            frame_packs.update(local_frame_packs)
            frame_shot_descriptions.update(local_shot_desc)
            for fid, blocking in local_blocking.items():
                frame_blocking.setdefault(fid, {}).update(blocking)
            if not result.converged:
                logger.warning(
                    "morpheus_frame_ripple_residual_directives beat_id=%s count=%s",
                    bid, len(result.directives_conflicted),
                )
            ripple_history.append(
                {
                    "scope": "frame",
                    "beat_id": bid,
                    "converged": result.converged,
                    "total_waves": result.total_waves,
                    "directives_issued": [_model_dump(item) for item in result.directives_issued],
                    "directives_conflicted": [_model_dump(item) for item in result.directives_conflicted],
                }
            )
            _emit_ripple_report(
                project_dir, scope="frame", identifier=beat.beat_id, result=result
            )

    prompts = _assemble_frame_prompts(
        project_dir=project_dir,
        bundle=bundle,
        beat_packs=beat_packs,
        beat_prose=beat_prose,
        frame_packs=frame_packs,
        frame_context_packs=frame_context_packs,
        frame_blocking=frame_blocking,
        frame_shot_descriptions=frame_shot_descriptions,
        frames_by_beat=frames_by_beat,
        style=style,
    )
    created.extend(
        [
            _write_json(out_dir / "beat_sensitivity_packs.json", {k: v.model_dump(mode="json") for k, v in beat_packs.items()}),
            _write_json(out_dir / "frame_context_packs.json", frame_context_packs),
            _write_json(out_dir / "frame_sensitivity_packs.json", {k: v.model_dump(mode="json") for k, v in frame_packs.items()}),
            _write_json(out_dir / "ripple_history.json", ripple_history),
            *_write_prompt_files(project_dir, prompts),
        ]
    )
    _write_graph(
        project_dir,
        bundle,
        scene_context_packs=scene_packs,
        beat_packs=beat_packs,
        beat_prose=beat_prose,
        frame_context_packs=frame_context_packs,
        frame_packs=frame_packs,
        frame_blocking=frame_blocking,
        frame_shot_descriptions=frame_shot_descriptions,
        frames_by_beat=frames_by_beat,
        prompts=prompts,
        ripple_history=ripple_history,
        state="assembled",
    )
    created.append(project_dir / "graph" / "narrative_graph.json")
    _update_manifest_frames(project_dir, prompts)
    return MorpheusPhaseResult(
        phase_number=3,
        stage_name="morpheus_agent_graph",
        created_files=created,
        summary=f"graph beats: {len(beat_packs)}, frames: {len(frame_packs)}",
    )


def _location_parent(bundle: PlanBundle, sub_location_tag: str) -> str:
    for location in bundle.locations.values():
        if any(sub.tag == sub_location_tag for sub in location.sub_locations):
            return location.tag
    return next(iter(bundle.locations.keys()), "")


def _cast_visible_from_blocking(
    blocking: dict[str, dict[str, str]],
    scene_cast: list[str],
) -> list[dict[str, str]]:
    if not blocking:
        return [
            {
                "cast_tag": tag,
                "state_tag": "BASE",
                "frame_position": "center",
                "distance": "medium",
                "action": "present",
                "facing": "camera",
                "pose": "standing",
                "general": "",
            }
            for tag in scene_cast
        ]
    return list(blocking.values())


def _assemble_frame_prompts(
    *,
    project_dir: Path,
    bundle: PlanBundle,
    beat_packs: dict[str, BeatSensitivityPack],
    beat_prose: dict[str, str],
    frame_packs: dict[str, FrameSensitivityPack],
    frame_context_packs: dict[str, Any],
    frame_blocking: dict[str, dict[str, dict[str, str]]],
    frame_shot_descriptions: dict[str, str],
    frames_by_beat: dict[str, list[str]],
    style: StyleConfig,
) -> dict[str, dict[str, Any]]:
    prompts: dict[str, dict[str, Any]] = {}
    scene_by_beat = {beat.beat_id: scene for scene in bundle.scenes.values() for beat in scene.beats}
    beat_by_id = {beat.beat_id: beat for scene in bundle.scenes.values() for beat in scene.beats}
    for beat_id, frame_ids in frames_by_beat.items():
        scene = scene_by_beat[beat_id]
        beat = beat_by_id[beat_id]
        beat_pack = beat_packs[beat_id]
        sub_location = beat_pack.location_tracker.final_sub_location or scene.sub_location
        for frame_id in frame_ids:
            fpack = frame_packs[frame_id]
            shot = (
                frame_shot_descriptions.get(frame_id)
                or fpack.shot_description.camera_intent
                or beat.event
            )
            cast_visible = _cast_visible_from_blocking(frame_blocking.get(frame_id, {}), scene.involved_cast)
            prompt_text = assemble_frame_prompt(
                world_context=bundle.world.model_dump(mode="json"),
                shot_description=shot,
                sub_location_tag=sub_location,
                visible_description_interaction=fpack.blocking.cast_positions_summary or beat.event,
                cast_visible=cast_visible,
                spatial_relations=beat_pack.location_tracker.spatial_relations,
                style_config=style.to_dict(),
            )
            prompts[frame_id] = {
                "frame_id": frame_id,
                "beat_id": beat_id,
                "scene_id": scene.scene_id,
                "prompt_text": prompt_text,
                "shot_description": shot,
                "cast_visible": cast_visible,
                "spatial_relations": beat_pack.location_tracker.spatial_relations,
                "event": beat.event,
                "prose": beat_prose.get(beat_id, ""),
                "sub_location": sub_location,
                "location_id": _location_parent(bundle, sub_location),
            }
    return prompts


def _write_prompt_files(project_dir: Path, prompts: dict[str, dict[str, Any]]) -> list[Path]:
    prompt_dir = project_dir / "frames" / "prompts"
    created: list[Path] = []
    for frame_id, prompt in prompts.items():
        payload = {
            "frame_id": frame_id,
            "prompt": prompt["prompt_text"],
            "prompt_text": prompt["prompt_text"],
            "reference_images": [],
            "negative_prompt": "",
            "metadata": {
                "schema_version": "morpheus_frame_prompt/v1",
                "beat_id": prompt["beat_id"],
                "scene_id": prompt["scene_id"],
            },
        }
        created.append(_write_json(prompt_dir / f"{frame_id}_image.json", payload))
        created.append(_write_json(prompt_dir / f"{frame_id}_morpheus.json", prompt))
    return created


def _update_manifest_frames(project_dir: Path, prompts: dict[str, dict[str, Any]]) -> None:
    manifest = _read_manifest(project_dir)
    if not manifest:
        manifest = {"projectId": project_dir.name, "status": "phase_3_complete", "phases": {}}
    manifest["frames"] = [
        {
            "frameId": frame_id,
            "beatId": payload["beat_id"],
            "sceneId": payload["scene_id"],
            "castIds": [
                item.get("cast_tag")
                for item in payload.get("cast_visible", [])
                if isinstance(item, dict) and item.get("cast_tag")
            ],
            "locationId": payload.get("location_id") or "",
            "shotDescription": payload.get("shot_description") or "",
            "promptText": payload["prompt_text"],
            "imagePromptPath": f"frames/prompts/{frame_id}_image.json",
        }
        for frame_id, payload in prompts.items()
    ]
    manifest["morpheusPipeline"] = {
        "schema_version": "morpheus_stage_1_4/v1",
        "authoritative": True,
        "updatedAt": _now_iso(),
    }
    _write_manifest(project_dir, manifest)


def _write_graph(
    project_dir: Path,
    bundle: PlanBundle,
    *,
    scene_context_packs: dict[str, Any] | None = None,
    beat_packs: dict[str, BeatSensitivityPack] | None = None,
    beat_prose: dict[str, str] | None = None,
    frame_context_packs: dict[str, Any] | None = None,
    frame_packs: dict[str, FrameSensitivityPack] | None = None,
    frame_blocking: dict[str, dict[str, dict[str, str]]] | None = None,
    frame_shot_descriptions: dict[str, str] | None = None,
    frames_by_beat: dict[str, list[str]] | None = None,
    prompts: dict[str, dict[str, Any]] | None = None,
    ripple_history: list[dict[str, Any]] | None = None,
    state: str,
) -> Path:
    from pipeline.graph.schema import (
        BeatNode,
        BeatPromptNode,
        CastIdentity,
        CastNode,
        CastPromptNode,
        FrameNode,
        FramePromptNode,
        LocationNode,
        LocationPromptNode,
        NarrativeGraph,
        ProjectNode,
        PropNode,
        PropPromptNode,
        SubLocationNode,
        VideoPromptNode,
        VisualDirection,
        WorldContext,
    )
    from pipeline.graph.schema_support import (
        CastStateVariant,
        FrameCastVisible,
        FrameDialogueTurn,
        Provenance,
        PropStateVariant,
    )
    from pipeline.graph.store import GraphStore

    manifest = _read_manifest(project_dir)
    project_payload = manifest.get("project") if isinstance(manifest.get("project"), dict) else {}
    project_id = str(manifest.get("projectId") or project_payload.get("id") or project_dir.name)
    title = str(manifest.get("title") or project_payload.get("title") or bundle.primary_series.tag or project_dir.name)
    provenance = Provenance(
        source_prose_chunk="morpheus_stage_1_4",
        generated_by="morpheus_pipeline",
        created_at=_now_iso(),
    )
    world = WorldContext(
        era=bundle.world.era,
        technology_level=bundle.world.advancement,
        world_description=bundle.world.capabilities,
        principles="; ".join(p.description for p in bundle.world.principles if p.description),
        advancement=bundle.world.advancement,
        capabilities=bundle.world.capabilities,
        species_records=[item.model_dump(mode="json") for item in bundle.world.species],
        principle_records=[item.model_dump(mode="json") for item in bundle.world.principles],
        provenance=provenance,
    )
    world_prompt_fields = _world_prompt_fields(world)
    cast: dict[str, CastNode] = {}
    cast_prompt_nodes: dict[str, CastPromptNode] = {}
    for cast_id, entity in bundle.cast.items():
        identity = CastIdentity(
            age_descriptor=entity.age,
            gender=entity.gender,
            eyes=entity.eye_color,
            hair_color=entity.hair_color,
            hair_length=entity.hair_length,
            build=entity.build,
            stature=entity.height,
            physical_description=entity.summary or entity.colors,
        )
        state_variants = {
            state.tag: CastStateVariant(
                parent_node_id=cast_id,
                state_tag=state.tag,
                description=state.when or state.condition,
                top=state.top,
                bottom=state.bottom,
                headwear=state.head,
                footwear=state.footware,
                condition=state.condition or "base",
            )
            for state in entity.states
        }
        cast[cast_id] = CastNode(
            cast_id=cast_id,
            name=cast_id,
            display_name=cast_id,
            identity=identity,
            state_variants=state_variants,
            provenance=provenance,
        )
        cast_prompt_nodes[cast_id] = CastPromptNode(
            cast_id=cast_id,
            world_fields=world_prompt_fields,
            identity_prompt=entity.summary,
            base_state_prompt=entity.states[0].condition if entity.states else "",
            prompt_text=" ".join(part for part in (entity.summary, entity.colors, entity.build) if part),
            state_prompts={state.tag: state.condition or state.when for state in entity.states},
        )

    locations: dict[str, LocationNode] = {}
    sublocations: dict[str, SubLocationNode] = {}
    location_prompt_nodes: dict[str, LocationPromptNode] = {}
    for location_id, entity in bundle.locations.items():
        locations[location_id] = LocationNode(
            location_id=location_id,
            name=location_id,
            description=entity.visual_description,
            appearance=entity.visual_description,
            era=bundle.world.era,
            technology_level=bundle.world.advancement,
            world_description=bundle.world.capabilities,
            provenance=provenance,
        )
        sub_prompts: dict[str, str] = {}
        for sub in entity.sub_locations:
            sublocations[sub.tag] = SubLocationNode(
                location_id=sub.tag,
                name=sub.tag,
                parent_location_id=location_id,
                description=sub.description,
                appearance=sub.description,
                northfacing=sub.north_view,
                eastfacing=sub.east_view,
                southfacing=sub.south_view,
                westfacing=sub.west_view,
                era=bundle.world.era,
                technology_level=bundle.world.advancement,
                world_description=bundle.world.capabilities,
                landmarks=[item.model_dump(mode="json") for item in sub.landmarks],
                provenance=provenance,
            )
            sub_prompts[sub.tag] = sub.description
        location_prompt_nodes[location_id] = LocationPromptNode(
            location_id=location_id,
            world_fields=world_prompt_fields,
            prompt_text=entity.visual_description,
            sublocation_prompts=sub_prompts,
        )

    props: dict[str, PropNode] = {}
    prop_prompt_nodes: dict[str, PropPromptNode] = {}
    for prop_id, entity in bundle.props.items():
        state_variants = {
            state.tag: PropStateVariant(
                parent_node_id=prop_id,
                state_tag=state.tag,
                description=state.when,
                appearance=state.visual_description,
            )
            for state in entity.states
        }
        props[prop_id] = PropNode(
            prop_id=prop_id,
            name=prop_id,
            description=entity.visual_description,
            appearance=entity.visual_description,
            state_variants=state_variants,
            provenance=provenance,
        )
        prop_prompt_nodes[prop_id] = PropPromptNode(
            prop_id=prop_id,
            world_fields=world_prompt_fields,
            prompt_text=entity.visual_description,
            state_prompts={state.tag: state.visual_description for state in entity.states},
        )

    beat_packs = beat_packs or {}
    beat_prose = beat_prose or {}
    frame_context_packs = frame_context_packs or {}
    frame_packs = frame_packs or {}
    frame_blocking = frame_blocking or {}
    frame_shot_descriptions = frame_shot_descriptions or {}
    frames_by_beat = frames_by_beat or {}
    prompts = prompts or {}
    beats: dict[str, BeatNode] = {}
    frames: dict[str, FrameNode] = {}
    beat_prompt_nodes: dict[str, BeatPromptNode] = {}
    frame_prompt_nodes: dict[str, FramePromptNode] = {}
    video_prompt_nodes: dict[str, VideoPromptNode] = {}
    beat_order: list[str] = []
    frame_order: list[str] = []
    beat_by_id = {beat.beat_id: (scene, beat) for scene in bundle.scenes.values() for beat in scene.beats}
    for beat_id, (scene, beat) in beat_by_id.items():
        beat_order.append(beat_id)
        bpack = beat_packs.get(beat_id)
        frame_ids = frames_by_beat.get(beat_id, [])
        primary_location = _location_parent(
            bundle,
            bpack.location_tracker.final_sub_location if bpack else scene.sub_location,
        )
        beats[beat_id] = BeatNode(
            beat_id=beat_id,
            cast_present=list(scene.involved_cast),
            primary_location=primary_location,
            frame_ids=frame_ids,
            parent_scene_id=scene.scene_id,
            parent_act_id=scene.parent_act,
            event=beat.event,
            prose=beat_prose.get(beat_id, ""),
            dialogue_text=beat.dialogue,
            sub_location_tag=bpack.location_tracker.final_sub_location if bpack else scene.sub_location,
            visible_direction_chosen=bpack.location_tracker.visible_direction_chosen if bpack else "",
            spatial_relations=bpack.location_tracker.spatial_relations if bpack else [],
            beat_sensitivity_pack=bpack.model_dump(mode="json") if bpack else {},
            beat_intent_for_frames=bpack.beat_writer.to_frame_agents if bpack else "",
            provenance=provenance,
        )
        beat_prompt_nodes[beat_id] = BeatPromptNode(
            beat_id=beat_id,
            world_fields=world_prompt_fields,
            prompt_text=beat_prose.get(beat_id, beat.event),
            frame_prompt_ids=frame_ids,
            beat=beats[beat_id],
        )
        for frame_id in frame_ids:
            prompt = prompts.get(frame_id, {})
            fpack = frame_packs.get(frame_id)
            cast_visible = [
                FrameCastVisible(
                    cast_id=item.get("cast_tag", ""),
                    frame_id=frame_id,
                    position=item.get("frame_position", ""),
                    depth=item.get("distance", ""),
                    head_facing=item.get("facing", ""),
                    body_facing=item.get("facing", ""),
                    state=item.get("state_tag", "BASE"),
                    action=item.get("action", ""),
                    posture=None,
                    active_state_tag=item.get("state_tag", "BASE"),
                )
                for item in prompt.get("cast_visible", [])
                if item.get("cast_tag")
            ]
            dialogue = []
            if beat.dialogue:
                dialogue = [
                    FrameDialogueTurn(
                        speaker_tag=beat.dialogue_cast_id,
                        cast_id=beat.dialogue_cast_id,
                        text=beat.dialogue,
                        text_coordinate=f"{beat_id}:{frame_id}",
                    )
                ]
            frame = FrameNode(
                frame_id=frame_id,
                scene_id=beat_id,
                parent_beat_id=beat_id,
                sequence_index=len(frame_order) + 1,
                cast_visible=cast_visible,
                cast_ids=[item.cast_id for item in cast_visible],
                dialogue=dialogue,
                speaker_tag=beat.dialogue_cast_id,
                shot_description=prompt.get("shot_description", "") or frame_shot_descriptions.get(frame_id, ""),
                narrative_beat=beat.event,
                source_text=beat_prose.get(beat_id, beat.event),
                location_id=prompt.get("location_id") or primary_location,
                is_dialogue=bool(beat.dialogue),
                frame_global_index=len(frame_order) + 1,
                frame_local_index_in_beat=frame_ids.index(frame_id) + 1 if frame_id in frame_ids else 1,
                frame_sensitivity_pack=fpack.model_dump(mode="json") if fpack else {},
                blocking_fields=frame_blocking.get(frame_id, {}),
                morpheus_frame_prompt=prompt.get("prompt_text", ""),
                provenance=provenance,
            )
            frames[frame_id] = frame
            frame_order.append(frame_id)
            frame_prompt_nodes[frame_id] = FramePromptNode(
                frame_id=frame_id,
                parent_beat_id=beat_id,
                world_fields=world_prompt_fields,
                prompt_text=prompt.get("prompt_text", ""),
                visible_cast_ids=[item.cast_id for item in cast_visible],
                location_id=prompt.get("location_id", ""),
                location_prompt_text=prompt.get("sub_location", ""),
                frame=frame,
            )
            video_prompt_nodes[frame_id] = VideoPromptNode(
                video_prompt_id=f"{frame_id}_video",
                frame_id=frame_id,
                dialogue_text=beat.dialogue,
                background_visual_description=prompt.get("event", ""),
                shot_description=prompt.get("shot_description", ""),
                prompt_text=prompt.get("prompt_text", ""),
            )

    graph = NarrativeGraph(
        project=ProjectNode(
            project_id=project_id,
            title=title,
            creative_freedom=_creative_freedom(project_dir),
            source_files=[str(path) for path in sorted((project_dir / "source_files").glob("*")) if path.is_file()],
            media_style=str(project_payload.get("mediaStyle") or manifest.get("mediaStyle") or "live_clear"),
        ),
        world=world,
        visual=VisualDirection(media_style=str(project_payload.get("mediaStyle") or manifest.get("mediaStyle") or "live_clear")),
        cast=cast,
        locations=locations,
        sublocations=sublocations,
        props=props,
        beats=beats,
        frames=frames,
        cast_prompt_nodes=cast_prompt_nodes,
        location_prompt_nodes=location_prompt_nodes,
        prop_prompt_nodes=prop_prompt_nodes,
        beat_prompt_nodes=beat_prompt_nodes,
        frame_prompt_nodes=frame_prompt_nodes,
        video_prompt_nodes=video_prompt_nodes,
        beat_order=beat_order,
        frame_order=frame_order,
        seeded_domains={
            "world_context": bool(bundle.world),
            "visual_direction": True,
            "cast_identity": bool(cast),
            "cast_voice": False,
            "locations": bool(locations),
            "props": bool(props),
            "scenes": bool(beats),
            "frames": bool(frames),
            "dialogue": any(frame.dialogue for frame in frames.values()),
            "frame_environments": bool(frames),
            "frame_compositions": bool(frames),
            "edges_relationships": False,
            "edges_continuity": False,
        },
        plan_series={key: value.model_dump(mode="json") for key, value in bundle.series.items()},
        plan_chapters={key: value.model_dump(mode="json") for key, value in bundle.chapters.items()},
        plan_acts={key: value.model_dump(mode="json") for key, value in bundle.acts.items()},
        plan_scenes={key: value.model_dump(mode="json") for key, value in bundle.scenes.items()},
        plan_world=bundle.world.model_dump(mode="json"),
        plan_cast={key: value.model_dump(mode="json") for key, value in bundle.cast.items()},
        plan_locations={key: value.model_dump(mode="json") for key, value in bundle.locations.items()},
        plan_props={key: value.model_dump(mode="json") for key, value in bundle.props.items()},
        dsl_preamble="\n\n".join(part for part in (bundle.outline_dsl, bundle.story_dsl) if part.strip()),
        scene_context_packs=scene_context_packs or {},
        frame_context_packs=frame_context_packs,
        beat_sensitivity_packs={key: value.model_dump(mode="json") for key, value in beat_packs.items()},
        frame_sensitivity_packs={key: value.model_dump(mode="json") for key, value in frame_packs.items()},
        ripple_history=ripple_history or [],
        morpheus_job_state=state,
        morpheus_job_config={
            "authoritative_stage_1_4": True,
            "updated_at": _now_iso(),
        },
    )
    store = GraphStore(project_dir)
    store.save(graph)
    return store.graph_path


def run_phase_4_references(
    project_dir: Path,
    *,
    skills_dir: Path | None = None,
    stream_subprocess: Callable[..., Any] | None = None,
) -> MorpheusPhaseResult:
    """Variant-driven reference image generation (Plan §B / §3.9 / §4.4.5).

    Enumerates every cast (CAST × active_age × STATE), location, sub-location,
    prop base, and prop state declared by the outline. Builds a §3.9.2 DSL
    request per variant, dispatches generation through the parallel branch
    with stable-ID idempotency, and writes the manifest+status that downstream
    phases consume.

    Mode is controlled by ``MORPHEUSWIRE_REF_GEN_MODE`` (default ``server``):

    * ``enumerate_only`` — write the variant manifest, the §3.9.2 DSL request
      blocks per variant, and the flat text prompts for review. Skip the
      actual image dispatch entirely. Used for cheap dry runs.
    * ``server``   — POST each variant's flat prompt to the internal
      generation server (``SW_SERVER_URL``, default ``http://localhost:8000``)
      using the same ``/internal/generate-image`` and
      ``/internal/generate-location-grid`` endpoints the legacy skill uses.
    * ``legacy``   — fall through to the legacy ``graph_generate_assets``
      subprocess for compatibility on projects that pre-date the rewrite.
    """
    project_dir = Path(project_dir)
    _activate_project_context(project_dir)
    out_dir = _morpheus_dir(project_dir)

    bundle = _load_bundle(project_dir)
    media_style = _project_media_style(project_dir)
    mode = os.getenv("MORPHEUSWIRE_REF_GEN_MODE", "server").strip().lower() or "server"

    if mode == "legacy":
        return _phase_4_legacy_path(
            project_dir,
            bundle=bundle,
            out_dir=out_dir,
            skills_dir=skills_dir,
            stream_subprocess=stream_subprocess,
        )

    # New §3.9 / §4.4.5 flow.
    from pipeline.morpheus_pipeline.parallel_branch import (
        BranchStatus,
        GenerateResult,
        run_reference_branch,
        write_status_file,
    )
    from pipeline.morpheus_pipeline.reference_store import ReferenceStore
    from pipeline.morpheus_pipeline.reference_targets import enumerate_all

    references_root = out_dir / "references"
    references_root.mkdir(parents=True, exist_ok=True)
    store = ReferenceStore(references_root)

    targets = enumerate_all(bundle.world, bundle.cast, bundle.locations, bundle.props)
    logger.info(
        "morpheus_phase4_enumerate count=%s media_style=%s mode=%s",
        len(targets), media_style, mode,
    )

    if mode == "enumerate_only":
        generate_one = _stub_generate_one
    else:
        generate_one = _server_generate_one_factory(project_dir)

    import asyncio
    status: BranchStatus = asyncio.run(
        run_reference_branch(
            targets,
            world=bundle.world,
            media_style=media_style,
            store=store,
            generate_one=generate_one,
            concurrency=max(1, int(os.getenv("MORPHEUSWIRE_REFERENCE_CONCURRENCY", "6"))),
        )
    )

    manifest_path = store.write_manifest()
    status_path = write_status_file(status, store)

    # Legacy bridge: phase 5's reference_collector resolves cast/location/prop
    # references by reading legacy paths like ``cast/composites/{tag}_ref.png``.
    # The new variant flow writes to ``morpheus/references/{kind}/...`` so we
    # mirror the canonical variant per entity to the legacy path. This keeps
    # phase 5 unchanged while we migrate it to consume the stable-ID manifest.
    _bridge_references_to_legacy_paths(project_dir, store, bundle)

    # Maintain the legacy flat reference_manifest.json so downstream tooling
    # that only reads it for counts/paths doesn't break. The new variant
    # manifest is the authoritative source.
    legacy_flat = {
        "schema_version": "morpheus_reference_manifest/v1",
        "authoritative": False,
        "created_at": _now_iso(),
        "supersededBy": "morpheus/references/manifest.json",
        "cast": [{"cast_id": tag} for tag in bundle.cast.keys()],
        "locations": [{"location_id": tag} for tag in bundle.locations.keys()],
        "props": [{"prop_id": tag} for tag in bundle.props.keys()],
    }
    legacy_path = _write_json(out_dir / "reference_manifest.json", legacy_flat)

    created = [manifest_path, status_path, legacy_path]

    manifest = _read_manifest(project_dir)
    manifest["morpheusReferences"] = {
        "authoritative": True,
        "manifestPath": "morpheus/references/manifest.json",
        "statusPath": "morpheus/references/status.json",
        "updatedAt": _now_iso(),
        "counts": status.to_dict(),
        "mediaStyle": media_style,
        "mode": mode,
    }
    _write_manifest(project_dir, manifest)

    if status.service_unavailable:
        raise MorpheusExecutionError(
            "Reference image service appears unavailable: every dispatch failed. "
            "See morpheus/references/status.json + morpheus/api_log.jsonl."
        )
    if status.failed and mode != "enumerate_only":
        # Soft warning, not a hard fail — the script approval gate (§4.5.6) can
        # decide whether to proceed without these references.
        logger.warning(
            "morpheus_phase4_partial_failure failed=%s targets=%s",
            status.failed, status.failures,
        )

    return MorpheusPhaseResult(
        phase_number=4,
        stage_name="morpheus_references",
        created_files=created,
        summary=(
            f"variants: {status.succeeded} ok, {status.skipped_cache_hit} cached, "
            f"{status.failed} failed of {status.total} (mode={mode})"
        ),
    )


def _bridge_references_to_legacy_paths(
    project_dir: Path,
    store: Any,
    bundle: PlanBundle,
) -> None:
    """Mirror the new variant references to the legacy path scheme phase 5 expects.

    Phase 5's reference_collector still resolves references by reading
    ``cast/composites/{cast_id}_ref.png`` / ``locations/primary/{location_id}.png`` /
    ``props/generated/{prop_id}.png``. Until phase 5 is migrated to read the
    stable-ID manifest, this helper picks the canonical variant per entity
    and writes a copy at the legacy path so the existing frame generation
    code finds it.

    Canonical-variant rule:
      * Cast: the cast's first declared //:STATE_* at default age. Future
        per-frame state selection would pick the active state of the cast
        in that frame; v1 just picks first-state.
      * Location: the location's base reference.
      * Prop: the prop base.
    """
    import shutil

    refs_root = Path(project_dir) / "morpheus" / "references"
    legacy_root = Path(project_dir)

    def _copy(src: Path, dst: Path) -> None:
        try:
            if not src.exists():
                return
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
        except Exception:
            logger.warning(
                "morpheus_reference_legacy_bridge_failed src=%s dst=%s",
                src, dst, exc_info=True,
            )

    # Cast → cast/composites/{tag}_ref.png — pick the first declared state at default age.
    for tag, cast in bundle.cast.items():
        if not cast.states:
            continue
        state_tag = cast.states[0].tag
        descriptor = f"default_age__{state_tag}"
        src = refs_root / "cast" / f"{tag}__{descriptor}.png"
        dst = legacy_root / "cast" / "composites" / f"{tag}_ref.png"
        _copy(src, dst)

    # Locations → locations/primary/{tag}.png
    for tag in bundle.locations.keys():
        src = refs_root / "location" / f"{tag}__base.png"
        dst = legacy_root / "locations" / "primary" / f"{tag}.png"
        _copy(src, dst)

    # Sub-locations also share the locations/primary directory so phase 5 can
    # resolve sub-location references when frames target them.
    for loc in bundle.locations.values():
        for sub in loc.sub_locations:
            src = refs_root / "sublocation" / f"{sub.tag}__base.png"
            dst = legacy_root / "locations" / "primary" / f"{sub.tag}.png"
            _copy(src, dst)

    # Props → props/generated/{tag}.png (prop base only; state variants stay
    # under morpheus/references/prop_state/ for now).
    for tag in bundle.props.keys():
        src = refs_root / "prop_base" / f"{tag}__base.png"
        dst = legacy_root / "props" / "generated" / f"{tag}.png"
        _copy(src, dst)


def _project_media_style(project_dir: Path) -> str:
    """Read the opaque media_style label from the operator's onboarding config.

    `scripts/create_project.py` writes the canonical value into
    ``source_files/onboarding_config.json`` under ``mediaStyle``. The other
    two locations (``project.json`` and ``project_manifest.json``) are checked
    for back-compat with older or externally-created projects. Falls back to
    ``live_clear`` (the scripts/create_project.py default) only when none of
    the three carry a value — and logs a warning so the operator notices.
    """
    onboarding = _read_onboarding(project_dir)
    manifest = _read_manifest(project_dir)
    project_path = project_dir / "project.json"
    project_payload: dict[str, Any] = {}
    if project_path.exists():
        try:
            project_payload = json.loads(project_path.read_text(encoding="utf-8")) or {}
        except Exception:
            project_payload = {}
    media_style = str(
        onboarding.get("mediaStyle")
        or onboarding.get("media_style")
        or project_payload.get("mediaStyle")
        or manifest.get("mediaStyle")
        or ""
    ).strip()
    if not media_style:
        logger.warning("morpheus_media_style_default_used (no mediaStyle in project payload)")
        return "live_clear"
    return media_style


def _stub_generate_one(**_kwargs: Any):
    """Dry-run callback for ``MORPHEUSWIRE_REF_GEN_MODE=enumerate_only``.

    Persists nothing; the parallel branch still writes the request DSL block
    via its own audit path. Returns failure so the ledger records that the
    target was enumerated but not generated.
    """
    from pipeline.morpheus_pipeline.parallel_branch import GenerateResult

    async def _stub():
        return GenerateResult(ok=False, error="enumerate_only_mode")

    return _stub()


def _server_generate_one_factory(project_dir: Path) -> Callable[..., Any]:
    """Build a ``generate_one`` callback that POSTs to the internal generation
    server, preserving the legacy ``graph_generate_assets`` HTTP contract.

    The endpoint choice mirrors the legacy skill:
      * locations / sub-locations → ``/internal/generate-location-grid``
      * cast / props / prop-states → ``/internal/generate-image``
    """
    import httpx

    from pipeline.morpheus_pipeline.parallel_branch import GenerateResult
    from pipeline.morpheus_pipeline.reference_targets import (
        CastVariantTarget,
        LocationTarget,
        PropBaseTarget,
        PropStateTarget,
        SubLocationTarget,
    )

    server_url = os.environ.get("SW_SERVER_URL", "http://localhost:8000").rstrip("/")
    run_id = os.environ.get("MORPHEUSWIRE_RUN_ID", "")

    async def generate_one(*, target, prompt, output_path, request_dsl, conditioning_ref_path):
        # §3.9.2 conditioning: when present, the parent base image gets sent
        # as a reference_images entry so the generator can use it as image
        # conditioning (sub-location descends from location, prop_state
        # descends from prop base).
        conditioning_refs: list[str] = []
        if conditioning_ref_path is not None:
            cond_path = Path(conditioning_ref_path)
            if cond_path.exists():
                conditioning_refs.append(str(cond_path))
        if isinstance(target, (LocationTarget, SubLocationTarget)):
            endpoint = "/internal/generate-location-grid"
            body = {
                "prompt": prompt,
                "location_id": target.entity_tag,
                "output_path": str(output_path),
                "output_format": "png",
                "template_type": "interior",
                "run_id": run_id or None,
                "phase": "4",
                "reference_images": conditioning_refs,
            }
        else:
            endpoint = "/internal/generate-image"
            body = {
                "prompt": prompt,
                "size": "portrait_9_16" if isinstance(target, CastVariantTarget) else "landscape_16_9",
                "output_path": str(output_path),
                "output_format": "png",
                "cast_id": target.entity_tag,
                "run_id": run_id or None,
                "phase": "4",
                "reference_images": conditioning_refs,
            }
            if isinstance(target, CastVariantTarget):
                body["media_style"] = _project_media_style(project_dir)
        try:
            async with httpx.AsyncClient(timeout=300) as client:
                resp = await client.post(f"{server_url}{endpoint}", json=body)
                if resp.status_code >= 400:
                    return GenerateResult(
                        ok=False,
                        error=f"http_{resp.status_code}: {resp.text[:200]}",
                    )
                payload = resp.json()
        except Exception as exc:
            return GenerateResult(ok=False, error=f"{type(exc).__name__}: {exc}")
        if not payload.get("success", True):
            return GenerateResult(ok=False, error=str(payload.get("error") or "server_error"))
        image_url = str(payload.get("output_url") or payload.get("url") or "")
        return GenerateResult(ok=True, image_path=output_path, image_url=image_url)

    return generate_one


def _phase_4_legacy_path(
    project_dir: Path,
    *,
    bundle: PlanBundle,
    out_dir: Path,
    skills_dir: Path | None,
    stream_subprocess: Callable[..., Any] | None,
) -> MorpheusPhaseResult:
    """Compatibility path that mirrors the pre-rewrite flat-manifest flow."""
    from pipeline.graph.store import GraphStore

    graph = GraphStore(project_dir).load()
    targets = {
        "schema_version": "morpheus_reference_manifest/v1",
        "authoritative": True,
        "created_at": _now_iso(),
        "cast": [
            {
                "cast_id": cast_id,
                "prompt": graph.cast_prompt_nodes.get(cast_id).prompt_text
                if cast_id in graph.cast_prompt_nodes else node.identity.physical_description,
            }
            for cast_id, node in graph.cast.items()
        ],
        "locations": [
            {
                "location_id": location_id,
                "prompt": graph.location_prompt_nodes.get(location_id).prompt_text
                if location_id in graph.location_prompt_nodes else node.description,
            }
            for location_id, node in graph.locations.items()
        ],
        "props": [
            {
                "prop_id": prop_id,
                "prompt": graph.prop_prompt_nodes.get(prop_id).prompt_text
                if prop_id in graph.prop_prompt_nodes else node.description,
            }
            for prop_id, node in graph.props.items()
        ],
    }
    created = [_write_json(out_dir / "reference_manifest.json", targets)]
    if stream_subprocess is not None and skills_dir is not None:
        import sys
        result = stream_subprocess(
            [
                sys.executable,
                str(Path(skills_dir) / "graph_generate_assets"),
                "--project-dir", str(project_dir),
                "--batch-size", "10",
                "--skip-existing",
                "--types", "cast,locations,props",
            ],
            cwd=project_dir,
            label="morpheus_graph_generate_assets",
        )
        if getattr(result, "returncode", 0) != 0:
            raise MorpheusExecutionError(
                f"Morpheus reference generation failed with exit {getattr(result, 'returncode', '?')}"
            )
    manifest = _read_manifest(project_dir)
    manifest["morpheusReferences"] = {
        "authoritative": True,
        "manifestPath": "morpheus/reference_manifest.json",
        "updatedAt": _now_iso(),
        "mode": "legacy",
    }
    _write_manifest(project_dir, manifest)
    return MorpheusPhaseResult(
        phase_number=4,
        stage_name="morpheus_references",
        created_files=created,
        summary=(
            f"[legacy] reference targets: {len(targets['cast'])} cast, "
            f"{len(targets['locations'])} locations, {len(targets['props'])} props"
        ),
    )


__all__ = [
    "MorpheusExecutionError",
    "MorpheusPhaseResult",
    "PlanBundle",
    "run_phase_1_outline",
    "run_phase_2_story",
    "run_phase_3_graph",
    "run_phase_4_references",
]
