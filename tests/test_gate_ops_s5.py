"""S5 — beat-gate typed ops + dirty footprint re-enrich."""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.graph.claim_builder import build_graph_from_claims
from pipeline.graph.field_enrichment import mock_field_completer, run_field_enrichment
from pipeline.graph.gate_ops import (
    add_beat,
    apply_gate_op,
    edit_beat_field,
    edit_entity,
    edit_spine,
    execute_dirty_reenrich,
    list_ops,
    remove_beat,
    reorder_beats,
    retag_beat_thread,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "claims"


def _graph():
    bible = json.loads((FIXTURES / "canned_bible.json").read_text(encoding="utf-8"))
    story = json.loads((FIXTURES / "canned_story.json").read_text(encoding="utf-8"))
    g = build_graph_from_claims(bible, story, project_id="s5_gate")
    run_field_enrichment(g, completer=mock_field_completer)
    return g


def test_list_ops_covers_redesign() -> None:
    ops = set(list_ops())
    for required in (
        "edit_beat_field",
        "edit_spine",
        "edit_thread",
        "retag_beat_thread",
        "add_beat",
        "remove_beat",
        "reorder_beats",
        "resize_frames",
        "edit_frame_bullet",
        "edit_entity",
        "add_entity",
        "raw_write",
    ):
        assert required in ops


def test_edit_beat_field_entry_exit_reprojects() -> None:
    g = _graph()
    before = list(g.story_projection_findings)
    r = edit_beat_field(g, "beat_002", "entry_state", "completely unrelated moonlight picnic")
    assert r.ok
    assert r.reproject
    assert "beat_002" in r.dirty_beats
    # findings may change
    assert g.beats["beat_002"].entry_state.startswith("completely unrelated")


def test_add_remove_beat_footprint() -> None:
    g = _graph()
    order_before = list(g.beat_order)
    r = add_beat(
        g,
        "beat_001",
        {"title": "Middle", "what_happens": "A connective beat.", "cast_present": ["cast_lin"]},
    )
    assert r.ok
    new_id = r.details["beatId"]
    assert new_id in g.beats
    assert g.beat_order.index(new_id) == order_before.index("beat_001") + 1
    # neighbor dirty
    assert "beat_001" in r.dirty_beats or new_id in r.dirty_beats
    # presence rebuilt
    assert any(
        p["beat_id"] == new_id and p["entity_id"] == "cast_lin"
        for p in g.beat_entity_presence
    )
    n_frames = len(g.frames)
    r2 = remove_beat(g, new_id)
    assert r2.ok
    assert new_id not in g.beats
    assert len(g.frames) < n_frames


def test_edit_entity_dirties_enrichment_only() -> None:
    g = _graph()
    r = edit_entity(g, "cast_lin", "display_name", "Lin the Clerk")
    assert r.ok
    assert r.dirty_ledger_keys
    assert all(k.startswith("cast.cast_lin") for k in r.dirty_ledger_keys)
    for k in r.dirty_ledger_keys:
        assert g.enrichment_ledger.get(k) == "dirty"


def test_reenrich_call_count_matches_footprint() -> None:
    g = _graph()
    edit_entity(g, "cast_lin", "age", "late 30s")
    dirty = {k for k, v in g.enrichment_ledger.items() if v == "dirty"}
    assert dirty

    calls: list[str] = []

    def counting(prompt: str, *, field_key: str, job) -> str:
        calls.append(field_key)
        return f"patched {field_key}"

    result = execute_dirty_reenrich(g, completer=counting, only_dirty=True)
    # Completer should only see footprint-related jobs (cast lin summary etc.)
    assert calls, result
    assert all("cast_lin" in c or c.startswith("cast.") for c in calls)
    # No world re-enrich if world was filled and not dirty
    assert not any(c.startswith("world.") for c in calls), calls
    assert result["metrics"]["attempted"] == len(calls)
    assert result["metrics"]["attempted"] <= len(dirty) + 2  # summary aliases


def test_edit_spine_arc_flags_reconcile() -> None:
    g = _graph()
    r = edit_spine(g, "arc", ["One", "Two", "Three", "Four"])
    assert r.ok
    assert r.reproject
    assert g.claim_meta.get("arc_position_reconcile") is True
    assert len(g.story_spine.arc) == 4


def test_retag_thread_reprojects() -> None:
    g = _graph()
    # Remove main tags from beat_002 then retag
    for th in g.narrative_threads:
        if th.get("is_main_plot"):
            th["beat_tags"] = [t for t in th.get("beat_tags") or [] if t.get("beat_id") != "beat_002"]
    r = retag_beat_thread(g, "beat_002", "thread_main", intensity=0.95)
    assert r.ok
    assert r.reproject
    main = next(t for t in g.narrative_threads if t.get("thread_id") == "thread_main")
    assert any(t.get("beat_id") == "beat_002" for t in main.get("beat_tags") or [])


def test_reorder_beats() -> None:
    g = _graph()
    rev = list(reversed(g.beat_order))
    r = reorder_beats(g, rev)
    assert r.ok
    assert g.beat_order == rev


def test_apply_gate_op_dispatch() -> None:
    g = _graph()
    r = apply_gate_op(
        g,
        "edit_beat_field",
        beat_id="beat_001",
        field="title",
        value="New title",
    )
    assert r.ok
    assert g.beats["beat_001"].title == "New title"


def test_scripted_add_remove_only_dirties_declared_footprint() -> None:
    """S5 confirm: add/remove only dirties declared neighbor footprint (not all entities)."""
    g = _graph()
    # Snapshot entity ledger (should stay filled)
    entity_filled = {
        k: v
        for k, v in g.enrichment_ledger.items()
        if v == "filled" and (k.startswith("cast.") or k.startswith("loc.") or k.startswith("prop.") or k.startswith("world."))
    }
    r = add_beat(g, "beat_001", {"title": "Insert"})
    assert r.ok
    # add_beat does not mark entity enrichment dirty
    assert not r.dirty_ledger_keys
    for k, v in entity_filled.items():
        assert g.enrichment_ledger.get(k) == v
