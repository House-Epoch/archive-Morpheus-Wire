"""Story Atom decides how many clips a cut has, not the frame count.

`clip_id` is the v2 ship unit and `frames_consumed` is a LIST -- several frames
collapse into one billable generation. Three separate places had instead been
counting frames and calling them clips:

* `recovery._clips` fell back to one lane entry per frame carrying a video
  prompt, keyed by the FRAME cid;
* `media/items.expected_items(sa, "clips")` priced one slot per authored frame
  (PR #455, to clear a gate 409);
* `media_plan.build_phase5_plan` planned one clip per beat and degraded to
  `mode="per_frame_fallback"` whenever multi-frame R2V was unverified.

Live `Brandon`, 2026-08-17: 30 frames -> 30 "clips", every one keyed by a frame
id (`frame_scene_0001_0001`), 823 credits held to render a cut shaped wrong.

The rule these tests hold: when Story Atom has packaged the cut, the clip set is
the package's. When it has packaged everything *except* clips, that is a failure
of the video waves and must be reported -- not replaced with a different cut.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.storyatom.packages.reader import HANDOFF_FORMAT


def _clip_package(clip_id: str, frames: list[str], *, sequence: int, duration: int = 4) -> dict:
    """A clip that consumes several frames -- the shape the old code lost."""
    return {
        "schema": "storyatom.video_generation.v2",
        "package_kind": "clip",
        "package_id": f"pkg_{clip_id}",
        "sequence": sequence,
        "clip_id": clip_id,
        "frames_consumed": frames,
        "duration_s": duration,
        "provider_ready": True,
        "reference_bindings": {
            "cast": [], "presence": [], "props": [], "places": [], "carried": []
        },
    }


def _frame_package(frame_id: str, *, sequence: int) -> dict:
    return {
        "package_kind": "frame",
        "package_id": f"pkg_{frame_id}",
        "sequence": sequence,
        "frame_id": frame_id,
        "prompt": f"render {frame_id}",
        "provider_ready": True,
        "reference_bindings": {
            "cast": [], "presence": [], "props": [], "places": [], "carried": []
        },
    }


def _project(tmp_path: Path, packages: list[dict]) -> Path:
    project = tmp_path / "project"
    graph_dir = project / "story_atom" / "sw_test" / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (project / "source_files").mkdir(parents=True, exist_ok=True)
    (project / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"projectScope": "short_story", "projectScopes": ["short_story"]}),
        encoding="utf-8",
    )
    # A readable Story Atom graph is what makes the cut Story Atom's to own --
    # the guard keys on it, so the fixture has to be a real SA project.
    (graph_dir / "project_graph.json").write_text(
        json.dumps(
            {
                "schema": "storyatom.graph/v1.5",
                "nodes": [
                    {"cid": "scene_0001", "fields": {"title": "the session", "number": 1}},
                    {"cid": "beat_scene_0001_0001", "fields": {"summary": "a take"}},
                ],
            }
        ),
        encoding="utf-8",
    )
    (graph_dir / "generation_packages.json").write_text(
        json.dumps(
            {
                "format": HANDOFF_FORMAT,
                "families": sorted({str(p["package_kind"]).split("_")[0] for p in packages}),
                "package_count": len(packages),
                "packages": packages,
                "gaps": [],
            }
        ),
        encoding="utf-8",
    )
    return project


# ── the package owns the count ─────────────────────────────────────────────


def test_ten_frames_can_be_three_clips(tmp_path: Path) -> None:
    """The whole point: frames collapse into clips, so the counts differ."""
    from pipeline.storyatom.packages import PackageRegistry

    frames = [f"frame_scene_0001_{i:04d}" for i in range(1, 11)]
    packages = [_frame_package(f, sequence=i) for i, f in enumerate(frames, start=1)]
    packages += [
        _clip_package("clip_scene_0001_0001", frames[0:4], sequence=1),
        _clip_package("clip_scene_0001_0002", frames[4:8], sequence=2),
        _clip_package("clip_scene_0001_0003", frames[8:10], sequence=3),
    ]
    project = _project(tmp_path, packages)

    clips = PackageRegistry.load(project).of_kind("clip")
    assert len(clips) == 3, "the cut has three clips, not ten"
    consumed = [f for record in clips for f in record.package["frames_consumed"]]
    assert len(consumed) == 10, "every frame is still accounted for"


def test_clip_identity_is_a_clip_id_not_a_frame_id(tmp_path: Path) -> None:
    """Brandon's tell: the clips lane listed `frame_scene_0001_0001`."""
    from pipeline.storyatom.packages import PackageRegistry

    project = _project(
        tmp_path,
        [_clip_package("clip_scene_0001_0001", ["frame_scene_0001_0001"], sequence=1)],
    )
    record = PackageRegistry.load(project).of_kind("clip")[0]
    assert record.package["clip_id"].startswith("clip_")
    assert not record.package["clip_id"].startswith("frame_")


def test_duration_comes_from_the_package_not_a_worst_case(tmp_path: Path) -> None:
    """The 823-credit hold priced every clip at the 10s clamp."""
    from pipeline.storyatom.packages import PackageRegistry

    project = _project(
        tmp_path,
        [_clip_package("clip_a", ["frame_1", "frame_2"], sequence=1, duration=4)],
    )
    record = PackageRegistry.load(project).of_kind("clip")[0]
    assert record.package["duration_s"] == 4


def test_clip_pricing_allows_only_clip_local_video_v2_findings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pricing and execution must accept the same healthy clip siblings."""
    from pipeline.media.items import expected_items
    from pipeline.storyatom.graph_handle import open_story_atom_graph

    project = _project(
        tmp_path,
        [
            _clip_package(
                "clip_scene_0001_0001",
                ["frame_scene_0001_0001"],
                sequence=1,
            )
        ],
    )
    manifest_path = (
        project
        / "story_atom"
        / "sw_test"
        / "graph"
        / "generation_packages.json"
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["packages"][0]["package_id"] = "clip_scene_0001_0001"
    manifest["authoring_revision"] = "sha256:test-video-revision"
    manifest["gaps"] = [
        {
            "kind": "video_v2_reference_outside_clip",
            "where": "clip_scene_0009_0001",
            "detail": "a later blocked clip must not hide this ready sibling",
        }
    ]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    from types import SimpleNamespace

    import pipeline.storyatom.packages as packages_module
    from pipeline.storyatom.packages import PackageRegistry

    registry = PackageRegistry.load(project, allow_legacy=True)
    observed: dict[str, object] = {}

    def _authority(*_args, **kwargs):
        observed.update(kwargs)
        return SimpleNamespace(registry=registry)

    monkeypatch.setattr(packages_module, "resolve_package_authority", _authority)

    story_atom = open_story_atom_graph(project)
    assert expected_items(
        story_atom,
        "clips",
        only=("clip_scene_0001_0001",),
    ) == ("clip:clip_scene_0001_0001",)
    assert "video_v2_*" in observed["allowed_gap_kinds"]


# ── the guard ──────────────────────────────────────────────────────────────


def _runtime(project: Path):
    from types import SimpleNamespace

    from pipeline.ensemble.media_runtime import EnsembleMediaRuntime

    return EnsembleMediaRuntime(
        SimpleNamespace(
            project_dir=project,
            config={"projectScope": "short_story", "projectScopes": ["short_story"]},
            _graph=lambda: None,
        ),
        require_spend=False,
    )


def test_clips_are_built_in_story_atom_sequence_not_manifest_order(
    tmp_path: Path,
) -> None:
    """A cut IS an ordering, and the manifest array is not a promise of it.

    `merge_manifests` unions by identity with later files winning, so a merged
    handoff can hold the clips out of order. Generation is order-sensitive (an
    extension continues the clip before it) and export already assembles by
    `sequence` -- reading the array in the render path meant a cut could be
    generated in one order and shipped in another.
    """
    from pipeline.storyatom.packages import PackageRegistry

    shuffled = [
        _clip_package("clip_c", ["frame_5"], sequence=3),
        _clip_package("clip_a", ["frame_1"], sequence=1),
        _clip_package("clip_b", ["frame_3"], sequence=2),
    ]
    project = _project(tmp_path, shuffled)
    registry = PackageRegistry.load(project)

    assert [r.package["clip_id"] for r in registry.of_kind("clip")] == [
        "clip_c", "clip_a", "clip_b",
    ], "precondition: the manifest really is out of order"
    assert [r.package["clip_id"] for r in registry.clips_in_order()] == [
        "clip_a", "clip_b", "clip_c",
    ]


def test_unsequenced_clips_sort_last_in_manifest_order(tmp_path: Path) -> None:
    """A partially-sequenced handoff must degrade predictably, not reshuffle."""
    from pipeline.storyatom.packages import PackageRegistry

    packages = [
        _clip_package("clip_b", ["frame_2"], sequence=2),
        _clip_package("clip_x", ["frame_9"], sequence=1),
    ]
    packages[1]["sequence"] = None
    project = _project(tmp_path, packages)

    ordered = [r.package["clip_id"] for r in PackageRegistry.load(project).clips_in_order()]
    assert ordered == ["clip_b", "clip_x"], "sequenced first, unsequenced trailing"


def test_global_logical_sequence_wins_when_scene_local_sequences_restart(
    tmp_path: Path,
) -> None:
    from pipeline.storyatom.packages import PackageRegistry

    packages = [
        _clip_package("clip_scene_0001_0001", ["frame_1"], sequence=1),
        _clip_package("clip_scene_0001_0002", ["frame_2"], sequence=2),
        _clip_package("clip_scene_0002_0001", ["frame_3"], sequence=1),
    ]
    packages[0]["logical_sequence"] = 1
    packages[1]["logical_sequence"] = 2
    packages[2]["logical_sequence"] = 3
    project = _project(tmp_path, packages)

    ordered = [
        record.package["clip_id"]
        for record in PackageRegistry.load(project).clips_in_order()
    ]

    assert ordered == [
        "clip_scene_0001_0001",
        "clip_scene_0001_0002",
        "clip_scene_0002_0001",
    ]


def test_duplicate_logical_sequences_preserve_authored_manifest_order(
    tmp_path: Path,
) -> None:
    from pipeline.storyatom.packages import PackageRegistry

    packages = [
        _clip_package("clip_scene_0001_0001", ["frame_1"], sequence=1),
        _clip_package("clip_scene_0001_0002", ["frame_2"], sequence=2),
        _clip_package("clip_scene_0002_0001", ["frame_3"], sequence=1),
    ]
    packages[0]["logical_sequence"] = 1
    packages[1]["logical_sequence"] = 2
    packages[2]["logical_sequence"] = 1
    project = _project(tmp_path, packages)

    ordered = [
        record.package["clip_id"]
        for record in PackageRegistry.load(project).clips_in_order()
    ]

    assert ordered == [
        "clip_scene_0001_0001",
        "clip_scene_0001_0002",
        "clip_scene_0002_0001",
    ]


def test_a_handoff_with_frames_but_no_clips_refuses_the_legacy_planner(
    tmp_path: Path,
) -> None:
    """Exactly Brandon's state: wave 8 packaged, waves 9-11 authored no clips."""
    project = _project(
        tmp_path,
        [_frame_package(f"frame_scene_0001_{i:04d}", sequence=i) for i in range(1, 31)],
    )
    reason = _runtime(project)._clip_packages_expected_but_absent()

    assert reason is not None, "a v2 cut with no clip packages must not fall back"
    assert "no clip packages" in reason
    assert "per-frame" in reason, "the reason should name what it is refusing to do"


def test_a_packaged_cut_allows_rendering(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        [
            _frame_package("frame_scene_0001_0001", sequence=1),
            _clip_package("clip_scene_0001_0001", ["frame_scene_0001_0001"], sequence=2),
        ],
    )
    assert _runtime(project)._clip_packages_expected_but_absent() is None


def test_a_canonical_project_with_no_handoff_is_not_refused(tmp_path: Path) -> None:
    """The boundary is the handoff, not "is this Story Atom".

    A canonical project has no packaged cut to contradict, and there a prompted
    frame genuinely IS a clip -- the authored v1.5 model, which
    `gate_facts()["expected_clip_count"]` counts the same way. An earlier draft
    of this guard refused these too and broke a supported path
    (test_partial_canonical_clips_advance_to_video_generation_but_not_review).
    """
    project = _project(tmp_path, [])
    (project / "story_atom" / "sw_test" / "graph" / "generation_packages.json").unlink()

    assert _runtime(project)._clip_packages_expected_but_absent() is None


def test_a_project_with_no_story_atom_graph_keeps_the_old_path(tmp_path: Path) -> None:
    """Pre-package projects still have to render; the guard is not a blanket ban.

    This is the only remaining caller of the legacy planner, and it retires
    with graph-v5.
    """
    project = tmp_path / "legacy"
    (project / "source_files").mkdir(parents=True, exist_ok=True)
    assert _runtime(project)._clip_packages_expected_but_absent() is None


def test_an_unreadable_registry_is_not_a_verdict(tmp_path: Path, monkeypatch) -> None:
    """A read failure must not masquerade as "Story Atom authored no clips"."""
    project = _project(tmp_path, [_frame_package("frame_a", sequence=1)])
    import pipeline.storyatom.packages as packages_mod

    def _boom(*_a, **_k):
        raise RuntimeError("registry unreadable")

    monkeypatch.setattr(packages_mod.PackageRegistry, "load", classmethod(_boom))
    assert _runtime(project)._clip_packages_expected_but_absent() is None
