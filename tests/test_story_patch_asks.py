"""A Morpheus story edit reaches Story Atom's store, not only the projection (ADR-010).

``update_graph_node`` used to rewrite ``graph/project_graph.json`` and stop.
That file is the projection; the runner authors from ``store.db`` and
re-exports the JSON after every stage, so an outline edit made before Script
was overwritten by Script. Now the edit is also a patch set under ``asks/`` in
the vendor's shape, and every engine drains pending asks into the store before
it runs a wave.
"""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.llm.project_tools import make_project_tool_executor
from pipeline.storyatom.adapter import StoryAtomRunResult
from pipeline.storyatom.graph_handle import open_story_atom_graph
from pipeline.storyatom.story_patch import (
    STATUS_APPLIED,
    STATUS_PENDING,
    apply_ask_to_projection,
    drain_pending_asks,
    list_asks,
    load_ask,
    pending_asks,
    propose_story_edit,
)
from pipeline.storyatom.testing import FixtureStoryAtomEngine
from pipeline.storyatom.v15_graph import find_sandbox_dir
from tests.support.storyatom_project import make_project


def _project(tmp_path: Path) -> Path:
    return make_project(tmp_path, frames=1, rendered={"frame_0001"})


def test_a_proposal_is_written_in_the_vendors_ask_shape(tmp_path: Path) -> None:
    project = _project(tmp_path)
    before = open_story_atom_graph(project).node("cast_ada")["name"]

    ask = propose_story_edit(
        project,
        cid="cast_ada",
        updates={"name": "Ada North", "station": "chief engineer"},
        request="rename Ada and give her a station",
        actor="user-1",
    )

    sandbox = find_sandbox_dir(project)
    assert ask.path == sandbox / "asks" / "ask_0001.json"
    stored = json.loads(ask.path.read_text(encoding="utf-8"))
    # The keys the vendor's ``apply`` reads (storyatom/cli.py _read_ask).
    assert set(stored) >= {"id", "request", "patches", "alternatives", "blast_radius", "recommendation"}
    assert stored["id"] == "ask_0001"
    assert stored["status"] == STATUS_PENDING
    by_field = {row["field"]: row for row in stored["patches"]}
    assert by_field["name"]["cid"] == "cast_ada"
    assert by_field["name"]["before"] == before
    assert by_field["name"]["after"] == "Ada North"
    assert by_field["station"].get("before_absent") is True or "before" in by_field["station"]
    # Nothing was written to the graph by proposing.
    assert open_story_atom_graph(project).node("cast_ada")["name"] == before


def test_the_projection_edit_shows_the_value_while_the_store_apply_is_pending(tmp_path: Path) -> None:
    project = _project(tmp_path)
    ask = propose_story_edit(project, cid="cast_ada", updates={"name": "Ada North"}, request="rename")

    apply_ask_to_projection(project, ask)

    assert open_story_atom_graph(project).node("cast_ada")["name"] == "Ada North"
    assert [row.ask_id for row in pending_asks(find_sandbox_dir(project))] == ["ask_0001"]


def test_update_graph_node_writes_the_ask_beside_the_projection_edit(tmp_path: Path) -> None:
    project = _project(tmp_path)
    execute = make_project_tool_executor(
        project_root=project,
        repo_root=Path(__file__).resolve().parents[1],
        skills_dir=tmp_path / "skills",
    )

    receipt = json.loads(
        execute("update_graph_node", json.dumps({"node_id": "cast_ada", "updates": {"name": "Ada North"}}))
    )

    assert receipt["ok"] is True
    assert receipt["receipt"] == {"name": "Ada North"}
    assert receipt["ask_id"] == "ask_0001"
    assert "store" in receipt["store_apply"]
    ask = load_ask(find_sandbox_dir(project) / "asks" / "ask_0001.json")
    assert ask.status == STATUS_PENDING
    assert ask.updates_for("cast_ada") == {"name": "Ada North"}


def test_a_wave_drains_pending_asks_into_the_store_first(tmp_path: Path) -> None:
    project = _project(tmp_path)
    sandbox = find_sandbox_dir(project)
    ask = propose_story_edit(project, cid="cast_ada", updates={"name": "Ada North"}, request="rename", actor="user-1")
    engine = FixtureStoryAtomEngine()

    outcomes = drain_pending_asks(engine, sandbox_root=sandbox.parent, project_id=sandbox.name)

    assert outcomes == [{"ask_id": "ask_0001", "ok": True, "cids": ["cast_ada"], "error": ""}]
    assert load_ask(ask.path).status == STATUS_APPLIED
    node = next(
        row
        for row in json.loads((sandbox / "graph" / "project_graph.json").read_text(encoding="utf-8"))["nodes"]
        if row.get("cid") == "cast_ada"
    )
    assert node["fields"]["name"] == "Ada North"
    assert "name" in node["locked"], "the approved field is locked so a re-run keeps it"
    assert node["locked_by"] == "human:user-1"
    # Draining again applies nothing: an applied ask is not re-applied.
    assert drain_pending_asks(engine, sandbox_root=sandbox.parent, project_id=sandbox.name) == []


def test_run_waves_drains_before_the_wave(tmp_path: Path, monkeypatch) -> None:
    project = _project(tmp_path)
    sandbox = find_sandbox_dir(project)
    propose_story_edit(project, cid="cast_ada", updates={"name": "Ada North"}, request="rename")
    engine = FixtureStoryAtomEngine()
    seen: list[str] = []
    real = engine.apply_patchset

    def spy(**kwargs):
        seen.append(kwargs["ask_id"])
        return real(**kwargs)

    monkeypatch.setattr(engine, "apply_patchset", spy)

    engine.run_waves(sandbox_root=sandbox.parent, project_id=sandbox.name, waves=("4",))

    assert seen == ["ask_0001"]
    assert not pending_asks(sandbox)


def test_a_failed_apply_stays_pending_with_the_error_and_the_wave_still_runs(tmp_path: Path) -> None:
    project = _project(tmp_path)
    sandbox = find_sandbox_dir(project)
    propose_story_edit(project, cid="cast_ada", updates={"name": "Ada North"}, request="rename")

    class Broken(FixtureStoryAtomEngine):
        def apply_patchset(self, *, sandbox_root, project_id, ask_id, approved_by):  # type: ignore[override]
            return StoryAtomRunResult(
                ok=False,
                returncode=2,
                phases=("apply",),
                sandbox_dir=Path(sandbox_root) / project_id,
                project_id=project_id,
                stdout_tail="",
                stderr_tail="cast_ada.name is locked by a human edit",
            )

    engine = Broken()
    outcomes = drain_pending_asks(engine, sandbox_root=sandbox.parent, project_id=sandbox.name)

    assert outcomes[0]["ok"] is False
    assert "locked" in outcomes[0]["error"]
    remaining = list_asks(sandbox)
    assert remaining[0].status == STATUS_PENDING
    assert "locked" in remaining[0].last_error
    # The wave still runs: the stuck proposal neither raises nor becomes the
    # wave's answer (the fixture's own answer here is its missing intake).
    result = engine.run_waves(sandbox_root=sandbox.parent, project_id=sandbox.name, waves=("4",))
    assert isinstance(result, StoryAtomRunResult)
    assert "locked" not in result.stderr_tail
    assert list_asks(sandbox)[0].status == STATUS_PENDING


def test_identity_fields_cannot_be_proposed(tmp_path: Path) -> None:
    import pytest

    from pipeline.storyatom.story_patch import StoryPatchError

    project = _project(tmp_path)
    with pytest.raises(StoryPatchError):
        propose_story_edit(project, cid="cast_ada", updates={"cid": "cast_bob"}, request="rename the id")
