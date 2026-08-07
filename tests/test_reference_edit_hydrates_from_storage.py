"""A reference that is in storage but not on this disk is not a missing file.

`update_entity_reference_and_propagate` read the reference image straight off
local disk and raised when it was not there. On a deployed project it is never
there: a runtime container holds only what it generated itself, and every other
asset lives in Supabase Storage.

Observed live on Phycho Cheer, driving the Studio as a user. "Change Julie's
hair ... and carry it into every frame she is in" came back:

    update_entity_reference_and_propagate: FileNotFoundError:
    reference image missing on disk: cast/composites/cast_julie_ref.png

while the Cast tab two panes away was rendering that exact object from
`project-assets/<project>/cast/composites/cast_julie_ref.png`. The file was
never missing; this was the only media path that did not pull it down first.

Every sibling does hydrate before reading — edit_media, regenerate_media,
extend_clip, add_frame, transition_clips, mass_edit, and frame_compose's
reference resolver. This one was the outlier, and the appearance-change path
routes through it, so the whole "change how she looks" workflow was dead on
every deployed project.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.llm import project_tools
from pipeline.llm.project_tools import make_project_tool_executor

REF_REL = "cast/composites/cast_julie_ref.png"


def _project(tmp_path: Path) -> Path:
    project = tmp_path / "proj"
    (project / "graph").mkdir(parents=True)
    (project / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps(
            {
                "schema_version": 5,
                "project": {
                    "project_id": "p",
                    "pipeline_engine": PIPELINE_ENGINE,
                    "gates": [
                        {"name": n, "status": "approved", "revision": 1}
                        for n in ("outline", "entity", "references", "script", "timeline", "video")
                    ],
                },
                "cast": [{"cast_id": "cast_julie", "name": "Julie Rivera"}],
                "locations": [], "props": [], "scenes": [], "beats": [],
                "frames": [], "dialogue": [], "dirty": [], "injects": [],
            }
        ),
        encoding="utf-8",
    )
    return project


def _run(project: Path, args: dict) -> dict:
    execute = make_project_tool_executor(
        project_root=project, repo_root=Path.cwd(), skills_dir=Path.cwd()
    )
    return json.loads(
        execute("update_entity_reference_and_propagate", json.dumps(args))
    )


@pytest.fixture
def storage(monkeypatch):
    """Stand in for Supabase Storage: the object exists, it is just not local."""
    calls: list[str] = []

    def _hydrate(project_dir: Path, rel_path: str) -> Path:
        calls.append(rel_path)
        cached = Path(project_dir) / ".cache" / "supabase_mirror" / rel_path
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(b"\x89PNG stored-copy")
        return cached

    monkeypatch.setattr(project_tools, "ensure_media_head_local_sync", _hydrate)
    return calls


@pytest.fixture
def edit_calls(monkeypatch):
    """Capture what the image editor was handed, without calling one."""
    seen: list[dict] = []

    class _Response:
        @staticmethod
        def raise_for_status() -> None:
            return None

        @staticmethod
        def json() -> dict:
            return {"ok": True, "prediction_id": "pred_1"}

    def _post(url: str, json: dict | None = None, **kwargs) -> _Response:
        payload = json or {}
        seen.append({"url": url, **payload})
        out = Path(payload["output_path"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"\x89PNG edited")
        return _Response()

    monkeypatch.setattr(project_tools.httpx, "post", _post)
    return seen


def test_a_reference_only_in_storage_is_pulled_down_not_refused(
    tmp_path: Path, storage, edit_calls
) -> None:
    """The live failure: nothing on disk, the object in storage, and a raise."""
    project = _project(tmp_path)
    assert not (project / REF_REL).exists()

    report = _run(project, {
        "entity_kind": "cast",
        "entity_id": "cast_julie",
        "reference_edit_prompt": "blunt platinum bob, chin-length",
        "propagate": False,
    })

    assert storage == [REF_REL], "the reference was never pulled from storage"
    assert report["ok"] is True
    assert report["reference_path"], "no edited reference was recorded"


def test_the_editor_is_handed_the_hydrated_copy(
    tmp_path: Path, storage, edit_calls
) -> None:
    """Hydrating and then editing the absent original would be worse than failing."""
    project = _project(tmp_path)

    _run(project, {
        "entity_kind": "cast",
        "entity_id": "cast_julie",
        "reference_edit_prompt": "blunt platinum bob, chin-length",
        "propagate": False,
    })

    assert len(edit_calls) == 1
    input_path = Path(edit_calls[0]["input_path"])
    assert input_path.exists()
    assert input_path.read_bytes() == b"\x89PNG stored-copy"


def test_an_object_in_neither_place_still_fails_and_says_so(
    tmp_path: Path, monkeypatch, edit_calls
) -> None:
    """Hydration must not turn a genuinely absent reference into a silent pass."""
    project = _project(tmp_path)

    def _absent(project_dir: Path, rel_path: str) -> Path:
        raise FileNotFoundError(rel_path)

    monkeypatch.setattr(project_tools, "ensure_media_head_local_sync", _absent)

    with pytest.raises(FileNotFoundError) as excinfo:
        _run(project, {
            "entity_kind": "cast",
            "entity_id": "cast_julie",
            "reference_edit_prompt": "blunt platinum bob, chin-length",
            "propagate": False,
        })

    message = str(excinfo.value)
    assert REF_REL in message
    assert "storage" in message, "the message must not still read as a local-disk fault"
    assert not edit_calls, "no image edit may be attempted without an input"


def test_the_edited_reference_is_recorded_on_a_graph_v5_project(
    tmp_path: Path, storage, edit_calls
) -> None:
    """The second failure, reached only once the first was fixed.

    The pointer write went through `patch_graph_node` with the LEGACY field
    names, so on a v5 project it raised

        ValueError: No field in this update is writable on the graph-v5 cast
        model: composite_path, composite_status

    after the image edit had already been paid for. The reference was never
    recorded and no frame was ever propagated to.
    """
    project = _project(tmp_path)

    report = _run(project, {
        "entity_kind": "cast",
        "entity_id": "cast_julie",
        "reference_edit_prompt": "blunt platinum bob, chin-length",
        "propagate": False,
    })

    graph = json.loads(
        (project / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8")
    )
    julie = next(c for c in graph["cast"] if c["cast_id"] == "cast_julie")
    recorded = json.dumps(julie)
    assert report["reference_path"] in recorded, (
        "the edited reference is not on the v5 node — the graph still points at "
        f"the pre-edit image: {julie}"
    )


def _project_with_frames(tmp_path: Path) -> Path:
    """Julie in two dirty frames — the shape the live propagation runs against."""
    project = _project(tmp_path)
    graph_path = project / "graph" / "narrative_graph.v5.json"
    payload = json.loads(graph_path.read_text(encoding="utf-8"))
    payload["locations"] = [{"location_id": "loc_1", "name": "Rooftop"}]
    payload["scenes"] = [{
        "scene_id": "scene_1", "title": "S", "ordinal": 1,
        "cast_ids": ["cast_julie"], "prop_ids": [],
        "location_ids": ["loc_1"], "sublocation_ids": [],
    }]
    payload["beats"] = [
        {"beat_id": "beat_1", "scene_id": "scene_1", "ordinal": 1, "location_id": "loc_1"}
    ]
    payload["frames"] = [
        {"frame_id": f, "beat_id": "beat_1", "scene_id": "scene_1",
         "visible_entity_ids": ["cast_julie"]}
        for f in ("frame_1", "frame_2")
    ]
    payload["dirty"] = [
        {"kind": "frame", "target_id": f, "reason": "morpheus_inject",
         "source_id": "cast_julie"}
        for f in ("frame_1", "frame_2")
    ]
    graph_path.write_text(json.dumps(payload), encoding="utf-8")
    return project


def test_the_new_reference_reaches_every_frame_she_is_in(
    tmp_path: Path, storage, edit_calls, monkeypatch
) -> None:
    """The leg that actually sends media, which no test covered.

    Every existing propagation test stops at `dry_run`, which returns before
    any work happens — so the run itself was only ever exercised live. This
    drives the whole call: hydrate, edit the reference, record it on the v5
    node, then re-edit each frame with the refreshed reference attached.
    """
    project = _project_with_frames(tmp_path)
    seen: list[dict] = []

    import pipeline.llm.media_tools_agent as media_tools_agent

    def _handlers(**_kwargs):
        def _edit_frame(**kw):
            seen.append(kw)
            return {"committed": True}
        return {"edit_frame": _edit_frame}

    monkeypatch.setattr(media_tools_agent, "make_media_tools_agent_handlers", _handlers)

    report = _run(project, {
        "entity_kind": "cast",
        "entity_id": "cast_julie",
        "reference_edit_prompt": "blunt platinum bob, chin-length",
        "propagate": True,
    })

    assert report["ok"] is True, report
    assert sorted(c["frame_id"] for c in seen) == ["frame_1", "frame_2"]
    # The point of the whole workflow: the frames are re-rendered *against the
    # new reference*. Without it they would be re-edited from prose alone and
    # drift away from the plate the user just paid to change.
    for call in seen:
        assert call["reference_paths"] == [report["reference_path"]]


def test_routing_through_attach_entity_image_does_not_widen_the_scope(
    tmp_path: Path, storage, edit_calls, monkeypatch
) -> None:
    """Money safety on the new door.

    `attach_entity_image` runs `mark_pipeline_invalidation`, which the
    hand-rolled `patch_graph_node` did not. That is the correct bookkeeping,
    but it dirties a cascade — and a frame Julie is not in must still never be
    re-rendered on her behalf. Every extra frame here is a paid render.
    """
    project = _project_with_frames(tmp_path)
    graph_path = project / "graph" / "narrative_graph.v5.json"
    payload = json.loads(graph_path.read_text(encoding="utf-8"))
    payload["cast"].append({"cast_id": "cast_dalin", "name": "Dalin Mars"})
    payload["scenes"][0]["cast_ids"].append("cast_dalin")
    payload["frames"].append({
        "frame_id": "frame_dalin_only", "beat_id": "beat_1",
        "scene_id": "scene_1", "visible_entity_ids": ["cast_dalin"],
    })
    payload["dirty"].append({
        "kind": "frame", "target_id": "frame_dalin_only",
        "reason": "morpheus_inject", "source_id": "cast_julie",
    })
    graph_path.write_text(json.dumps(payload), encoding="utf-8")

    seen: list[dict] = []
    import pipeline.llm.media_tools_agent as media_tools_agent

    def _handlers(**_kwargs):
        def _edit_frame(**kw):
            seen.append(kw)
            return {"committed": True}
        return {"edit_frame": _edit_frame}

    monkeypatch.setattr(media_tools_agent, "make_media_tools_agent_handlers", _handlers)

    _run(project, {
        "entity_kind": "cast",
        "entity_id": "cast_julie",
        "reference_edit_prompt": "blunt platinum bob, chin-length",
        "propagate": True,
    })

    edited = sorted(c["frame_id"] for c in seen)
    assert "frame_dalin_only" not in edited, (
        "a frame Julie is not in was re-rendered on her behalf — that is paid "
        f"work the user did not ask for: {edited}"
    )
    assert edited == ["frame_1", "frame_2"]


def test_a_local_reference_is_not_re_fetched(
    tmp_path: Path, storage, edit_calls
) -> None:
    """Hydration is a miss path, not a round trip on every edit."""
    project = _project(tmp_path)
    local = project / REF_REL
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_bytes(b"\x89PNG local-copy")

    _run(project, {
        "entity_kind": "cast",
        "entity_id": "cast_julie",
        "reference_edit_prompt": "blunt platinum bob, chin-length",
        "propagate": False,
    })

    assert storage == [], "a reference already on disk was fetched anyway"
    assert Path(edit_calls[0]["input_path"]).read_bytes() == b"\x89PNG local-copy"
