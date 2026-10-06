"""Visual Inspector for Morpheus Wire.

Performs cinematographic visual inspection on generated stills and video clips.
The observation loop is non-destructive (never halts or rejects), providing
continuity guidance (framing, lighting, character positions, camera motion)
to inform the subsequent prompt in the directing loop.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional
import requests

logger = logging.getLogger("morpheus.directing.visual_inspector")


@dataclass
class FrameInspectionResult:
    cid: str
    image_path: str
    observation: str
    framing: str = ""
    lighting: str = ""
    palette: str = ""
    character_positions: str = ""
    continuity_guidance: str = ""
    needs_tuning: bool = False
    tuning_instruction: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class VideoInspectionResult:
    cid: str
    video_path: str
    observation: str
    camera_motion: str = ""
    subject_action: str = ""
    motion_termination: str = ""
    continuity_guidance: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class VisualInspector:
    """Multimodal cinematographic inspection engine for stills and video clips."""

    def __init__(self, project_dir: Path | str):
        self.project_dir = Path(project_dir).resolve()
        self.frames_inspection_log = self.project_dir / "frames" / "inspections.json"
        self.video_inspection_log = self.project_dir / "video" / "inspections.json"
        self.xai_key = os.getenv("XAI_API_KEY", "").strip()
        self.openai_key = os.getenv("OPENAI_API_KEY", "").strip()
        self.openai_base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip()
        self.gemini_key = os.getenv("GEMINI_API_KEY", "").strip()

    def _call_vision_model(self, image_path: Path, system_prompt: str, user_prompt: str) -> Optional[str]:
        """Call multimodal LLM with image base64."""
        if not image_path.is_file():
            return None

        try:
            with open(image_path, "rb") as f:
                b64_data = base64.b64encode(f.read()).decode("utf-8")
        except Exception as exc:
            logger.warning("Failed to encode image %s for inspection: %s", image_path, exc)
            return None

        mime = "image/jpeg" if image_path.suffix.lower() in (".jpg", ".jpeg") else "image/png"
        data_uri = f"data:{mime};base64,{b64_data}"

        # 1. Try xAI Grok Vision
        if self.xai_key:
            for model_cand in ["grok-4.3", "grok-4.20-0309-non-reasoning", "grok-4.5"]:
                try:
                    headers = {
                        "Authorization": f"Bearer {self.xai_key}",
                        "Content-Type": "application/json",
                    }
                    payload = {
                        "model": model_cand,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {
                                "role": "user",
                                "content": [
                                    {"type": "text", "text": user_prompt},
                                    {"type": "image_url", "image_url": {"url": data_uri}},
                                ],
                            },
                        ],
                        "max_tokens": 300,
                        "temperature": 0.3,
                    }
                    resp = requests.post(
                        "https://api.x.ai/v1/chat/completions",
                        headers=headers,
                        json=payload,
                        timeout=30.0,
                    )
                    if resp.status_code == 200:
                        content = resp.json()["choices"][0]["message"]["content"]
                        if content and content.strip():
                            return content.strip()
                except Exception as exc:
                    logger.debug("xAI model %s vision call failed: %s", model_cand, exc)

        # 2. Try OpenAI compatible vision endpoint
        if self.openai_key:
            try:
                headers = {
                    "Authorization": f"Bearer {self.openai_key}",
                    "Content-Type": "application/json",
                }
                payload = {
                    "model": os.getenv("OPENAI_MODEL", "gpt-4o"),
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": user_prompt},
                                {"type": "image_url", "image_url": {"url": data_uri}},
                            ],
                        },
                    ],
                    "max_tokens": 300,
                    "temperature": 0.3,
                }
                resp = requests.post(
                    f"{self.openai_base.rstrip('/')}/chat/completions",
                    headers=headers,
                    json=payload,
                    timeout=30.0,
                )
                if resp.status_code == 200:
                    content = resp.json()["choices"][0]["message"]["content"]
                    if content and content.strip():
                        return content.strip()
            except Exception as exc:
                logger.debug("OpenAI vision call failed: %s", exc)

        return None

    def inspect_frame_still(
        self,
        cid: str,
        image_path: Path | str,
        context: Optional[Dict[str, Any]] = None,
    ) -> FrameInspectionResult:
        """Inspect a generated frame still to extract visual continuity data for the next prompt."""
        path = Path(image_path).resolve()
        ctx = context or {}
        event_line = ctx.get("line", "")
        location_name = ctx.get("location_name", "")
        cast_names = ctx.get("cast_names", [])

        system_prompt = (
            "You are the Director of Photography for a high-end cinematic feature film. "
            "Your role is to inspect the newly rendered still image and extract precise visual notes "
            "so the director and prompt author can maintain flawless visual and lighting continuity "
            "in the subsequent shot."
        )

        user_prompt = (
            f"Shot context: {event_line}\n"
            f"Location: {location_name}\n"
            f"Characters: {', '.join(cast_names) if cast_names else 'None'}\n\n"
            "Inspect this cinematic still. Describe in 2-3 concise sentences:\n"
            "1. Camera framing & angle (wide, medium, close-up, Dutch angle, eye-level)\n"
            "2. Subject placement and pose (where characters are in the frame, direction they face)\n"
            "3. Key lighting direction & color palette (dominant color accents, shadows, speculars)\n"
            "4. Specific continuity guidance for the next shot in this scene."
        )

        observation_text = self._call_vision_model(path, system_prompt, user_prompt)

        if not observation_text:
            # Fallback deterministic continuity observation based on context
            cast_desc = f"with {', '.join(cast_names)} in position" if cast_names else "environmental framing"
            observation_text = (
                f"Framed at {location_name or 'the scene location'} {cast_desc}. "
                f"Lighting established from ambient and practical sources matching '{event_line}'. "
                f"Maintain consistent color temperature, contrast, and subject wardrobe for continuity."
            )

        # Check for tuning need
        needs_tuning = False
        tuning_instruction = ""
        if "TUNING NEEDED:" in observation_text:
            parts = observation_text.split("TUNING NEEDED:", 1)
            observation_text = parts[0].strip()
            tuning_instruction = parts[1].strip().split("\n")[0]
            needs_tuning = True
        elif cast_names and any(
            f"no {name.lower()}" in observation_text.lower()
            or f"{name.lower()} is missing" in observation_text.lower()
            or f"without {name.lower()}" in observation_text.lower()
            for name in cast_names
        ):
            needs_tuning = True
            tuning_instruction = f"Re-anchor and emphasize presence of {', '.join(cast_names)} matching character reference turnaround."

        # Build continuity guidance
        continuity_note = observation_text
        if len(continuity_note) > 280:
            continuity_note = continuity_note[:277] + "..."

        result = FrameInspectionResult(
            cid=cid,
            image_path=str(path.relative_to(self.project_dir).as_posix() if path.is_relative_to(self.project_dir) else path),
            observation=observation_text,
            continuity_guidance=continuity_note,
            needs_tuning=needs_tuning,
            tuning_instruction=tuning_instruction,
        )

        self._save_frame_inspection(result)
        return result

    def inspect_video_clip(
        self,
        cid: str,
        video_path: Path | str,
        context: Optional[Dict[str, Any]] = None,
    ) -> VideoInspectionResult:
        """Inspect a generated video clip (by sampling its final frame) to guide the next clip's motion."""
        path = Path(video_path).resolve()
        ctx = context or {}
        event_line = ctx.get("line", "")
        motion_prompt = ctx.get("motion_prompt", "")

        # Extract last frame using ffmpeg
        temp_frame = path.with_suffix(".last_frame.jpg")
        extracted_frame = False
        try:
            cmd = [
                "ffmpeg", "-y",
                "-sseof", "-0.5",
                "-i", str(path),
                "-update", "1",
                "-q:v", "2",
                str(temp_frame),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if proc.returncode == 0 and temp_frame.is_file():
                extracted_frame = True
        except Exception as exc:
            logger.debug("Failed to extract last frame from video: %s", exc)

        observation_text: Optional[str] = None
        if extracted_frame:
            system_prompt = (
                "You are the Film Director analyzing the final frame of the previous video clip. "
                "Describe how the camera and subjects completed their motion so the next incoming clip "
                "can cut smoothly without jarring discontinuity."
            )
            user_prompt = (
                f"Event beat: {event_line}\n"
                f"Motion direction applied: {motion_prompt}\n\n"
                "Inspect this final frame of the clip in 2 concise sentences:\n"
                "1. Ending framing and character resting poses.\n"
                "2. Direction and momentum the next clip should pick up from."
            )
            observation_text = self._call_vision_model(temp_frame, system_prompt, user_prompt)
            try:
                temp_frame.unlink(missing_ok=True)
            except Exception:
                pass

        if not observation_text:
            observation_text = (
                f"Clip motion concluded following: {motion_prompt or event_line}. "
                f"Incoming clip should preserve subject velocity, camera trajectory, and gaze direction."
            )

        result = VideoInspectionResult(
            cid=cid,
            video_path=str(path.relative_to(self.project_dir).as_posix() if path.is_relative_to(self.project_dir) else path),
            observation=observation_text,
            camera_motion=motion_prompt,
            continuity_guidance=observation_text[:280],
        )

        self._save_video_inspection(result)
        return result

    def _save_frame_inspection(self, result: FrameInspectionResult) -> None:
        """Record frame inspection to JSON."""
        try:
            self.frames_inspection_log.parent.mkdir(parents=True, exist_ok=True)
            log: Dict[str, Any] = {}
            if self.frames_inspection_log.is_file():
                try:
                    log = json.loads(self.frames_inspection_log.read_text(encoding="utf-8"))
                except Exception:
                    log = {}
            log[result.cid] = result.to_dict()
            self.frames_inspection_log.write_text(json.dumps(log, indent=2), encoding="utf-8")
        except Exception as exc:
            logger.warning("Failed to save frame inspection log: %s", exc)

    def _save_video_inspection(self, result: VideoInspectionResult) -> None:
        """Record video inspection to JSON."""
        try:
            self.video_inspection_log.parent.mkdir(parents=True, exist_ok=True)
            log: Dict[str, Any] = {}
            if self.video_inspection_log.is_file():
                try:
                    log = json.loads(self.video_inspection_log.read_text(encoding="utf-8"))
                except Exception:
                    log = {}
            log[result.cid] = result.to_dict()
            self.video_inspection_log.write_text(json.dumps(log, indent=2), encoding="utf-8")
        except Exception as exc:
            logger.warning("Failed to save video inspection log: %s", exc)
