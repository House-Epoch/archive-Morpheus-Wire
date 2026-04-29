from __future__ import annotations

import json
from pathlib import Path

from graph.bible_builder import build_bible


SKELETON = """\
#### A. Story Foundation

- **Story premise** — Mei finds a letter that reopens a buried betrayal.
- **Arc summary** — Mei starts guarded, follows the evidence through the library, and ends ready to confront the person who hid the letter.
- **Thematic through-lines** — Trust must be rebuilt from physical evidence.
- **Thematic through-lines** — Archives preserve emotional debts as much as facts.

///CAST: id=cast_mei | name=Mei Tan | age=early 30s | gender=woman | build=lean | hair=black bob | clothing=gray coat | personality=guarded, precise | role=protagonist | arc=learns to trust
///LOCATION: id=loc_library | name=Old Library | type=interior | atmosphere=dusty and tense | material_palette=oak, brass | architecture=arched stacks | description=Tall shelves cut the light into narrow bars.
///LOCATION_DIR: id=loc_library | direction=east | features=large bookshelf, reading tables | depth=deep aisles
///PROP: id=prop_letter | name=Sealed Letter | description=cream paper with a red wax seal | significance=reveals the betrayal | associated_cast=cast_mei | materials=paper, wax
///SCENE: id=scene_01 | title=The Letter | location=loc_library | time_of_day=night | cast=cast_mei | props=prop_letter | mood=tense | pacing=slow
Mei finds the letter between two ledgers.
"""


def test_build_bible_writes_structured_artifacts(tmp_path: Path) -> None:
    project_dir = tmp_path
    creative_dir = project_dir / "creative_output"
    creative_dir.mkdir()
    (creative_dir / "outline_skeleton.md").write_text(SKELETON, encoding="utf-8")

    written = build_bible(project_dir)

    assert set(written) == {"cast", "locations", "props", "summary"}
    cast = json.loads((project_dir / "bible" / "bible_cast.json").read_text(encoding="utf-8"))
    locations = json.loads((project_dir / "bible" / "bible_locations.json").read_text(encoding="utf-8"))
    props = json.loads((project_dir / "bible" / "bible_props.json").read_text(encoding="utf-8"))
    summary = json.loads((project_dir / "bible" / "bible_summary.json").read_text(encoding="utf-8"))

    assert cast["cast"][0]["cast_id"] == "cast_mei"
    assert locations["locations"][0]["location_id"] == "loc_library"
    assert locations["locations"][0]["directions"]["east"]["key_features"] == ["large bookshelf", "reading tables"]
    assert props["props"][0]["prop_id"] == "prop_letter"
    assert summary["entity_counts"] == {"cast": 1, "locations": 1, "props": 1}
    assert "Mei finds a letter" in summary["story_premise"]
    assert "starts guarded" in summary["arc_summary"]
    assert summary["thematic_through_lines"] == [
        "Trust must be rebuilt from physical evidence.",
        "Archives preserve emotional debts as much as facts.",
    ]
