from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from media.paths import frame_composed_dir
from pipeline import phase6_transitions
from pipeline import project_runtime_config as _project_runtime_config
from pipeline.cast_identity_quality import (
    edit_distance_le_one as _cast_edit_distance_le_one,
    is_allowed_numbered_cast_name as _cast_is_allowed_numbered_cast_name,
    suspicious_cast_name_reasons as _cast_suspicious_cast_name_reasons,
)
from pipeline.node_declaration_checks import graph_node_declaration_gaps


def _log(*_args: Any, **_kwargs: Any) -> None:
    return None


def _log_warn(*_args: Any, **_kwargs: Any) -> None:
    return None


def quality_gate_phase_3(base: Path) -> list[str]:
    """Validate Phase 2 outputs. Returns list of failure reasons."""
    issues = []

    # Manifest frame count
    manifest = json.loads((base / "project_manifest.json").read_text())
    output_size = _project_runtime_config.project_output_size(base, manifest)
    frames = manifest.get("frames", [])
    manifest_frames_by_id = {
        frame.get("frameId"): frame for frame in frames if frame.get("frameId")
    }
    if len(frames) < 10:
        issues.append(f"Only {len(frames)} frames in manifest — expected 10+ for this story size")

    # Frame-budget overshoot soft warning. The CC's frame-allocation contract
    # in agent_prompts/creative_coordinator.md is "approximately N", not an
    # exact cap, and the Phase 3a parser counts the prose markers it actually
    # finds. So a `frameBudget=10` skeleton can land 12-15 frames if the CC
    # weighs the opening or close more heavily. That's normally fine, but a
    # 50%+ overshoot is a strong signal the budget got ignored — costs the
    # user 1.5×–2× on Phase 5 video generation. Surface as a quality-gate
    # warning (logged, non-blocking) so operators can spot the drift in
    # screenwire_pipeline_events without auto-failing legitimate runs.
    requested_budget = _project_runtime_config.project_frame_budget(base, manifest)
    if requested_budget and len(frames) > int(requested_budget * 1.5):
        _log_warn(
            f"Frame count {len(frames)} exceeds requested budget "
            f"{requested_budget} by >50% — CC over-allocated; review the "
            f"per-scene beat distribution in outline_skeleton.md"
        )

    # Check frame entity tags
    missing_tags = 0
    for f in frames:
        if not f.get("castIds") and not f.get("locationId"):
            missing_tags += 1
    if missing_tags > 0 and missing_tags > len(frames) * 0.2:
        issues.append(f"{missing_tags}/{len(frames)} frames missing castIds/locationId tags")

    # Dialogue
    dialogue_path = base / "dialogue.json"
    if not dialogue_path.exists():
        issues.append("dialogue.json missing")
    else:
        try:
            dlg = json.loads(dialogue_path.read_text())
            lines = dlg if isinstance(dlg, list) else dlg.get("lines", dlg.get("dialogue", []))
            if len(lines) < 3:
                issues.append(f"Only {len(lines)} dialogue line(s) — expected more")
        except (json.JSONDecodeError, Exception) as e:
            issues.append(f"dialogue.json parse error: {e}")

    # Cast/location/prop profiles
    cast_jsons = list((base / "cast").glob("*.json"))
    protagonist_count = _project_runtime_config.count_protagonists(manifest, base)
    min_cast_profiles = 1 if output_size == "short" and protagonist_count == 1 else 2
    if min_cast_profiles != 2:
        _log(
            "Phase 2 gate adjusted for short single-protagonist project: "
            f"min_cast_profiles={min_cast_profiles}"
        )
    if len(cast_jsons) < min_cast_profiles:
        issues.append(
            f"Only {len(cast_jsons)} cast profile(s) — expected at least {min_cast_profiles} "
            f"for output size {output_size}"
        )

    loc_jsons = list((base / "locations").glob("*.json"))
    if len(loc_jsons) < 1:
        issues.append(f"No location profiles found")

    # Graph-level cast integrity
    graph_path = base / "graph" / "narrative_graph.json"
    if not graph_path.exists():
        issues.append("graph/narrative_graph.json missing")
        return issues

    try:
        from pipeline.graph.store import GraphStore
        from pipeline.graph.api import get_frame_cast_records
        from pipeline.graph.frame_dialogue import iter_frame_dialogue_records

        def _dialogue_requires_visible_primary_speaker(frame, dialogue_record, visible_cast_ids) -> bool:
            cast_id = str(dialogue_record.get("cast_id") or "").lower()
            speaker = str(dialogue_record.get("speaker") or "").lower()
            source_text = (getattr(frame, "source_text", "") or "").lower()
            if any(
                token in f"{cast_id} {speaker} {source_text}"
                for token in ("voice over", "voiceover", "voice_over", "on phone", "phone")
            ):
                return False

            first_line = source_text.splitlines()[0].strip() if source_text else ""
            if "(" in first_line and ")" in first_line and visible_cast_ids:
                alias = first_line.split("(", 1)[1].split(")", 1)[0].strip().lower()
                for visible_cast_id in visible_cast_ids:
                    cast_node = graph.cast.get(visible_cast_id)
                    if cast_node is None:
                        continue
                    for raw in (
                        getattr(cast_node, "display_name", None),
                        getattr(cast_node, "name", None),
                        getattr(cast_node, "source_name", None),
                    ):
                        normalized = re.sub(r"\s+", " ", (raw or "").strip()).lower()
                        if normalized and alias == normalized:
                            return False
            return True

        store = GraphStore(str(base))
        graph = store.load()
        dialogue_records = list(iter_frame_dialogue_records(graph))
        dialogue_records_by_id_map = {
            str(record.get("dialogue_id") or ""): record
            for record in dialogue_records
            if str(record.get("dialogue_id") or "")
        }
        skeleton_path = base / "creative_output" / "outline_skeleton.md"
        if skeleton_path.exists():
            skeleton_text = skeleton_path.read_text(encoding="utf-8")
            authored_dialogue_tags = len(re.findall(r"^///DLG:\s", skeleton_text, flags=re.MULTILINE))
            if authored_dialogue_tags and authored_dialogue_tags != len(dialogue_records):
                issues.append(
                    f"Dialogue tag mismatch: outline_skeleton.md contains {authored_dialogue_tags} ///DLG tag(s) "
                    f"but graph has {len(dialogue_records)} dialogue record(s)"
                )

        primary_dialogue_frames = {
            str(record.get("primary_visual_frame") or record.get("frame_id") or "").strip()
            for record in dialogue_records
            if str(record.get("primary_visual_frame") or record.get("frame_id") or "").strip()
        }
        if len(dialogue_records) > len(primary_dialogue_frames):
            issues.append(
                f"Dialogue coverage mismatch: {len(dialogue_records)} dialogue record(s) but only "
                f"{len(primary_dialogue_frames)} primary dialogue frame(s)"
            )

        scene_cast_conflicts: list[str] = []
        manifest_cast_conflicts: list[str] = []
        missing_manifest_frames: list[str] = []
        dialogue_presence_conflicts: list[str] = []

        for frame_id in graph.frame_order:
            frame = graph.frames.get(frame_id)
            if not frame:
                continue

            raw_visible_cast_ids = sorted({
                cs.cast_id
                for cs in get_frame_cast_records(graph, frame_id)
                if getattr(getattr(cs, "frame_role", None), "value", getattr(cs, "frame_role", None)) != "referenced"
            })
            frame_prompt = (getattr(graph, "frame_prompt_nodes", {}) or {}).get(frame_id)
            prompt_visible_cast_ids = list(getattr(frame_prompt, "visible_cast_ids", []) or [])
            frame_visible_cast_ids = list(getattr(frame, "cast_ids", []) or [])
            frame_visible_cast_ids.extend(
                str(getattr(item, "cast_id", "") or "")
                for item in getattr(frame, "cast_visible", []) or []
            )
            visible_cast_ids = sorted(set(
                prompt_visible_cast_ids
                or frame_visible_cast_ids
                or raw_visible_cast_ids
            ))

            beat = graph.beats.get(frame.beat_id)
            beat_cast_ids = set(getattr(beat, "cast_present", []) or [])
            extra_cast = [cast_id for cast_id in visible_cast_ids if cast_id not in beat_cast_ids]
            if extra_cast:
                scene_cast_conflicts.append(
                    f"{frame_id} ({frame.beat_id}) has visible cast not in beat.cast_present: {', '.join(extra_cast)}"
                )

            manifest_frame = manifest_frames_by_id.get(frame_id)
            if not manifest_frame:
                missing_manifest_frames.append(frame_id)
            else:
                manifest_cast_ids = sorted(manifest_frame.get("castIds") or [])
                if manifest_cast_ids != visible_cast_ids:
                    manifest_cast_conflicts.append(
                        f"{frame_id}: manifest.castIds={manifest_cast_ids} graph.visibleCast={visible_cast_ids}"
                    )

            if frame.dialogue_ids:
                for dialogue_id in frame.dialogue_ids:
                    dialogue_record = dialogue_records_by_id_map.get(dialogue_id)
                    if not dialogue_record:
                        continue
                    speaker_cast_id = str(dialogue_record.get("cast_id") or "").strip()
                    if (
                        dialogue_record.get("primary_visual_frame") == frame_id
                        and _dialogue_requires_visible_primary_speaker(frame, dialogue_record, visible_cast_ids)
                        and speaker_cast_id not in visible_cast_ids
                    ):
                        dialogue_presence_conflicts.append(
                            f"{frame_id}: primary dialogue speaker {speaker_cast_id} missing from visible cast"
                        )

        if missing_manifest_frames:
            issues.append(
                f"{len(missing_manifest_frames)} graph frames missing from manifest.frames[] "
                f"(sample: {', '.join(missing_manifest_frames[:5])})"
            )
        if scene_cast_conflicts:
            issues.append(
                f"{len(scene_cast_conflicts)} frame(s) have visible cast outside scene.cast_present "
                f"(sample: {'; '.join(scene_cast_conflicts[:3])})"
            )
        if manifest_cast_conflicts:
            issues.append(
                f"{len(manifest_cast_conflicts)} frame(s) have manifest castIds that do not match graph visible cast "
                f"(sample: {'; '.join(manifest_cast_conflicts[:3])})"
            )
        if dialogue_presence_conflicts:
            issues.append(
                f"{len(dialogue_presence_conflicts)} primary dialogue frame(s) omit the speaker from visible cast "
                f"(sample: {'; '.join(dialogue_presence_conflicts[:3])})"
            )

        total_graph_frames = max(len(graph.frame_order), 1)
        dialogue_frames = sum(
            1
            for frame_id in graph.frame_order
            if (
                (frame := graph.frames.get(frame_id)) is not None
                and (frame.is_dialogue or bool(frame.dialogue_ids))
            )
        )
        dialogue_ratio = dialogue_frames / total_graph_frames
        if total_graph_frames >= 2 and dialogue_ratio < 0.45:
            issues.append(
                f"Dialogue density too low: {dialogue_frames}/{total_graph_frames} frame(s) "
                f"({dialogue_ratio:.0%}) carry dialogue or dialogue reaction coverage — target is at least 45%"
            )

        suspicious_cast_names: list[str] = []
        seen_cast_tokens: dict[str, tuple[str, str]] = {}
        near_duplicate_cast_names: list[str] = []
        for cast_id, cast_node in sorted(graph.cast.items()):
            display_name = getattr(cast_node, "display_name", None) or cast_node.name
            reasons = _cast_suspicious_cast_name_reasons(display_name)
            if reasons:
                suspicious_cast_names.append(f"{cast_id} ({display_name}): {', '.join(reasons)}")
            compact = re.sub(r"[^a-z0-9]+", "", display_name.lower())
            if not compact:
                continue
            for seen_compact, (seen_cast_id, seen_display_name) in seen_cast_tokens.items():
                if compact == seen_compact or _cast_edit_distance_le_one(compact, seen_compact):
                    current_numbered = _cast_is_allowed_numbered_cast_name(display_name)
                    seen_numbered = _cast_is_allowed_numbered_cast_name(seen_display_name)
                    if current_numbered and seen_numbered:
                        current_role = display_name.strip().lower().split()[0]
                        seen_role = seen_display_name.strip().lower().split()[0]
                        if current_role == seen_role:
                            continue
                    near_duplicate_cast_names.append(
                        f"{seen_cast_id} and {cast_id} have near-duplicate display names"
                    )
                    break
            seen_cast_tokens.setdefault(compact, (cast_id, display_name))

        if suspicious_cast_names:
            issues.append(
                f"{len(suspicious_cast_names)} cast name(s) look unnormalized "
                f"(sample: {'; '.join(suspicious_cast_names[:3])})"
            )
        if near_duplicate_cast_names:
            issues.append(
                f"{len(near_duplicate_cast_names)} near-duplicate cast name pair(s) detected "
                f"(sample: {'; '.join(near_duplicate_cast_names[:3])})"
            )

        issues.extend(graph_node_declaration_gaps(graph))

    except Exception as e:
        issues.append(f"graph cast integrity check failed: {e}")

    return issues


def quality_gate_phase_4(base: Path) -> list[str]:
    issues: list[str] = []

    manifest = json.loads((base / "project_manifest.json").read_text())
    cast = manifest.get("cast", [])

    composites = list((base / "cast" / "composites").glob("*.png"))
    expected_composites = sum(1 for c in cast if c.get("role") != "voice_only")
    if len(composites) < expected_composites:
        issues.append(f"{len(composites)} composites but {expected_composites} non-voice cast members")

    for img in composites:
        if img.stat().st_size < 10240:
            issues.append(f"Composite {img.name} is only {img.stat().st_size} bytes \u2014 may be corrupt")

    loc_imgs = list((base / "locations" / "primary").glob("*.png"))
    if len(loc_imgs) < 1:
        issues.append("No location images generated")

    cover_img = base / "reports" / "project_cover.png"
    if not cover_img.exists():
        issues.append("Project cover image not generated")
    elif cover_img.stat().st_size < 10240:
        issues.append(f"Project cover image is only {cover_img.stat().st_size} bytes - may be corrupt")

    return issues


def quality_gate_phase_5(base: Path) -> list[str]:
    issues: list[str] = []

    manifest = json.loads((base / "project_manifest.json").read_text())
    frames = manifest.get("frames", [])

    composed_dir = base / frame_composed_dir()
    composed = list(composed_dir.glob("*_gen.png")) if composed_dir.exists() else []
    if len(composed) < len(frames) * 0.8:
        issues.append(f"Only {len(composed)}/{len(frames)} frames composed")

    for img in composed:
        if img.stat().st_size < 10240:
            issues.append(f"Composed frame {img.name} is only {img.stat().st_size} bytes \u2014 may be corrupt")

    try:
        from pipeline.graph.store import GraphStore
        from pipeline.graph.validators.prompt_pair import (
            IssueSeverity,
            PromptPairCategory,
            validate_all_prompt_pairs,
        )

        store = GraphStore(str(base))
        graph = store.load()
        image_prompts: dict[str, dict[str, Any]] = {}
        video_prompts: dict[str, dict[str, Any]] = {}
        for frame_id in graph.frame_order:
            image_path = base / "frames" / "prompts" / f"{frame_id}_image.json"
            video_path = base / "video" / "prompts" / f"{frame_id}_video.json"
            if image_path.exists():
                image_prompts[frame_id] = json.loads(image_path.read_text())
            if video_path.exists():
                video_prompts[frame_id] = json.loads(video_path.read_text())

        prompt_issues = [
            issue
            for issue in validate_all_prompt_pairs(graph, image_prompts, video_prompts)
            if issue.severity == IssueSeverity.ERROR
            and issue.category == PromptPairCategory.SUBJECT_COUNT_CONSISTENCY
        ]
        if prompt_issues:
            issues.append(
                f"{len(prompt_issues)} prompt subject-count contradiction(s) remain "
                f"(sample: {'; '.join(issue.description for issue in prompt_issues[:3])})"
            )
    except Exception as e:
        issues.append(f"phase 4 prompt consistency check failed: {e}")

    return issues


def quality_gate_phase_6(base: Path) -> list[str]:
    issues: list[str] = []

    manifest = json.loads((base / "project_manifest.json").read_text())
    frames = manifest.get("frames", [])

    clips_dir = base / "video" / "clips"
    prompt_dir = base / "video" / "prompts"

    def _existing_clip_for_frame(frame: dict[str, Any], frame_id: str) -> Path | None:
        declared = str(frame.get("videoPath") or frame.get("video_path") or "").strip()
        if declared:
            declared_path = Path(declared)
            if not declared_path.is_absolute():
                declared_path = base / declared_path
            if declared_path.exists() and declared_path.is_file():
                return declared_path
        for candidate in (
            clips_dir / f"{frame_id}.mp4",
            clips_dir / f"{frame_id}.mov",
            clips_dir / f"{frame_id}.webm",
        ):
            if candidate.exists() and candidate.is_file():
                return candidate
        return None

    missing_prompts: list[str] = []
    missing_clips: list[str] = []
    frame_clip_paths: list[Path] = []
    for frame in frames:
        frame_id = frame.get("frameId")
        if not frame_id:
            continue
        if not (prompt_dir / f"{frame_id}_video.json").exists():
            missing_prompts.append(frame_id)
        clip_path = _existing_clip_for_frame(frame, frame_id)
        if clip_path is None:
            missing_clips.append(frame_id)
        else:
            frame_clip_paths.append(clip_path)

    if len(frame_clip_paths) < len(frames) * 0.8:
        issues.append(f"Only {len(frame_clip_paths)}/{len(frames)} video clips generated")

    if missing_prompts:
        issues.append(
            f"{len(missing_prompts)} frame(s) missing video prompt JSON "
            f"(sample: {', '.join(missing_prompts[:5])})"
        )
    if missing_clips:
        issues.append(
            f"{len(missing_clips)} frame(s) missing expected clip output "
            f"(sample: {', '.join(missing_clips[:5])})"
        )

    frame_ids = [
        str(frame.get("frameId") or "").strip()
        for frame in frames
        if str(frame.get("frameId") or "").strip()
    ]
    if len(frame_ids) > 1:
        missing_transition_pairs = phase6_transitions.missing_untracked_transition_pair_ids(base, frame_ids)
        if missing_transition_pairs:
            issues.append(
                f"{len(missing_transition_pairs)} transition pair(s) were never attempted "
                f"(sample: {', '.join(missing_transition_pairs[:5])})"
            )

    unique_clips = {
        clip.resolve()
        for clip in frame_clip_paths
        if clip.exists() and clip.is_file()
    }
    for clip in sorted(unique_clips):
        if clip.stat().st_size < 10240:
            issues.append(f"Clip {clip.name} is only {clip.stat().st_size} bytes \u2014 may be corrupt")

    return issues
