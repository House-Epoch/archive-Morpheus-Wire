"""Executable northstar for the post-#50 handoff alignment pass.

These tests intentionally pin architecture boundaries that drifted while the
individual PRs were landing. They should become green by correcting the machine
implementation, not by weakening the assertions.
"""
from __future__ import annotations

import json
from pathlib import Path

from storyatom import canon
from storyatom.waves.spec import AGENTS


def test_movement_does_not_reread_raw_choreography() -> None:
    movement = AGENTS["movement_action_agent"]
    assert "cho_" not in movement.load_bearing
    assert "chr_" in movement.load_bearing
    assert "arc_" in movement.load_bearing


def test_choreography_can_see_source_established_noncast_bodies() -> None:
    choreography = AGENTS["choreography_agent"]
    assert "xtr_" in choreography.load_bearing
    assert "crd_" in choreography.load_bearing
    assert "chr_" not in choreography.load_bearing


def test_noncast_body_namespaces_are_declared_before_chrono() -> None:
    xtr = canon.NAMESPACES["xtr_"]
    crd = canon.NAMESPACES["crd_"]
    assert float(xtr.wave) < 3.0
    assert float(crd.wave) < 3.0


def test_arc_canon_metadata_matches_execution_wave() -> None:
    arc = canon.NAMESPACES["arc_"]
    assert arc.wave == AGENTS["arc_agent"].wave == "3.4"


def test_page_schema_uses_current_agent_envelope() -> None:
    root = Path(__file__).resolve().parents[1]
    schema = json.loads(
        (root / "schemas" / "pages.schema.json").read_text(encoding="utf-8")
    )
    assert {"nodes", "has_more"}.issubset(schema["required"])
    page = schema["properties"]["nodes"]["items"]
    assert {"cid", "number", "tiling", "panel_budget"}.issubset(page["required"])
