"""Deterministic Scene Pack artifact builder.

Scene Packs make each skeleton scene independently consumable by Stage 2 writers.
They are derived from ``creative_output/outline_skeleton.md`` without LLM calls.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pipeline.graph.parser import _attach_staging_plans, _extract_scene_map
from core.morpheuswire_contracts import normalize_frame_budget


def _model_to_json(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return {str(k): _model_to_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_model_to_json(item) for item in value]
    return value


def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp_path.replace(path)
    return path


def _read_frame_budget(project_dir: Path) -> int | None:
    config_path = project_dir / "source_files" / "onboarding_config.json"
    if not config_path.exists():
        return None
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    try:
        return normalize_frame_budget(config.get("frameBudget", config.get("frame_budget", "auto")))
    except Exception:
        return None


def _scene_map_budget(project_dir: Path) -> dict[int, int]:
    scene_map_path = project_dir / "source_files" / "scene_map.json"
    if not scene_map_path.exists():
        return {}
    try:
        payload = json.loads(scene_map_path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    scenes = payload.get("scenes")
    if not isinstance(scenes, list):
        return {}
    budget_by_scene: dict[int, int] = {}
    for item in scenes:
        if not isinstance(item, dict):
            continue
        try:
            scene_number = int(item.get("scene_number") or 0)
        except (TypeError, ValueError):
            continue
        raw_budget = item.get("frame_budget") or item.get("frameBudget") or item.get("allocated_frames")
        try:
            budget = int(raw_budget)
        except (TypeError, ValueError):
            continue
        if scene_number > 0 and budget > 0:
            budget_by_scene[scene_number] = budget
    return budget_by_scene


def _allocated_budget(scene_number: int, scene_count: int, total_budget: int | None, explicit: dict[int, int]) -> int | None:
    """Return one scene's share without ever exceeding the project budget.

    Explicit scene-map values are treated as weights, not unchecked absolute
    allocations.  This keeps their relative emphasis while allowing zero-frame
    coverage beats when the project budget is smaller than the scene count.
    """

    if scene_count <= 0:
        return None
    if total_budget is None:
        return explicit.get(scene_number)

    total = max(0, int(total_budget))
    weights = [max(1, int(explicit.get(index, 1))) for index in range(1, scene_count + 1)]
    weight_total = sum(weights)
    raw = [total * weight / weight_total for weight in weights]
    allocated = [int(value) for value in raw]
    leftover = total - sum(allocated)
    order = sorted(
        range(scene_count),
        key=lambda index: (raw[index] - allocated[index], weights[index], -index),
        reverse=True,
    )
    for index in order[:leftover]:
        allocated[index] += 1
    if not 1 <= scene_number <= scene_count:
        return 0
    return allocated[scene_number - 1]


def _extract_dialogue_by_scene(skeleton_text: str) -> dict[str, dict[str, list[str]]]:
    dialogue_by_scene: dict[str, dict[str, list[str]]] = {}
    current_scene = ""
    for raw_line in skeleton_text.splitlines():
        line = raw_line.strip()
        scene_match = re.match(r"^///(?:BEAT|SCENE):\s*(.+)$", line)
        if scene_match:
            id_match = re.search(r"(?:^|\|)\s*id=([^|]+)", scene_match.group(1))
            current_scene = id_match.group(1).strip() if id_match else ""
            continue
        dlg_match = re.match(r"^///DLG:\s*(.+)$", line)
        if dlg_match and current_scene:
            payload = dlg_match.group(1).strip()
            speaker = "unknown"
            gist = payload
            speaker_match = re.search(r"(?:^|\|)\s*speaker=([^|]+)", payload)
            gist_match = re.search(r"(?:^|\|)\s*(?:gist|line|text)=([^|]+)", payload)
            if speaker_match:
                speaker = speaker_match.group(1).strip()
            elif ":" in payload:
                speaker, _, gist = payload.partition(":")
                speaker = speaker.strip() or "unknown"
                gist = gist.strip()
            if gist_match:
                gist = gist_match.group(1).strip()
            dialogue_by_scene.setdefault(current_scene, {}).setdefault(speaker, []).append(gist)
    return dialogue_by_scene


def _extract_scene_summary(skeleton_text: str, scene_id: str) -> str:
    pattern = re.compile(
        rf"^///(?:BEAT|SCENE):\s*.*\bid={re.escape(scene_id)}\b.*$",
        re.MULTILINE,
    )
    match = pattern.search(skeleton_text)
    if not match:
        return ""
    start = match.end()
    next_match = re.search(r"^///(?:BEAT|SCENE):\s", skeleton_text[start:], flags=re.MULTILINE)
    end = start + next_match.start() if next_match else len(skeleton_text)
    block = skeleton_text[start:end]
    lines: list[str] = []
    for line in block.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("///") or stripped.startswith("|"):
            continue
        lines.append(stripped)
        if len(" ".join(lines)) > 900:
            break
    return "\n".join(lines).strip()


def _position_block_plan() -> dict[str, Any]:
    """Static schema needs handed to Phase 2 writers with every scene pack."""
    return {
        "framing_sequence": [
            {"tier": "beginning", "staging_beat": "start"},
            {"tier": "mid", "staging_beat": "mid"},
            {"tier": "end", "staging_beat": "end"},
        ],
        "cast_position_block": {
            "token_template": "///cast{tag}_base/variant-state_center-frame_face-right_head-turned-right_looking-at-book",
            "required_fields": [
                "cast_id",
                "active_state_tag",
                "screen_position",
                "facing_direction",
                "head_direction",
                "looking_at",
                "action",
            ],
            "questions": [
                "What is this cast state?",
                "Where is this cast in frame position?",
                "Where is this cast body turned direction?",
                "Where is this cast head facing?",
                "What is this cast doing?",
            ],
        },
        "prop_position_block": {
            "token_template": "///prop_book_center-frame_to-cast-right_open-page",
            "required_fields": [
                "prop_id",
                "screen_position",
                "relational_position_to_cast",
                "state_action_form",
            ],
            "questions": [
                "Where is this prop in frame position?",
                "Where is this prop relative to cast?",
                "What state/action/form is this prop in?",
            ],
        },
        "location_position_block": {
            "token_template": "///location_library_East-View_Large-bookshelf_Populated-with-students",
            "required_fields": [
                "location_id",
                "camera_view_direction",
                "visible_background",
                "state",
                "location_name",
            ],
            "questions": [
                "Which direction is the camera facing?",
                "What background features are visible?",
                "What state is the location in?",
                "What is the location name?",
            ],
        },
    }


def build_scene_packs(project_dir: str | Path) -> dict[str, str]:
    """Build Scene Pack JSON artifacts for every beat in the skeleton."""
    base = Path(project_dir)
    skeleton_path = base / "creative_output" / "outline_skeleton.md"
    if not skeleton_path.exists():
        raise FileNotFoundError(f"outline_skeleton.md not found: {skeleton_path}")

    skeleton_text = skeleton_path.read_text(encoding="utf-8")
    warnings: list[str] = []
    scenes, scene_order = _extract_scene_map(skeleton_text, warnings)
    _attach_staging_plans(skeleton_text, scenes, warnings)

    total_budget = _read_frame_budget(base)
    explicit_budget = _scene_map_budget(base)
    dialogue_by_scene = _extract_dialogue_by_scene(skeleton_text)
    scene_count = len(scene_order)
    written: dict[str, str] = {}

    for scene_id in scene_order:
        scene = scenes[scene_id]
        beat_id = scene.beat_id
        scene_number = int(scene.scene_number or 0)
        scene_dir = base / "scene_packs" / f"scene_{scene_number:02d}"
        frame_budget = _allocated_budget(scene_number, scene_count, total_budget, explicit_budget)
        framing_tiers = {
            "beginning": "start",
            "mid": "mid",
            "end": "end",
        }
        contract = {
            "beat_id": beat_id,
            "scene_id": beat_id,
            "scene_number": scene_number,
            "title": scene.title,
            "frame_budget": frame_budget,
            "time_of_day": getattr(scene.time_of_day, "value", scene.time_of_day),
            "location_id": scene.location_id,
            "cast_present": list(scene.cast_present),
            "props_present": list(scene.props_present),
            "mood_keywords": list(scene.mood_keywords),
            "pacing": scene.pacing,
            "framing_tiers": framing_tiers,
            "position_block_plan": _position_block_plan(),
        }
        staging = {
            "beat_id": beat_id,
            "scene_id": beat_id,
            "beats": _model_to_json(scene.staging_plan),
        }
        summary = {
            "beat_id": beat_id,
            "scene_id": beat_id,
            "scene_number": scene_number,
            "summary": _extract_scene_summary(skeleton_text, beat_id),
            "warnings": warnings,
        }
        dialogue = dialogue_by_scene.get(beat_id, {})

        _write_json(scene_dir / "scene_contract.json", contract)
        _write_json(scene_dir / "staging_sequence.json", staging)
        _write_json(scene_dir / "summary.json", summary)
        _write_json(scene_dir / "dialogue_by_speaker.json", dialogue)
        written[beat_id] = scene_dir.relative_to(base).as_posix()

    manifest = {
        "scene_count": scene_count,
        "beat_order": scene_order,
        "scene_order": scene_order,
        "scene_packs": written,
        "warnings": warnings,
    }
    _write_json(base / "scene_packs" / "manifest.json", manifest)
    return written


__all__ = ["build_scene_packs"]
