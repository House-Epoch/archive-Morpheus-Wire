from __future__ import annotations

import json
from pathlib import Path

import llm.project_tools as project_tools


def test_build_project_tools_exposes_morpheus_media_and_research_tools() -> None:
    names = {tool["name"] for tool in project_tools.build_project_tools()}
    assert "query_graph_database" in names
    assert "get_frame_context" in names
    assert "get_full_graph_snapshot" in names
    assert "query_graph_relations" in names
    assert "create_graph_node" in names
    assert "delete_graph_node" in names
    assert "grep_project_research" in names
    assert "generate_image_with_nanobanana" in names
    assert "edit_image_with_nanobanana" in names
    assert "generate_video_with_grok" in names
    assert "extend_video_with_grok" in names
    assert "regenerate_frame_image" in names
    assert "regenerate_video_clip" in names


def test_tool_executor_supports_query_and_grep(tmp_path: Path, monkeypatch) -> None:
    project_root = tmp_path / "project"
    repo_root = tmp_path / "repo"
    skills_dir = repo_root / "skills"
    project_root.mkdir()
    repo_root.mkdir()
    skills_dir.mkdir()
    (project_root / "creative_output").mkdir()
    (project_root / "creative_output" / "creative_output.md").write_text(
        "Dialogue density is low here.\nAnother line.\n",
        encoding="utf-8",
    )

    class _FakeStore:
        def __init__(self, *_args, **_kwargs):
            pass

        def exists(self):
            return True

        def load(self):
            return object()

    monkeypatch.setattr(project_tools, "GraphStore", _FakeStore)
    monkeypatch.setattr(
        project_tools,
        "query_graph",
        lambda _graph, node_type, filters=None: [
            {"node_type": node_type, "filters": filters or {}, "id": "scene_01"}
        ],
    )
    monkeypatch.setattr(
        project_tools,
        "get_frame_context",
        lambda _graph, frame_id: {"frame": {"frame_id": frame_id}, "scene": None},
    )

    execute = project_tools.make_project_tool_executor(
        project_root=project_root,
        repo_root=repo_root,
        skills_dir=skills_dir,
    )

    query_result = json.loads(
        execute(
            "query_graph_database",
            json.dumps({"node_type": "scene", "filters": {"location_id": "loc_001"}}),
        )
    )
    grep_result = json.loads(
        execute(
            "grep_project_research",
            json.dumps({"pattern": "dialogue density", "path": "creative_output"}),
        )
    )
    context_result = json.loads(
        execute("get_frame_context", json.dumps({"frame_id": "f_001"}))
    )

    assert query_result[0]["node_type"] == "scene"
    assert query_result[0]["filters"] == {"location_id": "loc_001"}
    assert grep_result[0]["path"] == "creative_output/creative_output.md"
    assert context_result["frame"]["frame_id"] == "f_001"


def test_tool_executor_media_routes_hit_internal_handlers(tmp_path: Path, monkeypatch) -> None:
    project_root = tmp_path / "project"
    repo_root = tmp_path / "repo"
    skills_dir = repo_root / "skills"
    for path in (project_root, repo_root, skills_dir):
        path.mkdir(parents=True, exist_ok=True)
    (project_root / "inputs").mkdir()
    (project_root / "inputs" / "source.png").write_bytes(b"png")
    (project_root / "inputs" / "clip.mp4").write_bytes(b"mp4")

    class _Response:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    calls: list[tuple[str, dict]] = []

    def _fake_post(url: str, json: dict, timeout: float):
        calls.append((url, json))
        return _Response({"success": True, "path": json["output_path"]})

    monkeypatch.setattr(project_tools.httpx, "post", _fake_post)
    monkeypatch.setenv("SW_PORT", "8123")

    execute = project_tools.make_project_tool_executor(
        project_root=project_root,
        repo_root=repo_root,
        skills_dir=skills_dir,
    )
    json.loads(
        execute(
            "generate_image_with_nanobanana",
            json.dumps({"prompt": "test", "output_path": "frames/test.png"}),
        )
    )
    json.loads(
        execute(
            "edit_image_with_nanobanana",
            json.dumps(
                {
                    "input_path": "inputs/source.png",
                    "prompt": "make it blue",
                    "output_path": "frames/test_edit.png",
                }
            ),
        )
    )
    json.loads(
        execute(
            "generate_video_with_grok",
            json.dumps(
                {
                    "image_path": "inputs/source.png",
                    "prompt": "camera moves slowly",
                    "output_path": "video/test.mp4",
                }
            ),
        )
    )
    json.loads(
        execute(
            "extend_video_with_grok",
            json.dumps(
                {
                    "video_path": "inputs/clip.mp4",
                    "prompt": "continue the scene",
                    "output_path": "video/test_ext.mp4",
                }
            ),
        )
    )

    routes = [url.removeprefix("http://127.0.0.1:8123") for url, _payload in calls]
    assert routes == [
        "/internal/fresh-generation",
        "/internal/edit-image",
        "/internal/generate-video",
        "/internal/extend-video",
    ]
    assert calls[1][1]["input_path"].replace("\\", "/").endswith("/inputs/source.png")
    assert calls[3][1]["video_path"].replace("\\", "/").endswith("/inputs/clip.mp4")


def test_tool_executor_supports_full_graph_snapshot_and_relations(tmp_path: Path, monkeypatch) -> None:
    project_root = tmp_path / "project"
    repo_root = tmp_path / "repo"
    skills_dir = repo_root / "skills"
    for path in (project_root, repo_root, skills_dir):
        path.mkdir(parents=True, exist_ok=True)

    class _Model:
        def __init__(self, **payload):
            self._payload = payload
            for key, value in payload.items():
                setattr(self, key, value)

        def model_dump(self, **_kwargs):
            return dict(self._payload)

    class _FakeGraph:
        def __init__(self) -> None:
            self.project = _Model(project_id="demo")
            self.world = _Model()
            self.visual = _Model()
            self.cast = {}
            self.locations = {}
            self.props = {}
            self.scenes = {"scene_001": _Model(scene_id="scene_001", title="Intro")}
            self.frames = {"f_001": _Model(frame_id="f_001", scene_id="scene_001")}
            self.dialogue = {}
            self.cast_frame_states = {}
            self.prop_frame_states = {}
            self.location_frame_states = {}
            self.storyboard_grids = {}
            self.edges = [
                _Model(
                    edge_id="scene_001__contains__f_001",
                    source_id="scene_001",
                    target_id="f_001",
                    edge_type="contains",
                )
            ]

        def model_dump(self, **_kwargs):
            return {
                "project": self.project.model_dump(),
                "frames": {"f_001": self.frames["f_001"].model_dump()},
                "edges": [edge.model_dump() for edge in self.edges],
            }

    class _FakeStore:
        def __init__(self, *_args, **_kwargs):
            pass

        def exists(self):
            return True

        def load(self):
            return _FakeGraph()

    monkeypatch.setattr(project_tools, "GraphStore", _FakeStore)

    execute = project_tools.make_project_tool_executor(
        project_root=project_root,
        repo_root=repo_root,
        skills_dir=skills_dir,
    )

    snapshot = json.loads(execute("get_full_graph_snapshot", json.dumps({})))
    relations = json.loads(
        execute(
            "query_graph_relations",
            json.dumps({"start_node": "scene_001", "edge_type": "contains"}),
        )
    )

    assert snapshot["frames"]["f_001"]["frame_id"] == "f_001"
    assert relations[0]["related_node_type"] == "frame"
    assert relations[0]["related_node_id"] == "f_001"


def test_tool_executor_marks_pipeline_dirty_for_project_writes(tmp_path: Path) -> None:
    project_root = tmp_path / "project"
    repo_root = tmp_path / "repo"
    skills_dir = repo_root / "skills"
    for path in (project_root, repo_root, skills_dir):
        path.mkdir(parents=True, exist_ok=True)
    (project_root / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Dirty Project",
                "phases": {f"phase_{idx}": {"status": "complete"} for idx in range(8)},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (project_root / "logs").mkdir(exist_ok=True)
    (project_root / "logs" / "ui_workspace_state.json").write_text(
        json.dumps(
            {
                "approvals": {
                    "skeletonApprovedAt": "2026-04-13T07:00:00Z",
                    "referencesApprovedAt": "2026-04-13T07:05:00Z",
                    "timelineApprovedAt": "2026-04-13T07:10:00Z",
                    "videoApprovedAt": "2026-04-13T07:15:00Z",
                }
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    execute = project_tools.make_project_tool_executor(
        project_root=project_root,
        repo_root=repo_root,
        skills_dir=skills_dir,
    )
    execute(
        "write_file",
        json.dumps({"path": "creative_output/creative_output.md", "content": "Reworked narrative beats.\n"}),
    )

    state = json.loads((project_root / "logs" / "ui_workspace_state.json").read_text(encoding="utf-8"))
    manifest = json.loads((project_root / "project_manifest.json").read_text(encoding="utf-8"))

    assert set(state["pipelineInvalidations"]) >= {"phase_3", "phase_4", "phase_5", "phase_6", "phase_7"}
    assert "timelineApprovedAt" not in state["approvals"]
    assert manifest["phases"]["phase_3"]["status"] == "ready"
