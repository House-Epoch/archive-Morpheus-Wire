"""Native Video Director for Morpheus Wire.

Completely decouples video directing from Story Atom (Waves 9-11).
Sequentially directs and renders each video clip conditioned on the authored
keyframes from NativeFrameDirector and the DLGX dialogue lines. Runs a
non-destructive motion inspection loop to guide subsequent clip camera
dynamics, pacing, and continuity.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from pipeline.directing.story_context import (
    StoryContext,
    _resolve_cast_reference,
    _resolve_location_reference,
    _resolve_prop_reference,
    load_story_context,
)
from pipeline.directing.visual_inspector import VideoInspectionResult, VisualInspector
from pipeline.handlers import get_handler
from pipeline.handlers.models import VideoClipInput

logger = logging.getLogger("morpheus.directing.native_video_director")


@dataclass
class VideoDirectingReport:
    total_events: int = 0
    rendered: List[str] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)
    inspections: List[Dict[str, Any]] = field(default_factory=list)
    failed: List[Dict[str, Any]] = field(default_factory=list)
    elapsed_s: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class NativeVideoDirector:
    """Agent loop directing video motion rendering with motion continuity inspection."""

    def __init__(
        self,
        project_dir: Path | str,
        handler: Optional[Any] = None,
        video_model: str = "auto",
    ):
        self.project_dir = Path(project_dir).resolve()
        self.clips_dir = self.project_dir / "video" / "clips"
        self.clips_dir.mkdir(parents=True, exist_ok=True)
        self.handler = handler
        self.inspector = VisualInspector(self.project_dir)
        self.video_model = (
            video_model
            if video_model and video_model != "auto"
            else os.getenv("MORPHEUSWIRE_VIDEO_MODEL", "auto")
        ).lower().strip()

    def _find_frame_still(self, seq: int, cid: str) -> Optional[Path]:
        """Locate the composed keyframe image for this event."""
        frames_dir = self.project_dir / "frames" / "composed"
        candidates = [
            frames_dir / f"frame_{seq:04d}_{cid}.png",
            frames_dir / f"{cid}.png",
            frames_dir / f"frame_{seq:04d}_{cid}.jpg",
            frames_dir / f"{cid}.jpg",
        ]
        for c in candidates:
            if c.is_file() and c.stat().st_size > 0:
                return c

        # Try glob matching
        matches = sorted(frames_dir.glob(f"*{cid}*.png"))
        if matches:
            return matches[0]

        # Check legacy scene frame numbering if present
        legacy_matches = sorted(frames_dir.glob(f"*_{seq:04d}_*.png"))
        if legacy_matches:
            return legacy_matches[0]

        return None

    def _select_ingredients(self, event: Dict[str, Any], context: StoryContext) -> List[Path]:
        """Select visual reference ingredients for character and location likeness."""
        references: List[Path] = []
        seen: set[str] = set()

        def _add(rel_or_abs: Optional[str]) -> None:
            if not rel_or_abs:
                return
            p = self.project_dir / rel_or_abs if not Path(rel_or_abs).is_absolute() else Path(rel_or_abs)
            if p.is_file() and str(p) not in seen:
                seen.add(str(p))
                references.append(p)

        for c_id in event.get("cast_ids", []):
            cast_data = context.cast.get(c_id, {})
            ref_path = cast_data.get("reference_image") or _resolve_cast_reference(self.project_dir, c_id)
            _add(ref_path)

        loc_id = event.get("location_id")
        if loc_id:
            loc_data = context.locations.get(loc_id, {})
            ref_path = loc_data.get("reference_image") or _resolve_location_reference(self.project_dir, loc_id)
            _add(ref_path)

        for p_id in event.get("prop_ids", []):
            prop_data = context.props.get(p_id, {})
            ref_path = prop_data.get("reference_image") or _resolve_prop_reference(self.project_dir, p_id)
            _add(ref_path)

        return references

    def _calculate_duration(self, dialogue_text: str) -> int:
        """Calculate optimal clip duration based on dialogue and action floor."""
        if not dialogue_text.strip():
            return 4  # Standard default clip duration

        # Floor at 3.0 words per second + 1.2s buffer
        words = len(dialogue_text.split())
        est = int(max(3.0, (words / 2.6) + 1.2))
        return min(max(est, 3), 10)

    def _synthesize_motion_prompt(
        self,
        event: Dict[str, Any],
        context: StoryContext,
        prior_inspection: Optional[VideoInspectionResult] = None,
    ) -> str:
        """Compose cinematic motion and camera direction for this clip."""
        event_line = event.get("line", "").strip()
        loc_id = event.get("location_id")
        loc_name = context.locations.get(loc_id, {}).get("name", "scene")

        camera_moves = [
            "Slow, controlled push-in toward the subject with subtle handheld stabilization.",
            "Subtle tracking dolly following the character's movement with atmospheric depth.",
            "Static, composed cinematic lock maintaining intense focus on subject gestures.",
            "Gentle eye-level pan revealing surrounding environment while tracking character action.",
        ]
        cam_dir = camera_moves[event.get("seq", 1) % len(camera_moves)]

        motion_parts = [
            f"Cinematic camera: {cam_dir}",
            f"Subject movement: {event_line}.",
            "Environmental motion: realistic physics, subtle atmospheric ambient drift, light reflections shifting realistically on surfaces.",
        ]

        if prior_inspection and prior_inspection.continuity_guidance:
            motion_parts.append(
                f"Motion continuity from previous shot: {prior_inspection.continuity_guidance} "
                "Ensure smooth visual pacing and match cutting momentum."
            )

        return " ".join(motion_parts)

    def _resolve_media_style(self, context_style: str = "", override: Optional[str] = None) -> str:
        """Resolve routing media style based on preference or context."""
        pref = (override or self.video_model or "auto").lower().strip()
        if pref in ("seedance", "seedance-2.5", "seedance_2.5"):
            return "seedance"
        if pref in ("grok", "grok-imagine", "grok-imagine-video-1.5"):
            return "live_clear"
        return context_style or "live_clear"

    def _probe_clip_duration(self, video_path: Path) -> float:
        """Return video duration in seconds via ffprobe."""
        try:
            cmd = [
                "ffprobe",
                "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(video_path),
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if res.returncode == 0 and res.stdout.strip():
                return float(res.stdout.strip())
        except Exception as exc:
            logger.debug("ffprobe duration check failed for %s: %s", video_path, exc)
        return 5.0

    async def repair_clip_segment(
        self,
        cid: str,
        start_s: float,
        end_s: float,
        edit_prompt: str,
        seq: Optional[int] = None,
        model_preference: str = "auto",
    ) -> Path:
        """Cut out an error chunk from a video clip, re-render the chunk conditioned on the slice boundary,
        and re-insert it in-place using Seedance 2.5 or Grok Imagine.
        """
        target_clip: Optional[Path] = None
        if seq is not None:
            cand = self.clips_dir / f"clip_{seq:04d}_{cid}.mp4"
            if cand.is_file():
                target_clip = cand
        if not target_clip:
            candidates = [
                self.clips_dir / f"{cid}.mp4",
                *sorted(self.clips_dir.glob(f"*{cid}*.mp4")),
            ]
            for c in candidates:
                if c.is_file() and c.stat().st_size > 0:
                    target_clip = c
                    break

        if not target_clip or not target_clip.is_file():
            raise FileNotFoundError(f"Video clip for {cid} not found to repair at {self.clips_dir}")

        total_duration = self._probe_clip_duration(target_clip)
        repair_dir = self.project_dir / "video" / "repairs" / cid
        repair_dir.mkdir(parents=True, exist_ok=True)

        start_s = max(0.0, float(start_s))
        end_s = min(total_duration, float(end_s))
        if end_s <= start_s:
            raise ValueError(f"Invalid repair interval: start_s={start_s} must be less than end_s={end_s}")

        repair_duration = max(1, min(10, int(round(end_s - start_s))))

        # 1. Extract head part A (0 .. start_s) if start_s > 0.05
        part_a = repair_dir / "head_part_a.mp4"
        has_part_a = False
        if start_s > 0.05:
            cmd_a = [
                "ffmpeg", "-y",
                "-i", str(target_clip),
                "-t", str(start_s),
                "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                "-c:a", "aac", "-b:a", "128k",
                str(part_a),
            ]
            res_a = subprocess.run(cmd_a, capture_output=True, text=True, check=False)
            if res_a.returncode == 0 and part_a.is_file() and part_a.stat().st_size > 0:
                has_part_a = True
            else:
                logger.warning("Could not slice head part A: %s", res_a.stderr)

        # 2. Extract conditioning frame at start_s
        condition_frame = repair_dir / "condition_frame.jpg"
        frame_seek = max(0.0, start_s - 0.04) if start_s > 0 else 0.0
        cmd_f = [
            "ffmpeg", "-y",
            "-ss", str(frame_seek),
            "-i", str(target_clip),
            "-vframes", "1",
            "-q:v", "2",
            str(condition_frame),
        ]
        subprocess.run(cmd_f, capture_output=True, text=True, check=False)

        # 3. Extract tail part B (end_s .. total_duration) if end_s < total_duration - 0.05
        part_b = repair_dir / "tail_part_b.mp4"
        has_part_b = False
        if end_s < total_duration - 0.05:
            cmd_b = [
                "ffmpeg", "-y",
                "-ss", str(end_s),
                "-i", str(target_clip),
                "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                "-c:a", "aac", "-b:a", "128k",
                str(part_b),
            ]
            res_b = subprocess.run(cmd_b, capture_output=True, text=True, check=False)
            if res_b.returncode == 0 and part_b.is_file() and part_b.stat().st_size > 0:
                has_part_b = True
            else:
                logger.warning("Could not slice tail part B: %s", res_b.stderr)

        # 4. Generate replacement segment
        handler = self.handler
        if handler is None:
            handler = get_handler(
                "video_clip",
                replicate_token=str(os.getenv("REPLICATE_API_TOKEN") or ""),
                xai_key=str(os.getenv("XAI_API_KEY") or ""),
            )

        repair_style = self._resolve_media_style(override=model_preference)
        repair_input = VideoClipInput(
            frame_id=f"{cid}_rep_{int(start_s)}_{int(end_s)}",
            dialogue_text="",
            motion_prompt=edit_prompt,
            frame_image_path=condition_frame if condition_frame.is_file() else None,
            suggested_duration=repair_duration,
            media_style=repair_style,
            output_dir=self.project_dir,
        )

        async with handler:
            rep_out = await handler.generate(repair_input)

        repaired_segment = getattr(rep_out, "video_path", None)
        if not repaired_segment or not Path(repaired_segment).is_file():
            raise RuntimeError(f"Video chunk repair generation failed: {getattr(rep_out, 'error', 'unknown error')}")

        repaired_path = Path(repaired_segment).resolve()

        # 5. Re-stitch segments back together
        segments_to_concat = []
        if has_part_a:
            segments_to_concat.append(part_a)
        segments_to_concat.append(repaired_path)
        if has_part_b:
            segments_to_concat.append(part_b)

        temp_stitched = repair_dir / "stitched_repair.mp4"
        if len(segments_to_concat) == 1:
            shutil.copyfile(repaired_path, temp_stitched)
        else:
            concat_txt = repair_dir / "repair_concat.txt"
            lines = [f"file '{p.as_posix()}'\n" for p in segments_to_concat]
            concat_txt.write_text("".join(lines), encoding="utf-8")
            cmd_stitch = [
                "ffmpeg", "-y",
                "-f", "concat",
                "-safe", "0",
                "-i", str(concat_txt),
                "-c:v", "libx264",
                "-preset", "fast",
                "-crf", "18",
                "-pix_fmt", "yuv420p",
                "-c:a", "aac",
                "-b:a", "128k",
                "-movflags", "+faststart",
                str(temp_stitched),
            ]
            stitch_res = subprocess.run(cmd_stitch, capture_output=True, text=True, check=False)
            if stitch_res.returncode != 0:
                raise RuntimeError(f"ffmpeg failed to stitch repaired video segments: {stitch_res.stderr}")

        # Overwrite target clip
        shutil.copyfile(temp_stitched, target_clip)
        canonical = self.clips_dir / f"clip_{seq:04d}_{cid}.mp4" if seq is not None else None
        if canonical and canonical != target_clip:
            shutil.copyfile(temp_stitched, canonical)
        compat = self.clips_dir / f"{cid}.mp4"
        if compat != target_clip:
            shutil.copyfile(temp_stitched, compat)

        # 6. Re-inspect repaired video clip
        self.inspector.inspect_video_clip(
            cid=cid,
            video_path=target_clip,
            context={"line": f"Repaired segment {start_s}s-{end_s}s", "motion_prompt": edit_prompt},
        )

        logger.info("Successfully repaired video clip segment for %s (%s-%ss)", cid, start_s, end_s)
        return target_clip

    async def run(
        self,
        progress_callback: Optional[Callable[[str, int], None]] = None,
        force: bool = False,
        operation: str = "generate_dialogue_video",
        tool_call_reason: str = "Frame Director completed a durable still; generate video.",
    ) -> VideoDirectingReport:
        """Execute the native video directing loop."""
        if operation != "generate_dialogue_video":
            raise ValueError(f"Unsupported Video Director operation: {operation}")
        logger.info("Video Director tool call: %s", tool_call_reason)
        start_time = time.time()
        context = load_story_context(self.project_dir)
        events = context.events
        total = len(events)
        report = VideoDirectingReport(total_events=total)

        if total == 0:
            logger.warning("No story events found in %s/story_context.json", self.project_dir)
            return report

        if progress_callback:
            progress_callback(f"Starting Native Video Directing for {total} clips...", 0)

        # Ensure video clip handler is initialized
        handler = self.handler
        if handler is None:
            handler = get_handler(
                "video_clip",
                replicate_token=str(os.getenv("REPLICATE_API_TOKEN") or ""),
                xai_key=str(os.getenv("XAI_API_KEY") or ""),
            )

        prior_inspection: Optional[VideoInspectionResult] = None

        # Check existing video inspection log
        inspection_log_path = self.project_dir / "video" / "inspections.json"
        existing_inspections: Dict[str, Any] = {}
        if inspection_log_path.is_file():
            try:
                existing_inspections = json.loads(inspection_log_path.read_text(encoding="utf-8"))
            except Exception:
                existing_inspections = {}

        try:
            async with handler:
                for idx, event in enumerate(events, start=1):
                    cid = event.get("cid", f"chr_{idx:04d}")
                    seq = event.get("seq", idx)
                    canonical_target = self.clips_dir / f"clip_{seq:04d}_{cid}.mp4"
                    compat_target = self.clips_dir / f"{cid}.mp4"
                    percent = int(10 + (idx / total) * 80)

                    # Check if already rendered
                    already_rendered = (canonical_target.is_file() and canonical_target.stat().st_size > 0) or (
                        compat_target.is_file() and compat_target.stat().st_size > 0
                    )

                    if already_rendered and not force:
                        active_file = canonical_target if canonical_target.is_file() else compat_target
                        rel_path = active_file.relative_to(self.project_dir).as_posix()
                        report.skipped.append(rel_path)

                        if cid in existing_inspections:
                            data = existing_inspections[cid]
                            prior_inspection = VideoInspectionResult(**data)
                        else:
                            prior_inspection = self.inspector.inspect_video_clip(
                                cid=cid,
                                video_path=active_file,
                                context={"line": event.get("line", ""), "motion_prompt": ""},
                            )
                        report.inspections.append(prior_inspection.to_dict())
                        if progress_callback:
                            progress_callback(f"Clip #{seq} ({cid}) already rendered, continuity cached.", percent)
                        continue

                    # 1. Locate conditioning frame still
                    still_path = self._find_frame_still(seq, cid)
                    if not still_path or not still_path.is_file():
                        logger.error("No keyframe image found for %s (seq %s). Skipping clip.", cid, seq)
                        report.failed.append({"cid": cid, "error": "missing_frame_still"})
                        continue

                    # 2. Resolve dialogue with speaker tags and duration
                    dialogue_lines = []
                    for d in event.get("dialogue", []):
                        spk = d.get("speaker_name", "").strip() or "Character"
                        txt = d.get("text", "").strip()
                        if txt:
                            dialogue_lines.append(f"{spk}: {txt}")
                    dialogue_text = "\n".join(dialogue_lines)
                    duration = self._calculate_duration(dialogue_text)

                    # 3. Select reference ingredients
                    references = self._select_ingredients(event, context)

                    # 4. Synthesize motion prompt with prior inspection memory
                    motion_prompt = self._synthesize_motion_prompt(event, context, prior_inspection)

                    if progress_callback:
                        progress_callback(f"Directing motion & rendering clip #{seq}/{total} ({cid})...", percent)

                    # 5. Generate Video Clip
                    try:
                        from pipeline.media.higgsfield_mcp_adapter import get_higgsfield_mcp_adapter
                        mcp_adapter = get_higgsfield_mcp_adapter()
                        produced_path = None

                        if mcp_adapter.is_enabled():
                            try:
                                if progress_callback:
                                    progress_callback(f"Rendering clip #{seq}/{total} via Higgsfield MCP subscription...", percent)
                                await mcp_adapter.generate_video_clip(
                                    prompt=motion_prompt,
                                    frame_image_path=still_path,
                                    references=references,
                                    suggested_duration=duration,
                                    media_style=self._resolve_media_style(context.media_style),
                                    output_path=canonical_target,
                                )
                                produced_path = canonical_target
                            except Exception as mcp_err:
                                logger.warning("Higgsfield MCP video generation failed (%s), falling back to handler.", mcp_err)
                                produced_path = None

                        if not produced_path:
                            clip_input = VideoClipInput(
                                frame_id=cid,
                                dialogue_text=dialogue_text,
                                motion_prompt=motion_prompt,
                                frame_image_path=still_path,
                                reference_images=references,
                                suggested_duration=duration,
                                media_style=self._resolve_media_style(context.media_style),
                                output_dir=self.project_dir,
                            )
                            output = await handler.generate(clip_input)
                            produced = getattr(output, "video_path", None)

                            if not produced or not Path(produced).is_file():
                                raise RuntimeError(f"Video generator returned no valid clip: {getattr(output, 'error', 'unknown error')}")

                            produced_path = Path(produced).resolve()

                        # Save to canonical and compat locations
                        if produced_path != canonical_target:
                            shutil.copyfile(produced_path, canonical_target)
                        if compat_target != canonical_target and produced_path != compat_target:
                            shutil.copyfile(produced_path, compat_target)

                        rel_path = canonical_target.relative_to(self.project_dir).as_posix()
                        report.rendered.append(rel_path)

                        # 6. Video Inspection Loop (Observe motion conclusion for the next clip)
                        prior_inspection = self.inspector.inspect_video_clip(
                            cid=cid,
                            video_path=canonical_target,
                            context={"line": event.get("line", ""), "motion_prompt": motion_prompt},
                        )
                        report.inspections.append(prior_inspection.to_dict())

                        if progress_callback:
                            obs_snippet = prior_inspection.observation[:80] + "..." if len(prior_inspection.observation) > 80 else prior_inspection.observation
                            progress_callback(f"Clip #{seq} inspected: {obs_snippet}", percent)

                    except Exception as exc:
                        logger.error("Failed to render clip for %s: %s", cid, exc)
                        report.failed.append({"cid": cid, "error": str(exc)})
                        if progress_callback:
                            progress_callback(f"Clip #{seq} render issue: {exc}", percent)

        finally:
            pass

        report.elapsed_s = time.time() - start_time
        if progress_callback:
            progress_callback(f"Completed Video Directing: {len(report.rendered)} rendered, {len(report.skipped)} skipped.", 100)

        # Stamp production state
        self._stamp_production_state(report)
        return report

    def _stamp_production_state(self, report: VideoDirectingReport) -> None:
        """Update production state records with rendered clips."""
        try:
            prod_path = self.project_dir / "graph" / "production_state.json"
            prod_path.parent.mkdir(parents=True, exist_ok=True)
            data: Dict[str, Any] = {}
            if prod_path.is_file():
                try:
                    data = json.loads(prod_path.read_text(encoding="utf-8"))
                except Exception:
                    data = {}

            artifacts = data.setdefault("artifacts", {})
            for r in report.rendered:
                stem = Path(r).stem
                artifacts[stem] = {
                    "video_artifact_id": r,
                    "status": "complete",
                    "updated_at": time.time(),
                }
            prod_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception as exc:
            logger.warning("Failed to stamp production state for video clips: %s", exc)
