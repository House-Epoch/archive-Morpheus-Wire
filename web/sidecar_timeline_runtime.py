"""Runtime adapter for sidecar timeline route helpers."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from web import sidecar_timeline_helpers as _helpers
from web.workspace_state import load_timeline_overrides, save_timeline_overrides


@dataclass(frozen=True)
class SidecarTimelineRuntime:
    project_dir: Callable[[], Path]
    load_json: Callable[[Path, Any], Any]
    workspace_snapshot: Callable[[str], dict[str, Any]]

    def timeline_overrides(self) -> dict[str, Any]:
        return load_timeline_overrides(self.project_dir())

    def save_timeline_overrides(self, overrides: dict[str, Any]) -> None:
        save_timeline_overrides(self.project_dir(), overrides)

    def helper_context(self) -> _helpers.TimelineHelperContext:
        return _helpers.TimelineHelperContext(
            project_dir=self.project_dir(),
            load_json=self.load_json,
            workspace_snapshot=self.workspace_snapshot,
        )

    def timeline_prompt_path(self, frame_id: str, kind: str) -> Path:
        return _helpers.timeline_prompt_path(self.project_dir(), frame_id, kind)

    def normalize_timeline_duration(self, value: float | int | None) -> float:
        return _helpers.normalize_timeline_duration(value)

    def normalize_video_request_duration(self, value: float | int | None) -> int:
        return _helpers.normalize_video_request_duration(value)

    def normalize_timeline_trim(self, value: float | int | None) -> float:
        return _helpers.normalize_timeline_trim(value)

    def timeline_image_rel_from_url(self, image_url: str | None) -> str | None:
        return _helpers.timeline_image_rel_from_url(image_url)

    def set_timeline_frame_duration(
        self,
        frame_id: str,
        duration: float,
        overrides: dict[str, Any],
    ) -> None:
        _helpers.set_timeline_frame_duration(
            frame_id,
            duration,
            overrides,
            context=self.helper_context(),
        )

    def set_timeline_frame_dialogue(
        self,
        frame_id: str,
        dialogue_id: str | None,
        overrides: dict[str, Any],
    ) -> None:
        _helpers.set_timeline_frame_dialogue(frame_id, dialogue_id, overrides)

    def set_timeline_frame_trim(
        self,
        frame_id: str,
        overrides: dict[str, Any],
        *,
        trim_start: float | None = None,
        trim_end: float | None = None,
    ) -> None:
        _helpers.set_timeline_frame_trim(
            frame_id,
            overrides,
            trim_start=trim_start,
            trim_end=trim_end,
        )

    def set_timeline_frame_image(self, frame_id: str, image_rel: str, overrides: dict[str, Any]) -> None:
        _helpers.set_timeline_frame_image(frame_id, image_rel, overrides)

    def set_timeline_frame_prompt(self, frame_id: str, prompt: str, overrides: dict[str, Any]) -> None:
        _helpers.set_timeline_frame_prompt(
            frame_id,
            prompt,
            overrides,
            context=self.helper_context(),
        )

    def set_timeline_dialogue_override(
        self,
        dialogue_id: str,
        field: str,
        value: Any,
        overrides: dict[str, Any],
    ) -> None:
        _helpers.set_timeline_dialogue_override(dialogue_id, field, value, overrides)

    def redistribute_dialogue_frames(
        self,
        project_id: str,
        dialogue_id: str,
        overrides: dict[str, Any],
        *,
        pinned_frame_id: str | None = None,
        pinned_duration: float | None = None,
    ) -> None:
        _helpers.redistribute_dialogue_frames(
            project_id,
            dialogue_id,
            overrides,
            context=self.helper_context(),
            pinned_frame_id=pinned_frame_id,
            pinned_duration=pinned_duration,
        )
