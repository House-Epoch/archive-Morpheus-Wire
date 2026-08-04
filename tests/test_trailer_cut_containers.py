"""A trailer's containers are authored at stage 3, and must survive translation.

Story Atom's `cut` phase selects across the finished world rather than
segmenting a story in sequence, so it writes ``graph/scenes.json`` *beside*
``graph/beats.json`` and a trailer's stage 1 stops after ``enrich`` with no
scenes at all.

``translate_stage3`` assumed the scenes already existed on the graph. Its
scene_order guard therefore dropped every beat the cut had just authored, the
graph never gained the cut's scenes either, and the trailer reached its script
gate with zero beats:

    FAIL: Phase 5 gate contract failed after subprocess success: beats_compiled
    is still false after script_generation -- no beat carries a compiled act,
    so the script gate can never open

Observed live on 2026-08-04 once the vendor pin was corrected and `cut` could
run at all. Built on the repository's own sandbox fixture so the entity shapes
are the ones the vendor really emits.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from pipeline.graph.v5.models import NarrativeGraphV5
from pipeline.storyatom.translate import translate_stage1, translate_stage3
from web.workspace_progress_v5 import _graph_facts


FIXTURE = Path(__file__).parent / "fixtures" / "storyatom_sandbox" / "blue-door-fixture"


def _sandbox(tmp_path: Path, *, stage1_authors_scenes: bool) -> Path:
    sandbox = tmp_path / "sandbox"
    shutil.copytree(FIXTURE, sandbox)
    if not stage1_authors_scenes:
        # Exactly what a trailer's stage 1 leaves behind: world/story/enrich ran,
        # the `scenes` phase never did.
        (sandbox / "graph" / "scenes.json").write_text(
            json.dumps({"scenes": [], "assumptions": []}), encoding="utf-8"
        )
        (sandbox / "graph" / "beats.json").write_text(
            json.dumps({"by_scene": {}}), encoding="utf-8"
        )
    return sandbox


def _cut_writes_its_containers(sandbox: Path) -> None:
    """The stage-3 `cut` writes scenes AND beats together, keyed to each other."""
    (sandbox / "graph" / "scenes.json").write_text(
        json.dumps(
            {
                "scenes": [
                    {
                        "id": "scene_1",
                        "number": 1,
                        "title": "Cold Open",
                        "entities": {"cast": ["cast_1"], "locations": ["loc_1"], "props": []},
                    },
                    {
                        "id": "scene_2",
                        "number": 2,
                        "title": "The Turn",
                        "entities": {"cast": ["cast_2"], "locations": ["loc_1"], "props": []},
                    },
                ],
                "assumptions": [],
            }
        ),
        encoding="utf-8",
    )
    (sandbox / "graph" / "beats.json").write_text(
        json.dumps(
            {
                "by_scene": {
                    "scene_1": {
                        "parent_scene_id": "scene_1",
                        "beats": [
                            {"id": "beat_1", "order": 1, "summary": "The compass will not settle."}
                        ],
                    },
                    "scene_2": {
                        "parent_scene_id": "scene_2",
                        "beats": [
                            {"id": "beat_1", "order": 1, "summary": "The door glows under the pier."}
                        ],
                    },
                }
            }
        ),
        encoding="utf-8",
    )


def _stage1(sandbox: Path) -> NarrativeGraphV5:
    return translate_stage1(sandbox, project_name="Cut Probe", project_id="p_cut")


def test_a_trailer_stage_one_graph_legitimately_has_no_scenes(tmp_path: Path) -> None:
    graph = _stage1(_sandbox(tmp_path, stage1_authors_scenes=False))
    assert graph.scenes == []
    # The world it DID author is what its first gate approves.
    assert graph.cast and graph.locations


def test_the_cut_containers_land_on_the_graph(tmp_path: Path) -> None:
    sandbox = _sandbox(tmp_path, stage1_authors_scenes=False)
    graph = _stage1(sandbox)
    _cut_writes_its_containers(sandbox)

    translated = translate_stage3(sandbox, graph)

    assert [scene.scene_id for scene in translated.scenes] == ["scene_1", "scene_2"]
    assert [scene.title for scene in translated.scenes] == ["Cold Open", "The Turn"]
    # The whole point: the beats survive instead of being dropped by a
    # scene_order built from an empty graph.
    assert len(translated.beats) == 2
    assert {beat.scene_id for beat in translated.beats} == {"scene_1", "scene_2"}


def test_the_translated_beats_can_open_the_script_gate(tmp_path: Path) -> None:
    # beats_compiled requires beats to exist AND every act to read "failed"
    # against a failed spatial world -- the documented degraded handoff. Zero
    # beats fails the first half, which is exactly what wedged the trailer.
    sandbox = _sandbox(tmp_path, stage1_authors_scenes=False)
    graph = _stage1(sandbox)
    _cut_writes_its_containers(sandbox)

    translated = translate_stage3(sandbox, graph)
    facts = _graph_facts(json.loads(translated.model_dump_json()))

    assert facts["beats_compiled"] is True


def test_a_trailer_with_no_cut_output_still_reports_an_empty_script(tmp_path: Path) -> None:
    # Adopting sandbox scenes must not invent beats: a cut that returned nothing
    # has to keep failing the gate rather than passing it vacuously.
    sandbox = _sandbox(tmp_path, stage1_authors_scenes=False)
    graph = _stage1(sandbox)

    translated = translate_stage3(sandbox, graph)

    assert translated.beats == []
    facts = _graph_facts(json.loads(translated.model_dump_json()))
    assert facts["beats_compiled"] is False


def test_a_scope_that_segments_at_stage_one_keeps_its_own_scenes(tmp_path: Path) -> None:
    # Film/short-film/comic must be untouched: their scenes come from stage 1,
    # and stage 3 must neither re-derive nor reorder them.
    sandbox = _sandbox(tmp_path, stage1_authors_scenes=True)
    graph = _stage1(sandbox)
    assert [scene.scene_id for scene in graph.scenes] == ["scene_1", "scene_2"]
    titles = [scene.title for scene in graph.scenes]

    translated = translate_stage3(sandbox, graph)

    assert [scene.scene_id for scene in translated.scenes] == ["scene_1", "scene_2"]
    assert [scene.title for scene in translated.scenes] == titles
    assert translated.beats
