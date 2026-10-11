from __future__ import annotations

import json
from pathlib import Path

import pytest
from pypdf import PdfWriter

from pipeline.llm.agreement_form import build_agreement_form
from pipeline.llm.project_tools import READ_TOOLS, make_project_tool_executor
from pipeline.storyatom.graph_handle import open_story_atom_graph
from tests.support.storyatom_project import make_project


def _executor(tmp_path: Path):
    project = make_project(
        tmp_path,
        frames=2,
        rendered={"frame_0001", "video_frame_0001", "cast_ada"},
    )
    pdf = PdfWriter()
    pdf.add_blank_page(width=72, height=72)
    with (project / "source_files" / "fixture.pdf").open("wb") as handle:
        pdf.write(handle)
    execute = make_project_tool_executor(
        project_root=project,
        repo_root=Path(__file__).resolve().parents[1],
        skills_dir=tmp_path / "skills",
    )
    return project, execute


def test_every_morpheus_read_tool_runs_against_the_shared_fixture(tmp_path: Path) -> None:
    _project, execute = _executor(tmp_path)
    arguments = {
        "get_project_index": {},
        "query_graph_database": {"node_type": "cast"},
        "get_graph_node": {"node_id": "cast_ada"},
        "graph_read": {"node_id": "cast_ada"},
        "resolve_reference": {"text": "Ada"},
        "graph_search": {"text": "Ada"},
        "locate_change": {"query": "Ada"},
        "plan_edit": {"request": "rename Ada", "target_refs": ["cast_ada"]},
        "estimate_edit_cost": {"node_id": "cast_ada"},
        "preview_contact_tree": {"entity_id": "cast_ada"},
        "plan_media_edit": {"entity_id": "cast_ada"},
        "preview_entity_swap": {"entity_id": "cast_ada"},
        "review_picture": {"frame_id": "frame_0001"},
        "get_frame_context": {"frame_id": "frame_0001"},
        "search_frames": {"query": "workshop"},
        "find_frames_with_cast": {"cast_id": "cast_ada"},
        "find_frames_with_entity": {"kind": "location", "id": "loc_workshop"},
        "get_full_graph_snapshot": {"max_chars": 20_000},
        "inventory_media": {},
        "list_missing_media": {},
        "read_script": {"max_chars": 2_000},
        "source_excerpt": {"query": "Test Fixture"},
        "phase_state": {},
        "job_status": {"job_id": "test_fixture_missing_job"},
        "get_operation_status": {"job_id": "test_fixture_missing_job"},
        "list_directory": {"path": "source_files"},
        "read_project_file": {"path": "source_files/onboarding_config.json"},
        "read_pdf": {"path": "source_files/fixture.pdf"},
        "grep_project_research": {
            "pattern": "Test Fixture",
            "path": "source_files",
        },
        "list_stash_versions": {},
        "read_edit_ledger": {"limit": 10},
        "compile_30s_composite": {"target_block_sec": 30.0},
        "check_cover_ingredients": {},
        "render_catalog_pdf": {},
        "render_storyboard_pdf": {},
        "get_shot_continuity": {"frame_id": "frame_0001"},
    }
    offered = {str(spec["name"]) for spec in READ_TOOLS}
    assert set(arguments) == offered

    results = {
        name: execute(name, json.dumps(arguments[name]))
        for name in sorted(arguments)
    }

    assert all(isinstance(result, str) for result in results.values())
    assert json.loads(results["get_graph_node"])["node"]["cid"] == "cast_ada"
    assert json.loads(results["inventory_media"])["pictures"][0]["image_available"]
    assert "PDF_PAGE_COUNT: 1" in results["read_pdf"]


def test_morpheus_write_receipt_and_plan_commit_reread_the_fixture_graph(
    tmp_path: Path,
) -> None:
    project, execute = _executor(tmp_path)

    receipt = json.loads(
        execute(
            "update_graph_node",
            json.dumps({"node_id": "cast_ada", "updates": {"name": "Ada North"}}),
        )
    )
    assert receipt["ok"] is True
    assert receipt["receipt"] == {"name": "Ada North"}

    preview = json.loads(
        execute(
            "plan_preview",
            json.dumps(
                {
                    "request": "rename the key and redraw the first frame",
                    "operations": [
                        {
                            "kind": "update_graph_node",
                            "node_id": "prop_key",
                            "updates": {"name": "Workshop key"},
                        },
                        {
                            "kind": "render",
                            "targets": [{"node_id": "frame_0001"}],
                        },
                    ],
                }
            ),
        )
    )
    committed = json.loads(
        execute(
            "plan_commit",
            json.dumps(
                {
                    "preview_id": preview["preview_id"],
                    "idempotency_key": "test_fixture_plan_commit",
                    "confirmed": True,
                }
            ),
        )
    )

    assert committed["ok"] is True
    assert committed["results"][1]["targets"] == ["frame_0001"]
    assert open_story_atom_graph(project).node("prop_key")["name"] == "Workshop key"


def test_blocked_morpheus_tool_raises_the_named_error(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    execute = make_project_tool_executor(
        project_root=project,
        repo_root=Path(__file__).resolve().parents[1],
        skills_dir=tmp_path / "skills",
        blocked_tools=frozenset({"plan_preview"}),
    )

    with pytest.raises(ValueError, match="plan_preview is not available"):
        execute("plan_preview", json.dumps({"operations": []}))


class _GraphPersistence:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.assets: dict[str, bytes] = {}
        self.operations: list[dict[str, object]] = []

    async def ensure_project(self, _project, *, include_graph_snapshot: bool) -> None:
        assert include_graph_snapshot is False

    async def ensure_asset_synced(self, project, rel_path, *, local_path):
        if self.fail and str(rel_path).endswith("project_graph.json"):
            raise RuntimeError("storage unavailable")
        self.assets[str(rel_path)] = local_path.read_bytes()
        return {"storage_object_path": f"{project.name}/{rel_path}"}

    async def record_graph_op(self, **payload):
        self.operations.append(payload)


def test_graph_edit_is_visible_after_fresh_pod_hydration(tmp_path: Path) -> None:
    persistence = _GraphPersistence()
    pod_a = tmp_path / "pod_a"
    pod_b = tmp_path / "pod_b"
    project_a = make_project(pod_a)
    project_b = make_project(pod_b)
    execute = make_project_tool_executor(
        project_root=project_a,
        repo_root=Path(__file__).resolve().parents[1],
        skills_dir=tmp_path / "skills",
        persistence=persistence,
    )

    receipt = json.loads(
        execute(
            "update_graph_node",
            json.dumps({"node_id": "cast_ada", "updates": {"name": "Ada Cloud"}}),
        )
    )
    assert receipt["ok"] is True
    graph_rel = next(rel for rel in persistence.assets if rel.endswith("project_graph.json"))
    target = project_b / graph_rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(persistence.assets[graph_rel])

    assert open_story_atom_graph(project_b).node("cast_ada")["name"] == "Ada Cloud"
    assert persistence.operations[0]["operation"] == "patch"


def test_graph_edit_rolls_back_when_required_publish_fails(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    before = open_story_atom_graph(project).node("cast_ada")["name"]
    execute = make_project_tool_executor(
        project_root=project,
        repo_root=Path(__file__).resolve().parents[1],
        skills_dir=tmp_path / "skills",
        persistence=_GraphPersistence(fail=True),
    )

    with pytest.raises(RuntimeError, match="storage unavailable"):
        execute(
            "update_graph_node",
            json.dumps({"node_id": "cast_ada", "updates": {"name": "Lost edit"}}),
        )

    assert open_story_atom_graph(project).node("cast_ada")["name"] == before


def test_estimate_edit_cost_feeds_exact_reference_and_page_quote(
    tmp_path: Path,
) -> None:
    project = make_project(tmp_path, scope="comic", frames=0, pages=2)
    execute = make_project_tool_executor(
        project_root=project,
        repo_root=Path(__file__).resolve().parents[1],
        skills_dir=tmp_path / "skills",
    )

    estimate = json.loads(
        execute("estimate_edit_cost", json.dumps({"node_id": "cast_ada"}))
    )
    form = build_agreement_form(task="change Ada's look", cost=estimate)

    assert estimate["credits_billed"] > 0
    assert estimate["affected"]["references"] == ["cast_ada"]
    assert estimate["affected"]["pages"] == ["page_0001", "page_0002"]
    assert form["charges"]["jobs"]["credits_billed"] == estimate["credits_billed"]
    assert form["charges"]["jobs"]["counts"] == {
        "reference": 1,
        "frame": 0,
        "clip": 0,
        "page": 2,
    }


def test_entity_reference_tool_refuses_unimplemented_paid_media_without_mutating(
    tmp_path: Path,
) -> None:
    project, execute = _executor(tmp_path)

    result = json.loads(
        execute(
            "update_entity_reference_and_propagate",
            json.dumps(
                {
                    "entity_kind": "cast",
                    "entity_id": "cast_ada",
                    "updates": {"name": "Ada North"},
                    "reference_edit_prompt": "give Ada a silver bob",
                    "regenerate_reference": True,
                    "propagate": True,
                }
            ),
        )
    )

    assert result["ok"] is False
    assert result["error_code"] == "paid_media_mutation_unsupported"
    assert result["reference_regenerated"] is False
    assert result["reference_rerender"] == "not_performed"
    assert result["propagated"] is False
    assert result["frames_edited"] == []
    assert open_story_atom_graph(project).node("cast_ada")["name"] == "Ada"


def test_entity_reference_tool_reports_graph_only_edit_without_media_claims(
    tmp_path: Path,
) -> None:
    project, execute = _executor(tmp_path)

    result = json.loads(
        execute(
            "update_entity_reference_and_propagate",
            json.dumps(
                {
                    "entity_kind": "cast",
                    "entity_id": "cast_ada",
                    "updates": {"name": "Ada North"},
                    "propagate": False,
                    "regenerate_reference": False,
                }
            ),
        )
    )

    assert result["ok"] is True
    assert result["reference_status"] == "stale_by_hash"
    assert result["reference_regenerated"] is False
    assert result["reference_rerender"] == "not_performed"
    assert result["propagated"] is False
    assert result["frames_edited"] == []
    assert open_story_atom_graph(project).node("cast_ada")["name"] == "Ada North"


def test_project_file_write_checks_allowlist_after_resolving_traversal(tmp_path: Path) -> None:
    project, execute = _executor(tmp_path)
    graph_path = project / "story_atom" / "test_fixture_storyatom" / "graph" / "project_graph.json"
    graph_before = graph_path.read_bytes()

    receipt = json.loads(
        execute(
            "write_project_file",
            json.dumps({"path": "notes/security-review.txt", "content": "safe"}),
        )
    )
    assert receipt["ok"] is True
    assert (project / "notes" / "security-review.txt").read_text(encoding="utf-8") == "safe"

    with pytest.raises(ValueError, match="only allowed inside project output folders"):
        execute(
            "write_project_file",
            json.dumps(
                {
                    "path": "notes/../story_atom/test_fixture_storyatom/graph/project_graph.json",
                    "content": "overwritten",
                }
            ),
        )

    assert graph_path.read_bytes() == graph_before


def test_project_file_write_rejects_symlink_escape(tmp_path: Path) -> None:
    project, execute = _executor(tmp_path)
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    sentinel = outside_dir / "sentinel.txt"
    sentinel.write_text("unchanged", encoding="utf-8")
    notes_dir = project / "notes"
    notes_dir.mkdir()
    link = notes_dir / "outside-link"
    try:
        link.symlink_to(outside_dir, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable: {exc}")

    with pytest.raises(ValueError, match="escapes project root"):
        execute(
            "write_project_file",
            json.dumps({"path": "notes/outside-link/sentinel.txt", "content": "overwritten"}),
        )

    assert sentinel.read_text(encoding="utf-8") == "unchanged"


def test_run_sync_hands_loop_bound_work_to_the_registered_host_loop() -> None:
    # Live 2026-09-04: swap_entity ran on a tool thread, _run_sync started a
    # fresh loop, and the sidecar's job spawner failed with "Event ... is
    # bound to a different event loop". With the host loop registered, the
    # worker thread must run the coroutine on that loop and wait for it.
    import asyncio
    import threading

    from pipeline.llm import project_tools

    host = asyncio.new_event_loop()
    ready = threading.Event()

    def _serve() -> None:
        asyncio.set_event_loop(host)
        host.call_soon(ready.set)
        host.run_forever()

    thread = threading.Thread(target=_serve, name="host-loop", daemon=True)
    thread.start()
    ready.wait(5)

    gate: dict[str, asyncio.Event] = {}

    async def _make_gate() -> None:
        gate["event"] = asyncio.Event()

    asyncio.run_coroutine_threadsafe(_make_gate(), host).result(5)

    async def _needs_host_loop() -> str:
        # Touches the loop-bound Event; under a fresh asyncio.run this raises.
        host_event = gate["event"]
        host_event.set()
        await host_event.wait()
        return f"ran on {threading.current_thread().name}"

    project_tools.register_host_loop(host)
    try:
        result = project_tools._run_sync(_needs_host_loop())
    finally:
        project_tools.register_host_loop(None)
        host.call_soon_threadsafe(host.stop)
        thread.join(5)
        host.close()

    assert result == "ran on host-loop"


def test_run_sync_without_a_host_loop_still_runs_locally() -> None:
    from pipeline.llm import project_tools

    async def _plain() -> int:
        return 7

    project_tools.register_host_loop(None)
    assert project_tools._run_sync(_plain()) == 7


def _fake_sidecar_spawn(monkeypatch: pytest.MonkeyPatch, spawned: list[dict]) -> None:
    import sys
    import types

    module = types.ModuleType("web.sidecar_app")

    async def _spawn_pipeline_phase_job(name: str, phase: int, **kwargs) -> dict:
        spawned.append({"name": name, "phase": phase, **kwargs})
        return {"id": name, "status": "queued"}

    module._spawn_pipeline_phase_job = _spawn_pipeline_phase_job  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "web.sidecar_app", module)


class _AuthPersistence:
    def __init__(self) -> None:
        self.authorizations: list[dict] = []

    async def create_media_execution_authorization(self, **kwargs) -> dict:
        self.authorizations.append(kwargs)
        return {"id": kwargs["authorization_id"], **kwargs}


def test_swap_entity_records_the_spend_authorization_before_it_enqueues(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Live 2026-09-04: the user approved ~19 credits in chat, the worker took
    # the job, and every frame failed with "media execution authorization
    # missing". The approval is the consent; swap_entity must write it.
    project, execute = _executor(tmp_path)
    persistence = _AuthPersistence()
    spawned: list[dict] = []
    monkeypatch.setenv("MORPHEUSWIRE_MEDIA_BILLING_MODE", "per_item")
    monkeypatch.setattr("pipeline.media.billing.get_persistence_client", lambda: persistence)
    monkeypatch.setattr(
        "web.sidecar_identity_context.current_request_user_ctx", lambda: {"id": "user-42"}
    )
    _fake_sidecar_spawn(monkeypatch, spawned)

    receipt = json.loads(execute("swap_entity", json.dumps({"entity_id": "cast_ada"})))

    assert receipt["ok"] is True and receipt["enqueued"] is True
    assert receipt["frames"] == ["frame_0001"]
    assert len(persistence.authorizations) == 1
    auth = persistence.authorizations[0]
    assert auth["stage"] == "frames"
    assert auth["actor_id"] == "user-42"
    assert auth["project_id"] == project.name
    assert auth["idempotency_key"].startswith("swap:cast_ada:")
    assert auth["metadata"]["source"] == "morpheus_swap_entity"
    assert receipt["authorization"]["id"] == auth["authorization_id"]
    assert spawned and spawned[0]["name"] == "entity_swap"


def test_swap_entity_refuses_to_enqueue_when_the_spend_cannot_be_authorized(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _project, execute = _executor(tmp_path)
    spawned: list[dict] = []
    monkeypatch.setenv("MORPHEUSWIRE_MEDIA_BILLING_MODE", "per_item")
    monkeypatch.setattr("pipeline.media.billing.get_persistence_client", lambda: _AuthPersistence())
    monkeypatch.setattr("web.sidecar_identity_context.current_request_user_ctx", lambda: {})
    monkeypatch.setattr("web.sidecar_identity_context.resolve_spawn_owner_user_id", lambda: "")
    _fake_sidecar_spawn(monkeypatch, spawned)

    receipt = json.loads(execute("swap_entity", json.dumps({"entity_id": "cast_ada"})))

    assert receipt["ok"] is False and receipt["enqueued"] is False
    assert "spend authorization failed" in receipt["error"]
    assert spawned == []
