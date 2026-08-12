from pathlib import Path

from web import workspace_sockets


def test_surfaces_for_project_loads_story_atom_graph_once(
    tmp_path: Path,
    monkeypatch,
) -> None:
    calls: list[Path] = []
    sandbox = tmp_path / "story_atom" / "sandbox"
    sandbox.mkdir(parents=True)

    monkeypatch.setattr(workspace_sockets, "storyatom_sandbox_dir", lambda _root: sandbox)

    def load_graph(path: Path):
        calls.append(path)
        return {
            "schema": "storyatom.graph/v1.5",
            "nodes": [{"cid": "syn_story", "fields": {"premise": "A premise"}}],
        }

    monkeypatch.setattr("pipeline.storyatom.v15_graph.load_project_graph", load_graph)

    surfaces = workspace_sockets.surfaces_for_project(
        tmp_path,
        ("outline", "entities", "script", "media"),
    )

    assert calls == [sandbox]
    assert surfaces["outline"]["values"]["outline.synopsis.premise"] == "A premise"
    assert all(surface["ready"] is True for surface in surfaces.values())
