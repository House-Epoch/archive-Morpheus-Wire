"""O2: deterministic scene/beat/dialogue/census extract."""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.graph.extract import (
    det_extract_enabled,
    dialogue_inventory_count,
    extract_dialogue,
    parse_scenes,
    run_deterministic_extract,
    write_extract_proposal,
)


SCREENPLAY = """\
INT. HARBOR CUSTOMS DESK - NIGHT

Fog presses the windows. LIN slides a leather ledger into an iron safe.

LIN
They will ask for the books.

She locks the safe as the foghorn moans.

EXT. HARBOR QUAY - NIGHT

INSPECTOR BRANT climbs the wet stone steps.

BRANT
Open the books, clerk.

LIN
The tide already took them.
"""

FREEFORM = """\
Mei walked into the flower shop at dawn. The paper lanterns were still lit.

"You are early," said the shopkeeper, wiping the counter.

Mei set a coin on the wood. "I need white peonies before the ceremony."

Outside, rain began to needle the street.
"""


def test_det_extract_flag_defaults_off(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_DET_EXTRACT", raising=False)
    assert det_extract_enabled() is False


def test_screenplay_scenes_nonempty() -> None:
    scenes = parse_scenes(SCREENPLAY)
    assert len(scenes) >= 2
    assert scenes[0]["source_format"] == "screenplay"
    assert scenes[0].get("location_name")
    assert scenes[0].get("int_ext") in {"INT", "EXT", "INT/EXT", ""}
    # Boundaries non-empty
    for scene in scenes:
        assert scene["source_span"].strip()
        assert scene["char_end"] > scene["char_start"] or scene["source_span"]


def test_screenplay_dialogue_inventory() -> None:
    inv = dialogue_inventory_count(SCREENPLAY)
    # Source has 3 spoken turns (LIN, BRANT, LIN)
    assert inv >= 3
    proposal = run_deterministic_extract(SCREENPLAY)
    assert proposal["counts"]["dialogue"] >= 3
    assert proposal["counts"]["scenes"] >= 2
    assert proposal["counts"]["beats"] >= 1
    # Dialogue count from extract ≥ inventory
    assert proposal["counts"]["dialogue"] >= inv


def test_freeform_scenes_and_dialogue() -> None:
    proposal = run_deterministic_extract(FREEFORM)
    assert proposal["counts"]["scenes"] >= 1
    assert proposal["counts"]["dialogue"] >= 2
    speakers = {d.get("speaker", "").lower() for d in proposal["dialogue"]}
    # At least one named speaker resolved
    assert any("mei" in s or "shopkeeper" in s for s in speakers if s)


def test_census_candidates_have_stable_ids() -> None:
    proposal = run_deterministic_extract(SCREENPLAY)
    candidates = proposal["candidates"]
    assert candidates
    ids = [c["id"] for c in candidates]
    assert len(ids) == len(set(ids))
    kinds = {c["kind_guess"] for c in candidates}
    assert "cast" in kinds or "location" in kinds
    for c in candidates:
        assert c["id"].startswith(("cast_", "loc_", "prop_"))
        assert 0.0 <= float(c["confidence"]) <= 1.0
        assert isinstance(c.get("evidence"), list)


def test_write_extract_proposal(tmp_path: Path) -> None:
    path = write_extract_proposal(tmp_path, SCREENPLAY)
    assert path.exists()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["counts"]["scenes"] >= 2
    assert data["generator"] == "pipeline.graph.extract.o2"


def test_dialogue_extract_screenplay_cues() -> None:
    lines = extract_dialogue(SCREENPLAY)
    texts = " ".join(d["line"].lower() for d in lines)
    assert "books" in texts or "tide" in texts
