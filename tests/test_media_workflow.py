"""The Morpheus media workflow: nothing renders without an authorized plan.

These lock the property the previous arrangement lost. A render branch was once
added ahead of the spend check and returned before reaching it, so it drew
pictures with no plan, no authorization and no hold — and no test noticed,
because the tests asserted on *outputs* rather than on whether the provider was
allowed to be called at all. So the assertions here are about the handler: was
it reached, and under what.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from pipeline.ensemble.spend import SpendAuthorizationError
from pipeline.media.workflow import run_clip_generation, run_image_generation
from pipeline.storyatom.graph_handle import open_story_atom_graph


class RecordingHandler:
    """Stands in for a provider and remembers whether it was ever reached."""

    def __init__(self, *, image_name: str = "out.png", video_name: str = "out.mp4") -> None:
        self.calls: list[Any] = []
        self.image_name = image_name
        self.video_name = video_name

    async def __aenter__(self) -> "RecordingHandler":
        return self

    async def __aexit__(self, *exc: object) -> bool:
        return False

    async def generate(self, payload: Any) -> Any:
        self.calls.append(payload)
        out_dir = Path(payload.output_dir)
        is_video = hasattr(payload, "motion_prompt")
        name = self.video_name if is_video else self.image_name
        produced = out_dir / f"{payload.frame_id}_{name}"
        produced.parent.mkdir(parents=True, exist_ok=True)
        produced.write_bytes(b"media")

        class _Out:
            success = True
            image_path = "" if is_video else str(produced)
            video_path = str(produced) if is_video else ""
            refs_used: list[str] = []

        return _Out()


def _project(tmp_path: Path, nodes: list[dict]) -> Path:
    project = tmp_path / "proj"
    graph_dir = project / "story_atom" / "sw_test" / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    payload = {"schema": "storyatom.graph/v1.5", "nodes": nodes}
    (graph_dir / "project_graph.json").write_text(json.dumps(payload), encoding="utf-8")
    return project


def _frame_nodes() -> list[dict]:
    return [
        {"cid": "cast_lira", "fields": {"name": "Lira"}},
        {
            "cid": "frame_0001",
            "fields": {"composition": "Lira on the shore at dawn", "subjects": ["cast_lira"]},
        },
        {
            "cid": "image_frame_0001",
            "fields": {"prompt": "Lira on the shore at dawn", "of": "frame_0001"},
        },
    ]


def test_no_image_renders_without_an_authorization(tmp_path: Path) -> None:
    """The provider must not be reached when the spend is not authorized."""
    project = _project(tmp_path, _frame_nodes())
    handler = RecordingHandler()

    with pytest.raises(SpendAuthorizationError):
        asyncio.run(run_image_generation(project, handler=handler, require_spend=True))

    assert handler.calls == [], "provider was called without an authorized spend plan"


def test_no_clip_renders_without_an_authorization(tmp_path: Path) -> None:
    nodes = _frame_nodes() + [
        {"cid": "video_frame_0001", "fields": {"prompt": "slow push in", "of": "frame_0001"}},
    ]
    project = _project(tmp_path, nodes)
    handler = RecordingHandler()

    with pytest.raises(SpendAuthorizationError):
        asyncio.run(run_clip_generation(project, handler=handler, require_spend=True))

    assert handler.calls == [], "video provider was called without an authorized spend plan"


def test_image_renders_and_records_production_state(tmp_path: Path) -> None:
    """With spend not required, the run draws and records what it drew."""
    project = _project(tmp_path, _frame_nodes())
    handler = RecordingHandler()

    report = asyncio.run(run_image_generation(project, handler=handler, require_spend=False))

    assert report.planned == ["frame_0001"]
    assert len(handler.calls) == 1
    assert report.rendered, "a drawn still must be reported"
    assert not report.failed
    # Production state is Morpheus's record; the graph stays Story Atom's.
    state_path = project / "graph" / "production_state.json"
    assert state_path.is_file(), "production_state.json must be written after a render"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert "frame_0001" in state["artifacts"]
    assert state["artifacts"]["frame_0001"]["image_artifact_id"].endswith(".png")


def test_already_rendered_units_are_not_repriced(tmp_path: Path) -> None:
    """A second run with nothing dirty must plan nothing and call nothing."""
    project = _project(tmp_path, _frame_nodes())
    handler = RecordingHandler()
    asyncio.run(run_image_generation(project, handler=handler, require_spend=False))
    assert len(handler.calls) == 1

    second = RecordingHandler()
    report = asyncio.run(run_image_generation(project, handler=second, require_spend=False))

    assert report.planned == []
    assert second.calls == [], "an already-drawn still must not be paid for twice"
    assert report.skipped


def test_a_clip_without_its_still_fails_by_name(tmp_path: Path) -> None:
    """Never a silent drop: say which clip could not be animated, and why."""
    nodes = _frame_nodes() + [
        {"cid": "video_frame_0001", "fields": {"prompt": "slow push in", "of": "frame_0001"}},
    ]
    project = _project(tmp_path, nodes)
    handler = RecordingHandler()

    report = asyncio.run(run_clip_generation(project, handler=handler, require_spend=False))

    assert handler.calls == [], "a clip cannot be animated before its still exists"
    assert report.failed, "the missing still must be reported, not skipped quietly"
    assert report.failed[0]["id"] == "frame_0001"
    assert "still" in report.failed[0]["error"].lower()


def test_authoring_hash_moves_when_the_story_content_moves(tmp_path: Path) -> None:
    """The hash must read the node's real content, not an empty container.

    This exists because it once did not. `nodes()` returns a *flattened* row —
    Story Atom's ``fields`` hoisted to the top level, the ``fields`` key left
    empty — so hashing ``node["fields"]`` hashed nothing, and a spend
    authorization survived any change to the story. The earlier tests all
    passed: they checked determinism, per-stage distinctness and style
    sensitivity, and none of them changed a word of the story.
    """
    project = _project(tmp_path, _frame_nodes())
    before = open_story_atom_graph(project).authoring_hash("frames")

    graph_path = project / "story_atom" / "sw_test" / "graph" / "project_graph.json"
    payload = json.loads(graph_path.read_text(encoding="utf-8"))
    for node in payload["nodes"]:
        if node["cid"] == "image_frame_0001":
            node["fields"]["prompt"] = "an entirely different shot"
    graph_path.write_text(json.dumps(payload), encoding="utf-8")

    assert open_story_atom_graph(project).authoring_hash("frames") != before


def test_style_change_invalidates_the_authoring_hash(tmp_path: Path) -> None:
    """Restyling is real new work and must not ride an old authorization."""
    project = _project(tmp_path, _frame_nodes())
    sa = open_story_atom_graph(project)
    before = sa.authoring_hash("frames")

    sa.media_style_prefix = (sa.media_style_prefix or "") + " chiaroscuro"
    assert sa.authoring_hash("frames") != before


# ── invalidation without a ledger ───────────────────────────────────────
#
# graph-v5 answered "is this stale?" with a DirtyRecord store plus a dependency
# closure that had to be planned, merged, cascaded and persisted — and a lost
# update to it silently discarded edits made while a render ran. These lock the
# replacement: a comparison of input fingerprints, with no ledger at all.


def _rewrite_prompt(project: Path, new_prompt: str) -> None:
    graph_path = project / "story_atom" / "sw_test" / "graph" / "project_graph.json"
    payload = json.loads(graph_path.read_text(encoding="utf-8"))
    for node in payload["nodes"]:
        if node["cid"] == "image_frame_0001":
            node["fields"]["prompt"] = new_prompt
    graph_path.write_text(json.dumps(payload), encoding="utf-8")


def test_changed_story_input_re_renders_that_picture(tmp_path: Path) -> None:
    """Edit the prompt and the picture is stale — no dirty ledger involved."""
    project = _project(tmp_path, _frame_nodes())
    asyncio.run(run_image_generation(project, handler=RecordingHandler(), require_spend=False))

    _rewrite_prompt(project, "Lira on the shore at night, lantern raised")

    second = RecordingHandler()
    report = asyncio.run(run_image_generation(project, handler=second, require_spend=False))

    assert report.planned == ["frame_0001"], "a changed input must re-plan its picture"
    assert len(second.calls) == 1
    assert any("inputs changed" in note for note in report.notes)


def test_unchanged_story_input_does_not_re_render(tmp_path: Path) -> None:
    """The comparison must not be so eager that it re-bills identical work."""
    project = _project(tmp_path, _frame_nodes())
    asyncio.run(run_image_generation(project, handler=RecordingHandler(), require_spend=False))

    second = RecordingHandler()
    report = asyncio.run(run_image_generation(project, handler=second, require_spend=False))

    assert report.planned == []
    assert second.calls == []


def test_a_changed_reference_restages_the_shots_that_use_it(tmp_path: Path) -> None:
    """One hop of propagation, with no dependency graph.

    A picture is drawn *from* its subjects' reference images. Re-render a cast
    reference and the shots showing that character must be stale — this is the
    reachability graph-v5 got from a DirtyRecord store and a transitive closure.
    """
    project = _project(tmp_path, _frame_nodes())
    asyncio.run(run_image_generation(project, handler=RecordingHandler(), require_spend=False))

    sa = open_story_atom_graph(project)
    frame = next(p for p in sa.pictures() if p.cid == "frame_0001")
    before = sa.unit_input_hash(frame)

    # The cast reference is re-rendered: its production record gets a new
    # fingerprint, exactly as a wardrobe edit would produce.
    sa.stamp_image("cast_lira", image_artifact_id="cast/lira.png", input_hash="wardrobe-v2")
    sa.save_production()

    after_sa = open_story_atom_graph(project)
    after_frame = next(p for p in after_sa.pictures() if p.cid == "frame_0001")
    assert after_sa.unit_input_hash(after_frame) != before, (
        "a shot must go stale when the reference it was drawn from changes"
    )


def test_an_artifact_without_a_fingerprint_is_not_re_billed(tmp_path: Path) -> None:
    """"I cannot tell" must not spend the operator's money."""
    project = _project(tmp_path, _frame_nodes())
    asyncio.run(run_image_generation(project, handler=RecordingHandler(), require_spend=False))

    # Simulate an artifact drawn before fingerprints existed.
    state_path = project / "graph" / "production_state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["artifacts"]["frame_0001"].pop("input_hash", None)
    state_path.write_text(json.dumps(state), encoding="utf-8")

    second = RecordingHandler()
    report = asyncio.run(run_image_generation(project, handler=second, require_spend=False))

    assert second.calls == [], "an un-fingerprinted artifact must not be re-rendered on spec"
    assert report.planned == []
