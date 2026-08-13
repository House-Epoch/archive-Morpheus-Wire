from __future__ import annotations

import json
import os
from pathlib import Path

from PIL import Image

from pipeline.graph.store import GraphStore
from pipeline.llm.morpheus_agent import (
    DEFAULT_MORPHEUS_AGENT_MODEL,
    MorpheusAgent,
    MorpheusResult,
    extract_visual_references,
)
from pipeline.llm.project_tools import build_project_tools, make_project_tool_executor
from tests.test_pipeline_smoke_e2e import build_live_smoke_graph


def _disable_remote_persistence(monkeypatch) -> None:
    import persistence.runtime as persistence_runtime
    import web.workspace_graph as workspace_graph

    monkeypatch.setattr(persistence_runtime, "schedule_graph_snapshot_sync", lambda *args, **kwargs: None)
    monkeypatch.setattr(workspace_graph, "schedule_graph_persistence", lambda *args, **kwargs: None)
    monkeypatch.setattr(workspace_graph, "sync_graph_snapshot_to_local", lambda *args, **kwargs: None)


def _seed_graph(project_dir: Path) -> None:
    graph = build_live_smoke_graph(project_dir)
    store = GraphStore(project_dir)
    store.save(graph)


def _write_test_image(path: Path, color: tuple[int, int, int] = (80, 50, 120)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (96, 64), color).save(path)


def test_agent_tool_list_exposes_current_schema_actions() -> None:
    names = {tool["name"] for tool in build_project_tools()}

    assert "audit_storyboard_continuity" in names
    assert "inventory_media" in names
    assert "list_missing_media" in names
    assert "plan_media_edit" in names
    assert "update_manifest_frame_blocks" in names
    assert "update_graph_node" in names
    assert "update_graph_nodes" in names
    assert "refresh_manifest_projection" in names
    assert "regenerate_cast_composite" in names
    assert "regenerate_location_reference" in names
    assert "regenerate_prop_reference" in names
    assert {
        "graph_read",
        "graph_search",
        "graph_write",
        "graph_add",
        "graph_delete",
        "source_excerpt",
        "plan_preview",
        "plan_commit",
        "job_status",
        "phase_state",
        "approve",
        "upload_request",
    } <= names


def test_storyboard_audit_tool_accepts_rep_context_arguments() -> None:
    audit_tool = next(tool for tool in build_project_tools() if tool["name"] == "audit_storyboard_continuity")
    props = audit_tool["parameters"]["properties"]

    assert "user_request" in props
    assert "frame_ids" in props
    assert props["max_frames"]["maximum"] == 8


def test_read_only_tool_list_excludes_mutations() -> None:
    names = {tool["name"] for tool in build_project_tools(allow_mutations=False)}

    assert "get_graph_node" in names
    assert "read_project_file" in names
    assert "audit_storyboard_continuity" in names
    assert "find_frames_with_cast" in names
    assert "update_manifest_frame_blocks" not in names
    assert "update_graph_node" not in names
    assert "regenerate_frame_image" not in names
    assert "graph_read" in names
    assert "graph_search" in names
    assert "plan_preview" in names
    assert "graph_write" not in names
    assert "plan_commit" not in names
    assert "approve" not in names
    assert "upload_request" not in names


def test_morpheus_operation_aliases_preview_without_mutation(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )

    node = json.loads(executor("graph_read", json.dumps({"node_type": "cast", "node_id": "cast_nova"})))
    assert node["cast_id"] == "cast_nova"
    search = json.loads(executor("graph_search", json.dumps({"query": "nova"})))
    assert search["matches"]
    preview = json.loads(
        executor(
            "plan_preview",
            json.dumps({"request": "inspect scene", "target_refs": ["scene 1"]}),
        )
    )
    assert preview["preview_id"].startswith("preview_")
    assert preview["graph_content_hash"]
    assert preview["status"] == "ready"

    mutation_preview = json.loads(
        executor(
            "plan_preview",
            json.dumps(
                {
                    "request": "update cast name",
                    "target_refs": ["cast_nova"],
                    "operation": {
                        "kind": "update_graph_node",
                        "node_type": "cast",
                        "node_id": "cast_nova",
                        "updates": {"name": "Nova Prime"},
                    },
                }
            ),
        )
    )
    committed = json.loads(
        executor(
            "plan_commit",
            json.dumps(
                {
                    "preview_id": mutation_preview["preview_id"],
                    "idempotency_key": "test-operation-1",
                    "confirmed": True,
                }
            ),
        )
    )
    assert committed["committed"] is True
    updated = json.loads(executor("graph_read", json.dumps({"node_type": "cast", "node_id": "cast_nova"})))
    assert updated["name"] == "Nova Prime"


def test_find_frames_with_cast_resolves_ordered_presence(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )

    result = json.loads(executor("find_frames_with_cast", json.dumps({"cast_id": "cast_nova"})))

    assert result["cast_id"] == "cast_nova"
    assert result["frame_count"] == 2
    assert result["frame_ids"] == ["f_001", "f_002"]
    sequence = [frame["sequence_index"] for frame in result["frames"]]
    assert sequence == sorted(sequence)
    assert all("image_exists" in frame and "video_exists" in frame for frame in result["frames"])

    empty = json.loads(executor("find_frames_with_cast", json.dumps({"cast_id": "cast_absent"})))
    assert empty["frame_count"] == 0
    assert empty["frame_ids"] == []


def test_audit_project_reports_whole_project_rollup(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )

    report = json.loads(executor("audit_project", json.dumps({})))

    # Whole timeline scanned (f_001, f_002), not a window.
    assert report["checked_frames"] == 2
    # Rollups are internally consistent with the issue list.
    assert sum(report["by_type"].values()) == report["issue_count"]
    assert sum(report["by_severity"].values()) == report["issue_count"]
    assert len(report["issues"]) == report["issue_count"]
    assert set(report["affected_frame_ids"]).issubset({"f_001", "f_002"})
    assert isinstance(report["summary"], str) and report["summary"]
    # No rendered clips exist, so the scan must not invent video-missing noise.
    assert "frame_video_missing" not in report["by_type"]
    # Issues are severity-ranked (hard before warn before info).
    rank = {"hard": 0, "warn": 1, "info": 2}
    severities = [rank.get(str(issue.get("severity")), 3) for issue in report["issues"]]
    assert severities == sorted(severities)

    # Read-only: available even when mutations are disabled.
    read_only = {tool["name"] for tool in build_project_tools(allow_mutations=False)}
    assert "audit_project" in read_only


def test_find_frames_with_entity_kinds_and_alias(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )

    cast = json.loads(executor("find_frames_with_entity", json.dumps({"kind": "cast", "id": "cast_nova"})))
    assert cast["kind"] == "cast"
    assert cast["frame_ids"] == ["f_001", "f_002"]
    assert all("image_exists" in f and "video_exists" in f and "detail" in f for f in cast["frames"])

    speaker = json.loads(
        executor("find_frames_with_entity", json.dumps({"kind": "dialogue_speaker", "id": "cast_nova"}))
    )
    assert "f_002" in speaker["frame_ids"]  # dlg_001 is Nova in f_002

    # Backward-compatible alias keeps cast_id / cast_state field names.
    alias = json.loads(executor("find_frames_with_cast", json.dumps({"cast_id": "cast_nova"})))
    assert alias["cast_id"] == "cast_nova"
    assert all("cast_state" in f for f in alias["frames"])

    # Unknown kind is a clear error, available read-only.
    read_only = {tool["name"] for tool in build_project_tools(allow_mutations=False)}
    assert {"find_frames_with_entity", "resolve_reference", "get_project_index"} <= read_only


def test_resolve_reference_scene_alias_and_range(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )

    # Scene<->beat aliasing: "scene 1" resolves to the beat id scene_01.
    scene = json.loads(executor("resolve_reference", json.dumps({"text": "scene 1"})))
    assert "scene_01" in [m["id"] for m in scene["matches"]]

    # Frame-range expansion uses frame_order.
    rng = json.loads(executor("resolve_reference", json.dumps({"text": "#1-#2"})))
    assert rng["kind"] == "frame"
    assert rng["expanded_frame_ids"] == ["f_001", "f_002"]

    # Out-of-range frames are reported missing, not invented.
    missing = json.loads(executor("resolve_reference", json.dumps({"text": "f_001-f_005"})))
    assert missing["expanded_frame_ids"] == ["f_001", "f_002"]
    assert "f_005" in missing["missing_frame_ids"]


def test_get_project_index_rollup(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )
    index = json.loads(executor("get_project_index", json.dumps({})))
    assert index["counts"]["frames"] == 2
    assert index["frame_order"] == ["f_001", "f_002"]
    assert "scene_01" in index["scenes"]
    assert index["cast_frame_counts"].get("cast_nova") == 2
    assert index["scene_frame_ranges"]["scene_01"]["frame_count"] == 2


def test_search_frames_index_rebuilds_after_edit(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )

    # First search builds and persists the corpus index.
    first = json.loads(executor("search_frames", json.dumps({"query": "pager warning"})))
    assert "f_002" in first["frame_ids"]
    index_path = tmp_path / "logs" / "search_index.json"
    assert index_path.exists()

    # A unique token is not present yet.
    none_yet = json.loads(executor("search_frames", json.dumps({"query": "zephyrquux"})))
    assert none_yet["frame_ids"] == []

    # Edit a frame to add the token (changes graph + manifest mtime), then the
    # index must rebuild and the new search must find it.
    executor("update_graph_node", json.dumps({
        "node_type": "frame", "node_id": "f_001",
        "updates": {"shot_description": "a lone zephyrquux on the ledge"},
    }))
    after = json.loads(executor("search_frames", json.dumps({"query": "zephyrquux"})))
    assert after["frame_ids"] == ["f_001"]


def test_plan_edit_resolves_targets_and_flags_misses(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )
    plan = json.loads(executor("plan_edit", json.dumps({
        "request": "give Nova a coat",
        "target_refs": ["cast:cast_nova", "scene 1", "#1-#2", "Definitely Not A Thing"],
    })))
    assert plan["resolved_frame_ids"] == ["f_001", "f_002"]
    assert "Definitely Not A Thing" in plan["missing_refs"]
    assert plan["summary"]

    # read-only availability
    read_only = {tool["name"] for tool in build_project_tools(allow_mutations=False)}
    assert {"plan_edit", "verify_edit", "read_edit_ledger"} <= read_only


def test_verify_edit_flags_missing_frames_and_media(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )
    report = json.loads(executor("verify_edit", json.dumps({"frame_ids": ["f_001", "f_999"]})))
    assert report["all_ok"] is False
    failed_ids = {f["frame_id"] for f in report["failed"]}
    assert "f_999" in failed_ids  # not in graph
    assert "f_001" in failed_ids  # image not rendered in the smoke graph


def test_media_tool_idempotency_replay_and_ledger_recording(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    from pipeline.agent.operations.edit_ledger import append_ledger_entry
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )

    # A keyed retry short-circuits to the prior result WITHOUT running the work
    # (no sidecar/network call) when a ledger entry with that key exists.
    append_ledger_entry(
        tmp_path, tool="edit_frame", target_ids=["f_001"],
        result={"committed": True, "frame_id": "f_001"}, idempotency_key="rerun-1",
    )
    replayed = json.loads(executor("edit_frame", json.dumps({
        "frame_id": "f_001", "user_prompt": "anything", "idempotency_key": "rerun-1",
    })))
    assert replayed.get("idempotent_replay") is True
    assert replayed.get("committed") is True

    # A filesystem-only mutating tool (revert_frame) records a ledger entry.
    executor("revert_frame", json.dumps({"frame_id": "f_001"}))
    ledger = json.loads(executor("read_edit_ledger", json.dumps({"frame_id": "f_001"})))
    assert "revert_frame" in [entry["tool"] for entry in ledger["entries"]]


def test_add_frame_idempotency_replays_prior_result(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    from pipeline.agent.operations.edit_ledger import append_ledger_entry
    # A prior add_frame ledger entry with this key must make a retry replay it
    # (no second frame generated) rather than re-run.
    append_ledger_entry(
        tmp_path, tool="add_frame", target_ids=["f_050"],
        result={"frame_id": "f_050", "inserted_in_manifest": True},
        idempotency_key="addkey-1",
    )
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )
    out = json.loads(executor("add_frame", json.dumps({
        "prompt": "a new beat", "idempotency_key": "addkey-1",
    })))
    assert out.get("idempotent_replay") is True
    assert out.get("frame_id") == "f_050"


def test_read_edit_ledger_tool_returns_entries(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    from pipeline.agent.operations.edit_ledger import append_ledger_entry
    append_ledger_entry(tmp_path, tool="edit_frame", target_ids=["f_001"], result={"committed": True})
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )
    ledger = json.loads(executor("read_edit_ledger", json.dumps({"frame_id": "f_001"})))
    assert ledger["count"] == 1
    assert ledger["entries"][-1]["tool"] == "edit_frame"


def test_get_operation_status_reads_job_store(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )

    import pipeline.agent.operations.mass_edit.runner as runner

    async def _fake_get(project_id, job_key):
        assert job_key == "op:mass_edit:abc"
        return {"status": "running", "progress": 42, "message": "chunk 2/5", "result": {}}

    monkeypatch.setattr(runner, "get_mass_edit_job", _fake_get)
    found = json.loads(executor("get_operation_status", json.dumps({"job_id": "op:mass_edit:abc"})))
    assert found["found"] is True
    assert found["status"] == "running"
    assert found["progress"] == 42

    # Unknown job / no persistence degrades gracefully (no raise).
    async def _none(project_id, job_key):
        return None

    monkeypatch.setattr(runner, "get_mass_edit_job", _none)
    missing = json.loads(executor("get_operation_status", json.dumps({"job_id": "op:mass_edit:nope"})))
    assert missing["found"] is False

    read_only = {tool["name"] for tool in build_project_tools(allow_mutations=False)}
    assert "get_operation_status" in read_only


def test_question_phrasing_defers_action_verb_heuristic() -> None:
    # Benign questions that merely contain an action verb / correction word
    # must read as questions so the deterministic execute heuristic does not
    # force them into the approval flow.
    questions = [
        "What does the set look like in scene 2?",
        "Where do the characters move during the chase?",
        "Are the lights off in the final frame?",
        "Can you tell me what changes between f_002 and f_003?",
        "How is Nova lit on the rooftop?",
    ]
    for prompt in questions:
        assert MorpheusAgent._looks_like_question(prompt), prompt

    # Genuine imperatives are not questions and still hit the verb heuristic.
    imperatives = [
        "switch Lyra to base for scene_03",
        "regenerate f_002 with the pager in her hand",
        "the coat color is wrong, fix it",
    ]
    for prompt in imperatives:
        assert not MorpheusAgent._looks_like_question(prompt), prompt
        assert (
            MorpheusAgent._ACTION_VERB_PATTERN.search(prompt)
            or MorpheusAgent._IMPLIED_CORRECTION_PATTERN.search(prompt)
            or MorpheusAgent._looks_like_desired_change(prompt)
        ), prompt


def test_search_frames_locates_action_by_keyword(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )

    # Unfocused natural-language question; stopwords are dropped to terms.
    pager = json.loads(executor("search_frames", json.dumps({"query": "where does the pager warning happen"})))
    assert set(pager["terms"]) == {"pager", "warning"}
    # f_002 mentions both pager and warning (score 2) so it ranks first; f_001
    # only mentions "warning" (score 1) and trails it.
    assert pager["frame_ids"][0] == "f_002"
    assert pager["frames"][0]["score"] == 2
    assert "pager" in pager["frames"][0]["matched_terms"]
    assert pager["frames"][0]["matched_fields"]

    # A term unique to the opening frame resolves to it alone.
    rooftop = json.loads(executor("search_frames", json.dumps({"query": "rooftop"})))
    assert rooftop["frame_ids"] == ["f_001"]

    # No textual match returns a well-formed empty payload.
    miss = json.loads(executor("search_frames", json.dumps({"query": "spaceship"})))
    assert miss["frame_count"] == 0
    assert miss["frame_ids"] == []


def test_morpheus_agent_uses_grok_latest_for_both_modes() -> None:
    assert DEFAULT_MORPHEUS_AGENT_MODEL == "grok-latest"
    if not (os.getenv("MORPHEUSWIRE_MORPHEUS_AGENT_MODEL") or os.getenv("MORPHEUSWIRE_AGENT_MODEL")):
        assert MorpheusAgent.CONVERSATE_MODEL == "grok-latest"
    assert MorpheusAgent.EXECUTE_MODEL == MorpheusAgent.CONVERSATE_MODEL


def test_visual_reference_extraction_keeps_readable_id() -> None:
    text, refs = extract_visual_references("I would inspect {{frame:f_007}} first.")

    assert text == "I would inspect f_007 first."
    assert refs == [{"type": "frame", "id": "f_007"}]


def test_morpheus_requests_permission_before_mutation(tmp_path: Path) -> None:
    agent = MorpheusAgent(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
        client=object(),  # type: ignore[arg-type]
    )

    response = agent.run(
        "Change frame f_008 so Lin is downstairs on the street.",
        system_prompt="",
        conversation_history=[],
    )

    assert isinstance(response, MorpheusResult)
    assert "review the execution plan" in response.text.lower()
    assert response.approval_plan is not None
    assert "Lin is downstairs" in response.approval_plan["task"]
    assert response.approval_plan["status"] == "pending"


def test_morpheus_approval_resolves_previous_permission_request(tmp_path: Path) -> None:
    agent = MorpheusAgent(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
        client=object(),  # type: ignore[arg-type]
    )
    history = [
        {"role": "user", "content": "Change frame f_008 so Lin is downstairs on the street."},
        {
            "role": "agent",
            "content": "I checked the project and this needs a targeted frame correction.",
            "approvalPlan": {
                "task": "Change frame f_008 so Lin is downstairs on the street.",
                "steps": ["Patch the frame location.", "Regenerate the affected image."],
            },
        },
        {"role": "user", "content": "yes do it"},
    ]

    # The approved plan is returned in FULL (task + steps), so the execute tier can
    # replay the SHOWN plan instead of re-deriving "underspecified" and no-opping.
    plan = agent._approved_pending_task("yes do it", history)
    assert isinstance(plan, dict)
    assert plan["task"] == "Change frame f_008 so Lin is downstairs on the street."
    assert plan["steps"] == ["Patch the frame location.", "Regenerate the affected image."]


def test_morpheus_approval_plan_researches_before_permission(tmp_path: Path) -> None:
    class FakePlanningClient:
        def __init__(self) -> None:
            self.calls: list[dict[str, object]] = []

        def generate_with_action_plan(self, **kwargs):
            self.calls.append(kwargs)
            return (
                "I checked the focused storyboard range and found the selected shots likely break continuity: "
                "the middle frames read as a different setup from the surrounding street-level sequence."
            )

    client = FakePlanningClient()
    agent = MorpheusAgent(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
        client=client,  # type: ignore[arg-type]
    )

    response = agent.run(
        "these shots do not line up with the rest",
        system_prompt="Current focus selection: storyboard::f_008 (Storyboard 8); storyboard::f_009 (Storyboard 9); storyboard::f_010 (Storyboard 10).",
        conversation_history=[],
    )

    assert isinstance(response, MorpheusResult)
    assert "checked the focused storyboard range" in response.text
    assert "audit_storyboard_continuity" not in response.text
    assert response.approval_plan is not None
    assert response.approval_plan["task"] == "these shots do not line up with the rest"
    assert "Inspect the current focus selection" in response.approval_plan["steps"][0]
    assert len(client.calls) == 1
    tool_names = {tool["name"] for tool in client.calls[0]["tools"]}  # type: ignore[index]
    assert "audit_storyboard_continuity" in tool_names
    assert "update_manifest_frame_blocks" not in tool_names
    assert "regenerate_frame_image" not in tool_names


def test_morpheus_approval_plan_does_not_store_tool_name_as_task(tmp_path: Path) -> None:
    agent = MorpheusAgent(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
        client=object(),  # type: ignore[arg-type]
    )

    response = agent._permission_request(
        "these shots do not line up with the rest",
        intent=type(
            "Intent",
            (),
            {
                "execute_task": "audit_storyboard_continuity",
                "task_steps": ["audit_storyboard_continuity"],
            },
        )(),
    )

    assert isinstance(response, MorpheusResult)
    assert response.approval_plan is not None
    assert response.approval_plan["task"] == "these shots do not line up with the rest"


def test_update_manifest_frame_blocks_patches_source_manifest(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    manifest_dir = tmp_path / "creative_output"
    manifest_dir.mkdir(parents=True)
    (manifest_dir / "manifest.md").write_text(
        "\n".join(
            [
                "///Beats",
                "/:id=beat_001",
                "//:Frames",
                "/:id=f_008",
                "/:location=loc_sub_balcony",
                "/:cast_visible::cast_mei::frame_left::foreground::left::left::base=Mei watches from upstairs",
                "/:cast_visible::cast_lin::frame_right::midground::up::up::base=Lin looks up",
                "/:shot_description=upstairs balcony composition",
                "/:lighting=shadowed balcony",
                "//:Frames",
                "/:id=f_009",
                "/:location=loc_sub_balcony",
                "/:shot_description=old shot",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )

    result = json.loads(
        executor(
            "update_manifest_frame_blocks",
            json.dumps(
                {
                    "patches": [
                        {
                            "frame_id": "f_008",
                            "updates": {
                                "location": "loc_lin_flower_shop",
                                "cast_visible": [
                                    "/:cast_visible::cast_lin::frame_center::foreground::forward::toward_camera::base=Lin stands downstairs on the street outside the flower shop"
                                ],
                                "shot_description": "street-level composition on Lin downstairs; Mei is not visible",
                            },
                        }
                    ]
                }
            ),
        )
    )

    assert result["ok"] is True
    text = (manifest_dir / "manifest.md").read_text(encoding="utf-8")
    assert "/:location=loc_lin_flower_shop" in text
    assert "Mei watches from upstairs" not in text
    assert "street-level composition on Lin downstairs" in text
    assert (manifest_dir / ".morpheus_stash" / "creative_output__manifest.md.v0").exists()


def test_update_graph_node_refreshes_manifest_projection(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )

    result = json.loads(
        executor(
            "update_graph_node",
            json.dumps(
                {
                    "node_type": "frame",
                    "node_id": "f_001",
                    "updates": {"shot_description": "Morpheus keeps Nova locked on the ledge."},
                }
            ),
        )
    )

    assert result["shot_description"] == "Morpheus keeps Nova locked on the ledge."
    manifest = json.loads((tmp_path / "project_manifest.json").read_text(encoding="utf-8"))
    frame = next(item for item in manifest["frames"] if item["frameId"] == "f_001")
    assert frame["shotDescription"] == "Morpheus keeps Nova locked on the ledge."

    workspace_state = json.loads((tmp_path / "logs/ui_workspace_state.json").read_text(encoding="utf-8"))
    assert workspace_state["pipelineInvalidations"]["phase_5"]["source"] == "morpheus_apply_mode"


def test_update_graph_nodes_batches_range_edits(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )

    result = json.loads(
        executor(
            "update_graph_nodes",
            json.dumps(
                {
                    "patches": [
                        {
                            "node_type": "frame",
                            "node_id": "f_001",
                            "updates": {"location_id": "loc_rooftop", "shot_description": "Nova holds frame one."},
                        },
                        {
                            "node_type": "frame",
                            "node_id": "f_002",
                            "updates": {"location_id": "loc_rooftop", "shot_description": "Nova holds frame two."},
                        },
                    ]
                }
            ),
        )
    )

    assert result["ok"] is True
    assert result["updated_count"] == 2
    assert [item["node_id"] for item in result["results"]] == ["f_001", "f_002"]
    manifest = json.loads((tmp_path / "project_manifest.json").read_text(encoding="utf-8"))
    frames = {item["frameId"]: item for item in manifest["frames"]}
    assert frames["f_001"]["shotDescription"] == "Nova holds frame one."
    assert frames["f_002"]["shotDescription"] == "Nova holds frame two."


def test_storyboard_continuity_audit_reports_targeted_issues(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )

    report = json.loads(
        executor(
            "audit_storyboard_continuity",
            json.dumps({"scene_id": "scene_01", "max_issues": 8}),
        )
    )

    assert report["checked_frames"] == 2
    assert report["issue_count"] >= 1
    assert any(issue["type"] == "frame_image_missing_or_unresolved" for issue in report["issues"])
    assert any("regenerate_frame_image" in hint for hint in report["repair_hints"])
    assert report["rep_storyboard_audit"]["status"].startswith("skipped:")


def test_storyboard_rep_audit_uses_grok_fast_reasoning_and_caps_at_8_images(tmp_path: Path, monkeypatch) -> None:
    _disable_remote_persistence(monkeypatch)
    graph = build_live_smoke_graph(tmp_path)
    base = graph.frames["f_001"]
    graph.frames = {}
    graph.frame_order = []
    graph.frame_prompt_nodes = {}
    for index in range(1, 11):
        frame_id = f"f_{index:03d}"
        frame = base.model_copy(deep=True)
        frame.frame_id = frame_id
        frame.sequence_index = index - 1
        frame.scene_id = "scene_01"
        frame.location_id = "loc_rooftop"
        frame.composed_image_path = f"frames/{frame_id}.png"
        frame.shot_description = f"manifest shot intent {index}"
        graph.frames[frame_id] = frame
        graph.frame_order.append(frame_id)
        _write_test_image(tmp_path / "frames" / f"{frame_id}.png", (40 + index, 50, 90))
    GraphStore(tmp_path).save(graph)

    captured: dict[str, object] = {}

    class FakeXAIClient:
        def generate_json(self, **kwargs):
            captured["model"] = kwargs["model"]
            content = kwargs["messages"][1]["content"]
            captured["image_count"] = sum(1 for item in content if item.get("type") == "image_url")
            captured["text"] = next(item["text"] for item in content if item.get("type") == "text")
            return {
                "status": "complete",
                "summary": "REP found a user-requested continuity correction.",
                "anchor_frame_id": "f_005",
                "user_request_matches": [
                    {
                        "frame_id": "f_005",
                        "matched_request": "keep Lin downstairs",
                        "confidence": 0.91,
                        "reason": "The request targets the selected frame span.",
                    }
                ],
                "fixes": [
                    {
                        "target_frame_id": "f_006",
                        "source": "user_requested",
                        "severity": "hard",
                        "issue_type": "user_requested_location_correction",
                        "anchor_frame_id": "f_005",
                        "visual_evidence": "The anchor keeps the street-level setup consistent.",
                        "manifest_mismatch": "The target should not show the upstairs location.",
                        "edit_prompt": "keep Lin downstairs at street level while preserving frame references",
                        "confidence": 0.91,
                    }
                ],
                "global_notes": ["Use edit-image from the anchor before broad regeneration."],
            }

    monkeypatch.setenv("XAI_API_KEY", "test-key")
    monkeypatch.setattr("pipeline.llm.project_tools.SyncXAIClient", lambda *args, **kwargs: FakeXAIClient())
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )

    report = json.loads(
        executor(
            "audit_storyboard_continuity",
            json.dumps(
                {
                    "frame_ids": ["f_004", "f_005", "f_006"],
                    "user_request": "Frames 4-6 should keep Lin downstairs on the street.",
                    "max_frames": 8,
                }
            ),
        )
    )

    rep = report["rep_storyboard_audit"]
    assert captured["model"] == "grok-latest"
    assert captured["image_count"] == 8
    assert "Frames 4-6 should keep Lin downstairs" in captured["text"]
    assert report["frame_window"] == [f"f_{index:03d}" for index in range(2, 10)]
    assert rep["model"] == "grok-latest"
    assert rep["anchor_frame_id"] == "f_005"
    assert rep["fixes"][0]["target_frame_id"] == "f_006"
    assert rep["fixes"][0]["image1_path"] == "frames/f_006.png"
    assert rep["fixes"][0]["image2_path"] == "frames/f_005.png"
    assert rep["fixes"][0]["input_image_path"] == "frames/f_006.png"
    assert rep["fixes"][0]["anchor_reference_image_path"] == "frames/f_005.png"
    assert rep["fixes"][0]["edit_job_images"] == [
        {"slot": "image1", "role": "target_edit_image", "path": "frames/f_006.png"},
        {"slot": "image2", "role": "stable_anchor_reference_frame", "path": "frames/f_005.png"},
    ]
    assert rep["fixes"][0]["edit_prompt"].startswith("Edit image1")
    assert "reference frame image2" in rep["fixes"][0]["edit_prompt"]
    assert rep["fixes"][0]["recommended_tool_sequence"]


def test_entity_propagation_scope_prefers_graph_dirty_records(tmp_path: Path, monkeypatch) -> None:
    # Direct graph-v5 project whose ledger already carries frame records from
    # an entity edit: the sweep must scope from the records (filtered to the
    # edited entity's provenance), not re-derive frames by presence.
    from pipeline.graph.v5.models import DirtyRecord
    from tests.test_graph_v5_dirty_convergence import make_direct_project

    _disable_remote_persistence(monkeypatch)
    make_direct_project(
        tmp_path,
        dirty=[
            DirtyRecord(kind="entity", target_id="cast_nova", reason="edit"),
            DirtyRecord(kind="frame", target_id="frame_1", reason="edit", source_id="cast_nova"),
            DirtyRecord(kind="frame", target_id="frame_2", reason="edit", source_id="cast_nova"),
            DirtyRecord(kind="frame", target_id="frame_3", reason="edit", source_id="prop_lantern"),
        ],
    )
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )

    report = json.loads(
        executor(
            "update_entity_reference_and_propagate",
            json.dumps({"entity_kind": "cast", "entity_id": "cast_nova", "dry_run": True}),
        )
    )

    assert report["frame_scope_source"] == "graph_dirty_records"
    assert report["frames_matched"] == ["frame_1", "frame_2"]
    assert report["frames_planned"] == ["frame_1", "frame_2"]
    assert report["propagated"] is False


def test_entity_propagation_records_scope_honors_state_tag(tmp_path: Path, monkeypatch) -> None:
    # state_tag must filter the graph-dirty-records path exactly like the
    # sweep filters detail: only frames whose state binding for the target
    # entity matches are planned, while the ledger stays the scope source.
    from pipeline.graph.v5.models import DirtyRecord, EntityStateBinding, stamp_content_hash
    from tests.test_graph_v5_dirty_convergence import build_direct_graph

    _disable_remote_persistence(monkeypatch)
    graph = build_direct_graph()
    graph.frames[0].bound_states = [
        EntityStateBinding(entity_id="cast_nova", state_id="base")
    ]
    graph.frames[1].bound_states = [
        EntityStateBinding(entity_id="cast_nova", state_id="wounded")
    ]
    graph.dirty = [
        DirtyRecord(kind="frame", target_id="frame_1", reason="edit", source_id="cast_nova"),
        DirtyRecord(kind="frame", target_id="frame_2", reason="edit", source_id="cast_nova"),
    ]
    graph = stamp_content_hash(graph)
    source_dir = tmp_path / "source_files"
    source_dir.mkdir(parents=True, exist_ok=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({"pipelineEngine": graph.project.pipeline_engine}),
        encoding="utf-8",
    )
    graph_path = tmp_path / "graph" / "narrative_graph.v5.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(graph.model_dump_json(indent=2), encoding="utf-8")
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )

    scoped = json.loads(
        executor(
            "update_entity_reference_and_propagate",
            json.dumps(
                {
                    "entity_kind": "cast",
                    "entity_id": "cast_nova",
                    "state_tag": "wounded",
                    "dry_run": True,
                }
            ),
        )
    )

    assert scoped["frame_scope_source"] == "graph_dirty_records"
    assert scoped["frames_planned"] == ["frame_2"]

    unfiltered = json.loads(
        executor(
            "update_entity_reference_and_propagate",
            json.dumps({"entity_kind": "cast", "entity_id": "cast_nova", "dry_run": True}),
        )
    )

    assert unfiltered["frame_scope_source"] == "graph_dirty_records"
    assert unfiltered["frames_planned"] == ["frame_1", "frame_2"]


def test_entity_propagation_scope_falls_back_to_sweep_without_records(tmp_path: Path, monkeypatch) -> None:
    # Legacy manifest project (no graph-v5 ledger): the presence sweep stays
    # the scope authority, exactly as before convergence.
    _disable_remote_persistence(monkeypatch)
    _seed_graph(tmp_path)
    executor = make_project_tool_executor(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )

    report = json.loads(
        executor(
            "update_entity_reference_and_propagate",
            json.dumps({"entity_kind": "cast", "entity_id": "cast_nova", "dry_run": True}),
        )
    )

    assert report["frame_scope_source"] == "entity_sweep_fallback"
    assert report["frames_matched"]
    assert report["propagated"] is False


# ── agent regeneration must not cost the operator their upload ────────
#
# The regeneration writes over the composite path, which is exactly where an
# uploaded identity lives. Versioning the upload aside protects the pixels,
# but only if the two failure modes below cannot strand the card.


def _cast_regen_executor(project_dir: Path, monkeypatch):
    _disable_remote_persistence(monkeypatch)
    _seed_graph(project_dir)
    return make_project_tool_executor(
        project_root=project_dir,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
    )


def test_failed_regeneration_restores_the_upload_and_leaves_the_node_alone(
    tmp_path: Path, monkeypatch
) -> None:
    # _post_internal_api reports a timeout / 5xx as {"ok": false} instead of
    # raising, so a failed render used to reach the graph patch and point
    # composite_path at a file nothing had written — blanking the card.
    import pipeline.llm.project_tools as project_tools

    executor = _cast_regen_executor(tmp_path, monkeypatch)
    composite = tmp_path / "cast" / "composites" / "cast_nova.png"
    _write_test_image(composite)
    original = composite.read_bytes()
    upload_rel = "cast/composites/cast_nova.png"
    # This GraphStore's CastNode has no `uploaded_base_identity` field, so the
    # supplied identity is stated in the shape it does have: a locked status
    # plus the composite path. cast_uploaded_reference_path reads both.
    executor("update_graph_node", json.dumps({
        "node_type": "cast", "node_id": "cast_nova",
        "updates": {"composite_status": "user_uploaded", "composite_path": upload_rel},
    }))

    monkeypatch.setattr(
        project_tools.httpx,
        "post",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            project_tools.httpx.TimeoutException("sidecar busy")
        ),
    )

    result = json.loads(executor("regenerate_cast_composite", json.dumps({"cast_id": "cast_nova"})))
    assert result.get("ok") is False

    # The operator's pixels are back where the card points, not stranded in a
    # _replaced_ sibling with the node pointing at nothing.
    assert composite.exists()
    assert composite.read_bytes() == original
    assert list(composite.parent.glob("cast_nova_replaced_*.png")) == []

    # The node still declares the upload it declared before the attempt.
    node = json.loads(executor("graph_read", json.dumps({"node_type": "cast", "node_id": "cast_nova"})))
    assert node.get("composite_status") == "user_uploaded"
    assert str(node.get("composite_path") or "") == upload_rel


def test_unreadable_upload_falls_back_to_the_descriptor_prompt(
    tmp_path: Path, monkeypatch
) -> None:
    # A recorded pointer to a file that is not readable here would otherwise
    # assemble "edit the supplied photograph" AND drop the physical
    # descriptors, then send reference_images: [] — an unconstrained stranger.
    import pipeline.llm.project_tools as project_tools

    executor = _cast_regen_executor(tmp_path, monkeypatch)
    executor("update_graph_node", json.dumps({
        "node_type": "cast", "node_id": "cast_nova",
        "updates": {
            "composite_status": "user_uploaded",
            "composite_path": "cast/composites/cast_nova_gone.png",
        },
    }))

    sent: dict[str, object] = {}

    class _Response:
        status_code = 200

        @staticmethod
        def raise_for_status() -> None:
            return None

        @staticmethod
        def json() -> dict[str, object]:
            return {"ok": True}

    def _capture(url, json=None, **kwargs):  # noqa: A002 - httpx kwarg name
        sent.update(json or {})
        out = Path((json or {}).get("output_path") or "")
        if out:
            _write_test_image(out)
        return _Response()

    monkeypatch.setattr(project_tools.httpx, "post", _capture)

    executor("regenerate_cast_composite", json.dumps({"cast_id": "cast_nova"}))

    assert sent.get("reference_images") == []
    prompt = str(sent.get("prompt") or "")
    # Never claim a supplied photograph that is not attached.
    assert "supplied" not in prompt.lower()
    assert prompt.strip() != ""
