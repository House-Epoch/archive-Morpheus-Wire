"""Outline and scripts packets are consumed, not reconstructed."""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.storyatom.presentation import (
    OUTLINE_FORMAT,
    SCRIPTS_FORMAT,
    load_outline_package,
    load_scripts_package,
    overlay_outline_sockets,
    packet_snapshot,
)


def _sandbox(tmp_path: Path) -> Path:
    sandbox = tmp_path / "story_atom" / "proj"
    graph = sandbox / "graph"
    graph.mkdir(parents=True)
    (graph / "project_graph.json").write_text("{}", encoding="utf-8")
    return sandbox


def test_outline_package_feeds_outline_sockets(tmp_path: Path) -> None:
    sandbox = _sandbox(tmp_path)
    (sandbox / "graph" / "outline_package.json").write_text(
        json.dumps(
            {
                "format": OUTLINE_FORMAT,
                "wave": "3.5",
                "synopsis": [
                    {
                        "cid": "syn_main",
                        "strings": {
                            "premise": "Mei keeps the ledger.",
                            "follows": "Mei",
                            "turns_on": "The bell.",
                        },
                    }
                ],
                "arcs": [],
                "events": [],
                "text": "#synopsis\tsyn_main\npremise\tMei keeps the ledger.\n",
            }
        ),
        encoding="utf-8",
    )

    packet = load_outline_package(tmp_path)
    assert packet is not None
    assert packet.format == OUTLINE_FORMAT
    assert packet.wave == "3.5"
    overlay = overlay_outline_sockets(
        {"surface": "outline", "values": {}, "labels": {}, "unresolved": ["outline.synopsis.premise"], "ready": False},
        packet,
    )
    assert overlay["source"] == "outline_package"
    assert overlay["values"]["outline.synopsis.premise"] == "Mei keeps the ledger."
    assert overlay["values"]["outline.synopsis.follows"] == "Mei"
    assert "outline.synopsis.premise" not in overlay["unresolved"]
    snap = packet_snapshot(packet)
    assert snap is not None
    assert "Mei keeps the ledger." in snap["text"]


def test_scripts_package_is_the_frames_gate_text(tmp_path: Path) -> None:
    sandbox = _sandbox(tmp_path)
    (sandbox / "graph" / "scripts_package.json").write_text(
        json.dumps(
            {
                "format": SCRIPTS_FORMAT,
                "wave": "7",
                "containers": [
                    {
                        "cid": "scene_0001",
                        "kind": "scene",
                        "frames": [
                            {
                                "cid": "frame_scene_0001_0001",
                                "gaps": [{"cid": "xtr_xiao_hong", "what": "extra edged here is not in the store"}],
                            }
                        ],
                        "gaps": [],
                    }
                ],
                "orphans": [],
                "text": "#scene\tscene_0001\n#frame\tframe_scene_0001_0001\n",
            }
        ),
        encoding="utf-8",
    )

    packet = load_scripts_package(tmp_path)
    assert packet is not None
    assert packet.wave == "7"
    snap = packet_snapshot(packet)
    assert snap is not None
    assert snap["text"].startswith("#scene")
    assert snap["gaps"][0]["cid"] == "xtr_xiao_hong"


def test_missing_packets_are_none(tmp_path: Path) -> None:
    _sandbox(tmp_path)
    assert load_outline_package(tmp_path) is None
    assert load_scripts_package(tmp_path) is None
    assert packet_snapshot(None) is None
