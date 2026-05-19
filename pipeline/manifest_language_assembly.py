"""Creative-output assembly and legacy parity-repair helpers."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Callable


LogFn = Callable[[str], None]

_MARKER_LINE_RE = re.compile(
    r"^///\s+(?!CAST:|LOCATION:|LOCATION_DIR:|PROP:|BEAT:|BEAT_STAGING:|SCENE:|SCENE_STAGING:|DLG:|"
    r"ADDITION_JUSTIFICATION:|FRAME_CONTRACT:|CONTRACT:|SENSITIVITY:)(.+)$"
)
_FRAME_CONTRACT_HEADER_RE = re.compile(r"^///FRAME_CONTRACT:\s*(.*)$")
_SCENE_TAG_RE = re.compile(r"^///(?:BEAT|SCENE):\s*(.+)$")
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

# Required FRAME_CONTRACT keys per quality_gate_phase_2's contract.
# Mirror exactly so repair cannot pass locally while the quality gate fails.
_REQUIRED_CONTRACT_KEYS: tuple[str, ...] = (
    "action_summary",
    "video_optimized_prompt_block",
    "suggested_duration",
    "visual_flow_element",
    "emotional_arc",
    "shot_description",
    "lighting",
    "background_visual_description",
    "sfx_description",
    "atmospheric_sound_description",
    "dialogue.coverage",
)

_CONTRACT_KEY_DEFAULTS: dict[str, str] = {
    "action_summary": "scene beat continues",
    "video_optimized_prompt_block": "subject in scene; ambient lighting; neutral mood",
    "suggested_duration": "4",
    "visual_flow_element": "motion",
    "emotional_arc": "static",
    "shot_description": "medium static frame; beat continuation",
    "lighting": "ambient soft neutral light",
    "background_visual_description": "scene location; near, mid, far depth",
    "sfx_description": "steady location room tone",
    "atmospheric_sound_description": "quiet diegetic ambience",
    "dialogue.coverage": "none",
}


def _safe_log(log_fn: LogFn | None, message: str) -> None:
    if log_fn is None:
        return
    try:
        log_fn(message)
    except Exception:
        return


def assemble_creative_output_from_drafts(
    project_dir: Path,
    scene_numbers: list[int],
    *,
    log_warn: LogFn | None = None,
    log_fn: LogFn | None = None,
) -> Path:
    creative_dir = project_dir / "creative_output"
    scenes_dir = creative_dir / "scenes"
    output_path = creative_dir / "creative_output.md"
    skeleton_path = creative_dir / "outline_skeleton.md"
    creative_dir.mkdir(parents=True, exist_ok=True)

    scene_tags_by_number: dict[int, str] = {}
    if skeleton_path.exists():
        skeleton_text = skeleton_path.read_text(encoding="utf-8", errors="replace")
        for match in re.finditer(r"^///(?:BEAT|SCENE):\s*.+$", skeleton_text, flags=re.MULTILINE):
            tag = match.group(0).strip()
            id_match = re.search(r"\bid\s*=\s*scene_?0*(\d+)\b", tag, flags=re.IGNORECASE)
            if id_match:
                scene_tags_by_number[int(id_match.group(1))] = tag

    assembled_parts: list[str] = []
    missing: list[int] = []
    for scene_num in scene_numbers:
        draft_path = scenes_dir / f"scene_{scene_num:02d}_draft.md"
        if not draft_path.exists():
            missing.append(scene_num)
            continue
        text = draft_path.read_text(encoding="utf-8").strip()
        if text:
            # Some model responses encode newlines into one physical line. The
            # parser is line-oriented, so normalize these deterministic artifacts
            # during assembly rather than letting one scene consume the rest.
            text = text.replace("&#10;", "\n").replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n")
            text = re.sub(r"^\s*```(?:\w+)?\s*\n", "", text)
            text = re.sub(r"\n\s*```\s*$", "", text).strip()
            expected_scene_id = f"scene_{scene_num:02d}"
            has_expected_scene_tag = re.search(
                rf"^///(?:BEAT|SCENE):\s*.*\bid\s*=\s*{re.escape(expected_scene_id)}\b",
                text,
                flags=re.MULTILINE | re.IGNORECASE,
            )
            if not has_expected_scene_tag:
                scene_tag = scene_tags_by_number.get(scene_num) or f"///BEAT: id={expected_scene_id}"
                text = scene_tag + "\n\n" + text
            assembled_parts.append(text)

    if missing:
        raise FileNotFoundError(
            "Cannot assemble creative_output.md; missing scene draft(s): "
            + ", ".join(f"{num:02d}" for num in missing)
        )

    if not assembled_parts:
        raise ValueError("Cannot assemble creative_output.md; no scene draft content found")

    assembled_text = "\n\n".join(assembled_parts).strip() + "\n"

    try:
        assembled_text = repair_creative_output_parity(assembled_text, log_fn=log_fn)
    except Exception as repair_exc:
        _safe_log(
            log_warn,
            f"Phase 2 parity repair skipped: {type(repair_exc).__name__}: {repair_exc}",
        )

    tmp_path = output_path.with_suffix(".md.tmp")
    tmp_path.write_text(assembled_text, encoding="utf-8")
    os.replace(tmp_path, output_path)
    return output_path


def parse_marker_fields(marker_body: str) -> dict[str, str]:
    """Parse a parser frame marker into a key->value map."""
    fields: dict[str, str] = {}
    segments = marker_body.split("|") if "|" in marker_body else [marker_body]
    for seg in segments:
        seg = seg.strip()
        if not seg:
            continue
        if seg == "dlg":
            fields["dlg"] = "true"
            continue
        if ":" in seg:
            k, _, v = seg.partition(":")
            fields[k.strip()] = v.strip()
    return fields


def parse_scene_tag_fields(scene_body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for seg in scene_body.split("|"):
        seg = seg.strip()
        if "=" in seg:
            k, _, v = seg.partition("=")
            fields[k.strip()] = v.strip()
    return fields


def parse_marker_assignment_for_cast(raw: str, cast_id: str) -> str:
    for item in (raw or "").split(","):
        item = item.strip()
        if not item:
            continue
        if "=" in item:
            key, _, value = item.partition("=")
        elif ":" in item:
            key, _, value = item.partition(":")
        else:
            continue
        if key.strip() == cast_id:
            return value.strip()
    return ""


def stub_frame_contract_for_legacy(
    scene_id: str,
    scene_fields: dict[str, str],
    marker_fields: dict[str, str],
    local_frame: int,
) -> str:
    """Synthesize a FRAME_CONTRACT block from a marker."""
    cast_csv = marker_fields.get("cast", "")
    cast_list = [c.strip() for c in cast_csv.split(",") if c.strip()]
    n_cast = len(cast_list)
    cam = marker_fields.get("cam", "east")
    has_dlg = marker_fields.get("dlg") == "true"
    pacing = scene_fields.get("pacing", "measured")
    location = scene_fields.get("location", "scene")
    mood_csv = scene_fields.get("mood", "neutral")

    if n_cast >= 3:
        shot = "wide"
    elif n_cast == 2:
        shot = "medium_two_shot"
    elif n_cast == 1:
        shot = "medium"
    else:
        shot = "wide"

    movement = "static" if pacing in {"measured", "slow-burn"} else "tracking"
    coverage = "primary" if has_dlg else "none"
    coverage_anchor = cast_list[0] if has_dlg and cast_list else "action_only"
    pov_owner = cast_list[0] if cast_list else "observer"
    focus = "character" if cast_list else "environment"
    visual_flow = "dialogue" if has_dlg else ("establishment" if local_frame == 1 else "motion")

    lines = [
        f"///FRAME_CONTRACT: beat_id={scene_id} | local_frame={local_frame}",
        f"| action_summary: Frame {local_frame} of {scene_id}: {pacing} beat in {location}",
        (
            f"| video_optimized_prompt_block: {shot.lower()} of "
            f"{', '.join(cast_list) or 'scene'} in {location}; "
            f"camera-direction {cam}; mood {mood_csv}"
        ),
        "| suggested_duration: 4",
        f"| visual_flow_element: {visual_flow}",
        "| emotional_arc: static",
        (
            f"| shot_description: {shot}; eye-level {movement}; {focus} focus; "
            f"{'ensemble' if n_cast > 1 else 'solo'} grouping; centered natural staging; "
            f"beat turn frame {local_frame}; mood {mood_csv}"
        ),
        "| lighting: ambient soft neutral light from the scene environment",
        f"| background_visual_description: {location}; still atmosphere; near, mid, far depth",
        "| sfx_description: ambient steady location room tone",
        "| atmospheric_sound_description: diegetic ambience",
        f"| dialogue.coverage: {coverage}",
        f"| dialogue.coverage_anchor: {coverage_anchor}",
        "| _stub: true",
    ]
    for cast_id in cast_list:
        defaults = {
            "screen_position": "frame_center",
            "facing_direction": "forward",
            "eye_direction": "forward",
            "looking_at": "scene",
            "posture": "standing",
            "frame_role": "subject" if cast_id == pov_owner else "background",
            "emotion": "neutral",
            "emotion_intensity": "0.5",
            "action": f"present in frame {local_frame}",
            "movement": "holds continuity position",
            "acting_cue": "play the beat clearly",
            "voice_quality": "silent",
        }
        for field, default in defaults.items():
            source_key = "facing_towards" if field == "facing_direction" else field
            value = parse_marker_assignment_for_cast(marker_fields.get(source_key, ""), cast_id) or default
            lines.append(f"| cast.{cast_id}.{field}: {value}")
    return "\n".join(lines) + "\n"


def repair_creative_output_parity(text: str, *, log_fn: LogFn | None = None) -> str:
    """Make parser markers authoritative and FRAME_CONTRACT blocks derived."""
    if not text:
        return text

    lines = text.split("\n")
    out: list[str] = []
    current_scene_id = ""
    current_scene_fields: dict[str, str] = {}
    pending_marker: dict[str, str] | None = None
    local_frame_for_scene = 0
    consumed_contract_for_pending = False
    skipping_orphan_contract = False
    repaired_synth_count = 0
    repaired_drop_count = 0

    def flush_pending_marker_with_stub() -> None:
        nonlocal pending_marker, consumed_contract_for_pending, repaired_synth_count
        if pending_marker is None or consumed_contract_for_pending:
            pending_marker = None
            consumed_contract_for_pending = False
            return
        stub = stub_frame_contract_for_legacy(
            current_scene_id,
            current_scene_fields,
            pending_marker,
            local_frame_for_scene,
        )
        out.append(stub.rstrip("\n"))
        repaired_synth_count += 1
        pending_marker = None
        consumed_contract_for_pending = False

    for line in lines:
        scene_match = _SCENE_TAG_RE.match(line)
        if scene_match:
            flush_pending_marker_with_stub()
            skipping_orphan_contract = False
            current_scene_fields = parse_scene_tag_fields(scene_match.group(1))
            current_scene_id = current_scene_fields.get("id", "")
            local_frame_for_scene = 0
            out.append(line)
            continue

        if _FRAME_CONTRACT_HEADER_RE.match(line):
            if pending_marker is None:
                skipping_orphan_contract = True
                repaired_drop_count += 1
                continue
            consumed_contract_for_pending = True
            skipping_orphan_contract = False
            out.append(line)
            continue

        if skipping_orphan_contract:
            stripped = line.lstrip()
            if stripped.startswith("|") or stripped == "":
                continue
            skipping_orphan_contract = False

        marker_match = _MARKER_LINE_RE.match(line)
        if marker_match:
            flush_pending_marker_with_stub()
            local_frame_for_scene += 1
            pending_marker = parse_marker_fields(marker_match.group(1))
            consumed_contract_for_pending = False
            out.append(line)
            continue

        out.append(line)

    flush_pending_marker_with_stub()

    if repaired_synth_count or repaired_drop_count:
        _safe_log(
            log_fn,
            f"Phase 2 parity repair: synthesized {repaired_synth_count} "
            f"FRAME_CONTRACT stub(s), dropped {repaired_drop_count} orphan(s)",
        )

    repaired_text = "\n".join(out)
    repaired_text, key_backfill_count = backfill_missing_contract_keys(repaired_text)
    if key_backfill_count:
        _safe_log(
            log_fn,
            f"Phase 2 parity repair: backfilled {key_backfill_count} missing "
            f"required key(s) across malformed FRAME_CONTRACT block(s)",
        )
    return repaired_text


def backfill_missing_contract_keys(text: str) -> tuple[str, int]:
    """Append missing required keys to each ///FRAME_CONTRACT block."""
    if not text:
        return text, 0

    lines = text.split("\n")
    total_backfilled = 0
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not _FRAME_CONTRACT_HEADER_RE.match(line):
            out.append(line)
            i += 1
            continue

        out.append(line)
        i += 1
        present_keys: set[str] = set()
        while i < len(lines):
            cont = lines[i]
            stripped = cont.lstrip()
            if stripped == "":
                if i + 1 < len(lines) and lines[i + 1].lstrip().startswith("|"):
                    out.append(cont)
                    i += 1
                    continue
                break
            if not stripped.startswith("|"):
                break
            match = re.match(r"\|\s*([^:]+?)\s*:\s*(.*)$", stripped)
            if match:
                present_keys.add(match.group(1).strip())
            out.append(cont)
            i += 1

        missing = [key for key in _REQUIRED_CONTRACT_KEYS if key not in present_keys]
        for key in missing:
            out.append(f"| {key}: {_CONTRACT_KEY_DEFAULTS[key]}")
            total_backfilled += 1
        if missing:
            out.append("| _backfilled: " + ",".join(missing))

    return "\n".join(out), total_backfilled


def clean_agent_stream_line(line: str) -> str:
    cleaned = _ANSI_RE.sub("", line.rstrip())
    cleaned = re.sub(r"\[(?:prose_worker_scene_\d+|creative_coordinator)\]\s*", "", cleaned)
    return cleaned


def extract_scene_draft_from_worker_output(scene_num: int, result: subprocess.CompletedProcess) -> str:
    """Recover a scene draft when an agent printed it instead of writing the file."""
    combined = "\n".join(part for part in (result.stdout or "", result.stderr or "") if part)
    if not combined.strip():
        return ""

    expected_scene_id = f"scene_{scene_num:02d}"
    lines = [clean_agent_stream_line(line) for line in combined.splitlines()]
    start_index: int | None = None
    for index, line in enumerate(lines):
        if line.startswith(("///BEAT:", "///SCENE:")) and re.search(
            rf"\bid\s*=\s*{re.escape(expected_scene_id)}\b",
            line,
            flags=re.IGNORECASE,
        ):
            start_index = index
            break
    if start_index is None:
        return ""

    captured: list[str] = []
    for line in lines[start_index:]:
        if re.fullmatch(rf"Scene\s+0*{scene_num}\s+complete\.?", line.strip(), flags=re.IGNORECASE):
            break
        captured.append(line)

    text = "\n".join(captured).strip()
    if not text.startswith(("///BEAT:", "///SCENE:")):
        return ""
    if "///FRAME_CONTRACT:" not in text or "///CONTRACT:" not in text or "///SENSITIVITY:" not in text:
        return ""
    return text + "\n"


def recover_scene_draft_from_worker_output(
    project_dir: Path,
    scene_num: int,
    result: subprocess.CompletedProcess,
    *,
    log_ok: LogFn | None = None,
) -> Path | None:
    scenes_dir = project_dir / "creative_output" / "scenes"
    draft_path = scenes_dir / f"scene_{scene_num:02d}_draft.md"
    recovered = extract_scene_draft_from_worker_output(scene_num, result)
    if recovered:
        scenes_dir.mkdir(parents=True, exist_ok=True)
        draft_path.write_text(recovered, encoding="utf-8")
        _safe_log(log_ok, f"Recovered scene {scene_num:02d} draft from prose worker stdout -> {draft_path}")
        return draft_path
    if draft_path.exists() and draft_path.stat().st_size >= 200:
        return draft_path
    return None
