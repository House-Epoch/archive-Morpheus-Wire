import json

import pytest

from pipeline.llm.xai_client import _parse_json_response


def test_parse_json_response_recovers_top_level_object_after_preamble() -> None:
    payload = _parse_json_response('reasoning text\n{"ok": true}', context="unit")
    assert payload == {"ok": True}


def test_parse_json_response_repairs_the_full_malformed_wrapper() -> None:
    raw = (
        '{"source_line_count":10,"scene_count":1,"arc_notes":"x","scenes":'
        '[{"scene_number":1,"title":"Opening"}]'
    )

    assert _parse_json_response(raw, context="scene_map") == {
        "source_line_count": 10,
        "scene_count": 1,
        "arc_notes": "x",
        "scenes": [{"scene_number": 1, "title": "Opening"}],
    }
