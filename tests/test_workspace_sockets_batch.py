import json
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


def test_extras_socket_reads_xtr_not_xtra_() -> None:
    """Story Atom mints extras as xtr_; the old xtra_ select found nothing."""
    from web.workspace_sockets import ENTITY_SOCKETS, resolve_socket

    extra_socket = next(s for s in ENTITY_SOCKETS if s.id == "entities.extras.items")
    assert extra_socket.select == "xtr_"

    graph = {
        "nodes": [
            {
                "cid": "xtr_ferryman",
                "fields": {
                    "name": "the ferryman",
                    "appearance": "salt-stiff oilskin",
                    "role": "extra",
                    "branch": "person",
                },
            }
        ]
    }
    value, ok = resolve_socket(graph, extra_socket)
    assert ok
    assert value[0]["id"] == "xtr_ferryman"
    assert value[0]["name"] == "the ferryman"


def test_outline_moments_resolve_dlg_ids_to_spoken_text() -> None:
    """chr_.dialogue[] already holds the excerpt ids. Outline displays the lines."""
    graph = {
        "nodes": [
            {
                "cid": "chr_0001",
                "fields": {
                    "line": "cast_kirya and cast_lyra arrive",
                    "lane_seq": 1,
                    "participants": ["cast_kirya", "cast_lyra"],
                    "dialogue": ["dlg_0001", "dlg_0002"],
                },
                "rehydrated": {
                    "fields": {
                        "line": "Kirya and Lyra arrive",
                        "participants": ["Kirya", "Lyra"],
                        "dialogue": [
                            "I told you the High Forest throws the best parties!",
                            "Yeah! You got me!",
                        ],
                    }
                },
            },
            {
                "cid": "dlg_0001",
                "fields": {
                    "line": "I told you the High Forest throws the best parties!",
                    "speaker": "cast_kirya",
                },
                "rehydrated": {"fields": {"speaker": "Kirya"}},
            },
            {
                "cid": "dlg_0002",
                "fields": {
                    "line": "Yeah! You got me!",
                    "speaker": "cast_lyra",
                },
                "rehydrated": {"fields": {"speaker": "Lyra"}},
            },
        ]
    }
    surface = workspace_sockets.resolve_surface(graph, "outline")
    items = surface["values"]["outline.items"]
    assert items[0]["dialogue"] == ["dlg_0001", "dlg_0002"]
    assert items[0]["dialogueLines"] == [
        {
            "id": "dlg_0001",
            "text": "I told you the High Forest throws the best parties!",
            "speaker": "Kirya",
        },
        {
            "id": "dlg_0002",
            "text": "Yeah! You got me!",
            "speaker": "Lyra",
        },
    ]


def test_outline_surface_resolves_mechanical_spk_dialogue_as_a_turn() -> None:
    graph = {
        "nodes": [
            {
                "cid": "chr_0001",
                "fields": {
                    "line": "Bowen delivers the news.",
                    "lane": "main",
                    "lane_seq": 1,
                    "dialogue": ["spk_dlg_0002_0001"],
                },
            },
            {
                "cid": "spk_dlg_0002_0001",
                "fields": {"line": "That track is off.", "speaker": "Jimmy Bowen"},
            },
        ]
    }

    surface = workspace_sockets.resolve_surface(graph, "outline")
    item = surface["values"]["outline.items"][0]
    assert item["dialogue"] == ["spk_dlg_0002_0001"]
    assert item["dialogueLines"] == [
        {
            "id": "spk_dlg_0002_0001",
            "text": "That track is off.",
            "speaker": "Jimmy Bowen",
        }
    ]


def test_script_surface_includes_extracted_and_authored_dialogue() -> None:
    graph = {
        "nodes": [
            {
                "cid": "scene_0001",
                "fields": {"title": "An exchange", "number": 1},
            },
            {
                "cid": "beat_0001",
                "fields": {
                    "title": "They answer",
                    "scene_id": "scene_0001",
                    "dialogue": ["dlg_0001", "dlgx_chr_0001_0001"],
                },
            },
            {
                "cid": "dlg_0001",
                "fields": {"line": "The source line.", "speaker": "cast_mei"},
            },
            {
                "cid": "dlgx_chr_0001_0001",
                "fields": {"text": "The authored answer.", "speaker": "cast_aqiao"},
            },
        ]
    }

    surface = workspace_sockets.resolve_surface(graph, "script")
    surface["ready"] = True
    dialogue = surface["values"]["script.dialogue"]

    assert [line["id"] for line in dialogue] == ["dlg_0001", "dlgx_chr_0001_0001"]
    assert "**cast_mei:** The source line." in workspace_sockets.script_markdown_from_surface(surface)
    assert "**cast_aqiao:** The authored answer." in workspace_sockets.script_markdown_from_surface(surface)


def test_stored_story_atom_smoke_graph_keeps_all_dlgx_on_script_surface() -> None:
    fixture = (
        Path(__file__).parent
        / "fixtures"
        / "storyatom_package_smoke"
        / "orchid_confident_short_film_20260818"
        / "story_atom"
        / "orchid-handoff-smoke-final-20260818"
        / "graph"
        / "project_graph.json"
    )
    graph = json.loads(fixture.read_text(encoding="utf-8"))
    expected = {
        str(node.get("cid"))
        for node in graph.get("nodes") or []
        if str(node.get("cid") or "").startswith("dlgx_")
    }

    surface = workspace_sockets.resolve_surface(graph, "script")
    received = {
        str(line.get("id"))
        for line in surface["values"]["script.dialogue"]
    }

    assert expected
    assert expected <= received
