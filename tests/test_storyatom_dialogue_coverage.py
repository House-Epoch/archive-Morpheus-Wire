"""Every authored spoken line is either attached, owned, or named as lost.

Live 2026-09-01 (Reliability Proof 0901): six performable lines, seven frames,
seven clips, and the film spoke two of them. The frame budget dropped the
chronicle events carrying the other four, nothing carried the lines, and the
vendor's hop count reported nothing. This module is the mechanical read that
names the loss at the script and video gates.
"""

from __future__ import annotations

from pipeline.storyatom.dialogue_coverage import coverage_from_graph, spoken_lines


def _dlg(cid: str, speaker: str, line: str, row: int, mode: str = "quoted") -> dict:
    return {
        "cid": cid,
        "type": "dlg",
        "fields": {"cid": cid, "speaker": speaker, "line": line, "extent": [row, row], "mode": mode},
    }


def _spk(parent: str, speaker: str, text: str, index: int = 1, count: int = 1) -> dict:
    cid = f"spk_{parent}_{index:04d}"
    return {
        "cid": cid,
        "type": "speech_tag",
        "fields": {
            "parent": parent,
            "speaker": speaker,
            "text": text,
            "chunk_index": index,
            "chunk_count": count,
        },
    }


def _evt(cid: str, dialogue: list[str]) -> dict:
    return {"cid": cid, "type": "evt", "fields": {"cid": cid, "dialogue": dialogue}}


def _frame(cid: str, evt_id: str, dialogue: list[str]) -> dict:
    return {
        "cid": cid,
        "type": "frame",
        "fields": {"cid": cid, "evt_id": evt_id, "dialogue": dialogue, "container_id": "scene_0001"},
    }


def _clip(clip_id: str, dialogue_ids: list[str], extension_ids: list[str] = ()) -> dict:
    return {
        "package_kind": "clip",
        "clip_id": clip_id,
        "acting": {"dialogue": [{"dialogue_id": cid} for cid in dialogue_ids]},
        "extension": {"dialogue": [{"dialogue_id": cid} for cid in extension_ids]},
    }


PIER = [
    _dlg("dlg_0001", "cast_teo", "They say the ferry turned back at the point.", 14),
    _dlg("dlg_0002", "cast_mara", "Then it will come around. It always comes around.", 16),
    _dlg("dlg_0003", "cast_teo", "Not in this fog.", 18),
    _dlg("dlg_0004", "cast_mara", "The fog is why I brought the lantern.", 20),
    _spk("dlg_0001", "cast_teo", "They say the ferry turned back at the point."),
    _spk("dlg_0002", "cast_mara", "Then it will come around. It always comes around."),
    _spk("dlg_0003", "cast_teo", "Not in this fog."),
    _spk("dlg_0004", "cast_mara", "The fog is why I brought the lantern."),
    _evt("evt_0001", []),
    _evt("evt_0002", ["spk_dlg_0001_0001"]),
    _evt("evt_0003", ["spk_dlg_0004_0001"]),
    _frame("frame_scene_0001_0001", "evt_0001", []),
    _frame("frame_scene_0001_0002", "evt_0002", ["spk_dlg_0001_0001"]),
    _frame("frame_scene_0001_0003", "evt_0003", []),
]


def test_spoken_lines_are_the_performable_chunks_in_source_order() -> None:
    lines = spoken_lines(PIER)
    assert [line.line_id for line in lines] == [
        "spk_dlg_0001_0001",
        "spk_dlg_0002_0001",
        "spk_dlg_0003_0001",
        "spk_dlg_0004_0001",
    ]
    assert lines[1].speaker == "cast_mara"
    assert lines[1].text.startswith("Then it will come around")


def test_a_frame_delivers_its_own_field_and_its_events_field() -> None:
    coverage = coverage_from_graph(PIER)
    # frame 2 names the tag itself; frame 3 only depicts the event that carries it.
    assert coverage.attached_to_frames == {"spk_dlg_0001_0001", "spk_dlg_0004_0001"}
    assert coverage.frame_by_line["spk_dlg_0004_0001"] == "frame_scene_0001_0003"
    report = coverage.as_report()
    assert report["stage"] == "frames"
    assert (report["authored"], report["spoken"], report["lost"]) == (4, 2, 2)
    assert [row["id"] for row in report["missing"]] == ["spk_dlg_0002_0001", "spk_dlg_0003_0001"]
    assert report["losses"][0].startswith('lost: cast_mara: "Then it will come around')


def test_clip_ownership_is_the_final_word_once_packaged() -> None:
    clips = [
        _clip("clip_scene_0001_0001", []),
        _clip("clip_scene_0001_0002", ["spk_dlg_0001_0001"], extension_ids=["spk_dlg_0002_0001"]),
        _clip("clip_scene_0001_0003", ["spk_dlg_0004_0001"]),
    ]
    coverage = coverage_from_graph(PIER, clip_packages=clips)
    report = coverage.as_report()
    assert report["stage"] == "clips"
    assert (report["authored"], report["spoken"], report["lost"]) == (4, 3, 1)
    assert [row["id"] for row in report["missing"]] == ["spk_dlg_0003_0001"]
    # dlg_0002 reached no picture but a clip carries it off-screen: reported, not lost.
    assert [row["id"] for row in report["carried"]] == ["spk_dlg_0002_0001"]
    assert report["carried"][0]["clipId"] == "clip_scene_0001_0002"
    assert report["clipByLine"]["spk_dlg_0001_0001"] == "clip_scene_0001_0002"


def test_reported_speech_and_reworded_lines_follow_the_vendor_projection() -> None:
    nodes = [
        _dlg("dlg_0001", "cast_a", "She asks him to go and look.", 3, mode="indirect"),
        _spk("dlg_0001", "cast_a", "She asks him to go and look."),
        {
            "cid": "dlgx_chr_0001_0001",
            "type": "dialogue",
            "fields": {"speaker": "cast_a", "mode": "spoken", "text": "Go and look.", "rewords": "dlg_0001", "seq": 1},
        },
        _dlg("dlg_0002", "", "Somebody shouted.", 5),
        _frame("frame_scene_0001_0001", "evt_missing", ["dlgx_chr_0001_0001"]),
    ]
    lines = spoken_lines(nodes)
    # The indirect report is superseded by the authored line; the speakerless
    # line is not performable and is not counted as lost.
    assert [line.line_id for line in lines] == ["dlgx_chr_0001_0001"]
    coverage = coverage_from_graph(nodes)
    assert coverage.as_report()["lost"] == 0


def _chr(cid: str, lane: str, seq: int, dialogue: list[str]) -> dict:
    return {"cid": cid, "type": "chrono", "fields": {"cid": cid, "lane": lane, "lane_seq": seq, "dialogue": dialogue}}


def test_the_script_gate_names_the_lines_a_scene_span_will_carry_into_clips() -> None:
    # chronicle 1..8 in one lane; lines on 3,4,5,6 and one on 8; the scene
    # wraps 1,3,6 and pictures deliver only the lines on 3 and 6.
    nodes = [
        *PIER,
        *[_chr(f"chr_{n:04d}", "lane_1", n, []) for n in (1, 2, 7)],
        _chr("chr_0003", "lane_1", 3, ["spk_dlg_0001_0001"]),
        _chr("chr_0004", "lane_1", 4, ["spk_dlg_0002_0001"]),
        _chr("chr_0005", "lane_1", 5, ["spk_dlg_0003_0001"]),
        _chr("chr_0006", "lane_1", 6, ["spk_dlg_0004_0001"]),
        _chr("chr_0008", "lane_1", 8, ["spk_dlg_0005_0001"]),
        _dlg("dlg_0005", "cast_teo", "Hold the lantern up.", 22),
        _spk("dlg_0005", "cast_teo", "Hold the lantern up."),
        {"cid": "scene_0001", "type": "scene", "fields": {"cid": "scene_0001", "events": ["chr_0001", "chr_0003", "chr_0006"]}},
    ]
    report = coverage_from_graph(nodes).as_report()
    assert report["stage"] == "frames"
    # 5 authored: 2 on frames, 3 unpictured but inside the scene's span (4, 5,
    # and the unwrapped run after 6 that reaches 8) -> carried, none lost.
    assert (report["authored"], report["spoken"], report["lost"]) == (5, 2, 0)
    assert [row["id"] for row in report["carried"]] == ["spk_dlg_0002_0001", "spk_dlg_0003_0001", "spk_dlg_0005_0001"]
    assert report["carried"][0]["sceneId"] == "scene_0001"
    assert report["missing"] == []


def test_a_line_on_an_event_no_scene_span_reaches_is_still_lost() -> None:
    # two scenes in one lane; the unwrapped event between them belongs to the
    # first scene's forward run, but an event in a lane no scene wraps is lost.
    nodes = [
        *PIER,
        _chr("chr_0003", "lane_1", 3, ["spk_dlg_0001_0001"]),
        _chr("chr_0006", "lane_1", 6, ["spk_dlg_0004_0001"]),
        _chr("chr_0101", "lane_2", 1, ["spk_dlg_0002_0001"]),
        _chr("chr_0102", "lane_2", 2, ["spk_dlg_0003_0001"]),
        {"cid": "scene_0001", "type": "scene", "fields": {"cid": "scene_0001", "events": ["chr_0003", "chr_0006"]}},
    ]
    report = coverage_from_graph(nodes).as_report()
    assert (report["authored"], report["spoken"], report["lost"]) == (4, 2, 2)
    assert [row["id"] for row in report["missing"]] == ["spk_dlg_0002_0001", "spk_dlg_0003_0001"]
    assert report["carried"] == []


def test_a_project_without_lines_reports_nothing_to_lose() -> None:
    coverage = coverage_from_graph([_frame("frame_scene_0001_0001", "evt_0001", [])])
    assert coverage.authored == 0
    assert coverage.as_report()["lost"] == 0


def test_an_authored_carried_list_leads_the_span_inference() -> None:
    # lane 2 is wrapped by no scene, so the lane walk cannot reach chr_0101;
    # the scene names it in carried_chr_ids and the line is carried, not lost.
    nodes = [
        *PIER,
        _chr("chr_0003", "lane_1", 3, ["spk_dlg_0001_0001"]),
        _chr("chr_0006", "lane_1", 6, ["spk_dlg_0004_0001"]),
        _chr("chr_0101", "lane_2", 1, ["spk_dlg_0002_0001"]),
        _chr("chr_0102", "lane_2", 2, ["spk_dlg_0003_0001"]),
        {"cid": "scene_0001", "type": "scene", "fields": {"cid": "scene_0001", "events": ["chr_0003", "chr_0006"], "carried_chr_ids": ["chr_0101"]}},
    ]
    report = coverage_from_graph(nodes).as_report()
    assert [row["id"] for row in report["carried"]] == ["spk_dlg_0002_0001"]
    assert report["carried"][0]["sceneId"] == "scene_0001"
    assert [row["id"] for row in report["missing"]] == ["spk_dlg_0003_0001"]
