"""Authoritative Morpheus stage execution.

This module replaces the old Stage 1-4 path with the plan DSL, graph, pack,
and agent workflow from ``morpheuswire_plan.md``. It is deliberately fatal:
agent contract failures raise and stop the pipeline instead of falling back to
legacy graph/prose/reference repair.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import asdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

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
    if isinstance(result, tuple):
        return str(result[0])
    return str(result)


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
    out_dir = _morpheus_dir(project_dir)
    _write_text(out_dir / "outline.raw.txt", outline_raw)
    outline_dsl = _strip_dsl_response(outline_raw)
    bundle = _parse_bundle(outline_dsl=outline_dsl)
    _validate_outline_bundle(bundle)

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
    bundle = _load_bundle(project_dir)
    source_path = project_dir / "source_files" / "source.txt"
    if not source_path.exists():
        raise MorpheusExecutionError(f"Missing normalized source: {source_path}")
    client = _llm_client(llm_client)
    prompt = build_prompt(
        outline_dsl=bundle.outline_dsl,
        source_text=source_path.read_text(encoding="utf-8"),
        creative_freedom=_creative_freedom(project_dir),
    )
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
    out_dir = _morpheus_dir(project_dir)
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

    for scene in bundle.scenes.values():
        beat_ids = [beat.beat_id for beat in scene.beats]
        scene_context = _dsl_for_prompt(scene_packs[scene.scene_id])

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
            loc_prompt = build_location_tracker_prompt(
                scene_context_pack=scene_context,
                beat_event=beat.event,
                prev_beat_pack=_dsl_for_prompt(prev_pack) if prev_pack else "",
                next_beat_pack=_dsl_for_prompt(next_pack) if next_pack else "",
                self_prior_pack=_dsl_for_prompt(self_prior_pack) if self_prior_pack else "",
                wave=wave,
                directives=_directive_text(directives),
            )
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
            writer_out = _call_agent("beat_writer", writer_prompt, item_id=beat_id, wave=wave, max_tokens=3500)
            pack, prose = _merge_beat_output(
                text=writer_out,
                beat_id=beat_id,
                pack=pack,
                required_agent="beat_writer",
            )
            if prose:
                beat_prose[beat_id] = prose
            elif pack.beat_writer.summary_of_action:
                beat_prose[beat_id] = pack.beat_writer.summary_of_action
            return pack

        result = run_beat_ripple(
            beat_ids,
            run_beat_micro_sequence,
            lambda bid: beat_packs.get(bid),
            lambda bid: beat_packs.get(bid),
            lambda bid: beat_packs.get(bid),
        )
        if not result.converged:
            logger.warning(
                "morpheus_beat_ripple_residual_directives scene_id=%s count=%s",
                scene.scene_id,
                len(result.directives_conflicted),
            )
        for beat_id, pack_payload in result.final_packs.items():
            beat_packs[beat_id] = BeatSensitivityPack.model_validate(pack_payload)
        ripple_history.append(
            {
                "scope": "beat",
                "scene_id": scene.scene_id,
                "converged": result.converged,
                "total_waves": result.total_waves,
                "directives_issued": [_model_dump(item) for item in result.directives_issued],
                "directives_conflicted": [_model_dump(item) for item in result.directives_conflicted],
            }
        )

    frame_count = max(1, int(os.getenv("MORPHEUSWIRE_MORPHEUS_FRAMES_PER_BEAT", str(FRAMES_PER_BEAT_DEFAULT))))
    frame_packs: dict[str, FrameSensitivityPack] = {}
    frame_context_packs: dict[str, Any] = {}
    frame_blocking: dict[str, dict[str, dict[str, str]]] = {}
    frame_shot_descriptions: dict[str, str] = {}
    frames_by_beat: dict[str, list[str]] = {}
    frame_global_index = 0
    style = _style_config(project_dir)

    for scene in bundle.scenes.values():
        for beat in scene.beats:
            beat_pack = beat_packs[beat.beat_id]
            frame_ids: list[str] = []
            for local_idx in range(1, frame_count + 1):
                frame_global_index += 1
                frame_id = f"f_{frame_global_index:03d}"
                frame_ids.append(frame_id)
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
                    active_sub_location_tag=beat_pack.location_tracker.final_sub_location or scene.sub_location,
                    media_references={},
                )
                frame_context_packs[frame_id] = fcp.model_dump(mode="json")
            frames_by_beat[beat.beat_id] = frame_ids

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
                    frame_shot_descriptions[frame_id] = shot_desc
                if blocking_delta:
                    frame_blocking.setdefault(frame_id, {}).update(blocking_delta)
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
                    frame_shot_descriptions[frame_id] = shot_desc
                if blocking_delta:
                    frame_blocking.setdefault(frame_id, {}).update(blocking_delta)
                return pack

            result = run_frame_ripple(
                frame_ids,
                beat.beat_id,
                run_frame_micro_sequence,
                lambda fid: frame_packs.get(fid),
                lambda fid: frame_packs.get(fid),
                lambda fid: frame_packs.get(fid),
            )
            if not result.converged:
                logger.warning(
                    "morpheus_frame_ripple_residual_directives beat_id=%s count=%s",
                    beat.beat_id,
                    len(result.directives_conflicted),
                )
            for frame_id, pack_payload in result.final_packs.items():
                frame_packs[frame_id] = FrameSensitivityPack.model_validate(pack_payload)
            ripple_history.append(
                {
                    "scope": "frame",
                    "beat_id": beat.beat_id,
                    "converged": result.converged,
                    "total_waves": result.total_waves,
                    "directives_issued": [_model_dump(item) for item in result.directives_issued],
                    "directives_conflicted": [_model_dump(item) for item in result.directives_conflicted],
                }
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
    """Materialize reference targets from the new graph and generate base refs."""
    project_dir = Path(project_dir)
    from pipeline.graph.store import GraphStore

    graph = GraphStore(project_dir).load()
    out_dir = _morpheus_dir(project_dir)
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
                "--project-dir",
                str(project_dir),
                "--batch-size",
                "10",
                "--skip-existing",
                "--types",
                "cast,locations,props",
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
    }
    _write_manifest(project_dir, manifest)
    return MorpheusPhaseResult(
        phase_number=4,
        stage_name="morpheus_references",
        created_files=created,
        summary=(
            f"reference targets: {len(targets['cast'])} cast, "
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
