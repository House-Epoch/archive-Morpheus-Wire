"""Regressions for review findings on the Story Atom Video-v2 handler boundary."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import pipeline.media.export as media_export
from pipeline.storyatom.packages import VIDEO_CONSUME_ALLOWED_GAP_KINDS
from pipeline.storyatom.packages.clip_runtime import VIDEO_V2_SCHEMA
from pipeline.storyatom.packages.execute import _v2_extension_transport, clip_owned_prompt
from pipeline.storyatom.packages.resolver import binding_requirements


def _package(*, extension_s: int = 11, extension_timeline: list[dict] | None = None) -> dict:
    if extension_timeline is None:
        extension_timeline = [
            {"kind": "move", "start_s": 0.0, "end_s": 9.0, "cue": "phase one"},
            {"kind": "settle", "start_s": 9.0, "end_s": float(extension_s), "cue": "phase two"},
        ]
    return {
        "schema": VIDEO_V2_SCHEMA,
        "package_kind": "clip",
        "package_id": "clip_scene_0001_0001",
        "clip_id": "clip_scene_0001_0001",
        "container_id": "scene_0001",
        "sequence": 1,
        "frames": [{"frame_id": "frame_scene_0001_0001", "role": "opening_anchor", "order": 1}],
        "frames_consumed": ["frame_scene_0001_0001"],
        "opening_anchor_context": {
            "frame_id": "frame_scene_0001_0001",
            "role": "opening_anchor",
            "authored_frame": {"composition": "The primary beat begins."},
        },
        "duration_s": 6,
        "voices": [],
        "acting": {"dialogue": []},
        "motion": {
            "direction": "Move through the authored primary beat.",
            "timeline": [{"kind": "primary_move", "start_s": 0.0, "end_s": 6.0, "cue": "primary authored cue"}],
        },
        "extension": {
            "required": True,
            "budget_s": extension_s,
            "dialogue": [],
            "motion_direction": "Continue the authored extension from beginning to end.",
            "timeline": extension_timeline,
        },
        "references": {
            "required": [
                {
                    "reference_id": "frame_scene_0001_0001",
                    "role": "opening_anchor",
                    "required": True,
                }
            ],
            "optional": [],
        },
        "tail_state": {},
        "provider_ready": True,
    }


def test_primary_motion_timeline_does_not_enter_provider_prompt() -> None:
    prompt = clip_owned_prompt(_package())
    assert "Move through the authored primary beat." in prompt
    assert "primary authored cue" not in prompt
    assert "[MOTION TIMELINE — STORY ATOM PRIMARY]" not in prompt
    assert '"kind": "primary_move"' not in prompt
    assert '"start_s": 0.0' not in prompt
    assert "frame_ids" not in prompt


def test_eleven_second_extension_partitions_exactly_nine_plus_two() -> None:
    prompts, durations = _v2_extension_transport(_package(extension_s=11), 11)
    assert durations == (9.0, 2.0)
    assert sum(durations) == 11.0
    assert "phase one" not in prompts[0]
    assert "phase two" not in prompts[0]
    assert "phase two" not in prompts[1]
    assert "Continue the authored extension from beginning to end." in prompts[0]
    assert "9.00s through 11.00s" in prompts[1]
    assert "[MOTION TIMELINE" not in prompts[0]
    assert "[MOTION TIMELINE" not in prompts[1]


def test_fourteen_second_extension_remains_ten_plus_four() -> None:
    package = _package(
        extension_s=14,
        extension_timeline=[
            {"kind": "move", "start_s": 0.0, "end_s": 10.0, "cue": "first ten"},
            {"kind": "settle", "start_s": 10.0, "end_s": 14.0, "cue": "last four"},
        ],
    )
    _prompts, durations = _v2_extension_transport(package, 14)
    assert durations == (10.0, 4.0)
    assert sum(durations) == 14.0


def test_multicall_extension_without_authored_motion_timeline_fails_closed() -> None:
    package = _package(extension_s=14, extension_timeline=[])
    with pytest.raises(RuntimeError, match="carries no authored extension.timeline"):
        _v2_extension_transport(package, 14)


def test_required_extra_identity_becomes_a_required_binding() -> None:
    package = _package()
    package["references"] = {
        "required": [
            {
                "reference_id": "frame_scene_0001_0001",
                "role": "opening_anchor",
                "required": True,
            },
            {
                "reference_id": "xtr_vendor_01",
                "role": "extra_identity",
                "entity_id": "xtr_vendor_01",
                "required": True,
            }
        ],
        "optional": [],
    }
    requirements = binding_requirements(package)
    assert len(requirements) == 2
    assert requirements[1].role == "extra"
    assert requirements[1].keys["cid"] == "xtr_vendor_01"
    assert requirements[1].required is True


def test_v2_export_orders_logical_clips_by_package_sequence(monkeypatch, tmp_path) -> None:
    records = [
        SimpleNamespace(
            identity="clip_b",
            sequence=2,
            package={"schema": VIDEO_V2_SCHEMA, "clip_id": "clip_b"},
        ),
        SimpleNamespace(
            identity="clip_a",
            sequence=1,
            package={"schema": VIDEO_V2_SCHEMA, "clip_id": "clip_a"},
        ),
    ]

    class Registry:
        def clips_in_order(self):
            return sorted(records, key=lambda record: record.sequence)

    monkeypatch.setattr(
        media_export,
        "resolve_package_authority",
        lambda *_args, **_kwargs: SimpleNamespace(
            lane="video_v2_package",
            registry=Registry(),
        ),
    )
    monkeypatch.setattr(
        media_export,
        "plan_packages",
        lambda *_args, **_kwargs: [
            SimpleNamespace(
                identity="clip_a",
                readiness="complete",
                production={"video_artifact_id": "video/a.mp4"},
            ),
            SimpleNamespace(
                identity="clip_b",
                readiness="complete",
                production={"video_artifact_id": "video/b.mp4"},
            ),
        ],
    )
    sa = SimpleNamespace(project_dir=tmp_path, production={})
    ids, rels = media_export._v2_export_rows(sa, "film")
    assert ids == ["clip_a", "clip_b"]
    assert rels == ["video/a.mp4", "video/b.mp4"]


def test_v2_export_keeps_stale_rendered_clip_and_threads_expected_revision(
    monkeypatch, tmp_path
) -> None:
    record = SimpleNamespace(
        identity="pkg_clip_a",
        sequence=1,
        package={"schema": VIDEO_V2_SCHEMA, "clip_id": "clip_a"},
    )
    seen: dict[str, object] = {}

    class Registry:
        def clips_in_order(self):
            return [record]

    def authority(*_args, **kwargs):
        seen.update(kwargs)
        return SimpleNamespace(lane="video_v2_package", registry=Registry())

    monkeypatch.setattr(media_export, "resolve_package_authority", authority)
    monkeypatch.setattr(
        media_export,
        "plan_packages",
        lambda *_args, **_kwargs: [
            SimpleNamespace(
                identity="pkg_clip_a",
                readiness="stale",
                production={
                    "video_artifact_id": "video/old.mp4",
                    "artifact_alias_of": "pkg_old_clip",
                },
            )
        ],
    )
    sa = SimpleNamespace(project_dir=tmp_path, production={})

    ids, rels = media_export._v2_export_rows(
        sa,
        "film",
        expected_authoring_revision="sha256:current",
    )

    assert seen["expected_authoring_revision"] == "sha256:current"
    assert seen["allowed_gap_kinds"] == VIDEO_CONSUME_ALLOWED_GAP_KINDS
    assert ids == ["pkg_clip_a"]
    assert rels == ["video/old.mp4"]
