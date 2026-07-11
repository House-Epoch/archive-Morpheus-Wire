from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from pipeline.contracts.registry import STAGES, get_stage
from pipeline.contracts.stage2_bundle import (
    publish_stage2_bundle,
    validate_stage2_bundle,
)
from pipeline.contracts.validation import validate_stage_io
from pipeline.graph.v4.adapters import audit_v3_overlaps, v3_to_v4
from pipeline.kernel.transactional_stage import (
    commit_existing_stage_outputs,
    verify_committed_artifact,
)
from pipeline.kernel.workflow_ledger import (
    LocalWorkflowLedger,
    StageFenceLostError,
)


def _stage2_project(root: Path) -> Path:
    creative = root / "creative_output"
    scenes = creative / "scenes"
    scenes.mkdir(parents=True)
    (creative / "outline_skeleton.md").write_text("outline\n", encoding="utf-8")
    (creative / "manifest.md").write_text("manifest\n", encoding="utf-8")
    (creative / "creative_output.md").write_text("///FRAME f_001\n", encoding="utf-8")
    (scenes / "scene_001.md").write_text("scene\n", encoding="utf-8")
    (creative / "phase2_node_rep_frame_contracts.json").write_text(
        json.dumps({"frame_contracts": [{"frame_id": "f_001"}]}),
        encoding="utf-8",
    )
    (creative / "phase2_node_rep_summary.json").write_text(
        json.dumps({"scenes": 1, "frames": 1, "cast_bundles": 0, "prop_bundles": 0}),
        encoding="utf-8",
    )
    (creative / "phase2_node_rep_wave.json").write_text("{}", encoding="utf-8")
    return root


def test_registry_is_complete_unique_and_prior_frame_conditioning_is_off() -> None:
    assert [stage.phase_number for stage in STAGES] == list(range(8))
    assert len({stage.key for stage in STAGES}) == 8
    assert all(stage.transactional for stage in STAGES)
    assert get_stage(3).requires_native_3d is True
    assert get_stage(5).prior_frame_conditioning is False
    assert get_stage(6).prior_frame_conditioning is False
    assert len({stage.contract_hash for stage in STAGES}) == 8


def test_stage2_bundle_is_hash_verified(tmp_path: Path) -> None:
    project = _stage2_project(tmp_path)
    bundle = publish_stage2_bundle(project, run_id="run-1")

    assert bundle.counts.frames == 1
    assert validate_stage2_bundle(project) == []
    output_report = validate_stage_io(project, get_stage(2), role="outputs")
    assert output_report.satisfied is True

    (project / "creative_output" / "creative_output.md").write_text(
        "tampered\n", encoding="utf-8"
    )
    assert any("changed after Stage 2 commit" in issue for issue in validate_stage2_bundle(project))


def test_stage2_commit_is_fenced_content_addressed_and_atomic(tmp_path: Path) -> None:
    project = _stage2_project(tmp_path)
    publish_stage2_bundle(project, run_id="00000000-0000-0000-0000-000000000010")
    ledger = LocalWorkflowLedger(
        project,
        run_id="00000000-0000-0000-0000-000000000010",
        project_id="project-a",
        configured_mode="shadow",
    )
    ledger.start_run()
    handle = ledger.begin_stage(2)

    commit = commit_existing_stage_outputs(ledger, handle)

    assert commit.stage_key == "phase_2_writer"
    assert commit.fence_version == 1
    assert not verify_committed_artifact(
        project,
        stage_key="phase_2_writer",
        logical_path="creative_output/stage2_bundle.json",
        run_id=ledger.run_id,
    )
    for artifact in commit.artifacts:
        assert (project / artifact.object_path).is_file()

    with sqlite3.connect(ledger.db_path) as connection:
        stage_status = connection.execute(
            "select status from stage_runs where stage_run_id=?", (handle.stage_run_id,)
        ).fetchone()[0]
        outbox_count = connection.execute(
            "select count(*) from outbox_events where stage_run_id=?", (handle.stage_run_id,)
        ).fetchone()[0]
        commit_count = connection.execute(
            "select count(*) from stage_commits where stage_run_id=?", (handle.stage_run_id,)
        ).fetchone()[0]
        lease_status = connection.execute(
            "select status from stage_leases where run_id=? and stage_key=?",
            (ledger.run_id, "phase_2_writer"),
        ).fetchone()[0]
    assert stage_status == "completed"
    assert outbox_count == 1
    assert commit_count == 1
    assert lease_status == "committed"


def test_old_fence_cannot_commit_after_new_lease(tmp_path: Path) -> None:
    project = _stage2_project(tmp_path)
    ledger = LocalWorkflowLedger(project, run_id="run-fence", configured_mode="shadow")
    ledger.start_run()
    first = ledger.acquire_stage_lease("phase_2_writer", owner="worker-a")
    assert ledger.release_stage_lease(first) is True
    second = ledger.acquire_stage_lease("phase_2_writer", owner="worker-b")

    assert second.fence_version == first.fence_version + 1
    with pytest.raises(StageFenceLostError):
        ledger.assert_stage_lease(first)


def test_work_item_input_hash_changes_when_input_bytes_change(tmp_path: Path) -> None:
    project = _stage2_project(tmp_path)
    ledger = LocalWorkflowLedger(project, run_id="run-input-hash", configured_mode="shadow")
    ledger.start_run()

    first = ledger.begin_stage(2)
    ledger.finish_stage(first, status="failed", error=RuntimeError("retry"))
    (project / "creative_output" / "manifest.md").write_text(
        "manifest changed\n", encoding="utf-8"
    )
    second = ledger.begin_stage(2)

    assert first.work_item_id != second.work_item_id
    with sqlite3.connect(ledger.db_path) as connection:
        hashes = {
            row[0]
            for row in connection.execute(
                "select input_hash from work_items where run_id=? and stage_key=?",
                (ledger.run_id, "phase_2_writer"),
            ).fetchall()
        }
    assert len(hashes) == 2


def test_v4_adapter_merges_presence_aliases_and_separates_projections() -> None:
    graph = {
        "project": {"project_id": "p1", "title": "Demo"},
        "world": {},
        "visual": {},
        "cast": {"cast_a": {"name": "A", "image_path": "cast/a.png"}},
        "locations": {},
        "sublocations": {},
        "props": {},
        "beats": {},
        "frames": {
            "f1": {
                "frame_id": "f1",
                "scene_id": "b1",
                "sequence_index": 0,
                "cast_ids": ["stale_alias"],
                "cast_visible": [{"cast_id": "cast_a", "screen_position": "center"}],
                "prop_ids": [],
                "prop_visible": [],
                "dialogue": [],
            }
        },
        "frame_order": ["f1"],
        "beat_order": ["b1"],
        "edges": [],
        "dialogue": {"legacy": {"text": "old"}},
    }

    v4 = v3_to_v4(graph)
    dumped = v4.model_dump(mode="json")

    assert dumped["schema_version"] == 4
    assert dumped["authored"]["frames"][0]["cast"][0]["cast_id"] == "cast_a"
    assert "cast_ids" not in dumped["authored"]["frames"][0]
    assert "image_path" not in dumped["authored"]["nodes"]["cast"]["cast_a"]["fields"]
    assert "frame_prompts" in dumped["projections"]["artifacts"]
    codes = {finding["code"] for finding in audit_v3_overlaps(graph)}
    assert {"retired_top_level_dialogue", "cast_presence_overlap"} <= codes
