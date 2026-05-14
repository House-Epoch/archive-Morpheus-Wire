from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from media.paths import frame_composed_dir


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

    unique_clips = {
        clip.resolve()
        for clip in frame_clip_paths
        if clip.exists() and clip.is_file()
    }
    for clip in sorted(unique_clips):
        if clip.stat().st_size < 10240:
            issues.append(f"Clip {clip.name} is only {clip.stat().st_size} bytes \u2014 may be corrupt")

    return issues
