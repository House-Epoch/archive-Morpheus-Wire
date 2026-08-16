from __future__ import annotations

import json
from pathlib import Path

from pipeline.storyatom.graph_handle import PictureUnit
from pipeline.storyatom.recovery import reconcile_storyatom_production
from web.workspace_workers import _failed_items_from_row


class _FakeStoryAtom:
    def __init__(self, root: Path, *, frame_count: int = 0, missing: set[str] | None = None) -> None:
        self.project_dir = root
        self.ready = True
        self.production = {"artifacts": {}}
        self._missing = set(missing or set())
        self._pictures = [
            PictureUnit(
                cid=f"frame_scene_0001_{index:04d}",
                kind="frame",
                fields={"composition": f"frame {index}"},
                image_prompt=f"draw frame {index}",
            )
            for index in range(1, frame_count + 1)
        ]
        for picture in self._pictures:
            if picture.cid in self._missing:
                continue
            self.production["artifacts"][picture.cid] = {
                "status": "complete",
                "image_artifact_id": f"frames/composed/{picture.cid}.png",
                "storage_bucket": "project-media",
                "storage_object_path": f"frames/composed/{picture.cid}.png",
            }
        self._scenes = [{"cid": "scene_0001", "title": "One"}]
        self._beats = [{"cid": "beat_0001", "scene_id": "scene_0001", "description": "A door opens."}]
        self._script = "# Script\n\n## Scene 1: One\n\n### beat_0001\nA door opens.\n"
        self._stage3 = True

    def pictures(self):
        return list(self._pictures)

    def image_available(self, cid: str) -> bool:
        return cid not in self._missing

    def unit_is_current(self, picture: PictureUnit, *, video: bool = False) -> bool:
        return True

    def video_available(self, cid: str) -> bool:
        return False

    def page_available(self, cid: str) -> bool:
        return False

    def page_is_current(self, cid: str) -> bool:
        return True

    def pages(self):
        return []

    def panels(self):
        return []

    def nodes(self, prefix: str):
        return []

    def cast(self):
        return []

    def ages_for_cast(self, cast_id: str):
        return []

    def scenes(self):
        return list(self._scenes)

    def beats(self):
        return list(self._beats)

    def stage3_authored(self):
        return self._stage3

    def script_markdown(self):
        return self._script

    def _artifact_available(self, cid: str, field: str) -> bool:
        row = self.production["artifacts"].get(cid) or {}
        return bool(row.get(field) or (field == "artifact_id" and row.get("artifact_id")))


def _write_scope(root: Path, scope: str = "film") -> None:
    source = root / "source_files"
    source.mkdir(parents=True, exist_ok=True)
    (source / "onboarding_config.json").write_text(
        json.dumps({"projectScope": scope, "projectScopes": [scope]}),
        encoding="utf-8",
    )


def test_recovery_reports_only_the_one_missing_frame(tmp_path: Path) -> None:
    _write_scope(tmp_path)
    missing = {"frame_scene_0001_0056"}
    sa = _FakeStoryAtom(tmp_path, frame_count=56, missing=missing)

    recovery = reconcile_storyatom_production(tmp_path, graph=sa)
    frames = recovery["frames"]

    assert frames["expected"] == 56
    assert frames["complete"] == 55
    assert frames["missing"] == ["frame_scene_0001_0056"]
    assert frames["retryTargets"] == ["frame_scene_0001_0056"]
    assert frames["recoverable"] is True
    assert frames["ready"] is False


def test_script_surface_requires_substantive_scope_complete_content(tmp_path: Path) -> None:
    _write_scope(tmp_path)
    sa = _FakeStoryAtom(tmp_path)

    ready = reconcile_storyatom_production(tmp_path, graph=sa)["script"]
    assert ready["ready"] is True
    assert ready["source"] == "storyatom.graph"
    assert "A door opens." in ready["text"]
    assert ready["contentHash"]

    # Stage-3-ish evidence alone is not enough. This is the historical awkward
    # gate shape: chrono/structural facts say "authored" while the actual review
    # surface contains no usable script.
    sa._script = "# Script\n"
    empty = reconcile_storyatom_production(tmp_path, graph=sa)["script"]
    assert empty["ready"] is False
    assert empty["missing"] == ["script_surface"]
    assert empty["text"] == ""


def test_worker_failed_items_promote_exact_retry_targets() -> None:
    row = {
        "payload": {
            "failedItems": [
                {
                    "kind": "frame",
                    "id": "frame_scene_0004_0011",
                    "status": "failed",
                    "errorType": "provider returned no image",
                }
            ]
        }
    }
    items = _failed_items_from_row(row)
    assert items == [
        {
            "id": "frame_scene_0004_0011",
            "kind": "frame",
            "status": "failed",
            "errorType": "provider returned no image",
        }
    ]
