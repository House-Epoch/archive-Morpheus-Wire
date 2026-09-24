"""Story authoring and maintenance use the bridge; Directors require a bound run."""
from __future__ import annotations

from pathlib import Path

import pytest

import pipeline.ensemble.worker_bridge as worker_bridge
from pipeline.ensemble.worker_bridge import build_command_plan, parse_args


def _args(
    operation: str | None,
    target_phase: int = 5,
    *,
    compat_export: bool = False,
    comic_pages: bool = False,
    project_dir: Path | None = None,
    only: tuple[str, ...] = (),
    expected_revision: str = "",
    media_only: bool = False,
):
    argv = [
        "--project-dir",
        str(project_dir or Path("/projects/project_1")),
        "--project-id",
        "project_1",
        "--target-phase",
        str(target_phase),
    ]
    if operation:
        argv.extend(["--operation", operation])
    if compat_export:
        argv.append("--compat-through-export")
    if comic_pages:
        argv.append("--comic-pages")
    for target in only:
        argv.extend(["--only", target])
    if expected_revision:
        argv.extend(["--expected-authoring-revision", expected_revision])
    if media_only:
        argv.append("--media-only")
    return parse_args(argv)


def _flag_value(command: list[str], flag: str) -> str:
    return command[command.index(flag) + 1]


def test_atom_outline_operation_runs_phases_zero_through_one() -> None:
    """atom_outline (Story Atom 1–4) maps to ensemble authoring through phase 1."""
    plan = build_command_plan(_args("atom_outline", target_phase=1))
    assert len(plan) == 1
    label, command = plan[0]
    assert label == "Story_Atom_authoring_stage_1"
    assert command[1:3] == ["-m", "pipeline.storyatom"]
    assert _flag_value(command, "--stage") == "1"
    assert "--package-wiki" in command


def test_legacy_skeleton_generation_alias_maps_to_atom_outline() -> None:
    plan = build_command_plan(_args("skeleton_generation", target_phase=1))
    assert len(plan) == 1
    assert _flag_value(plan[0][1], "--stage") == "1"


def test_preproduction_operation_runs_phase_two_only() -> None:
    plan = build_command_plan(_args("preproduction_build", target_phase=3))
    assert plan == []


@pytest.mark.parametrize("phase", [0, 2, 4, 5])
def test_phase_without_a_story_atom_stage_refuses_to_invent_an_author(phase: int) -> None:
    with pytest.raises(ValueError, match=f"phase {phase} has no active Story Atom author"):
        worker_bridge._phase_command(_args("atom_outline"), phase)


def test_reference_operation_runs_native_reference_render() -> None:
    plan = build_command_plan(_args("reference_build", target_phase=4))
    assert [label for label, _ in plan] == ["Native_media_render_references"]
    assert _flag_value(plan[0][1], "--render") == "references"


def test_script_operation_stops_after_story_plan() -> None:
    plan = build_command_plan(_args("script_generation"))
    assert [label for label, _ in plan] == [
        "Story_Atom_authoring_stage_3",
    ]
    assert _flag_value(plan[0][1], "--stage") == "3"
    assert "--package-wiki" in plan[0][1]


def test_ui_target_phase_fallback_maps_to_operations() -> None:
    plan = build_command_plan(_args(None, target_phase=4))
    assert [label for label, _ in plan] == ["Native_media_render_references"]
    with pytest.raises(ValueError, match="director_binding_required"):
        build_command_plan(_args(None, target_phase=6))


def test_export_is_its_own_operation_not_a_phase_six_child() -> None:
    """Northstar: stage 5 ends at GATE video; stage 6 export continues it.

    Chaining Graph-v5_final_export onto the video_generation job assembled the
    MP4 / comic zip / PDF in the same job that rendered clips, so deliverables
    shipped with no human approval boundary between stage 5 and stage 6.
    """
    plan = build_command_plan(_args("export", target_phase=7))
    assert [label for label, _ in plan] == ["Native_media_render_export"]
    assert _flag_value(plan[0][1], "--render") == "export"
    assert plan[0][1][1:3] == ["-m", "pipeline.media.cli"]


def test_entity_swap_operation_runs_the_swap_lane_for_one_entity() -> None:
    plan = build_command_plan(_args("entity_swap", only=("cast_ada",)))

    assert [label for label, _command in plan] == ["Native_media_render_swap"]
    command = plan[0][1]
    assert _flag_value(command, "--render") == "swap"
    assert _flag_value(command, "--only") == "cast_ada"
    assert "pipeline.media.cli" in command


@pytest.mark.parametrize("operation", ["frame_generation", "video_generation"])
@pytest.mark.parametrize("options", [
    {}, {"media_only": True}, {"comic_pages": True}, {"compat_export": True},
    {"only": ("frame-a", "clip-b")},
    {"expected_revision": "rev-b", "media_only": True},
    {"comic_pages": True, "compat_export": True, "only": ("page-a",)},
])
def test_unbound_director_jobs_cannot_bypass_binding(operation, options, monkeypatch):
    monkeypatch.setenv("MORPHEUSWIRE_FORCE_PHASE6_REGEN", "1")
    with pytest.raises(ValueError, match="director_binding_required"):
        build_command_plan(_args(operation, target_phase=6, **options))


def test_comic_page_job_uses_native_renderer_only_for_persisted_comic_scope(tmp_path):
    source = tmp_path / "source_files"
    source.mkdir()
    (source / "onboarding_config.json").write_text(
        '{"projectScope":"comic","projectScopes":["comic"]}', encoding="utf-8"
    )
    plan = build_command_plan(_args("video_generation", target_phase=6, project_dir=tmp_path))
    assert [label for label, _ in plan] == ["Native_media_render_pages"]
    assert _flag_value(plan[0][1], "--render") == "pages"
    with pytest.raises(ValueError, match="director_binding_required"):
        build_command_plan(_args("frame_generation", target_phase=5, project_dir=tmp_path))

    (source / "onboarding_config.json").write_text(
        '{"projectScope":"comic","projectScopes":["comic","trailer"]}', encoding="utf-8"
    )
    with pytest.raises(ValueError, match="director_binding_required"):
        build_command_plan(_args("video_generation", target_phase=6, project_dir=tmp_path,
                                 comic_pages=True))


@pytest.mark.parametrize("render", ["frames", "clips"])
def test_native_media_child_cannot_be_constructed_for_director_lane(render):
    with pytest.raises(ValueError, match="not an active frame/video production lane"):
        worker_bridge._render_command(_args("frame_generation"), render)


def test_targeted_reference_retry_preserves_ids_and_revision(tmp_path, monkeypatch):
    monkeypatch.setattr("pipeline.storyatom.adapter.current_authoring_revision", lambda *_: "rev-b")
    monkeypatch.setattr("pipeline.media.items.paid_stage_scopes_for_job",
                        lambda *_a, **_k: (("references", ("state-a", "state-a")),))
    plan = build_command_plan(_args("reference_build", project_dir=tmp_path,
                                   only=("state-a",), expected_revision="rev-b"))
    assert [label for label, _ in plan] == ["Native_media_render_references"]
    command = plan[0][1]
    assert _flag_value(command, "--expected-authoring-revision") == "rev-b"
    assert command.count("--only") == 1
    assert _flag_value(command, "--only") == "state-a"
    with pytest.raises(ValueError, match="authoring_revision_mismatch"):
        build_command_plan(_args("reference_build", project_dir=tmp_path,
                                only=("state-a",), expected_revision="rev-old"))
