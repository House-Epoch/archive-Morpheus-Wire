"""Wave ≤3.5 variants and the dialogue roster reach story_context.json."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from pipeline.directing.story_context import (
    StoryContext,
    _extract_dialogue_roster,
    _extract_variants,
    extract_story_context,
    load_story_context,
)


def _make_store(project_dir: Path) -> None:
    store_dir = project_dir / "story_atom" / "proj_test"
    store_dir.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(store_dir / "store.db")
    try:
        con.execute("CREATE TABLE nodes (cid TEXT, type TEXT, fields TEXT, is_current INTEGER)")
        nodes = {
            "cast_courier": ("cast", {"name": "The Courier", "description": "A quiet fixer."}),
            "state_courier_wet": ("state", {"name": "rain-soaked", "cast_id": "cast_courier",
                                            "wardrobe": "soaked navy coat", "condition": "dripping",
                                            "applies": ["chr_0002", "chr_0001"]}),
            "state_trigger_rain": ("state_trigger", {"name": "rain starts", "cast_id": "cast_courier",
                                                     "trigger": "the storm breaks"}),
            "age_courier_teen": ("age", {"name": "teen", "cast_id": "cast_courier", "band": "teen",
                                         "face": "softer jaw", "applies": []}),
            "prop_core": ("prop", {"name": "the AI voice core", "description": "A palm-sized sphere."}),
            "mode_core_active": ("mode", {"name": "active", "prop_id": "prop_core",
                                          "appearance": "glowing seams", "applies": ["chr_0002"]}),
            "loc_market": ("loc", {"name": "the night market", "description": "Lanterns and rain."}),
            "subloc_market_stall": ("subloc", {"name": "the voice stall", "loc_id": "loc_market",
                                               "description": "A tarped stall.", "applies": ["chr_0001"]}),
            "dlg_0001": ("dlg", {"text": "Keep your voice down.", "speaker": "cast_courier",
                                 "speaker_display": "The Courier", "delivery": "low, urgent",
                                 "on_screen": True}),
            "chr_0001": ("chr", {"line": "The courier crosses the market.",
                                 "participants": ["cast_courier", "loc_market"], "dialogue": []}),
            "chr_0002": ("chr", {"line": "The courier unlatches the jig.",
                                 "participants": ["cast_courier", "prop_core"],
                                 "dialogue": ["dlg_0001"]}),
        }
        for cid, (node_type, fields) in nodes.items():
            con.execute("INSERT INTO nodes VALUES (?, ?, ?, 1)", (cid, node_type, json.dumps(fields)))
        con.commit()
    finally:
        con.close()


def test_extract_variants_classifies_and_owns(tmp_path: Path) -> None:
    _make_store(tmp_path)
    variants = _extract_variants(tmp_path)
    assert set(variants) == {"state_courier_wet", "state_trigger_rain", "age_courier_teen",
                             "mode_core_active", "subloc_market_stall"}
    wet = variants["state_courier_wet"]
    assert wet["kind"] == "wardrobe_state" and wet["owner"] == "cast_courier"
    assert wet["wardrobe"] == "soaked navy coat"
    assert wet["applies"] == ["chr_0001", "chr_0002"]  # sorted
    # state_trigger_ must not be read as a wardrobe state.
    assert variants["state_trigger_rain"]["kind"] == "state_trigger"
    assert variants["mode_core_active"]["owner"] == "prop_core"
    assert variants["subloc_market_stall"]["kind"] == "sublocation"


def test_dialogue_roster_carries_delivery_and_moments(tmp_path: Path) -> None:
    _make_store(tmp_path)
    events = [{"cid": "chr_0002", "dialogue": [{"id": "dlg_0001"}]}]
    roster = _extract_dialogue_roster(tmp_path, events)
    assert len(roster) == 1
    line = roster[0]
    assert line["cid"] == "dlg_0001" and line["speaker_name"] == "The Courier"
    assert line["delivery"] == "low, urgent" and line["on_screen"] is True
    assert line["moments"] == ["chr_0002"]


def test_extract_story_context_writes_variants_and_dialogue(tmp_path: Path) -> None:
    _make_store(tmp_path)
    (tmp_path / "project.json").write_text(json.dumps({"id": "proj_test", "name": "Wire Test"}),
                                           encoding="utf-8")
    context = extract_story_context(tmp_path)
    assert context.variants["state_courier_wet"]["owner"] == "cast_courier"
    assert context.dialogue and context.dialogue[0]["text"] == "Keep your voice down."
    # The cache round-trips both fields.
    cached = load_story_context(tmp_path)
    assert cached.variants.keys() == context.variants.keys()
    assert [d["cid"] for d in cached.dialogue] == [d["cid"] for d in context.dialogue]


def test_story_context_from_dict_tolerates_older_cache() -> None:
    old = {"project_id": "p", "name": "n", "scope": "film", "cast": {}, "events": []}
    context = StoryContext.from_dict(old)
    assert context.variants == {} and context.dialogue == []
