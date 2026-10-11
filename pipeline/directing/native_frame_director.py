"""Native Frame Director for Morpheus Wire.

Decoupled from Story Atom past Wave 3.5. Sequentially authors cinematic
keyframes from the chronological events in story_context.json, binds the
relevant ingredients (character turnarounds, location plates, prop renders),
generates each still, and runs a non-destructive visual inspection loop
whose observations guide the subsequent still's prompt for visual continuity.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from pipeline.directing.cut import select_events
from pipeline.directing.event_location import describe_references, event_location_id, reference_plan
from pipeline.directing.story_text import entity_names, humanize, project_look
from pipeline.media_style import resolve_media_style_prefix
from pipeline.directing.story_context import StoryContext, load_story_context
from pipeline.directing.storyboard_pdf import StoryboardPDFBuilder
from pipeline.directing.visual_inspector import FrameInspectionResult, VisualInspector
from pipeline.handlers.models import FrameInput, ImageEditInput

logger = logging.getLogger("morpheus.directing.native_frame_director")


@dataclass
class FrameDirectingReport:
    total_events: int = 0
    rendered: List[str] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)
    tuned: List[str] = field(default_factory=list)
    inspections: List[Dict[str, Any]] = field(default_factory=list)
    failed: List[Dict[str, Any]] = field(default_factory=list)
    storyboard_pdf: Optional[str] = None
    storyboard_pages: List[str] = field(default_factory=list)
    elapsed_s: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class NativeFrameDirector:
    """Agent loop directing keyframe composition with visual continuity inspection and rolling storyboard PDF."""

    def __init__(
        self,
        project_dir: Path | str,
        handler: Optional[Any] = None,
        edit_handler: Optional[Any] = None,
    ):
        self.project_dir = Path(project_dir).resolve()
        self.frames_dir = self.project_dir / "frames" / "composed"
        self.frames_dir.mkdir(parents=True, exist_ok=True)
        self.handler = handler
        self.edit_handler = edit_handler
        self.inspector = VisualInspector(self.project_dir)
        self.storyboard_builder = StoryboardPDFBuilder(self.project_dir)

    def _select_ingredients(self, event: Dict[str, Any], context: StoryContext) -> List[Path]:
        """The still's references: where it opens, then who and what is in it."""
        return [ref.path for ref in reference_plan(self.project_dir, context, event, opening_only=True)]

    def _synthesize_frame_prompt(
        self,
        event: Dict[str, Any],
        context: StoryContext,
        prior_inspection: Optional[FrameInspectionResult] = None,
    ) -> str:
        """Compose rich cinematic image prompt incorporating narrative beat and prior visual memory."""
        event_line = humanize(event.get("line", ""), entity_names(context)).strip()
        media_style = context.media_style or "live_clear"
        aspect_ratio = context.aspect_ratio or "16:9"

        # Resolve location context
        loc_id = event_location_id(context, event)
        loc_info = context.locations.get(loc_id, {}) if loc_id else {}
        loc_name = loc_info.get("name", "")
        loc_desc = loc_info.get("description", "")

        # Resolve cast context
        cast_descs = []
        for cid in event.get("cast_ids", []):
            c_info = context.cast.get(cid, {})
            name = c_info.get("name", cid)
            desc = c_info.get("description", "")
            clothing = c_info.get("clothing", "")
            entry = f"{name}"
            if desc:
                entry += f" ({desc})"
            if clothing:
                entry += f" wearing {clothing}"
            cast_descs.append(entry)

        # Dialogue context
        dialogue_clause = ""
        dlgs = event.get("dialogue", [])
        if dlgs:
            d_entry = dlgs[0]
            speaker = d_entry.get("speaker_name", "Character")
            text = d_entry.get("text", "")
            if text:
                dialogue_clause = f" Emotional beat: {speaker} speaking with measured intensity ('{text}')."

        # The project's style leads the prompt; live styles open with "live action".
        style_prefix = resolve_media_style_prefix(None, media_style)

        look = project_look(self.project_dir)
        prompt_parts = [
            style_prefix,
            *([f"Look: {look}"] if look else []),
            f"Aspect ratio {aspect_ratio}.",
            f"Scene event: {event_line}.",
        ]

        if loc_desc:
            prompt_parts.append(f"Environment: {loc_name}. {loc_desc}")
        elif loc_name:
            prompt_parts.append(f"Environment: {loc_name}.")

        if cast_descs:
            prompt_parts.append(f"Characters present: {'; '.join(cast_descs)}.")

        if dialogue_clause:
            prompt_parts.append(dialogue_clause)

        # Visual Continuity Guidance from Inspection Loop
        if prior_inspection and prior_inspection.continuity_guidance:
            prompt_parts.append(
                f"Visual continuity with preceding still: {prior_inspection.continuity_guidance} "
                "Maintain consistent lighting key, color grading, weather reflections, and character wardrobe."
            )

        prompt_parts.append(describe_references(reference_plan(self.project_dir, context, event, opening_only=True)))
        # Image models paint any name they read as signage; keep the frame wordless.
        prompt_parts.append("No legible text, lettering, captions or labels anywhere in the image.")
        return " ".join(prompt_parts)

    async def tune_frame_still(
        self,
        cid: str,
        still_path: Path,
        tuning_instruction: str,
        references: List[Path],
    ) -> Optional[Path]:
        """Perform in-place image editing pass while it's cheaper before video generation."""
        edit_handler = self.edit_handler
        if edit_handler is None:
            return None  # No image-edit route: the still stays as rendered.

        try:
            prompt = (
                f"Maintain the overall composition, lighting, camera angle, and environment of image 1. "
                f"{tuning_instruction}"
            )
            # Contract: images[0] is the picture being edited, followed by reference ingredients
            ordered_images = [still_path] + [r for r in references if r.is_file() and r != still_path]

            edit_input = ImageEditInput(
                frame_id=f"{cid}_tuned",
                prompt=prompt,
                images=ordered_images,
                output_dir=self.project_dir,
            )

            async with edit_handler:
                output = await edit_handler.generate(edit_input)
                produced = getattr(output, "image_path", None)
                if produced and Path(produced).is_file():
                    return Path(produced).resolve()
        except Exception as exc:
            logger.warning("Image tuning failed for %s: %s", cid, exc)
        return None

    async def run(
        self,
        progress_callback: Optional[Callable[[str, int], None]] = None,
        force: bool = False,
        redo: Optional[set[str]] = None,
        operation: str = "generate_cinematic_frame",
        tool_call_reason: str = "CHR is complete; generate the first cinematic still before video.",
    ) -> FrameDirectingReport:
        """Execute the native frame directing loop with rolling 8-up storyboard PDF."""
        if operation != "generate_cinematic_frame":
            raise ValueError(f"Unsupported Frame Director operation: {operation}")
        logger.info("Frame Director tool call: %s", tool_call_reason)
        start_time = time.time()
        context = load_story_context(self.project_dir)
        events = select_events(self.project_dir, context.events)  # the director's cut, or every moment
        total = len(events)
        report = FrameDirectingReport(total_events=total)

        if total == 0:
            logger.warning("No story events found in %s/story_context.json", self.project_dir)
            return report
        # Every still is grounded in its location; check them all before spending anything.
        for event in events:
            reference_plan(self.project_dir, context, event, opening_only=True)

        # Compile initial storyboard state
        pdf_path, page_paths = self.storyboard_builder.build_storyboard(context)
        report.storyboard_pdf = str(pdf_path.relative_to(self.project_dir).as_posix() if pdf_path.is_file() else None)
        report.storyboard_pages = [str(p.relative_to(self.project_dir).as_posix()) for p in page_paths]

        if progress_callback:
            progress_callback(f"Starting Frame Directing loop for {total} chronology events...", 0)

        # Ensure frame handler is initialized
        handler = self.handler
        if handler is None:
            raise RuntimeError("No media handler is configured for this director.")

        prior_inspection: Optional[FrameInspectionResult] = None

        # Check existing inspection log to resume continuity if skipping rendered frames
        inspection_log_path = self.project_dir / "frames" / "inspections.json"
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
                    canonical_target = self.frames_dir / f"frame_{seq:04d}_{cid}.png"
                    compat_target = self.frames_dir / f"{cid}.png"
                    percent = int(10 + (idx / total) * 75)

                    # Check if already rendered
                    already_rendered = (canonical_target.is_file() and canonical_target.stat().st_size > 0) or (
                        compat_target.is_file() and compat_target.stat().st_size > 0
                    )

                    if already_rendered and not force and cid not in (redo or ()):
                        active_file = canonical_target if canonical_target.is_file() else compat_target
                        rel_path = active_file.relative_to(self.project_dir).as_posix()
                        report.skipped.append(rel_path)

                        # Load or seed inspection for continuity
                        if cid in existing_inspections:
                            data = existing_inspections[cid]
                            prior_inspection = FrameInspectionResult(**data)
                        else:
                            prior_inspection = self.inspector.inspect_frame_still(
                                cid=cid,
                                image_path=active_file,
                                context={
                                    "line": event.get("line", ""),
                                    "location_name": context.locations.get(event.get("location_id", ""), {}).get("name", ""),
                                    "cast_names": [context.cast.get(c, {}).get("name", c) for c in event.get("cast_ids", [])],
                                },
                            )
                        report.inspections.append(prior_inspection.to_dict())
                        if progress_callback:
                            progress_callback(f"Still #{seq} ({cid}) already rendered, continuity cached.", percent)
                        continue

                    # Review living storyboard delta
                    next_missing = self.storyboard_builder.get_next_missing_shot(context)
                    delta_desc = f" [Next delta: #{next_missing.seq} {next_missing.cid}]" if next_missing else ""
                    if progress_callback:
                        progress_callback(f"Directing frame #{seq}/{total} ({cid}){delta_desc}...", percent)

                    # 1. Select reference ingredients
                    references = self._select_ingredients(event, context)

                    # 2. Synthesize prompt with prior inspection memory
                    prompt = self._synthesize_frame_prompt(event, context, prior_inspection)

                    # 3. Generate Still
                    try:
                        frame_input = FrameInput(
                            frame_id=cid,
                            prompt=prompt,
                            reference_images=references,
                            output_dir=self.project_dir,
                            reference_mode="frame",
                        )
                        output = await handler.generate(frame_input)
                        produced = getattr(output, "image_path", None)

                        if not produced or not Path(produced).is_file():
                            raise RuntimeError(f"Frame generator returned no valid image: {getattr(output, 'error', 'unknown error')}")

                        produced_path = Path(produced).resolve()

                        # Save to canonical and compat locations
                        if produced_path != canonical_target:
                            shutil.copyfile(produced_path, canonical_target)
                        if compat_target != canonical_target and produced_path != compat_target:
                            shutil.copyfile(produced_path, compat_target)

                        rel_path = canonical_target.relative_to(self.project_dir).as_posix()
                        report.rendered.append(rel_path)

                        # 4. Visual Inspection Loop (Observe still & check for tuning)
                        prior_inspection = self.inspector.inspect_frame_still(
                            cid=cid,
                            image_path=canonical_target,
                            context={
                                "line": event.get("line", ""),
                                "location_name": context.locations.get(event.get("location_id", ""), {}).get("name", ""),
                                "cast_names": [context.cast.get(c, {}).get("name", c) for c in event.get("cast_ids", [])],
                            },
                        )

                        # 5. Image-sensitive tuning while it's cheaper
                        if prior_inspection.needs_tuning and prior_inspection.tuning_instruction:
                            if progress_callback:
                                progress_callback(
                                    f"Frame #{seq} tuning: {prior_inspection.tuning_instruction[:60]}...",
                                    percent,
                                )
                            tuned_path = await self.tune_frame_still(
                                cid=cid,
                                still_path=canonical_target,
                                tuning_instruction=prior_inspection.tuning_instruction,
                                references=references,
                            )
                            if tuned_path and tuned_path.is_file():
                                if tuned_path != canonical_target:
                                    shutil.copyfile(tuned_path, canonical_target)
                                if compat_target != canonical_target and tuned_path != compat_target:
                                    shutil.copyfile(tuned_path, compat_target)
                                report.tuned.append(canonical_target.relative_to(self.project_dir).as_posix())
                                # Re-inspect tuned image to verify and guide next shot
                                prior_inspection = self.inspector.inspect_frame_still(
                                    cid=cid,
                                    image_path=canonical_target,
                                    context={
                                        "line": event.get("line", ""),
                                        "location_name": context.locations.get(event.get("location_id", ""), {}).get("name", ""),
                                        "cast_names": [context.cast.get(c, {}).get("name", c) for c in event.get("cast_ids", [])],
                                    },
                                )

                        report.inspections.append(prior_inspection.to_dict())

                        # 6. Mechanically update the living 8-up storyboard PDF
                        pdf_path, page_paths = self.storyboard_builder.build_storyboard(context)
                        report.storyboard_pdf = str(pdf_path.relative_to(self.project_dir).as_posix() if pdf_path.is_file() else None)
                        report.storyboard_pages = [str(p.relative_to(self.project_dir).as_posix()) for p in page_paths]

                        if progress_callback:
                            obs_snippet = prior_inspection.observation[:70] + "..." if len(prior_inspection.observation) > 70 else prior_inspection.observation
                            progress_callback(f"Frame #{seq} compiled to storyboard ({obs_snippet})", percent)

                    except Exception as exc:
                        logger.error("Failed to render frame for %s: %s", cid, exc)
                        report.failed.append({"cid": cid, "error": str(exc)})
                        if progress_callback:
                            progress_callback(f"Frame #{seq} render issue: {exc}", percent)

        finally:
            pass

        # Final mechanical storyboard update
        pdf_path, page_paths = self.storyboard_builder.build_storyboard(context)
        report.storyboard_pdf = str(pdf_path.relative_to(self.project_dir).as_posix() if pdf_path.is_file() else None)
        report.storyboard_pages = [str(p.relative_to(self.project_dir).as_posix()) for p in page_paths]

        report.elapsed_s = time.time() - start_time
        if progress_callback:
            progress_callback(
                f"Completed Frame Directing: {len(report.rendered)} rendered, "
                f"{len(report.tuned)} tuned, {len(report.skipped)} cached.",
                100,
            )

        # Stamp production state
        self._stamp_production_state(report)
        return report

    def _stamp_production_state(self, report: FrameDirectingReport) -> None:
        """Update production state records so project graph recognises the frames."""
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
                    "image_artifact_id": r,
                    "status": "complete",
                    "updated_at": time.time(),
                }
            prod_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception as exc:
            logger.warning("Failed to stamp production state for frames: %s", exc)
