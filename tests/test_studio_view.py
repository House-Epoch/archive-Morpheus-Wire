import json
from pathlib import Path

from pipeline.studio_view import studio_view


def test_studio_view_reads_world_moments_and_media_from_files(tmp_path: Path) -> None:
    root = tmp_path / "neon"
    (root / "story").mkdir(parents=True)
    (root / "project.json").write_text(json.dumps({"name": "Neon", "scope": "trailer", "media_style": "live_clear",
        "aspect_ratio": "16:9", "meta": {"conversation_context": {
            "premise": "A courier runs.", "synopsis": "A courier runs the night market.",
            "notes": "Wet streets. No guns.", "look": "live action, real life, sodium lamps",
            "agreed_duration_seconds": 20}}}))
    (root / "story_context.json").write_text(json.dumps({
        "project_id": "p", "name": "Neon", "scope": "trailer", "media_style": "live_clear", "aspect_ratio": "16:9",
        "cast": {"cast_a": {"cid": "cast_a", "name": "The Courier"}},
        "locations": {"loc_market": {"cid": "loc_market", "name": "the market"}}, "props": {},
        "events": [{"cid": "chr_0001", "seq": 1, "line": "cast_a runs through subloc_market_stall", "cast_ids": ["cast_a"],
                    "participants": ["cast_a", "subloc_market_stall"], "dialogue": [{"speaker_name": "The Courier", "text": "Go."}]},
                   {"cid": "chr_0002", "seq": 2, "line": "cast_a hides", "cast_ids": ["cast_a"]}],
    }))
    (root / "story" / "cut.json").write_text(json.dumps({"moments": ["chr_0001"]}))
    for rel in ("cast/composites/cast_a_ref.png", "frames/composed/frame_0001_chr_0001.png"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(b"png")

    view = studio_view(root)
    assert view["brief"]["premise"] == "A courier runs." and view["brief"]["durationSec"] == 20
    assert view["brief"]["synopsis"] == "A courier runs the night market."
    assert view["brief"]["notes"] == "Wet streets. No guns."
    assert view["brief"]["look"] == "live action, real life, sodium lamps"
    assert view["cast"][0]["imageUrl"].startswith("/api/projects/neon/file/cast/composites/cast_a_ref.png?v=")
    assert view["cast"][0]["moments"] == [1, 2]
    assert view["locations"][0]["imageUrl"] is None
    first, second = view["moments"]
    assert first["inCut"] and not second["inCut"]
    assert first["line"] == "The Courier runs through market stall"
    assert first["locationIds"] == ["loc_market"] and first["frameUrl"] and first["clipUrl"] is None
    assert first["dialogue"] == [{"speaker": "The Courier", "text": "Go."}]
    assert view["finalCut"] is None and view["audio"] == []
