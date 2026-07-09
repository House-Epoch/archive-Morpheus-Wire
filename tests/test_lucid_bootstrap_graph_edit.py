"""Lucid bootstrap + graph-edit agent + topology freeze."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.graph.field_usage import FIELD_USAGE, banned_stage1_field_prefixes, field_usage_for_prompt
from pipeline.graph.graph_edit_agent import (
    build_graph_edit_user_prompt,
    freeze_topology,
    run_graph_edit_on_file,
)
from pipeline.graph.lucid_bootstrap import materialize_proposed_graph
from pipeline.graph.sketch_correct import apply_correction_ops
from pipeline.graph.sketch_types import CorrectionOp
from pipeline.graph.store import GraphStore


SOURCE = """
ORCHID AND THE STONE

Mei waits in the glass atrium of the old conservatory.
Brant enters with a sealed book under his arm.
"They will ask for the books," Mei says.
Brant opens the books for the clerk.
The stone glows once, then stills.
"""


def test_field_usage_catalog_has_topology_and_bans() -> None:
    assert any(r["path"].startswith("beats") for r in FIELD_USAGE)
    text = field_usage_for_prompt(stage1_only=True)
    assert "FIELD USAGE" in text
    assert "topology" in text.lower() or "beat_id" in text
    bans = banned_stage1_field_prefixes()
    assert "act_frame" in bans
    assert "shot_description" in bans


def test_materialize_proposed_graph_writes_files(tmp_path: Path) -> None:
    boot = materialize_proposed_graph(
        SOURCE,
        project_id="orchid_test",
        title="Orchid",
        project_dir=tmp_path,
    )
    graph = boot["graph"]
    assert len(graph.beats) >= 1
    assert len(graph.frames) >= 1
    assert (graph.claim_meta or {}).get("topology_frozen") is False
    assert graph.sketch_meta.source == "lucid_bootstrap"
    assert (tmp_path / "graph" / "narrative_graph.json").is_file()
    assert (tmp_path / "creative_output" / "proposed_graph.json").is_file()
    assert (tmp_path / "creative_output" / "census_proposal.json").is_file()
    assert (tmp_path / "creative_output" / "det_active_schema.json").is_file()
    assert boot["paths"].get("graph")


def test_spine_and_world_patch_ops(tmp_path: Path) -> None:
    boot = materialize_proposed_graph(SOURCE, project_id="p", project_dir=tmp_path)
    graph = boot["graph"]
    report = apply_correction_ops(
        graph,
        [
            CorrectionOp(
                op="patch",
                target_kind="spine",
                target_id="story_spine",
                fields={
                    "logline": "Mei and Brant deliver sealed books.",
                    "throughline": "Will the stone answer?",
                    "arc": ["wait", "delivery", "glow"],
                },
            ),
            CorrectionOp(
                op="patch",
                target_kind="world",
                target_id="world",
                fields={"era": "near-present", "culture": "conservatory bureaucracy"},
            ),
        ],
        actor="test",
    )
    assert report["applied"], report
    assert graph.story_spine.logline.startswith("Mei")
    assert graph.story_spine.throughline
    assert list(graph.story_spine.arc) == ["wait", "delivery", "glow"]
    assert graph.world.era == "near-present"


def test_graph_edit_user_prompt_includes_field_usage_and_graph() -> None:
    boot = materialize_proposed_graph(SOURCE, project_id="p")
    graph = boot["graph"]
    prompt = build_graph_edit_user_prompt(
        source_text=SOURCE,
        graph=graph,
        census=boot.get("census"),
        role="story",
        graph_path="graph/narrative_graph.json",
    )
    assert "FIELD USAGE" in prompt
    assert "PROPOSED_GRAPH" in prompt
    assert "DET_ACTIVE_SCHEMA" in prompt
    assert "BEAT WORK ITEMS" in prompt or "coding agent" in prompt.lower()
    assert "SOURCE_SPAN" in prompt or "OPEN_FINDINGS" in prompt


def test_run_graph_edit_allow_llm_false(tmp_path: Path) -> None:
    materialize_proposed_graph(SOURCE, project_id="p", project_dir=tmp_path)
    rep = run_graph_edit_on_file(
        tmp_path,
        source_text=SOURCE,
        role="bible",
        allow_llm=False,
    )
    assert rep["ok"] is True
    assert rep["ops_n"] == 0
    assert (tmp_path / "creative_output" / "claims" / "graph_edit_bible.json").is_file()


def test_run_graph_edit_with_mock_llm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    materialize_proposed_graph(SOURCE, project_id="p", project_dir=tmp_path)

    class FakeSync:
        def generate_json(self, **kwargs):
            return {
                "ops": [
                    {
                        "op": "patch",
                        "target_kind": "spine",
                        "target_id": "story_spine",
                        "fields": {
                            "logline": "Mock logline from graph edit.",
                            "throughline": "Does the stone wake?",
                        },
                    },
                    {
                        "op": "patch",
                        "target_kind": "beat",
                        "target_id": "beat_001",
                        "fields": {
                            "beat_intent": "establish the wait",
                            "entry_state": "Mei alone",
                            "exit_state": "Brant arrives",
                            "what_happens": "Mei waits; Brant enters with the sealed book.",
                        },
                    },
                ],
                "notes": "mock",
                "meta": {"role": "story"},
            }

    monkeypatch.setattr(
        "pipeline.llm.xai_client.SyncXAIClient",
        lambda *a, **k: FakeSync(),
    )
    rep = run_graph_edit_on_file(
        tmp_path,
        source_text=SOURCE,
        role="story",
        allow_llm=True,
    )
    assert rep["ok"] is True
    assert rep["ops_n"] >= 2
    applied = (rep.get("report") or {}).get("applied") or []
    assert applied, rep
    g = GraphStore(tmp_path).load()
    assert g.story_spine.logline == "Mock logline from graph edit."
    beat = g.beats.get("beat_001")
    assert beat is not None
    assert beat.beat_intent == "establish the wait"


def test_freeze_topology(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    materialize_proposed_graph(SOURCE, project_id="p", project_dir=tmp_path)
    fr = freeze_topology(tmp_path, by="test_approve")
    assert fr["ok"] is True
    g = GraphStore(tmp_path).load()
    assert (g.claim_meta or {}).get("topology_frozen") is True
    assert (g.claim_meta or {}).get("topology_frozen_by") == "test_approve"
    beat_id = next(iter(g.beats))
    before_frames = list(g.beats[beat_id].frame_ids or [])

    class FakeSync:
        def generate_json(self, **kwargs):
            return {
                "ops": [
                    {
                        "op": "patch",
                        "target_kind": "beat",
                        "target_id": beat_id,
                        "fields": {
                            "frame_ids": ["x"],
                            "what_happens": "Allowed narrative after freeze.",
                        },
                    },
                    {
                        "op": "drop",
                        "target_kind": "cast",
                        "target_id": "cast_noise",
                    },
                ],
                "notes": "post-freeze",
            }

    monkeypatch.setattr(
        "pipeline.llm.xai_client.SyncXAIClient",
        lambda *a, **k: FakeSync(),
    )
    rep = run_graph_edit_on_file(
        tmp_path,
        source_text=SOURCE,
        role="story",
        allow_llm=True,
    )
    g2 = GraphStore(tmp_path).load()
    assert (g2.claim_meta or {}).get("topology_frozen") is True
    assert rep["ok"] is True
    # topology field stripped; narrative patch kept; drop rejected
    assert list(g2.beats[beat_id].frame_ids or []) == before_frames
    assert g2.beats[beat_id].what_happens == "Allowed narrative after freeze."


def test_cli_bootstrap(tmp_path: Path) -> None:
    (tmp_path / "source_files").mkdir(parents=True)
    (tmp_path / "source_files" / "story.txt").write_text(SOURCE, encoding="utf-8")

    import types

    skill_path = (
        Path(__file__).resolve().parents[1]
        / "pipeline"
        / "agent"
        / "skills"
        / "graph_sketch_correct"
    )
    code = skill_path.read_text(encoding="utf-8")
    mod = types.ModuleType("graph_sketch_correct_skill")
    mod.__file__ = str(skill_path)
    exec(compile(code, str(skill_path), "exec"), mod.__dict__)  # noqa: S102
    rc = mod.main(["--project-dir", str(tmp_path), "--bootstrap"])
    assert rc == 0
    assert (tmp_path / "graph" / "narrative_graph.json").is_file()
    raw = json.loads((tmp_path / "graph" / "narrative_graph.json").read_text(encoding="utf-8"))
    assert raw.get("beats")
