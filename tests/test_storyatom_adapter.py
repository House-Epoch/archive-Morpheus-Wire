"""Subprocess contract tests for the story-atom adapter (no real vendor runs)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from core.vendor_pins import STORY_SUBMODULE, vendors_root
from core.windows_path import path_write_bytes_atomic
from pipeline.storyatom import adapter as sa_adapter
from pipeline.storyatom.adapter import (
    STAGE1_WAVES,
    STAGE3_WAVES,
    STAGE4_WAVES,
    STAGE_VIDEO_WAVES,
    StoryAtomEngine,
    StoryAtomRunResult,
    StoryAtomStageError,
    StoryAtomUnavailableError,
    SubprocessStoryAtomEngine,
    EXPAND_PROMPT_WAVE,
    map_creative_freedom,
    map_scope,
    package_wiki,
    project_expand_prompt,
    stage1_waves_for_config,
    run_stage1,
    run_stage3,
    run_stage4,
    run_stage_video,
    sandbox_root,
    storyatom_runtime_sandbox_root,
    select_intake_files,
    stage_video_authored,
    stage_video_complete,
    stage_video_waves,
    wrap_bags_unpaid,
)
from pipeline.storyatom.testing import FixtureStoryAtomEngine


@pytest.mark.parametrize('config,expected', [
    ({'projectScopes': ['comic']}, 'comic'),
    ({'projectScopes': ['trailer'], 'projectScope': 'film'}, 'trailer'),
    ({'projectScopes': ['comic', 'film'], 'projectScope': 'film'}, 'comic'),
    ({'projectScope': 'comic'}, 'comic'),
    ({}, 'feature-length'),
])
def test_authoring_scope_uses_canonical_config_selection(tmp_path, config, expected):
    assert sa_adapter.project_scope(tmp_path, config=config) == expected


@pytest.mark.skipif(
    os.name != "nt" or sys.version_info[:2] != (3, 12),
    reason="exercises the real Windows Python 3.12 long-path filesystem boundary",
)
def test_outline_contract_check_accepts_existing_file_beyond_max_path(tmp_path: Path) -> None:
    from pipeline.storyatom.adapter import _outline_artifacts_present

    sandbox = tmp_path.joinpath(*(["nested-segment-" + "x" * 34] * 4))
    path = sandbox / "graph" / "project_graph.json"
    assert len(str(path)) > 260
    path_write_bytes_atomic(path, b'{"nodes": [{"cid": "chr_1"}]}\n')

    assert _outline_artifacts_present(sandbox)


def test_stage4_comic_handoff_counts_pages_not_panels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A five-page comic may legitimately contain nineteen image panels."""
    from pipeline.storyatom import readiness as sa_readiness
    from pipeline.storyatom.packages import reader as package_reader

    report = SimpleNamespace(
        pictures=SimpleNamespace(observed={"pictures": 19}),
        counts={"pages": 5, "panels": 19},
    )
    monkeypatch.setattr(sa_readiness, "inspect_sandbox", lambda *_a, **_k: report)
    monkeypatch.setattr(package_reader, "discover_handoff_paths", lambda *_a, **_k: [tmp_path / "handoff.json"])
    monkeypatch.setattr(
        package_reader,
        "load_manifest",
        lambda *_a, **_k: SimpleNamespace(
            packages=[{"package_kind": "comic_page"} for _ in range(5)]
        ),
    )

    assert sa_adapter._stage4_handoff_complete(tmp_path, "comic")


@pytest.fixture(autouse=True)
def _hermetic_vendor_root(tmp_path_factory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point the adapter at a stand-in vendor tree instead of the real checkout.

    Every subprocess-contract test below stubs ``subprocess.run``, so none of
    them executes a line of story-atom code -- they assert the *adapter's*
    behaviour (argv construction, tail capping, timeout forwarding, wiki
    harvest). The only thing they needed the real tree for was to get past
    ``SubprocessStoryAtomEngine.vendor_dir``, which requires
    ``vendors/story_atom/storyatom/__init__.py`` to exist.

    Depending on the real checkout made these tests environment-dependent:
    ``vendors/story_atom`` is a private git submodule, and CI's plain
    ``actions/checkout@v4`` never populates it, so all six failed on every run
    with ``StoryAtomUnavailableError`` regardless of the code under test. A
    stand-in package satisfies the probe and keeps the assertions hermetic.

    Tests that genuinely exercise the *unavailable* path
    (``test_unavailable_when_vendors_root_is_empty``) set their own
    ``MORPHEUSWIRE_VENDORS_ROOT`` in the test body, which runs after this
    fixture and therefore still wins.
    """
    vendor_root = tmp_path_factory.mktemp("vendors")
    package = vendor_root / STORY_SUBMODULE / "storyatom"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    monkeypatch.setenv("MORPHEUSWIRE_VENDORS_ROOT", str(vendor_root))


def _make_project(
    tmp_path: Path,
    *,
    source_files: list[str] | None = None,
    project_name: str = "Blue Door",
    with_pitch: bool = True,
    scope: str = "film",
) -> Path:
    project = tmp_path / "proj"
    source_dir = project / "source_files"
    source_dir.mkdir(parents=True)
    if with_pitch:
        (source_dir / "pitch.md").write_text("A pitch.", encoding="utf-8")
    config = {
        "projectName": project_name,
        "projectId": "blue_door_001",
        "creativeFreedom": "balanced",
        "projectScope": scope,
        "mediaStyle": "live_clear",
        "sourceFiles": (
            source_files if source_files is not None else ["source_files/pitch.md"]
        ),
    }
    (source_dir / "onboarding_config.json").write_text(
        json.dumps(config, indent=2), encoding="utf-8"
    )
    return project


class _RunRecorder:
    def __init__(self, *, stdout: str = "ok\n", on_call=None, plant_outline: bool = True) -> None:
        self.calls: list[dict] = []
        self.stdout = stdout
        self.on_call = on_call
        self.plant_outline = plant_outline

    def __call__(self, command, **kwargs):
        self.calls.append({"command": list(command), **kwargs})
        if self.on_call is not None:
            self.on_call(command, kwargs)
        if self.plant_outline:
            _plant_spawned_sandbox(list(command), kwargs.get("env") or {})
        return 0, self.stdout, ""


def _plant_complete_outline(sandbox_dir: Path) -> None:
    sandbox_dir.mkdir(parents=True, exist_ok=True)
    graph = sandbox_dir / "graph"
    graph.mkdir(parents=True, exist_ok=True)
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
    db = sandbox_dir / "store.db"
    if not db.exists():
        db.write_bytes(b"checkpoint")


def _plant_spawned_sandbox(command: list[str], env: dict) -> None:
    verb = command[3] if len(command) > 3 else ""
    project_id = "blue_door_001"
    if "--project" in command:
        project_id = command[command.index("--project") + 1]
    elif "--project-id" in command:
        project_id = command[command.index("--project-id") + 1]
    root = Path(str(env.get("STORYATOM_SANDBOX_ROOT") or ".")).resolve()
    sandbox_dir = root / project_id
    if verb == "intake":
        source = sandbox_dir / "source"
        source.mkdir(parents=True, exist_ok=True)
        (source / "grid.json").write_text("{}", encoding="utf-8")
        return
    if verb == "run":
        _plant_complete_outline(sandbox_dir)


def test_scope_and_freedom_vocabulary_mapping() -> None:
    assert map_scope("film") == "feature-length"
    assert map_scope("short_story") == "short-film"
    assert map_scope("comic") == "comic"
    assert map_scope("trailer") == "trailer"
    assert map_scope("music_video") == "short-film"
    assert map_scope("unknown") == "feature-length"
    assert map_creative_freedom("strict") == "strict"
    assert map_creative_freedom("balanced") == "balanced"
    assert map_creative_freedom("creative") == "creative"
    assert map_creative_freedom("") == "balanced"


def test_expand_prompt_is_off_until_the_wizard_asks() -> None:
    assert project_expand_prompt({}) is False
    assert project_expand_prompt({"expandPrompt": True}) is True
    assert project_expand_prompt({"expand_prompt": "yes"}) is True
    from pipeline.storyatom.authoring_checkpoint import OUTLINE_WAVES

    assert STAGE1_WAVES == OUTLINE_WAVES
    assert stage1_waves_for_config("feature-length", {}) == STAGE1_WAVES
    assert stage1_waves_for_config(
        "feature-length",
        {"expandPrompt": True, "creativeFreedom": "balanced"},
    ) == (EXPAND_PROMPT_WAVE, *STAGE1_WAVES)
    assert stage1_waves_for_config(
        "feature-length",
        {"expandPrompt": True, "creativeFreedom": "strict"},
    ) == STAGE1_WAVES


def test_project_id_prefers_configured_checkpoint_before_graph(tmp_path: Path) -> None:
    project = tmp_path / "project"
    configured = project / "story_atom" / "sw_lg_original"
    configured.mkdir(parents=True)
    (configured / ".morpheuswire_retry_checkpoint.json").write_text("{}", encoding="utf-8")
    sibling_graph = project / "story_atom" / "sw_hashed" / "graph"
    sibling_graph.mkdir(parents=True)
    (sibling_graph / "project_graph.json").write_text("{}", encoding="utf-8")

    assert sa_adapter.storyatom_project_id(
        project, {"projectId": "sw_lg_original"}
    ) == "sw_lg_original"


def test_project_id_migrates_long_checkpoint_to_durable_short_alias(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "project"
    configured = project / "story_atom" / "sw_lg_original"
    configured.mkdir(parents=True)
    checkpoint = configured / ".morpheuswire_retry_checkpoint.json"
    checkpoint.write_text('{"remainingWaves":["3"]}', encoding="utf-8")
    partial = project / "story_atom" / "sw_deadbeef"
    partial.mkdir(parents=True)
    (partial / "store.db").write_bytes(b"partial")
    monkeypatch.setattr(sa_adapter, "_windows_short_sandbox_required", lambda *_args: True)

    short_id = sa_adapter.storyatom_project_id(project, {"projectId": "sw_lg_original"})
    short = project / "story_atom" / short_id

    assert short_id.startswith("sw_")
    assert (short / checkpoint.name).read_text(encoding="utf-8") == checkpoint.read_text(encoding="utf-8")
    assert sa_adapter.storyatom_project_id(project, {"projectId": "sw_lg_original"}) == short_id


def test_windows_short_id_budget_covers_deep_storyatom_runtime_paths(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class WindowsOnly:
        name = "nt"

    monkeypatch.setattr(sa_adapter, "os", WindowsOnly())
    project = Path(
        r"C:\mw\projects\9835f239-5a5d-4797-a1b2-b3f8915e6e44"
        r"\postpaid_proof_0830_1788078105693_2sbxbeqnafaxnzpx0tx572yeqx"
    )
    configured = "sw_lg_postpaid_proof_0830_1788078105693_2sbxbeqnafaxnzpx0tx572yeqx"

    assert sa_adapter._windows_short_sandbox_required(
        project,
        configured,
        {"sourceFiles": ["source_files/pitch.md"]},
    ) is True


def test_windows_runtime_sandbox_uses_extended_length_namespace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class WindowsOnly:
        name = "nt"

    monkeypatch.setattr(sa_adapter, "os", WindowsOnly())
    runtime = storyatom_runtime_sandbox_root(tmp_path / "story_atom")

    assert runtime.startswith("\\\\?\\")
    assert runtime.endswith("story_atom")


def test_non_windows_runtime_sandbox_keeps_normal_absolute_path(
    tmp_path: Path,
) -> None:
    if os.name == "nt":
        pytest.skip("non-Windows spelling contract")
    expected = str((tmp_path / "story_atom").resolve())
    assert storyatom_runtime_sandbox_root(tmp_path / "story_atom") == expected


def test_layered_video_waves_are_produce_only_not_stage4() -> None:
    """MW video phase owns 9->10->11; frame stage 4 must not run them."""
    assert all(wave not in STAGE4_WAVES for wave in ("9", "10", "11"))
    assert STAGE_VIDEO_WAVES == ("9", "10", "11")
    assert stage_video_waves("feature-length") == ("9", "10", "11")
    assert stage_video_waves("trailer") == ("9", "10", "11")
    assert stage_video_waves("comic") == ()


def test_run_stage1_subprocess_contract(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _make_project(tmp_path)
    recorder = _RunRecorder()
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)
    monkeypatch.setattr(sa_adapter, "_stage4_handoff_complete", lambda *_a: True)

    result = run_stage1(project, SubprocessStoryAtomEngine())

    assert result.ok is True
    assert result.phases == STAGE1_WAVES
    assert result.project_id == "blue_door_001"
    assert result.sandbox_dir == sandbox_root(project) / "blue_door_001"
    assert len(recorder.calls) == 3
    assert sa_adapter.execution_frontier_waves(
        result.sandbox_dir, expected_project_id="blue_door_001"
    ) == STAGE1_WAVES

    intake, run, package = recorder.calls
    assert intake["command"][:4] == [sys.executable, "-m", "pipeline.storyatom.hosted_cli", "intake"]
    assert str((project / "source_files" / "pitch.md").resolve()) in intake["command"]
    for flag, value in (
        ("--name", "Blue Door"),
        ("--project-id", "blue_door_001"),
        ("--freedom", "balanced"),
        ("--scope", "feature-length"),
    ):
        index = intake["command"].index(flag)
        assert intake["command"][index + 1] == value
    assert run["command"][:4] == [sys.executable, "-m", "pipeline.storyatom.hosted_cli", "run"]
    assert run["command"][4:6] == ["--project", "blue_door_001"]
    assert run["command"][6] == "--waves"
    wave_end = run["command"].index("--gate")
    assert run["command"][7:wave_end] == list(STAGE1_WAVES)
    assert run["command"][wave_end : wave_end + 2] == ["--gate", "none"]
    scope_index = run["command"].index("--scope")
    assert run["command"][scope_index : scope_index + 2] == ["--scope", "feature-length"]
    assert package["command"][:4] == [sys.executable, "-m", "pipeline.storyatom.hosted_cli", "package"]
    assert package["command"][4:6] == ["--project", "blue_door_001"]
    package_scope = package["command"].index("--scope")
    assert package["command"][package_scope : package_scope + 2] == ["--scope", "feature-length"]

    for call in recorder.calls:
        env = call["env"]
        sandbox = Path(env["STORYATOM_SANDBOX_ROOT"])
        assert sandbox.is_absolute()
        assert env["STORYATOM_SANDBOX_ROOT"] == storyatom_runtime_sandbox_root(
            sandbox_root(project)
        )
        assert env["PYTHONUTF8"] == "1"
        assert env["PYTHONIOENCODING"] == "utf-8"
        assert call["cwd"] == str(vendors_root() / "story_atom")
        assert call["timeout"] == pytest.approx(sa_adapter.DEFAULT_TIMEOUT_SECONDS)


def test_run_stage1_passes_expand_prompt_when_onboarding_asks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _make_project(tmp_path)
    config_path = project / "source_files" / "onboarding_config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["expandPrompt"] = True
    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    recorder = _RunRecorder()
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)

    result = run_stage1(project, SubprocessStoryAtomEngine())

    assert result.ok is True
    intake, run, _package = recorder.calls
    assert "--expand-prompt" in intake["command"]
    wave_end = run["command"].index("--gate")
    assert run["command"][7:wave_end] == [EXPAND_PROMPT_WAVE, *STAGE1_WAVES]


def test_run_stage1_skips_intake_when_source_grid_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _make_project(tmp_path)
    grid = sandbox_root(project) / "blue_door_001" / "source" / "grid.json"
    grid.parent.mkdir(parents=True)
    grid.write_text("{}", encoding="utf-8")
    (grid.parent.parent / 'status.json').write_text(json.dumps({
        'project_id': 'blue_door_001', 'creative_freedom': 'balanced',
        'scope': 'feature-length', 'expand_prompt': False}), encoding='utf-8')
    recorder = _RunRecorder()
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)

    result = run_stage1(project, SubprocessStoryAtomEngine())

    assert result.ok is True
    assert [call["command"][3] for call in recorder.calls] == ["run", "package"]


def test_run_stage1_forwards_selected_scope_over_stale_checkpoint_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _make_project(tmp_path, scope="trailer")
    grid = sandbox_root(project) / "blue_door_001" / "source" / "grid.json"
    grid.parent.mkdir(parents=True)
    grid.write_text("{}", encoding="utf-8")
    (grid.parent.parent / "status.json").write_text(json.dumps({
        "project_id": "blue_door_001", "creative_freedom": "balanced",
        "scope": "full-feature", "expand_prompt": False,
    }), encoding="utf-8")
    recorder = _RunRecorder()
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)

    result = run_stage1(project, SubprocessStoryAtomEngine())

    assert result.ok is True
    run = next(call["command"] for call in recorder.calls if call["command"][3] == "run")
    package = next(call["command"] for call in recorder.calls if call["command"][3] == "package")
    assert run[run.index("--scope") + 1] == "trailer"
    assert package[package.index("--scope") + 1] == "trailer"


def test_wrap_bags_unpaid_detects_location_refuse() -> None:
    result = StoryAtomRunResult(
        ok=False,
        returncode=2,
        phases=STAGE1_WAVES,
        sandbox_dir=Path("."),
        project_id="x",
        stderr_tail=(
            "location_agent: loc_qinhuai_canal — has_interior and entered "
            "require radial{} with six bearings 000..300; node refused"
        ),
    )
    assert wrap_bags_unpaid(result) is True
    clean = StoryAtomRunResult(
        ok=False,
        returncode=2,
        phases=STAGE1_WAVES,
        sandbox_dir=Path("."),
        project_id="x",
        stderr_tail="AuthoringWaveFailed: structurally unreadable",
    )
    assert wrap_bags_unpaid(clean) is False


def test_run_stage1_requests_wrap_authoring_after_unpaid_bags(tmp_path: Path) -> None:
    project = _make_project(tmp_path)
    grid = sandbox_root(project) / "blue_door_001" / "source" / "grid.json"
    grid.parent.mkdir(parents=True)
    grid.write_text("{}", encoding="utf-8")
    (grid.parent.parent / 'status.json').write_text(json.dumps({
        'project_id': 'blue_door_001', 'creative_freedom': 'balanced',
        'scope': 'feature-length', 'expand_prompt': False}), encoding='utf-8')
    calls: list[tuple[str, ...]] = []

    class _WrapRecoveryEngine(StoryAtomEngine):
        def intake(self, **kwargs):
            raise AssertionError("intake should be skipped")

        def run_waves(self, *, sandbox_root, project_id, waves, frame_budget=None, scope=None):
            calls.append(tuple(str(wave) for wave in waves))
            sandbox_dir = Path(sandbox_root) / project_id
            if len(calls) == 1:
                return StoryAtomRunResult(
                    ok=False,
                    returncode=2,
                    phases=tuple(waves),
                    sandbox_dir=sandbox_dir,
                    project_id=project_id,
                    stderr_tail=(
                        "location_agent: loc_bridge — has_interior and entered "
                        "require radial{}; node refused"
                    ),
                )
            _plant_complete_outline(sandbox_dir)
            return StoryAtomRunResult(
                ok=True,
                returncode=0,
                phases=tuple(waves),
                sandbox_dir=sandbox_dir,
                project_id=project_id,
            )

        def package(self, *, sandbox_root, project_id, scope=None):
            return StoryAtomRunResult(
                ok=True,
                returncode=0,
                phases=("package",),
                sandbox_dir=Path(sandbox_root) / project_id,
                project_id=project_id,
            )

    result = run_stage1(project, _WrapRecoveryEngine())

    assert result.ok is True
    assert calls[0] == STAGE1_WAVES
    assert calls[1] == tuple(wave for wave in STAGE1_WAVES if float(wave) >= 2)


def test_run_stage1_rejects_ok_without_durable_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _make_project(tmp_path)
    recorder = _RunRecorder(plant_outline=False)
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)

    with pytest.raises(StoryAtomStageError, match="without durable authored state"):
        run_stage1(project, SubprocessStoryAtomEngine())


def test_run_stage3_requires_stage1_sandbox(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _make_project(tmp_path)
    recorder = _RunRecorder(plant_outline=False)
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)
    engine = SubprocessStoryAtomEngine()

    with pytest.raises(StoryAtomStageError, match="run stage 1 first"):
        run_stage3(project, engine)

    grid = sandbox_root(project) / "blue_door_001" / "source" / "grid.json"
    grid.parent.mkdir(parents=True)
    grid.write_text("{}", encoding="utf-8")
    with pytest.raises(StoryAtomStageError, match="store.db checkpoint"):
        run_stage3(project, engine)

    sandbox = sandbox_root(project) / "blue_door_001"
    (sandbox / "store.db").write_bytes(b"closed-storyatom-checkpoint")
    scenes = sandbox_root(project) / "blue_door_001" / "graph" / "scenes.json"
    scenes.parent.mkdir(parents=True)
    scenes.write_text('{"scenes": []}', encoding="utf-8")
    (scenes.parent / "beats.json").write_text('{"beats": [{"id": "beat_1"}]}', encoding="utf-8")
    (scenes.parent / "project_graph.json").write_text(
        '{"format": "storyatom.graph/v1.5", "nodes": [{"cid": "beat_1"}]}',
        encoding="utf-8",
    )
    result = run_stage3(project, engine)
    assert result.phases == STAGE3_WAVES
    run_calls = [c for c in recorder.calls if c["command"][3] == "run"]
    assert run_calls, "expected a storyatom run invocation"
    cmd = run_calls[-1]["command"]
    assert cmd[6] == "--waves"
    wave_end = cmd.index("--gate")
    assert cmd[7:wave_end] == list(STAGE3_WAVES)
    assert any(c["command"][3] == "package" for c in recorder.calls)


def test_run_stage3_rejects_success_without_authored_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _make_project(tmp_path)
    sandbox = sandbox_root(project) / "blue_door_001"
    (sandbox / "source").mkdir(parents=True)
    (sandbox / "source" / "grid.json").write_text("{}", encoding="utf-8")
    (sandbox / "store.db").write_bytes(b"closed-storyatom-checkpoint")
    graph_dir = sandbox / "graph"
    graph_dir.mkdir(parents=True)
    (graph_dir / "project_graph.json").write_text(
        '{"nodes": [{"cid": "scene_0001", "type": "scene"}]}',
        encoding="utf-8",
    )
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", _RunRecorder())

    with pytest.raises(StoryAtomStageError, match="returned success without"):
        run_stage3(project, SubprocessStoryAtomEngine())


def test_comic_stage3_requires_pages_and_panels_in_authored_package(tmp_path: Path) -> None:
    from pipeline.storyatom.adapter import stage3_complete

    sandbox = tmp_path / "story_atom" / "comic"
    graph = sandbox / "graph" / "project_graph.json"
    graph.parent.mkdir(parents=True)
    graph.write_text('{"nodes": [{"cid": "page_0001"}]}', encoding="utf-8")
    assert stage3_complete(sandbox, "comic") is False

    graph.write_text(
        '{"nodes": [{"cid": "page_0001"}, {"cid": "panel_0001"}]}',
        encoding="utf-8",
    )
    assert stage3_complete(sandbox, "comic") is True


@pytest.mark.parametrize(
    ("scope", "empty_cid", "authored_cid"),
    [
        ("film", "scene_0001", "beat_0001"),
        ("trailer", "scene_0001", "cut_0001"),
    ],
)
def test_stage3_film_and_trailer_require_scope_authored_package_nodes(
    tmp_path: Path,
    scope: str,
    empty_cid: str,
    authored_cid: str,
) -> None:
    from pipeline.storyatom.adapter import stage3_complete

    sandbox = tmp_path / "story_atom" / scope
    graph = sandbox / "graph" / "project_graph.json"
    graph.parent.mkdir(parents=True)
    graph.write_text(json.dumps({"nodes": [{"cid": empty_cid}]}), encoding="utf-8")
    assert stage3_complete(sandbox, scope) is False

    graph.write_text(json.dumps({"nodes": [{"cid": authored_cid}]}), encoding="utf-8")
    assert stage3_complete(sandbox, scope) is True


def test_stage3_film_accepts_beats_still_only_in_the_store(tmp_path: Path) -> None:
    import sqlite3

    from pipeline.storyatom.adapter import stage3_complete
    from pipeline.storyatom.v15_graph import load_project_graph

    sandbox = tmp_path / "story_atom" / "film"
    graph = sandbox / "graph" / "project_graph.json"
    graph.parent.mkdir(parents=True)
    graph.write_text(
        json.dumps({"nodes": [{"cid": "scene_0001", "fields": {"title": "Outline"}}]}),
        encoding="utf-8",
    )
    con = sqlite3.connect(sandbox / "store.db")
    con.execute("CREATE TABLE nodes (cid TEXT, type TEXT, is_current INTEGER, fields TEXT)")
    con.execute("INSERT INTO nodes VALUES ('beat_0001', 'beat', 1, '{\"summary\":\"A turn.\"}')")
    con.commit()
    con.close()

    assert stage3_complete(sandbox, "film") is True
    loaded = load_project_graph(sandbox)
    assert loaded is not None
    assert any(str(node.get("cid") or "") == "beat_0001" for node in (loaded.get("nodes") or []))
    rewritten = json.loads(graph.read_text(encoding="utf-8"))
    assert any(str(node.get("cid") or "") == "beat_0001" for node in rewritten["nodes"])


def test_store_node_cids_does_not_load_large_node_payloads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3

    from pipeline.storyatom import v15_graph

    con = sqlite3.connect(tmp_path / "store.db")
    con.execute("CREATE TABLE nodes (cid TEXT, type TEXT, is_current INTEGER, fields TEXT, body TEXT)")
    con.execute("INSERT INTO nodes VALUES (?, ?, ?, ?, ?)", ("frame_0001", "frame", 1, "{large fields are irrelevant here}", "large body"))
    con.execute("INSERT INTO nodes VALUES (?, ?, ?, ?, ?)", ("frame_stale", "frame", 0, "{stale}", "stale body"))
    con.commit()
    con.close()

    monkeypatch.setattr(
        v15_graph,
        "store_current_nodes",
        lambda _sandbox: (_ for _ in ()).throw(AssertionError("CID freshness must not decode node payloads")),
    )
    assert v15_graph.store_node_cids(tmp_path) == {"frame_0001"}


def test_stage3_offline_fallback_rejects_empty_artifact_files(tmp_path: Path) -> None:
    from pipeline.storyatom.adapter import stage3_complete

    sandbox = tmp_path / "story_atom" / "film"
    beats = sandbox / "graph" / "beats.json"
    beats.parent.mkdir(parents=True)
    beats.write_text('{"beats": []}', encoding="utf-8")
    assert stage3_complete(sandbox, "film") is False
    beats.write_text('{"beats": [{"cid": "beat_0001"}]}', encoding="utf-8")
    assert stage3_complete(sandbox, "film") is True

    comic = tmp_path / "story_atom" / "comic"
    comic_graph = comic / "graph"
    comic_graph.mkdir(parents=True)
    pages = comic_graph / "pages.json"
    panels = comic_graph / "panels.json"
    pages.write_text('{"pages": []}', encoding="utf-8")
    panels.write_text('{"panels": []}', encoding="utf-8")
    assert stage3_complete(comic, "comic") is False
    pages.write_text('{"pages": [{"cid": "page_0001"}]}', encoding="utf-8")
    panels.write_text('{"panels": [{"cid": "panel_0001"}]}', encoding="utf-8")
    assert stage3_complete(comic, "comic") is True


def test_run_stage_video_invokes_all_layered_video_waves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _make_project(tmp_path)
    sandbox = sandbox_root(project) / "blue_door_001"
    (sandbox / "source").mkdir(parents=True)
    (sandbox / "source" / "grid.json").write_text("{}", encoding="utf-8")
    (sandbox / "graph").mkdir(parents=True)
    (sandbox / "graph" / "scenes.json").write_text('{"scenes": []}', encoding="utf-8")
    (sandbox / "store.db").write_bytes(b"closed-storyatom-checkpoint")
    recorder = _RunRecorder()
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)

    with pytest.raises(StoryAtomStageError, match="stage-4 package"):
        run_stage_video(project, SubprocessStoryAtomEngine())

    (sandbox / "graph" / "project_graph.json").write_text(
        '{"nodes": [{"cid": "video_frame_scene_0001_0001", "type": "video"}]}',
        encoding="utf-8",
    )
    # This subprocess-contract test does not execute Story Atom. The produce
    # gate has two sets: agents finish (authored clips exist) then clip
    # production. Model not-authored before waves, authored after packaging.
    authored = iter((False, True))
    monkeypatch.setattr(
        sa_adapter,
        "stage_video_authored",
        lambda _root, **_kwargs: next(authored, True),
    )

    result = run_stage_video(project, SubprocessStoryAtomEngine())
    assert result.ok is True
    assert result.phases == STAGE_VIDEO_WAVES
    run_calls = [c for c in recorder.calls if c["command"][3] == "run"]
    assert run_calls, "expected a storyatom run invocation for layered Video v2"
    cmd = run_calls[-1]["command"]
    assert cmd[6] == "--waves"
    wave_end = cmd.index("--gate")
    assert cmd[7:wave_end] == ["9", "10", "11"]
    assert any(c["command"][3] == "package" for c in recorder.calls)


def test_comic_stage_waves_skip_film_frames_and_video_directing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pipeline.storyatom.adapter import stage_phases, stage_video_waves

    s1, s3, s4 = stage_phases("comic")
    assert "4" not in s1
    assert s3 == ("4", "5")
    assert "6" not in s4
    assert s4 == ("7", "8")
    assert stage_video_waves("comic") == ()


def test_run_stage4_comic_requires_stage3_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pipeline.storyatom.adapter import StoryAtomStageError, run_stage4

    project = _make_project(tmp_path, scope="comic")
    sandbox = sandbox_root(project) / "blue_door_001"
    (sandbox / "source").mkdir(parents=True)
    (sandbox / "source" / "grid.json").write_text("{}", encoding="utf-8")
    (sandbox / "graph").mkdir(parents=True)
    (sandbox / "graph" / "scenes.json").write_text('{"scenes": []}', encoding="utf-8")
    (sandbox / "store.db").write_bytes(b"closed-storyatom-checkpoint")
    recorder = _RunRecorder()
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)
    monkeypatch.setattr(sa_adapter, "_stage4_handoff_complete", lambda *_a: True)

    with pytest.raises(StoryAtomStageError, match="stage-3 atoms"):
        run_stage4(project, SubprocessStoryAtomEngine())

    (sandbox / "graph" / "project_graph.json").write_text(
        '{"nodes": [{"cid": "page_0001", "type": "page"}, '
        '{"cid": "panel_page_0001_0001", "type": "panel"}]}',
        encoding="utf-8",
    )
    result = run_stage4(project, SubprocessStoryAtomEngine())
    assert result.ok is True
    assert list(result.phases) == ["7", "8"]


def test_select_intake_files_declared_source_excludes_derived_pitch(tmp_path: Path) -> None:
    project = _make_project(tmp_path, source_files=["source_files/story.txt"])
    source_dir = project / "source_files"
    (source_dir / "story.txt").write_text("Story.", encoding="utf-8")
    (source_dir / "source_index.json").write_text("{}", encoding="utf-8")
    (source_dir / "source_freeze.v1.json").write_text("{}", encoding="utf-8")
    (source_dir / "visual_references.md").write_text("# refs", encoding="utf-8")
    (source_dir / "script.fountain").write_text("INT.", encoding="utf-8")
    normalized = source_dir / ".normalized"
    normalized.mkdir()
    (normalized / "story_deadbeef.txt").write_text("normalized", encoding="utf-8")

    selected = select_intake_files(project)
    names = [item.name for item in selected]
    assert names == ["story.txt"]
    assert all(item.is_absolute() for item in selected)


def test_select_intake_files_fallback_excludes_internal_names(tmp_path: Path) -> None:
    project = _make_project(tmp_path, source_files=[], with_pitch=False)
    source_dir = project / "source_files"
    (source_dir / "story.txt").write_text("Story.", encoding="utf-8")
    (source_dir / "cover.png").write_bytes(b"\x89PNG\r\n")
    (source_dir / "source_index.json").write_text("{}", encoding="utf-8")
    (source_dir / "source_freeze.v1.json").write_text("{}", encoding="utf-8")
    (source_dir / "visual_references.md").write_text("# refs", encoding="utf-8")
    nested = source_dir / ".normalized"
    nested.mkdir()
    (nested / "story_deadbeef.txt").write_text("normalized", encoding="utf-8")

    names = sorted(item.name for item in select_intake_files(project))
    assert names == ["cover.png", "story.txt"]


def test_unavailable_when_vendors_root_is_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty = tmp_path / "no_vendors"
    empty.mkdir()
    monkeypatch.setenv("MORPHEUSWIRE_VENDORS_ROOT", str(empty))
    engine = SubprocessStoryAtomEngine()
    sandbox = tmp_path / "proj" / "story_atom"

    with pytest.raises(StoryAtomUnavailableError, match="git submodule update"):
        engine.run_waves(sandbox_root=sandbox, project_id="p1", waves=STAGE1_WAVES)
    with pytest.raises(StoryAtomUnavailableError):
        engine.intake(sandbox_root=sandbox, project_id="p1", name="P", files=[tmp_path / "a.md"])
    with pytest.raises(StoryAtomUnavailableError):
        engine.package(sandbox_root=sandbox, project_id="p1")


def test_stdout_and_stderr_tails_are_capped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _make_project(tmp_path)
    recorder = _RunRecorder(stdout=("x" * 11996) + "TAIL")
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)

    result = SubprocessStoryAtomEngine().run_phases(
        sandbox_root=sandbox_root(project), project_id="p1", phases=("world",)
    )
    assert len(result.stdout_tail) == 4000
    assert result.stdout_tail.endswith("TAIL")


def test_run_waves_passes_the_project_scope_to_story_atom_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict] = []
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", lambda command, **kwargs: (
        calls.append({"command": list(command), **kwargs}) or (0, "ok", "")
    ))

    SubprocessStoryAtomEngine().run_waves(
        sandbox_root=tmp_path / "sandbox", project_id="project-a",
        waves=("3", "3.5"), scope="trailer",
    )

    command = calls[0]["command"]
    assert command[3:]
    assert command[command.index("--scope") + 1] == "trailer"
    assert command[command.index("--waves") + 1:command.index("--gate")] == ["3", "3.5"]


def test_package_wiki_harvests_pdf_into_reports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _make_project(tmp_path)
    wiki = sandbox_root(project) / "blue_door_001" / "wiki" / "project_wiki.pdf"

    def _write_wiki(command, kwargs):
        wiki.parent.mkdir(parents=True, exist_ok=True)
        wiki.write_bytes(b"%PDF-1.4 fixture")

    recorder = _RunRecorder(on_call=_write_wiki)
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)

    result = package_wiki(project, SubprocessStoryAtomEngine())

    assert recorder.calls[0]["command"][3] == "package"
    assert result.ok is True
    harvested = project / "reports" / "blue-door_wiki.pdf"
    assert result.wiki_pdf == harvested
    assert harvested.read_bytes() == b"%PDF-1.4 fixture"


@pytest.mark.parametrize("configured", [None, "900"])
def test_whole_graph_provider_deadline_reaches_subprocess(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, configured: str | None
) -> None:
    if configured is None:
        monkeypatch.delenv("OPENAI_REQUEST_TIMEOUT_SECONDS", raising=False)
    else:
        monkeypatch.setenv("OPENAI_REQUEST_TIMEOUT_SECONDS", configured)
    recorder = _RunRecorder()
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)
    SubprocessStoryAtomEngine().package(sandbox_root=tmp_path / "sb", project_id="p1")
    call = recorder.calls[0]
    assert float(call["env"]["OPENAI_REQUEST_TIMEOUT_SECONDS"]) == float(configured or 1800)
    assert call["timeout"] >= float(call["env"]["OPENAI_REQUEST_TIMEOUT_SECONDS"]) + 120


def test_custom_timeout_reaches_subprocess(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recorder = _RunRecorder()
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)
    SubprocessStoryAtomEngine(timeout_seconds=42.0).package(
        sandbox_root=tmp_path / "sb", project_id="p1"
    )
    assert recorder.calls[0]["timeout"] == pytest.approx(42.0)


def test_fixture_engine_supports_both_stages_without_subprocess(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _no_subprocess(*args, **kwargs):  # pragma: no cover - guard only
        raise AssertionError("fixture engine must not spawn subprocesses")

    monkeypatch.setattr(subprocess, "run", _no_subprocess)
    monkeypatch.setattr(subprocess, "Popen", _no_subprocess)
    project = _make_project(tmp_path)
    engine = FixtureStoryAtomEngine()

    stage1 = run_stage1(project, engine)
    assert stage1.ok is True
    # The outline reads the source and stops before anything is cut, so the
    # scene list is not one of its artifacts.
    assert not (stage1.sandbox_dir / "graph" / "scenes.json").is_file()

    stage3 = run_stage3(project, engine)
    assert stage3.ok is True
    # Scenes and the beats under them land together, in the pass that runs once
    # the reference images are approved.
    assert (stage3.sandbox_dir / "graph" / "scenes.json").is_file()
    assert (stage3.sandbox_dir / "graph" / "beats.json").is_file()

    stage4 = run_stage4(project, engine)
    assert stage4.ok is True
    assert (stage4.sandbox_dir / "graph" / "frames.json").is_file()

    video = run_stage_video(project, engine)
    assert video.ok is True
    handoff = json.loads(
        (video.sandbox_dir / "graph" / "generation_packages.json").read_text(
            encoding="utf-8"
        )
    )
    assert handoff["authoring_revision"]
    assert any(
        item.get("schema") == "storyatom.video_generation.v2"
        for item in handoff["packages"]
    )

    packaged = package_wiki(project, engine)
    assert packaged.ok is True
    assert packaged.wiki_pdf is not None and packaged.wiki_pdf.is_file()
    assert packaged.wiki_pdf.parent == project / "reports"


@pytest.mark.parametrize(
    ("scope", "required_cids"),
    [
        ("trailer", {"cut_0001"}),
        ("comic", {"page_0001", "panel_0001"}),
    ],
)
def test_fixture_engine_packages_scope_specific_stage3_nodes(
    tmp_path: Path, scope: str, required_cids: set[str]
) -> None:
    from pipeline.storyatom.adapter import stage3_complete

    project = _make_project(tmp_path, scope=scope)
    engine = FixtureStoryAtomEngine()
    stage1 = run_stage1(project, engine)
    assert stage3_complete(stage1.sandbox_dir, scope) is False

    stage3 = run_stage3(project, engine)
    payload = json.loads(
        (stage3.sandbox_dir / "graph" / "project_graph.json").read_text(encoding="utf-8")
    )
    cids = {node["cid"] for node in payload["nodes"]}
    assert required_cids <= cids
    assert stage3_complete(stage3.sandbox_dir, scope) is True


def _stage4_ready_sandbox(project: Path, *, beats: bool = True) -> Path:
    sandbox = sandbox_root(project) / "blue_door_001"
    (sandbox / "source").mkdir(parents=True)
    (sandbox / "source" / "grid.json").write_text("{}", encoding="utf-8")
    (sandbox / "graph").mkdir(parents=True)
    (sandbox / "store.db").write_bytes(b"closed-storyatom-checkpoint")
    nodes = [{"cid": "beat_0001", "type": "beat"}] if beats else []
    (sandbox / "graph" / "project_graph.json").write_text(
        json.dumps({"nodes": nodes}), encoding="utf-8"
    )
    return sandbox


def _write_graph_nodes(sandbox: Path, cids: list[str]) -> None:
    (sandbox / "graph" / "project_graph.json").write_text(
        json.dumps({"nodes": [{"cid": cid} for cid in cids]}), encoding="utf-8"
    )


def test_stage4_complete_requires_an_image_leaf_for_every_picture(tmp_path: Path) -> None:
    from pipeline.storyatom.adapter import stage4_complete

    project = _make_project(tmp_path)
    sandbox = _stage4_ready_sandbox(project)
    _write_graph_nodes(sandbox, ["beat_0001"])
    assert stage4_complete(sandbox, "film") is False
    _write_graph_nodes(sandbox, ["beat_0001", "frame_0001", "frame_0002"])
    assert stage4_complete(sandbox, "film") is False
    _write_graph_nodes(sandbox, ["beat_0001", "frame_0001", "frame_0002", "image_frame_0001"])
    assert stage4_complete(sandbox, "film") is False
    _write_graph_nodes(
        sandbox,
        ["beat_0001", "frame_0001", "frame_0002", "image_frame_0001", "image_frame_0002"],
    )
    assert stage4_complete(sandbox, "film") is True


def test_stage4_complete_reads_events_when_no_frame_cids_exist(tmp_path: Path) -> None:
    from pipeline.storyatom.adapter import stage4_complete

    project = _make_project(tmp_path, scope="short_story")
    sandbox = _stage4_ready_sandbox(project)
    _write_graph_nodes(sandbox, ["beat_0001", "evt_0001"])
    assert stage4_complete(sandbox, "short_story") is False
    _write_graph_nodes(sandbox, ["beat_0001", "evt_0001", "image_evt_0001"])
    assert stage4_complete(sandbox, "short_story") is True


def test_stage4_complete_uses_panels_for_comic(tmp_path: Path) -> None:
    from pipeline.storyatom.adapter import stage4_complete

    project = _make_project(tmp_path, scope="comic")
    sandbox = _stage4_ready_sandbox(project)
    _write_graph_nodes(sandbox, ["page_0001", "panel_0001"])
    assert stage4_complete(sandbox, "comic") is False
    _write_graph_nodes(sandbox, ["page_0001", "panel_0001", "image_panel_0001"])
    assert stage4_complete(sandbox, "comic") is True


def test_run_stage_video_skips_when_v2_clip_packages_are_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pipeline.storyatom.packages.reader import HANDOFF_FORMAT

    project = _make_project(tmp_path)
    sandbox = _stage4_ready_sandbox(project)
    _write_graph_nodes(
        sandbox,
        ["beat_0001", "frame_0001", "image_frame_0001", "video_frame_0001"],
    )
    revision = "sha256:video-ready"
    (sandbox / "graph" / "generation_packages.feature-length.json").write_text(
        json.dumps(
            {
                "format": HANDOFF_FORMAT,
                "scope": "feature-length",
                "authoring_revision": revision,
                "families": ["frame", "clip"],
                "package_count": 2,
                "gaps": [],
                "packages": [
                        {
                            "schema": "storyatom.frame_generation.v2",
                            "package_kind": "frame",
                            "package_id": "frame_0001",
                            "frame_id": "frame_0001",
                            "sequence": 1,
                            "provider_ready": True,
                        },
                        {
                            "schema": "storyatom.video_generation.v2",
                            "package_kind": "clip",
                            "package_id": "clip_scene_0001_0001",
                            "clip_id": "clip_scene_0001_0001",
                        "frames_consumed": ["frame_0001"],
                        "duration_s": 4,
                        "provider_ready": True,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    recorder = _RunRecorder()
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)
    monkeypatch.setattr(
        SubprocessStoryAtomEngine,
        "current_authoring_revision",
        lambda self, **kwargs: revision,
    )

    result = run_stage_video(project, SubprocessStoryAtomEngine())

    assert result.ok is True
    assert result.phases == ()
    assert "already complete" in result.stdout_tail
    assert recorder.calls == [], "a complete video stage must not spawn the vendor"


def _write_video_v2_handoff(
    sandbox: Path,
    *,
    revision: str,
    clips: list[dict[str, object]],
) -> None:
    from pipeline.storyatom.packages.reader import HANDOFF_FORMAT

    frame_ids = [str(clip["frames_consumed"][0]) for clip in clips]
    frames = [
        {
            "schema": "storyatom.frame_generation.v2",
            "package_kind": "frame",
            "package_id": frame_id,
            "frame_id": frame_id,
            "sequence": index,
            "provider_ready": True,
        }
        for index, frame_id in enumerate(frame_ids, start=1)
    ]
    (sandbox / "graph" / "generation_packages.feature-length.json").write_text(
        json.dumps(
            {
                "format": HANDOFF_FORMAT,
                "scope": "feature-length",
                "authoring_revision": revision,
                "families": ["frame", "clip"],
                "package_count": len(frames) + len(clips),
                "gaps": [],
                "packages": [*frames, *clips],
            }
        ),
        encoding="utf-8",
    )


def _video_v2_clip(clip_id: str, *, provider_ready: bool) -> dict[str, object]:
    frame_id = clip_id.replace("clip_", "frame_", 1)
    return {
        "schema": "storyatom.video_generation.v2",
        "package_kind": "clip",
        "package_id": clip_id,
        "clip_id": clip_id,
        "frames_consumed": [frame_id],
        "duration_s": 4,
        "provider_ready": provider_ready,
    }


def test_stage_video_authored_is_true_when_waiting_clips_remain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _make_project(tmp_path)
    sandbox = _stage4_ready_sandbox(project)
    revision = "sha256:video-agents-done"
    _write_video_v2_handoff(
        sandbox,
        revision=revision,
        clips=[
            _video_v2_clip("clip_scene_0001_0001", provider_ready=True),
            _video_v2_clip("clip_scene_0002_0002", provider_ready=False),
        ],
    )
    monkeypatch.setattr(
        SubprocessStoryAtomEngine,
        "current_authoring_revision",
        lambda self, **kwargs: revision,
    )
    engine = SubprocessStoryAtomEngine()

    assert stage_video_authored(project, engine) is True
    assert stage_video_complete(project, engine) is False


def test_stage_video_authored_orders_scene_local_frame_sequences_like_clips(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pipeline.storyatom.packages.reader import HANDOFF_FORMAT

    project = _make_project(tmp_path)
    sandbox = _stage4_ready_sandbox(project)
    revision = "sha256:multi-scene-video-agents-done"
    frame_ids = [
        "frame_scene_0001_0001",
        "frame_scene_0001_0002",
        "frame_scene_0002_0001",
        "frame_scene_0002_0002",
    ]
    frames = [
        {
            "package_kind": "frame",
            "package_id": frame_id,
            "frame_id": frame_id,
            "container_id": frame_id.removeprefix("frame_").rsplit("_", 1)[0],
            "sequence": int(frame_id.rsplit("_", 1)[1]),
            "provider_ready": True,
        }
        for frame_id in frame_ids
    ]
    clips = [
        {
            **_video_v2_clip(frame_id.replace("frame_", "clip_", 1), provider_ready=True),
            "container_id": frame_id.removeprefix("frame_").rsplit("_", 1)[0],
            "sequence": int(frame_id.rsplit("_", 1)[1]),
            "logical_sequence": logical_sequence,
        }
        for logical_sequence, frame_id in enumerate(frame_ids, start=1)
    ]
    (sandbox / "graph" / "generation_packages.feature-length.json").write_text(
        json.dumps(
            {
                "format": HANDOFF_FORMAT,
                "scope": "feature-length",
                "authoring_revision": revision,
                "families": ["frame", "clip"],
                "package_count": len(frames) + len(clips),
                "gaps": [],
                "packages": [*frames, *clips],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        SubprocessStoryAtomEngine,
        "current_authoring_revision",
        lambda self, **kwargs: revision,
    )

    assert stage_video_authored(project, SubprocessStoryAtomEngine()) is True


def test_run_stage_video_skips_waves_when_agents_already_finished(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _make_project(tmp_path)
    sandbox = _stage4_ready_sandbox(project)
    revision = "sha256:video-agents-done"
    _write_video_v2_handoff(
        sandbox,
        revision=revision,
        clips=[
            _video_v2_clip("clip_scene_0001_0001", provider_ready=True),
            _video_v2_clip("clip_scene_0002_0002", provider_ready=False),
        ],
    )
    recorder = _RunRecorder()
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)
    monkeypatch.setattr(
        SubprocessStoryAtomEngine,
        "current_authoring_revision",
        lambda self, **kwargs: revision,
    )

    result = run_stage_video(project, SubprocessStoryAtomEngine())

    assert result.ok is True
    assert result.phases == ()
    assert "agents already finished" in result.stdout_tail
    assert "clip production" in result.stdout_tail
    assert recorder.calls == [], "finished video agents must not rerun waves 9-11"


def test_run_stage_video_continues_after_agents_when_some_clips_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _make_project(tmp_path)
    sandbox = _stage4_ready_sandbox(project)
    _write_graph_nodes(
        sandbox,
        ["beat_0001", "frame_0001", "image_frame_0001", "video_frame_0001"],
    )
    authored = iter((False, True))
    monkeypatch.setattr(
        sa_adapter,
        "stage_video_authored",
        lambda _root, **_kwargs: next(authored, True),
    )
    monkeypatch.setattr(sa_adapter, "stage_video_complete", lambda *_a, **_k: False)
    recorder = _RunRecorder()
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)

    result = run_stage_video(project, SubprocessStoryAtomEngine())

    assert result.ok is True
    assert result.phases == STAGE_VIDEO_WAVES
    assert any(call["command"][3] == "package" for call in recorder.calls)


def test_run_stage_video_fails_when_agents_produce_no_clip_packages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _make_project(tmp_path)
    sandbox = _stage4_ready_sandbox(project)
    _write_graph_nodes(
        sandbox,
        ["beat_0001", "frame_0001", "image_frame_0001", "video_frame_0001"],
    )
    monkeypatch.setattr(sa_adapter, "stage_video_authored", lambda *_a, **_k: False)
    monkeypatch.setattr(sa_adapter, "stage_video_complete", lambda *_a, **_k: False)
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", _RunRecorder())

    with pytest.raises(
        StoryAtomStageError,
        match="no storyatom.video_generation.v2 clip packages were produced",
    ):
        run_stage_video(project, SubprocessStoryAtomEngine())


def test_current_authoring_revision_uses_vendor_revision_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _make_project(tmp_path, scope="short_story")
    revision = "sha256:store-revision"
    recorder = _RunRecorder(
        stdout=json.dumps(
            {
                "format": "storyatom.package_fingerprint.v1",
                "package_fingerprint": revision,
            }
        )
        + "\n"
    )
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)

    assert sa_adapter.current_authoring_revision(
        project, engine=SubprocessStoryAtomEngine()
    ) == revision
    command = recorder.calls[0]["command"]
    assert command[3:] == [
        "revision",
        "--project",
        "blue_door_001",
        "--scope",
        "short-film",
        "--json",
    ]


def test_stage4_complete_treats_map_image_documents_as_image_leaves(
    tmp_path: Path,
) -> None:
    """Wave-8 stills can live in map/image even when the JSON export dropped them.

    Live Orchids 2026-08-14: 61 frame_ rows, 61 map/image/*.md files, zero
    image_ rows in project_graph.json. The old cid-only bar re-ran waves 6-8
    and the render never reached Replicate.
    """
    from pipeline.storyatom.adapter import stage4_complete

    project = _make_project(tmp_path)
    sandbox = _stage4_ready_sandbox(project)
    _write_graph_nodes(sandbox, ["beat_0001", "frame_0001", "frame_0002"])
    image_dir = sandbox / "map" / "image"
    image_dir.mkdir(parents=True)
    (image_dir / "image_frame_0001.md").write_text(
        "---\n"
        "id: image_frame_0001\n"
        "type: image\n"
        "picture: [[frame_0001]]\n"
        "prompt: |-\n"
        "  composition\n"
        "  A lantern on the stair.\n",
        encoding="utf-8",
    )
    assert stage4_complete(sandbox, "film") is False
    (image_dir / "image_frame_0002.md").write_text(
        "---\n"
        "id: image_frame_0002\n"
        "type: image\n"
        "picture: [[frame_0002]]\n"
        "prompt: |-\n"
        "  composition\n"
        "  The same stair from the landing.\n",
        encoding="utf-8",
    )
    assert stage4_complete(sandbox, "film") is True


def test_run_stage4_skips_waves_when_the_pictures_are_already_authored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _make_project(tmp_path)
    sandbox = _stage4_ready_sandbox(project)
    _write_graph_nodes(sandbox, ["beat_0001", "frame_0001", "image_frame_0001"])
    recorder = _RunRecorder()
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)
    monkeypatch.setattr(sa_adapter, "_stage4_handoff_complete", lambda *_a: True)
    monkeypatch.setattr(sa_adapter, "_stage4_handoff_complete", lambda *_a: True)

    result = run_stage4(project, SubprocessStoryAtomEngine())

    assert result.ok is True
    assert result.phases == ()
    assert "already complete" in result.stdout_tail
    assert recorder.calls == [], "a complete stage 4 must not spawn the vendor"


def test_run_stage4_still_runs_when_a_picture_has_no_image_leaf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _make_project(tmp_path)
    sandbox = _stage4_ready_sandbox(project)
    _write_graph_nodes(
        sandbox, ["beat_0001", "frame_0001", "image_frame_0001", "frame_0002"]
    )
    recorder = _RunRecorder()
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)
    monkeypatch.setattr(sa_adapter, "_stage4_handoff_complete", lambda *_a: True)

    result = run_stage4(project, SubprocessStoryAtomEngine())

    assert result.ok is True
    run_calls = [c for c in recorder.calls if c["command"][3] == "run"]
    assert run_calls, "an incomplete stage 4 must still author the missing pictures"


def test_run_stage4_repackages_authored_pictures_when_handoff_is_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _make_project(tmp_path)
    sandbox = _stage4_ready_sandbox(project)
    _write_graph_nodes(sandbox, ["beat_0001", "frame_0001", "image_frame_0001"])
    recorder = _RunRecorder()
    readiness = iter((False, True))
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)
    monkeypatch.setattr(
        sa_adapter, "_stage4_handoff_complete", lambda *_a: next(readiness)
    )

    result = run_stage4(project, SubprocessStoryAtomEngine())

    assert result.ok is True
    assert [call["command"][3] for call in recorder.calls] == ["package"]


def test_spawn_streaming_mirrors_child_output_instead_of_capturing_it(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    from pipeline.storyatom.adapter import _spawn_streaming

    script = tmp_path / "chatty.py"
    script.write_text(
        "\n".join(
            [
                "import sys",
                "print('[SUBSTAGE] phase=4 stage=4 label=waves', flush=True)",
                "print('a warning', file=sys.stderr, flush=True)",
                "",
            ]
        ),
        encoding="utf-8",
    )

    returncode, out, err = _spawn_streaming(
        [sys.executable, str(script)],
        cwd=str(tmp_path),
        env=dict(os.environ),
        timeout=60.0,
    )

    assert returncode == 0
    assert "[SUBSTAGE]" in out
    assert "a warning" in err
    captured = capfd.readouterr()
    assert "[SUBSTAGE]" in captured.out
    assert "a warning" in captured.err


def test_spawn_streaming_kills_and_reports_a_child_that_outruns_its_timeout(tmp_path: Path) -> None:
    from pipeline.storyatom.adapter import _spawn_streaming

    script = tmp_path / "sleepy.py"
    script.write_text(
        "import sys, time\n"
        "print('starting', flush=True)\n"
        "time.sleep(30)\n",
        encoding="utf-8",
    )

    with pytest.raises(subprocess.TimeoutExpired) as excinfo:
        _spawn_streaming(
            [sys.executable, str(script)],
            cwd=str(tmp_path),
            env=dict(os.environ),
            timeout=2.0,
        )
    assert "starting" in (excinfo.value.output or "")


def test_subprocess_engine_turns_timeout_into_retryable_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vendor = tmp_path / "vendor"
    vendor.mkdir()
    engine = SubprocessStoryAtomEngine(timeout_seconds=17)
    monkeypatch.setattr(engine, "vendor_dir", lambda: vendor)

    def _timeout(*_args: object, **_kwargs: object) -> tuple[int, str, str]:
        raise subprocess.TimeoutExpired(
            cmd=["storyatom"],
            timeout=17,
            output="preserved stdout",
            stderr="preserved stderr",
        )

    monkeypatch.setattr(sa_adapter, "_spawn_streaming", _timeout)

    result = engine._invoke(
        ["stage", "1"],
        sandbox_root=tmp_path / "sandbox",
        project_id="project-1",
        phases=("1",),
    )

    assert result.ok is False
    assert result.returncode == 124
    assert "preserved stdout" in result.stdout_tail
    assert "STORYATOM_SUBPROCESS_TIMEOUT" in result.stderr_tail
    assert "retryable=true" in result.stderr_tail


def test_timeout_checkpoint_resumes_at_first_unfinished_wave(tmp_path: Path) -> None:
    sandbox = tmp_path / "sandbox"
    eval_dir = sandbox / "eval"
    eval_dir.mkdir(parents=True)
    started_at_ns = 1_000_000_000
    for wave in ("1", "2", "2.2"):
        path = eval_dir / f"wave_{wave}.json"
        path.write_text("{}", encoding="utf-8")
        os.utime(path, ns=(started_at_ns + 1, started_at_ns + 1))

    sa_adapter._write_retry_checkpoint(
        sandbox,
        STAGE1_WAVES,
        started_at_ns=started_at_ns,
    )

    assert sa_adapter._checkpointed_waves(sandbox, STAGE1_WAVES) == (
        "2.5",
        "2.7",
        "3",
        "3.2",
        "3.4",
        "3.5",
    )


def test_retry_checkpoint_is_fenced_to_exact_wave_plan(tmp_path: Path) -> None:
    sandbox = tmp_path / "sandbox"
    marker = sandbox / ".morpheuswire_retry_checkpoint.json"
    marker.parent.mkdir(parents=True)
    marker.write_text(
        json.dumps(
            {
                "wavePlan": list(STAGE1_WAVES),
                "remainingWaves": ["3", "3.2", "3.4", "3.5"],
            }
        ),
        encoding="utf-8",
    )

    assert sa_adapter._checkpointed_waves(sandbox, STAGE1_WAVES) == (
        "3",
        "3.2",
        "3.4",
        "3.5",
    )
    assert sa_adapter._checkpointed_waves(sandbox, ("4", "5")) == ("4", "5")


def test_retry_checkpoint_accepts_self_consistent_narrowed_suffix(
    tmp_path: Path,
) -> None:
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    (sandbox / ".morpheuswire_retry_checkpoint.json").write_text(
        json.dumps(
            {
                "format": "morpheuswire.storyatom_retry_checkpoint.v1",
                "wavePlan": ["3", "3.2", "3.4", "3.5"],
                "remainingWaves": ["3", "3.2", "3.4", "3.5"],
            }
        ),
        encoding="utf-8",
    )

    assert sa_adapter._checkpointed_waves(sandbox, STAGE1_WAVES) == (
        "3",
        "3.2",
        "3.4",
        "3.5",
    )


def test_retry_checkpoint_rejects_noncanonical_narrowed_plan(
    tmp_path: Path,
) -> None:
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    (sandbox / ".morpheuswire_retry_checkpoint.json").write_text(
        json.dumps(
            {
                "format": "morpheuswire.storyatom_retry_checkpoint.v1",
                "wavePlan": ["2", "3.2", "3"],
                "remainingWaves": ["3.2", "3"],
            }
        ),
        encoding="utf-8",
    )

    assert sa_adapter._checkpointed_waves(sandbox, STAGE1_WAVES) == STAGE1_WAVES


def test_execution_frontier_round_trips_exact_requested_suffix(tmp_path: Path) -> None:
    sandbox = tmp_path / "sandbox"
    requested = ("3", "3.2", "3.4", "3.5")

    sa_adapter._write_execution_frontier(
        sandbox,
        project_id="project-1",
        wave_plan=STAGE1_WAVES,
        requested_waves=requested,
    )

    assert sa_adapter.execution_frontier_waves(
        sandbox, expected_project_id="project-1"
    ) == requested


@pytest.mark.parametrize(
    "payload",
    ["[]", "{}", '{"format":"morpheuswire.storyatom_execution_frontier.v1","projectId":"other"}'],
)
def test_execution_frontier_rejects_malformed_or_cross_project_receipts(
    tmp_path: Path, payload: str
) -> None:
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    (sandbox / ".morpheuswire_execution_frontier.json").write_text(
        payload, encoding="utf-8"
    )

    assert sa_adapter.execution_frontier_waves(
        sandbox, expected_project_id="project-1"
    ) is None


def test_stage4_packages_once_after_waves(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _make_project(tmp_path)
    sandbox = _stage4_ready_sandbox(project)
    _write_graph_nodes(sandbox, ["beat_0001", "frame_0001"])
    recorder = _RunRecorder()
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)
    monkeypatch.setattr(sa_adapter, "_stage4_handoff_complete", lambda *_a: True)

    result = run_stage4(project, SubprocessStoryAtomEngine())

    assert result.ok is True
    run_calls = [c for c in recorder.calls if c["command"][3] == "run"]
    package_calls = [c for c in recorder.calls if c["command"][3] == "package"]
    assert run_calls, "stage 4 must still run its waves"
    assert "8" in run_calls[-1]["command"], "wave 8 (package) is part of stage 4"
    assert len(package_calls) == 1, "stage 4 must publish one validated canonical handoff"


def test_stage3_still_exports_because_it_has_no_package_wave(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _make_project(tmp_path)
    sandbox = sandbox_root(project) / "blue_door_001"
    (sandbox / "source").mkdir(parents=True)
    (sandbox / "source" / "grid.json").write_text("{}", encoding="utf-8")
    (sandbox / "graph").mkdir(parents=True)
    (sandbox / "store.db").write_bytes(b"closed-storyatom-checkpoint")
    (sandbox / "graph" / "project_graph.json").write_text(
        json.dumps({"nodes": [{"cid": "scene_0001"}, {"cid": "beat_0001"}]}),
        encoding="utf-8",
    )
    recorder = _RunRecorder(plant_outline=False)
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", recorder)

    run_stage3(project, SubprocessStoryAtomEngine())

    assert any(c["command"][3] == "package" for c in recorder.calls), (
        "stage 3 has no package wave and still needs the graph export"
    )
