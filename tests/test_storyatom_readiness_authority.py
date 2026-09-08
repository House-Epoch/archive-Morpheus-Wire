from pipeline.storyatom.readiness import inspect_graph


def test_beats_compiled_compatibility_waits_for_picture_handoff() -> None:
    graph = {
        "nodes": [
            {"cid": "chr_0001"},
            {"cid": "cast_0001"},
            {"cid": "loc_0001"},
            {"cid": "beat_0001"},
            {"cid": "frame_0001"},
        ]
    }
    facts = inspect_graph(graph, scope="feature-length").as_facts()
    assert facts["script_authored"] is True
    assert facts["pictures_packaged"] is False
    assert facts["beats_compiled"] is False


def test_beats_compiled_compatibility_opens_with_picture_handoff() -> None:
    graph = {
        "nodes": [
            {"cid": "chr_0001"},
            {"cid": "cast_0001"},
            {"cid": "loc_0001"},
            {"cid": "beat_0001"},
            {"cid": "frame_0001"},
            {"cid": "image_frame_0001", "prompt": "frame"},
        ]
    }
    facts = inspect_graph(graph, scope="feature-length").as_facts()
    assert facts["script_authored"] is True
    assert facts["pictures_packaged"] is True
    assert facts["beats_compiled"] is True
