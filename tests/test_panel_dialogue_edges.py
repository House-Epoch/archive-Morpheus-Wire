from __future__ import annotations

import json
from pathlib import Path

from pipeline.storyatom.graph_handle import open_story_atom_graph


def test_panel_dialogue_ids_include_field_and_edges(tmp_path: Path) -> None:
    sandbox = tmp_path / "story_atom" / "sandbox" / "graph"
    sandbox.mkdir(parents=True)
    (sandbox / "project_graph.json").write_text(
        json.dumps(
            {
                "nodes": [
                    {
                        "cid": "panel_page_0001_0001",
                        "type": "panel",
                        "fields": {
                            "page_id": "page_0001",
                            "dialogue": [
                                {"id": "dlg_field"},
                                {"id": "dlgx_chr_0008_0001", "lettering": "burst"},
                            ],
                            "edges": [{"type": "speaks", "to": "dlg_edge"}],
                        },
                    },
                    {
                        "cid": "dlg_field",
                        "type": "dialogue",
                        "fields": {"text": "From the field.", "speaker": "Lyra"},
                    },
                    {
                        "cid": "dlg_edge",
                        "type": "dialogue",
                        "fields": {"text": "From the edge.", "speaker": "Kirya"},
                    },
                    {
                        "cid": "dlg_pointed",
                        "type": "dialogue",
                        "fields": {
                            "text": "I point at the panel.",
                            "speaker": "Bok",
                            "frame_id": "panel_page_0001_0001",
                        },
                    },
                    {
                        "cid": "dlg_graph",
                        "type": "dialogue",
                        "fields": {"text": "From the graph edge.", "speaker": "Mother"},
                    },
                    {
                        "cid": "dlgx_chr_0008_0001",
                        "type": "dlgx",
                        "fields": {"text": "Dad!", "speaker": "cast_lyra"},
                    },
                ],
                "edges": [
                    {
                        "from": "dlg_graph",
                        "to": "panel_page_0001_0001",
                        "type": "on",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    panels = open_story_atom_graph(tmp_path).panels()
    assert panels
    ids = set(panels[0].dialogue_ids)
    assert ids == {
        "dlg_field",
        "dlg_edge",
        "dlg_pointed",
        "dlg_graph",
        "dlgx_chr_0008_0001",
    }
