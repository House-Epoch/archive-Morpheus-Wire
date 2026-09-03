from __future__ import annotations

import json
from pathlib import Path

import pytest
from pypdf import PdfWriter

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
