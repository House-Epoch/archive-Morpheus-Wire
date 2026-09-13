"""Story Atom graph-shape monitor: one authored contract per Morpheus stage."""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.storyatom.adapter import (
    StoryAtomStageError,
    SubprocessStoryAtomEngine,
    run_stage1,
    stage1_complete,
)
from pipeline.storyatom.readiness import (
    OUTLINE_ISSUE_CHRONOLOGY,
    OUTLINE_ISSUE_NODES,
    inspect_graph,
    inspect_project,
    inspect_sandbox,
    outline_issues,
    outline_shape,
    pictures_shape,
    script_shape,
)
from pipeline.storyatom.testing import FixtureStoryAtomEngine
from web.workspace_progress_storyatom import derive_storyatom_status


def test_outline_requires_chronology_cast_and_locations() -> None:
    empty = outline_shape([])
    assert empty.complete is False
    assert OUTLINE_ISSUE_NODES in empty.issues

    partial = outline_shape(["cast_ada", "loc_shop"])
    assert partial.complete is False
    assert OUTLINE_ISSUE_CHRONOLOGY in partial.issues

    complete = outline_shape(["chr_0001", "cast_ada", "loc_shop"])
    assert complete.complete is True
    assert complete.issues == ()


def _sandbox_with_outline_and_call(
    tmp_path: Path, *, status: str
) -> Path:
    import sqlite3

    sandbox = tmp_path / "story"
    graph = sandbox / "graph"
    graph.mkdir(parents=True)
    (graph / "project_graph.json").write_text(
        json.dumps(
            {
                "nodes": [
                    {"cid": "chr_0001"},
                    {"cid": "cast_ada"},
                    {"cid": "loc_shop"},
                ]
            }
        ),
        encoding="utf-8",
    )
    with sqlite3.connect(sandbox / "store.db") as connection:
        connection.executescript(
            """
            create table authoring_calls(
              sequence integer primary key, project text, agent text,
              scope text, target text, status text, wave text
            );
            """
        )
        connection.execute(
            "insert into authoring_calls values (1,?,?,?,?,?,?)",
            (sandbox.name, "viewer_agent", "", "main", status, "3.5"),
        )
    return sandbox


def test_unfinished_viewer_call_blocks_outline_even_when_nodes_exist(
    tmp_path: Path,
) -> None:
    sandbox = _sandbox_with_outline_and_call(tmp_path, status="incomplete")
    report = inspect_sandbox(sandbox)
    assert report.outline.complete is False
    assert report.as_facts()["outline_authored"] is False
    assert report.as_facts()["has_cast"] is True
    assert any(
        issue.startswith("authoring_incomplete@viewer_agent:main")
        for issue in report.outline.issues
    )
    assert stage1_complete(sandbox) is False


def test_completed_viewer_call_keeps_outline_complete(tmp_path: Path) -> None:
    sandbox = _sandbox_with_outline_and_call(tmp_path, status="complete")
    assert inspect_sandbox(sandbox).outline.complete is True
    assert stage1_complete(sandbox) is True


def test_script_does_not_treat_outline_chronology_as_a_cut() -> None:
    outline_cids = ["chr_0001", "cast_mei", "loc_pavilion", "scene_0001"]
    assert script_shape(outline_cids, "short_story").complete is False
    assert script_shape(outline_cids, "film").complete is False
    assert script_shape([*outline_cids, "beat_0001"], "short_story").complete is True
    assert script_shape(["page_0001"], "comic").complete is False
    assert script_shape(["page_0001", "panel_0001"], "comic").complete is True
    assert script_shape(["cut_0001"], "trailer").complete is True


def test_pictures_require_an_image_leaf_for_every_picture() -> None:
    assert pictures_shape(["frame_0001"], "film").complete is False
    assert pictures_shape(["frame_0001", "image_frame_0001"], "film").complete is True
    assert pictures_shape(["evt_0001", "image_evt_0001"], "short_story").complete is True
    assert pictures_shape(["panel_0001", "image_panel_0001"], "comic").complete is True


def test_field_routes_inventory_image_and_video_without_inventing() -> None:
    report = inspect_graph(
        {
            "nodes": [
                {"cid": "frame_0001", "fields": {"shot_description": "A still."}},
                {"cid": "image_frame_0001", "fields": {"prompt": "Draw the still."}},
                {"cid": "video_frame_0001", "fields": {"video_prompt": "Hold, then turn."}},
            ]
        },
        scope="film",
    )
    image = next(route for route in report.routes if route.use == "image")
    video = next(
        route
        for route in report.routes
        if route.use == "video" and route.field == "video_prompt"
    )
    assert image.present is True
    assert image.source == "image_leaf"
    assert video.present is True
    assert video.source == "video_leaf"
    assert report.as_facts()["outline_authored"] is False
    assert report.pictures.complete is True


def test_missing_wave8_video_leaf_does_not_make_pictures_incomplete() -> None:
    """Current Story Atom mints video_{first frame} as a mailbox, not a prerequisite."""
    assert pictures_shape(["frame_0001", "image_frame_0001"], "film").complete is True
    report = inspect_graph(
        {
            "nodes": [
                {"cid": "frame_0001", "fields": {"shot_description": "A still."}},
                {"cid": "image_frame_0001", "fields": {"prompt": "Draw the still."}},
            ]
        },
        scope="film",
    )
    assert report.pictures.complete is True
    assert report.pictures.missing == ()
    video_routes = [route for route in report.routes if route.use == "video"]
    assert video_routes
    assert all(route.present is False for route in video_routes)


def test_inspect_project_and_worker_issues_agree(tmp_path: Path) -> None:
    project = tmp_path / "project"
    graph = project / "story_atom" / "sw_test" / "graph"
    graph.mkdir(parents=True)
    (project / "source_files").mkdir()
    (project / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"projectScope": "film"}),
        encoding="utf-8",
    )
    (graph / "project_graph.json").write_text(
        json.dumps({"nodes": [{"cid": "cast_ada"}, {"cid": "loc_shop"}]}),
        encoding="utf-8",
    )
    issues = outline_issues(project)
    assert OUTLINE_ISSUE_CHRONOLOGY in issues
    assert inspect_project(project).outline.complete is False

    payload = json.loads((graph / "project_graph.json").read_text(encoding="utf-8"))
    payload["nodes"].append({"cid": "chr_0001"})
    (graph / "project_graph.json").write_text(json.dumps(payload), encoding="utf-8")
    assert outline_issues(project) == []
    report = inspect_project(project)
    assert report.outline.complete is True
    assert report.script.complete is False


def test_stage1_complete_rejects_a_graph_file_without_outline_shape(tmp_path: Path) -> None:
    sandbox = tmp_path / "story_atom" / "proj"
    graph = sandbox / "graph"
    graph.mkdir(parents=True)
    (sandbox / "store.db").write_bytes(b"checkpoint")
    (graph / "project_graph.json").write_text(
        json.dumps({"nodes": [{"cid": "scene_0001"}]}),
        encoding="utf-8",
    )
    assert stage1_complete(sandbox) is False
    (graph / "project_graph.json").write_text(
        json.dumps(
            {
                "nodes": [
                    {"cid": "chr_0001"},
                    {"cid": "cast_ada"},
                    {"cid": "loc_shop"},
                ]
            }
        ),
        encoding="utf-8",
    )
    assert stage1_complete(sandbox) is True


def test_stage1_complete_accepts_authored_character_free_story(tmp_path: Path) -> None:
    sandbox = tmp_path / "story_atom" / "proj"
    graph = sandbox / "graph"
    graph.mkdir(parents=True)
    (sandbox / "store.db").write_bytes(b"checkpoint")
    (graph / "project_graph.json").write_text(
        json.dumps({"nodes": [{"cid": "chr_0001"}, {"cid": "loc_puddle"}]}),
        encoding="utf-8",
    )
    (sandbox / "run_report.json").write_text(
        json.dumps(
            {
                "waves": [
                    {
                        "wave": "2",
                        "agents": [
                            {"agent": "cast_agent", "calls": 1, "problems": []}
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    assert stage1_complete(sandbox) is True
    report = inspect_sandbox(sandbox)
    assert report.outline.complete is True
    assert report.counts["cast"] == 0


def test_run_stage1_resumes_complete_checkpoint_without_provider_calls(tmp_path: Path) -> None:
    project = _project(tmp_path)
    sandbox = project / "story_atom" / "blue_door_001"
    (sandbox / "source").mkdir(parents=True)
    (sandbox / "source" / "grid.json").write_text("{}", encoding="utf-8")
    (sandbox / "store.db").write_bytes(b"checkpoint")
    # A resumable intake includes the vendor's saved policy, not just its graph.
    (sandbox / "status.json").write_text(json.dumps({
        "project_id": "blue_door_001", "creative_freedom": "balanced",
        "scope": "feature-length", "expand_prompt": False,
    }), encoding="utf-8")
    graph = sandbox / "graph"
    graph.mkdir(parents=True)
    (graph / "project_graph.json").write_text(
        json.dumps(
            {
                "nodes": [
                    {"cid": "chr_0001"},
                    {"cid": "cast_ada"},
                    {"cid": "loc_shop"},
                ]
            }
        ),
        encoding="utf-8",
    )

    class NoCalls:
        def intake(self, **_kwargs):
            raise AssertionError("completed checkpoint must not intake")

        def run_waves(self, **_kwargs):
            raise AssertionError("completed checkpoint must not call a provider")

        def package(self, **_kwargs):
            raise AssertionError("existing package must not be regenerated")

    result = run_stage1(project, NoCalls())

    assert result.ok is True
    assert result.phases == ()


def _project(tmp_path: Path, *, scope: str = "film") -> Path:
    project = tmp_path / "proj"
    source = project / "source_files"
    source.mkdir(parents=True)
    (source / "pitch.md").write_text("A pitch.", encoding="utf-8")
    (source / "onboarding_config.json").write_text(
        json.dumps(
            {
                "projectName": "Blue Door",
                "projectId": "blue_door_001",
                "creativeFreedom": "balanced",
                "projectScope": scope,
                "mediaStyle": "live_clear",
                "sourceFiles": ["source_files/pitch.md"],
            }
        ),
        encoding="utf-8",
    )
    return project


def test_run_stage1_fails_when_a_present_graph_is_not_an_outline(
    tmp_path: Path, monkeypatch
) -> None:
    from core.vendor_pins import STORY_SUBMODULE
    from pipeline.storyatom import adapter as sa_adapter

    vendor = tmp_path / "vendors" / STORY_SUBMODULE / "storyatom"
    vendor.mkdir(parents=True)
    (vendor / "__init__.py").write_text("", encoding="utf-8")
    monkeypatch.setenv("MORPHEUSWIRE_VENDORS_ROOT", str(tmp_path / "vendors"))
    project = _project(tmp_path)

    def _spawn(command, **kwargs):
        sandbox = project / "story_atom" / "blue_door_001"
        (sandbox / "source").mkdir(parents=True, exist_ok=True)
        (sandbox / "source" / "grid.json").write_text("{}", encoding="utf-8")
        (sandbox / "store.db").write_bytes(b"checkpoint")
        graph = sandbox / "graph"
        graph.mkdir(parents=True, exist_ok=True)
        (graph / "project_graph.json").write_text(
            json.dumps({"nodes": [{"cid": "cast_only"}]}),
            encoding="utf-8",
        )
        return 0, "ok\n", ""

    monkeypatch.setattr(sa_adapter, "_spawn_streaming", _spawn)
    try:
        run_stage1(project, SubprocessStoryAtomEngine())
    except StoryAtomStageError as exc:
        assert "missing" in str(exc)
    else:
        raise AssertionError("incomplete outline must not complete stage 1")


def test_fixture_stage1_lands_a_complete_outline(tmp_path: Path) -> None:
    project = _project(tmp_path)
    result = run_stage1(project, FixtureStoryAtomEngine())
    assert result.ok is True
    assert stage1_complete(result.sandbox_dir) is True
    report = inspect_sandbox(result.sandbox_dir, "film")
    assert report.outline.complete is True
    assert report.script.complete is False


def test_short_film_outline_does_not_open_script_review(tmp_path: Path) -> None:
    project = tmp_path / "project"
    graph = project / "story_atom" / "sa_project" / "graph"
    graph.mkdir(parents=True)
    (graph / "project_graph.json").write_text(
        json.dumps(
            {
                "nodes": [
                    {"cid": "scene_0001", "fields": {"title": "Cut later"}},
                    {"cid": "chr_0001", "fields": {"text": "A moment."}},
                    {"cid": "cast_mei", "fields": {"name": "Mei"}},
                    {"cid": "loc_shop", "fields": {"name": "Shop"}},
                ]
            }
        ),
        encoding="utf-8",
    )
    config = project / "source_files" / "onboarding_config.json"
    config.parent.mkdir(parents=True)
    config.write_text(
        json.dumps(
            {
                "projectScope": "short_story",
                "projectScopes": ["short_story"],
                "mediaStyle": "live_clear",
            }
        ),
        encoding="utf-8",
    )
    facts = inspect_project(project).as_facts()
    assert facts["outline_authored"] is True
    assert facts["script_authored"] is False
    assert derive_storyatom_status(
        project,
        {
            "skeletonApprovedAt": "one",
            "preAssetsApprovedAt": "two",
            "referencesApprovedAt": "three",
        },
    ) == ("generating_script", 62)


def test_missing_project_uses_the_same_no_graph_issue(tmp_path: Path) -> None:
    assert outline_issues(tmp_path) == [OUTLINE_ISSUE_NODES]
    assert inspect_project(tmp_path).available is False
