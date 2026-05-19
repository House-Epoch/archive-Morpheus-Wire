from __future__ import annotations

import json
from pathlib import Path

from pipeline.phase2_round_snapshot import build_round_graph_snapshot


def test_build_round_graph_snapshot_reads_bibles_and_frame_contracts(tmp_path: Path) -> None:
    bible_dir = tmp_path / "bible"
    bible_dir.mkdir(parents=True)
    (bible_dir / "bible_cast.json").write_text(
        json.dumps([{"cast_id": "cast_nova", "name": "Nova"}]),
        encoding="utf-8",
    )
    (bible_dir / "bible_props.json").write_text(
        json.dumps({"props": [{"prop_id": "prop_key", "name": "Key"}]}),
        encoding="utf-8",
    )
    creative_dir = tmp_path / "creative_output"
    creative_dir.mkdir()
    (creative_dir / "creative_output.md").write_text(
        "\n".join(
            [
                "///FRAME_CONTRACT: scene_id=scene_01 | local_frame=1",
                "| directing.movement_path: dolly forward",
                "| cast.cast_nova.pose: standing",
                "| prop.prop_key.status: held",
            ]
        ),
        encoding="utf-8",
    )

    snapshot = build_round_graph_snapshot(tmp_path)

    assert snapshot["cast"]["cast_nova"]["name"] == "Nova"
    assert snapshot["props"]["prop_key"]["name"] == "Key"
    assert snapshot["frame_order"] == ["f_001"]
    frame = snapshot["frames"]["f_001"]
    assert frame["scene_id"] == "scene_01"
    assert frame["directing"]["movement_path"] == "dolly forward"
    assert frame["cast_visible"] == [
        {"cast_id": "cast_nova", "frame_id": "f_001", "pose": "standing"}
    ]
    assert frame["prop_visible"] == [
        {"prop_id": "prop_key", "frame_id": "f_001", "status": "held"}
    ]
