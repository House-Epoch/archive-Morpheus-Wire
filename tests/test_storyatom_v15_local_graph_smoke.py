"""Smoke: real SA v1.5 project_graph → MW graph-v5 without inventing or renaming.

Uses the captured local wizard verify sandbox
(``tests/fixtures/storyatom_sandbox/v15_local_wizard``) so broken id rewrites,
empty event summaries, and missing scene/subloc wiring fail in CI.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.storyatom.translate import translate_stage1, write_graph
from pipeline.storyatom.v15_graph import load_project_graph

FIXTURE = (
    Path(__file__).resolve().parent / "fixtures" / "storyatom_sandbox" / "v15_local_wizard"
)


@pytest.fixture(autouse=True)
def _no_vendor_root_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_VENDORS_ROOT", raising=False)


def test_v15_local_graph_fixture_present() -> None:
    assert (FIXTURE / "graph" / "project_graph.json").is_file()
    assert (FIXTURE / "source" / "grid.json").is_file()
    payload = load_project_graph(FIXTURE)
    assert payload is not None
    assert payload.get("format") == "storyatom.graph/v1.5"
    assert len(payload.get("nodes") or []) >= 15


def test_translate_preserves_sa_machine_ids_and_prose() -> None:
    sa = load_project_graph(FIXTURE)
    assert sa is not None
    by_type: dict[str, list[dict]] = {}
    for node in sa.get("nodes") or []:
        by_type.setdefault(str(node.get("type") or ""), []).append(node)

    graph = translate_stage1(
        FIXTURE,
        project_name="v1.5 wizard verify local",
        project_id="sw_lg_v15_wizard_verify_local_smoke",
        scope="short_story",
        creative_freedom="balanced",
        media_style="claymation",
        media_style_prefix="claymation, handcrafted stop-motion",
    )

    # --- machine ids from SA top-level cid, not rehydrated display names ---
    cast = by_type["cast"][0]
    assert graph.cast[0].cast_id == cast["cid"] == "cast_cartographer"
    assert graph.cast[0].name == (cast.get("fields") or {}).get("name") == "the cartographer"

    loc_cids = {n["cid"] for n in by_type["loc"]}
    mw_loc_ids = {loc.location_id for loc in graph.locations}
    assert loc_cids == mw_loc_ids == {"loc_harbour_town", "loc_starlit_corridor"}

    scene = by_type["scene"][0]
    assert graph.scenes[0].scene_id == scene["cid"] == "scene_0001"
    assert graph.scenes[0].title == (scene.get("fields") or {}).get("title")

    nar = by_type["nar"][0]
    assert graph.story.narratives[0].narrative_id == nar["cid"] == "nar_the_unmapped_gap"

    # --- prose not emptied ---
    premise = str((by_type["syn"][0].get("fields") or {}).get("premise") or "")
    assert premise
    assert graph.story.synopsis == premise or premise in graph.story.synopsis

    spine = str((nar.get("fields") or {}).get("spine") or "")
    assert spine
    assert spine in (graph.story.narratives[0].description or "")

    for loc in graph.locations:
        sa_loc = next(n for n in by_type["loc"] if n["cid"] == loc.location_id)
        sa_desc = str((sa_loc.get("fields") or {}).get("description") or "")
        assert sa_desc
        assert loc.description == sa_desc

    # --- cast role + station (shell summary) preserved ---
    fields = cast.get("fields") or {}
    assert graph.cast[0].role == fields.get("role") == "protagonist"
    assert graph.cast[0].description == fields.get("station")
    assert "cartographer" in (graph.cast[0].description or "").lower()
    color = fields.get("color") or {}
    assert graph.cast[0].phenotype.get("eyes") == color.get("eyes")
    assert graph.ages
    age = graph.ages[0]
    assert age.source_age_id == "age_cartographer_adult"
    assert age.cast_id == "cast_cartographer"
    assert "build" in age.physiological
    assert "ink stains" in age.physiological.get("marks", "")

    # --- events carry SA content; scenes cite them ---
    event_ids = {e.event_id for e in graph.events}
    assert "evt_chr_0001" in event_ids
    assert "evt_ke_door_opened" in event_ids
    for event in graph.events:
        assert event.summary.strip(), f"empty summary for {event.event_id}"

    scene_mw = graph.scenes[0]
    assert "evt_chr_0001" in scene_mw.event_ids
    assert scene_mw.cast_ids == ["cast_cartographer"]
    assert "loc_harbour_town" in scene_mw.location_ids
    assert scene_mw.narrative_id == "nar_the_unmapped_gap"

    # --- sublocation survives with machine id + parent ---
    assert graph.sublocations
    sub = graph.sublocations[0]
    assert sub.location_id == "subloc_harbour_town_blue_door_wall"
    assert sub.parent_location_id == "loc_harbour_town"
    assert "blue door" in (sub.name or "").lower() or "blue door" in (sub.description or "").lower()

    # --- location descriptions not truncated to empty ---
    harbour = next(l for l in graph.locations if l.location_id == "loc_harbour_town")
    assert "blue door" in harbour.description.lower()
    assert len(harbour.description) > 100


def test_write_graph_roundtrip_validates(tmp_path: Path) -> None:
    graph = translate_stage1(
        FIXTURE,
        project_name="v1.5 wizard verify local",
        project_id="sw_lg_v15_wizard_verify_local_smoke",
        scope="short_story",
        creative_freedom="balanced",
        media_style="claymation",
        media_style_prefix="claymation",
    )
    path = write_graph(tmp_path, graph)
    assert path.is_file()
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 5
    assert payload["cast"][0]["cast_id"] == "cast_cartographer"
    assert payload["scenes"][0]["scene_id"] == "scene_0001"
    assert payload["scenes"][0]["event_ids"]
    assert payload["locations"]
    assert payload["sublocations"]
