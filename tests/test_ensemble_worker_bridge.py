"""The worker bridge runs the v0.2.1 ensemble exclusively — no legacy child.

Scenes tell beats what to do, beats are separate per-scene agent calls, and
frames are mechanical; the retired REP/legacy orchestrator must never appear
in any operation's command plan.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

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


def test_no_operation_ever_invokes_the_legacy_orchestrator(
    monkeypatch,
) -> None:
    # This is a structural command-boundary assertion.  Restyle's optional
    # clip child is selected from the hydrated project plan and the synthetic
    # /projects/project_1 fixture deliberately has no project to price.
    monkeypatch.setattr(
        "pipeline.ensemble.spend.stage_spend_required",
        lambda *_args, **_kwargs: False,
    )
    for operation in worker_bridge.DIRECT_PHASE_BY_OPERATION:
        for _, command in build_command_plan(_args(operation, target_phase=6)):
            assert "orchestrator.py" not in " ".join(command)
            assert command[1:3] in (
                ["-m", "pipeline.ensemble.cli"],
                ["-m", "pipeline.media.cli"],
                ["-m", "pipeline.storyatom"],
            )


def test_picture_clip_and_page_renders_use_the_story_atom_media_cli() -> None:
    frame = build_command_plan(_args("frame_generation"))[1][1]
    film = build_command_plan(_args("video_generation", target_phase=6))[1][1]
    comic = build_command_plan(
        _args("video_generation", target_phase=6, comic_pages=True)
    )[1][1]

    assert frame[1:3] == ["-m", "pipeline.media.cli"]
    assert film[1:3] == ["-m", "pipeline.media.cli"]
    assert comic[1:3] == ["-m", "pipeline.media.cli"]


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


def test_reference_operation_runs_native_reference_render() -> None:
    plan = build_command_plan(_args("reference_build", target_phase=4))
    assert [label for label, _ in plan] == ["Native_media_render_references"]
    assert _flag_value(plan[0][1], "--render") == "references"


def test_script_operation_runs_phase_three_per_scene_beats() -> None:
    plan = build_command_plan(_args("script_generation"))
    assert [label for label, _ in plan] == ["Story_Atom_authoring_stage_3"]
    assert _flag_value(plan[0][1], "--stage") == "3"
    assert "--package-wiki" in plan[0][1]


def test_frame_operation_runs_mechanical_phase_four_then_native_render() -> None:
    plan = build_command_plan(_args("frame_generation"))
    assert [label for label, _ in plan] == [
        "Story_Atom_authoring_stage_4",
        "Native_media_render_frames",
    ]
    assert _flag_value(plan[0][1], "--stage") == "4"
    assert "--package-wiki" not in plan[0][1]
    assert _flag_value(plan[1][1], "--render") == "frames"


def test_media_retry_scope_reaches_the_native_media_child_only() -> None:
    plan = build_command_plan(
        _args("frame_generation", only=("frame-a", "frame-b", "frame-a"))
    )

    assert [label for label, _command in plan] == ["Native_media_render_frames"]
    media = plan[0][1]
    assert [media[index + 1] for index, value in enumerate(media) if value == "--only"] == [
        "frame-a",
        "frame-b",
    ]


def test_targeted_clip_retry_executes_exact_prerequisites_before_clip(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from pipeline.media import items

    monkeypatch.setattr(
        items,
        "paid_stage_scopes_for_job",
        lambda *_args, **_kwargs: (
            ("references", ("state-a",)),
            ("frames", ("frame-a",)),
            ("clips", ("clip-a",)),
        ),
    )

    plan = build_command_plan(
        _args(
            "video_generation",
            target_phase=6,
            project_dir=tmp_path,
            only=("clip-a",),
        )
    )

    assert [label for label, _command in plan] == [
        "Native_media_render_references",
        "Native_media_render_frames",
        "Native_media_render_clips",
    ]
    assert [
        _flag_value(command, "--only")
        for _label, command in plan
    ] == ["state-a", "frame-a", "clip-a"]
    assert all("pipeline.storyatom" not in command for _label, command in plan)


def test_targeted_mixed_phase_six_retry_splits_clip_and_page_children(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from pipeline.media import items

    monkeypatch.setattr(
        items,
        "paid_stage_scopes_for_job",
        lambda *_args, **_kwargs: (
            ("clips", ("clip-a",)),
            ("pages", ("page-b",)),
        ),
    )

    plan = build_command_plan(
        _args(
            "video_generation",
            target_phase=6,
            project_dir=tmp_path,
            only=("clip-a", "page-b"),
            comic_pages=True,
            compat_export=True,
        )
    )

    assert [label for label, _command in plan] == [
        "Native_media_render_clips",
        "Native_media_render_pages",
    ]
    assert [
        _flag_value(command, "--only") for _label, command in plan
    ] == ["clip-a", "page-b"]


def test_comic_frame_operation_authors_panels_without_rendering_frames(
    tmp_path: Path,
) -> None:
    config = tmp_path / "source_files" / "onboarding_config.json"
    config.parent.mkdir(parents=True)
    config.write_text(
        '{"projectScope":"comic","projectScopes":["comic"]}',
        encoding="utf-8",
    )

    plan = build_command_plan(_args("frame_generation", project_dir=tmp_path))

    assert [label for label, _ in plan] == ["Story_Atom_authoring_stage_4"]
    assert _flag_value(plan[0][1], "--stage") == "4"


def test_video_operation_runs_phase_five_then_native_clips() -> None:
    plan = build_command_plan(_args("video_generation", target_phase=6))
    assert [label for label, _ in plan] == [
        "Story_Atom_authoring_stage_5",
        "Native_media_render_clips",
    ]
    assert "--package-wiki" not in plan[0][1]
    assert _flag_value(plan[1][1], "--render") == "clips"


def test_video_compat_flag_runs_verified_graph_v5_export() -> None:
    plan = build_command_plan(_args("video_generation", target_phase=6, compat_export=True))
    assert [label for label, _ in plan] == [
        "Story_Atom_authoring_stage_5",
        "Native_media_render_clips",
    ]


def test_film_comic_mix_renders_pages_between_clips_and_export() -> None:
    plan = build_command_plan(
        _args("video_generation", target_phase=6, compat_export=True, comic_pages=True)
    )
    assert [label for label, _ in plan] == [
        "Story_Atom_authoring_stage_5",
        "Native_media_render_clips",
        "Native_media_render_pages",
    ]
    assert _flag_value(plan[2][1], "--render") == "pages"


def test_comic_only_renders_pages_then_export_without_clips() -> None:
    plan = build_command_plan(_args("video_generation", target_phase=6, comic_pages=True))
    assert [label for label, _ in plan] == [
        "Story_Atom_authoring_stage_5",
        "Native_media_render_pages",
    ]
    assert _flag_value(plan[1][1], "--render") == "pages"


def test_phase6_retry_forces_native_clip_and_page_regeneration(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_FORCE_PHASE6_REGEN", "1")

    film = build_command_plan(_args("video_generation", target_phase=6))
    comic = build_command_plan(
        _args("video_generation", target_phase=6, comic_pages=True)
    )

    assert "--force" in film[1][1]
    assert "--force" in comic[1][1]


def test_ui_target_phase_fallback_maps_to_operations() -> None:
    plan = build_command_plan(_args(None, target_phase=4))
    assert [label for label, _ in plan] == ["Native_media_render_references"]
    plan = build_command_plan(_args(None, target_phase=6))
    assert [label for label, _ in plan] == [
        "Story_Atom_authoring_stage_5",
        "Native_media_render_clips",
    ]


def test_export_is_its_own_operation_not_a_phase_six_child() -> None:
    """Northstar: stage 5 ends at GATE video; stage 6 export continues it.

    Chaining Graph-v5_final_export onto the video_generation job assembled the
    MP4 / comic zip / PDF in the same job that rendered clips, so deliverables
    shipped with no human approval boundary between stage 5 and stage 6.
    """
    for kwargs in ({"compat_export": True}, {"comic_pages": True}, {"compat_export": True, "comic_pages": True}):
        plan = build_command_plan(_args("video_generation", target_phase=6, **kwargs))
        renders = [
            _flag_value(command, "--render")
            for _, command in plan
            if "--render" in command
        ]
        assert "export" not in renders, kwargs

    plan = build_command_plan(_args("export", target_phase=7))
    assert [label for label, _ in plan] == ["Native_media_render_export"]
    assert _flag_value(plan[0][1], "--render") == "export"
    assert plan[0][1][1:3] == ["-m", "pipeline.media.cli"]


def test_normal_authoring_always_splits_before_provider_when_revision_is_unchanged(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    """A -> A still needs the transactional unbound-voucher/hold binding."""
    from pipeline.storyatom import adapter

    monkeypatch.setattr(adapter, "current_authoring_revision", lambda *_args: "rev-a")
    children: list[list[str]] = []

    async def run_child(command, _active):
        children.append(command)
        return 0

    monkeypatch.setattr(worker_bridge, "_run_child", run_child)
    result = asyncio.run(
        worker_bridge._main_async(
            _args(
                "frame_generation",
                project_dir=tmp_path,
                expected_revision="rev-a",
            )
        )
    )

    assert result == 75
    assert [command[1:3] for command in children] == [["-m", "pipeline.storyatom"]]
    assert "AUTHORING_REVISION_TRANSITION old=rev-a new=rev-a" in capsys.readouterr().out


def test_normal_authoring_revision_change_stops_before_provider(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    from pipeline.storyatom import adapter

    revisions = iter(("rev-a", "rev-b"))
    monkeypatch.setattr(
        adapter,
        "current_authoring_revision",
        lambda *_args: next(revisions),
    )
    children: list[list[str]] = []

    async def run_child(command, _active):
        children.append(command)
        return 0

    monkeypatch.setattr(worker_bridge, "_run_child", run_child)
    result = asyncio.run(
        worker_bridge._main_async(
            _args(
                "video_generation",
                target_phase=6,
                project_dir=tmp_path,
                expected_revision="rev-a",
            )
        )
    )

    assert result == 75
    assert [command[1:3] for command in children] == [["-m", "pipeline.storyatom"]]
    assert "AUTHORING_REVISION_TRANSITION old=rev-a new=rev-b" in capsys.readouterr().out


def test_media_only_claim_is_exact_revision_bound_and_skips_authoring(
    tmp_path: Path,
) -> None:
    plan = build_command_plan(
        _args(
            "frame_generation",
            project_dir=tmp_path,
            expected_revision="rev-b",
            media_only=True,
        )
    )

    assert [label for label, _command in plan] == ["Native_media_render_frames"]
    command = plan[0][1]
    assert _flag_value(command, "--expected-authoring-revision") == "rev-b"
