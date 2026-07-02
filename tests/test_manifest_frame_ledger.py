"""Beat-scoped skeleton ledger for the Phase-1 frame waves (B3).

`manifest_skeleton_beat_ledger` projects the full skeleton marker down to the
TARGET beat's entities (kept full) plus id-resolvable stubs for everything
else, so per-beat frame calls stop re-sending the entire skeleton N+ times.
`_frame_ledger_skeleton_text` is the phase-1 wiring behind
MORPHEUSWIRE_MANIFEST_FRAME_LEDGER (scoped default | full legacy).
"""

from __future__ import annotations

import pytest

from pipeline import manifest_language
from pipeline.phases import phase_1_outline


# Synthetic skeleton: 3 cast (alice has 2 ages / 3 states), 2 locations (the
# harbor has 2 sublocations + a landmark), 2 props (with states), 3 beats
# referencing subsets, one unknown section, and deliberate malformed lines in
# a kept-full block (alice) and a reduced block (carol).
SKELETON = "\n".join(
    [
        "///Project",
        "/:id=project_ledger_test",
        "/:title=Ledger Test",
        "/:media_style=live_clear",
        "///World",
        "/:era=age of sail",
        "/:description=A stormy harbor city of lamplit piers, tar-black hulls, and gull-swept market squares.",
        "/:visuals=wet cobblestones, brass lanterns, rope coils, fog banks rolling off the breakwater",
        "//:Principles",
        "/:id=principle_realism",
        "/:description=Weather and tide obey real physics; no supernatural forces intervene.",
        "//:Species",
        "/:id=species_human",
        "/:anatomy=ordinary human anatomy",
        "///VisualDirection",
        "/:media_style=live_clear",
        "/:style_prefix=grounded maritime cinematography with warm lantern keylight",
        "///Cast",
        "/:id=cast_alice",
        "/:name=Alice",
        "/:summary=harbor pilot who knows every shoal",
        "/:description=Alice reads the water like a ledger and trusts no chart she has not corrected herself.",
        "/:head::eyes=grey eyes ::hair=salt-bleached braid ::face=weathered focused face",
        "NOTE: keep alice exactly as drawn in the reference sketch",
        "//:Age",
        "/:parent_cast_id=cast_alice",
        "/:id=young",
        "/:summary=teenage deckhand years",
        "//:State",
        "/:parent_cast_id=cast_alice",
        "/:parent_age_id=young",
        "/:id=deckhand",
        "/:name=Deckhand",
        "/:summary=young Alice working the docks",
        "/:clothing::top=patched canvas smock ::bottom=rolled duck trousers ::footwear=bare feet ::condition=tar-stained",
        "//:State",
        "/:parent_cast_id=cast_alice",
        "/:parent_age_id=young",
        "/:id=festival",
        "/:name=Festival",
        "/:summary=young Alice at the lantern festival",
        "/:clothing::top=embroidered shawl ::bottom=linen skirt ::accessory=paper lantern ::condition=clean",
        "//:Age",
        "/:parent_cast_id=cast_alice",
        "/:id=adult",
        "/:summary=licensed harbor pilot",
        "//:State",
        "/:parent_cast_id=cast_alice",
        "/:parent_age_id=adult",
        "/:id=pilot_oilskins",
        "/:name=Pilot Oilskins",
        "/:summary=storm watch uniform",
        "/:clothing::top=red harbor coat ::bottom=oilskin trousers ::headwear=souwester hat ::condition=rain-slick",
        "///Cast",
        "/:id=cast_bob",
        "/:name=Bob",
        "/:summary=dockside lamplighter",
        "/:description=Bob trims every wick on the pier before the evening packet arrives.",
        "/:head::eyes=brown eyes ::hair=short grey crop ::face=soot-smudged friendly face",
        "//:Age",
        "/:parent_cast_id=cast_bob",
        "/:id=default",
        "/:summary=working years",
        "//:State",
        "/:parent_cast_id=cast_bob",
        "/:parent_age_id=default",
        "/:id=work_coat",
        "/:name=Work Coat",
        "/:summary=Bob on his lighting rounds",
        "/:clothing::top=waxed lamplighter coat ::bottom=wool trousers ::accessory=brass wick-trimmer ::condition=soot-flecked",
        "///Cast",
        "/:id=cast_carol",
        "/:name=Carol",
        "/:summary=harbormistress and tide-ledger keeper",
        "/:description=Carol audits every manifest and remembers each captain by their debts.",
        "/:head::eyes=green eyes ::hair=iron-grey bun ::face=sharp appraising face",
        "FREEFORM: carol takes her tea black at the tower window",
        "//:Age",
        "/:parent_cast_id=cast_carol",
        "/:id=old",
        "/:summary=decades commanding the signal tower",
        "//:State",
        "/:parent_cast_id=cast_carol",
        "/:parent_age_id=old",
        "/:id=formal",
        "/:name=Formal",
        "/:summary=Carol in official dress",
        "/:clothing::top=plum court gown ::bottom=matching skirts ::accessory=tide-ledger chatelaine ::condition=immaculate",
        "///Locations",
        "/:id=loc_harbor",
        "/:name=Harbor",
        "/:summary=the lamplit working harbor",
        "/:description=A crescent of piers under the breakwater, loud with rigging and gulls.",
        "/:views::north_facing=breakwater and open sea ::south_facing=market square ::east_facing=drydock cranes ::west_facing=customs house",
        "//:Sub_Locations",
        "/:parent_location_id=loc_harbor",
        "/:id=loc_harbor_docks",
        "/:name=Docks",
        "/:summary=tar-stained boarding piers",
        "/:description=Slick planking between mooring bollards, stacked crates, coiled hawsers.",
        "/:views::north_facing=gangways and hulls ::south_facing=harbor lane ::east_facing=fish stalls ::west_facing=pilot boats",
        "//:Landmark",
        "/:parent_location_id=loc_harbor",
        "/:parent_sublocation_id=loc_harbor_docks",
        "/:id=landmark_harbor_bell",
        "/:visual_description=verdigris harbor bell on a squat oak frame",
        "/:wall_or_floor=floor",
        "/:fixed_or_movable=fixed",
        "//:Sub_Locations",
        "/:parent_location_id=loc_harbor",
        "/:id=loc_harbor_market",
        "/:name=Market",
        "/:summary=gull-swept market square",
        "/:description=Awning stalls around a dry fountain, fish barrels, chalkboard prices.",
        "///Locations",
        "/:id=loc_tower",
        "/:name=Signal Tower",
        "/:summary=the harbormistress signal tower",
        "/:description=A granite drum tower hung with signal flags and a copper speaking-trumpet.",
        "/:views::north_facing=sea approaches ::south_facing=town roofs ::east_facing=cliff stairs ::west_facing=harbor crescent",
        "//:Sub_Locations",
        "/:parent_location_id=loc_tower",
        "/:id=loc_tower_roof",
        "/:name=Tower Roof",
        "/:summary=flag deck atop the tower",
        "/:description=Wind-scoured flag deck with halyard cleats and a brass telescope stand.",
        "//:Landmark",
        "/:parent_location_id=loc_tower",
        "/:parent_sublocation_id=loc_tower_roof",
        "/:id=landmark_signal_mast",
        "/:visual_description=white signal mast with crossed yards and flag halyards",
        "/:wall_or_floor=floor",
        "/:fixed_or_movable=fixed",
        "///Props",
        "/:id=prop_lantern",
        "/:name=Storm Lantern",
        "/:summary=Alice's brass storm lantern",
        "/:appearance=dented brass storm lantern with a whale-oil reservoir and smoked glass",
        "/:use=carried on night pilotage and dock rounds",
        "//:State",
        "/:parent_prop_id=prop_lantern",
        "/:id=lit",
        "/:name=Lit",
        "/:summary=burning with a warm ring of light",
        "/:appearance=amber flame behind smoked glass, halo on wet planking",
        "//:State",
        "/:parent_prop_id=prop_lantern",
        "/:id=unlit",
        "/:name=Unlit",
        "/:summary=cold and shuttered",
        "/:appearance=shutters closed, wick trimmed, faint oil sheen",
        "///Props",
        "/:id=prop_map",
        "/:name=Harbor Map",
        "/:summary=Carol's corrected chart of the shoals",
        "/:appearance=vellum chart inked with soundings and marginal tide tables",
        "/:use=settling disputes over anchorage and draft",
        "//:State",
        "/:parent_prop_id=prop_map",
        "/:id=folded",
        "/:name=Folded",
        "/:summary=folded into a waxed leather wallet",
        "/:appearance=creased vellum square tied with tarred twine",
        "///ProductionNotes",
        "keep the fog plates from reel two",
        "/:custom_field=unknown sections pass through untouched",
        "///Beats",
        "/:id=scene_01",
        "/:title=Night Boarding",
        "/:time_of_day=night",
        "/:cast_present::cast_alice::cast_bob",
        "/:primary_location::loc_harbor_docks",
        "/:props_present::prop_lantern",
        "/:source_anchor=the packet ship warped in against the bell",
        "///Beats",
        "/:id=scene_02",
        "/:title=Tower Audit",
        "/:time_of_day=morning",
        "/:cast_present::cast_carol",
        "/:primary_location::loc_tower_roof",
        "/:props_present::prop_map",
        "/:source_anchor=the harbormistress unfolded her corrected chart",
        "///Beats",
        "/:id=scene_03",
        "/:title=Market Errand",
        "/:time_of_day=noon",
        "/:cast_present::cast_alice",
        "/:primary_location::loc_harbor_market",
        "/:props_present",
        "/:source_anchor=alice crossed the market with the tide turning",
    ]
) + "\n"


def _beats() -> dict[str, dict]:
    records = manifest_language._manifest_extract_beat_blocks(SKELETON)
    return {str(beat["id"]): beat for beat in records}


def _ledger(beat_id: str) -> str:
    return manifest_language.manifest_skeleton_beat_ledger(SKELETON, _beats()[beat_id])


def test_fixture_beats_parse() -> None:
    beats = _beats()
    assert set(beats) == {"scene_01", "scene_02", "scene_03"}


def test_target_beat_entities_keep_full_detail() -> None:
    ledger = _ledger("scene_01")

    # (a) target-beat cast keep full blocks, including compound clothing lines
    # and all age/state detail.
    assert "/:clothing::top=red harbor coat ::bottom=oilskin trousers" in ledger
    assert "/:clothing::top=patched canvas smock" in ledger
    assert "/:description=Alice reads the water like a ledger" in ledger
    assert "/:head::eyes=grey eyes" in ledger
    assert "/:clothing::top=waxed lamplighter coat" in ledger
    # malformed line inside a kept-full block passes through untouched
    assert "NOTE: keep alice exactly as drawn in the reference sketch" in ledger

    # the owning root location of the beat's primary sublocation keeps its
    # full block: description, views, both sublocations, and the landmark.
    assert "/:description=Slick planking between mooring bollards" in ledger
    assert "/:visual_description=verdigris harbor bell on a squat oak frame" in ledger
    assert "/:views::north_facing=breakwater and open sea" in ledger
    assert "/:description=Awning stalls around a dry fountain" in ledger

    # beat props keep full detail (incl. state appearance lines).
    assert "/:appearance=dented brass storm lantern" in ledger
    assert "/:appearance=amber flame behind smoked glass, halo on wet planking" in ledger

    # kept-full global sections.
    assert "/:description=A stormy harbor city of lamplit piers" in ledger
    assert "/:anatomy=ordinary human anatomy" in ledger
    assert "/:style_prefix=grounded maritime cinematography" in ledger


def test_non_beat_entities_reduced_but_ids_resolvable() -> None:
    ledger = _ledger("scene_01")

    # (b) non-beat cast reduced to id/name/summary + age/state id stubs.
    assert "/:id=cast_carol" in ledger
    assert "/:name=Carol" in ledger
    assert "/:summary=harbormistress and tide-ledger keeper" in ledger
    assert "/:id=old" in ledger  # age id stub survives
    assert "/:id=formal" in ledger  # state id stays resolvable
    assert "/:parent_age_id=old" in ledger
    assert "/:name=Formal" in ledger
    assert "plum court gown" not in ledger  # clothing detail dropped
    assert "/:description=Carol audits every manifest" not in ledger
    assert "/:head::eyes=green eyes" not in ledger
    assert "/:summary=Carol in official dress" not in ledger  # state summary dropped
    # malformed line inside a REDUCED block is dropped.
    assert "FREEFORM: carol takes her tea black" not in ledger

    # non-beat location reduced: root + sublocation ids/names survive,
    # landmarks/views/descriptions drop.
    assert "/:id=loc_tower" in ledger
    assert "/:id=loc_tower_roof" in ledger
    assert "/:parent_location_id=loc_tower" in ledger
    assert "/:description=A granite drum tower" not in ledger
    assert "/:visual_description=white signal mast" not in ledger
    assert "landmark_signal_mast" not in ledger
    assert "/:views::north_facing=sea approaches" not in ledger
    assert "/:description=Wind-scoured flag deck" not in ledger

    # non-beat prop reduced: id/name/summary + state id/name stubs only.
    assert "/:id=prop_map" in ledger
    assert "/:id=folded" in ledger
    assert "/:parent_prop_id=prop_map" in ledger
    assert "/:appearance=vellum chart inked with soundings" not in ledger
    assert "/:appearance=creased vellum square" not in ledger


def test_all_beats_blocks_retained() -> None:
    ledger = _ledger("scene_01")

    # (c) every ///Beats block is kept verbatim for story-ordering context.
    assert ledger.count("///Beats") == SKELETON.count("///Beats") == 3
    for line in (
        "/:cast_present::cast_alice::cast_bob",
        "/:cast_present::cast_carol",
        "/:primary_location::loc_tower_roof",
        "/:source_anchor=alice crossed the market with the tide turning",
    ):
        assert line in ledger


def test_unknown_sections_pass_through_untouched() -> None:
    ledger = _ledger("scene_01")
    assert "///ProductionNotes" in ledger
    assert "keep the fog plates from reel two" in ledger
    assert "/:custom_field=unknown sections pass through untouched" in ledger


def test_ledger_is_smaller_and_deterministic() -> None:
    ledger = _ledger("scene_01")
    # (e) the projection must actually shed volume.
    assert len(ledger) < len(SKELETON)
    assert ledger == _ledger("scene_01")


def test_other_beat_scopes_swap_which_entities_stay_full() -> None:
    ledger = _ledger("scene_02")
    # carol + tower + map are the full ones now...
    assert "plum court gown" in ledger
    assert "/:visual_description=white signal mast" in ledger
    assert "/:appearance=vellum chart inked with soundings" in ledger
    # ...and alice/harbor/lantern are reduced to stubs.
    assert "red harbor coat" not in ledger
    assert "/:id=pilot_oilskins" in ledger
    assert "verdigris harbor bell" not in ledger
    assert "/:id=loc_harbor_docks" in ledger
    assert "/:appearance=dented brass storm lantern" not in ledger
    assert "/:id=prop_lantern" in ledger


def test_empty_cast_and_props_reduce_all(monkeypatch: pytest.MonkeyPatch) -> None:
    warnings: list[str] = []
    monkeypatch.setattr(manifest_language, "log_warn", warnings.append)
    beat = {
        "id": "scene_x",
        "header_text": "\n".join(
            [
                "///Beats",
                "/:id=scene_x",
                "/:cast_present",
                "/:primary_location",
                "/:props_present",
            ]
        ),
    }

    ledger = manifest_language.manifest_skeleton_beat_ledger(SKELETON, beat)

    for detail in ("red harbor coat", "plum court gown", "waxed lamplighter coat"):
        assert detail not in ledger
    assert "/:appearance=dented brass storm lantern" not in ledger
    assert "verdigris harbor bell" not in ledger
    # ids all remain resolvable.
    for entity_id in (
        "/:id=cast_alice",
        "/:id=cast_bob",
        "/:id=cast_carol",
        "/:id=loc_harbor",
        "/:id=loc_harbor_docks",
        "/:id=prop_lantern",
        "/:id=prop_map",
    ):
        assert entity_id in ledger
    # empty primary_location -> all locations reduced, exactly one warning.
    assert len(warnings) == 1
    assert "primary_location" in warnings[0]


def test_unknown_primary_location_reduces_all_locations(monkeypatch: pytest.MonkeyPatch) -> None:
    warnings: list[str] = []
    monkeypatch.setattr(manifest_language, "log_warn", warnings.append)
    beat = {
        "id": "scene_y",
        "cast_present": ["cast_bob"],
        "primary_location": "loc_ghost_pier",
        "props_present": [],
    }

    ledger = manifest_language.manifest_skeleton_beat_ledger(SKELETON, beat)

    assert "/:clothing::top=waxed lamplighter coat" in ledger  # explicit list keys honored
    assert "verdigris harbor bell" not in ledger
    assert "/:visual_description=white signal mast" not in ledger
    assert "/:id=loc_harbor" in ledger and "/:id=loc_tower" in ledger
    assert len(warnings) == 1
    assert "loc_ghost_pier" in warnings[0]


def test_json_shaped_beat_keys_take_precedence_over_header_text() -> None:
    beat = {
        "id": "scene_01",
        "cast_present": ["cast_carol"],
        "primary_location": "loc_tower_roof",
        "props_present": ["prop_map"],
        "header_text": _beats()["scene_01"]["header_text"],
    }

    ledger = manifest_language.manifest_skeleton_beat_ledger(SKELETON, beat)

    assert "plum court gown" in ledger
    assert "red harbor coat" not in ledger
    assert "/:visual_description=white signal mast" in ledger
    assert "verdigris harbor bell" not in ledger


def test_frame_ledger_env_full_returns_input_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    beat = _beats()["scene_01"]

    # (d) `full` restores the legacy behavior byte-for-byte.
    monkeypatch.setenv("MORPHEUSWIRE_MANIFEST_FRAME_LEDGER", "full")
    assert phase_1_outline._frame_ledger_skeleton_text(SKELETON, beat) == SKELETON

    # unset (default) and explicit `scoped` both project the ledger.
    monkeypatch.delenv("MORPHEUSWIRE_MANIFEST_FRAME_LEDGER", raising=False)
    scoped_default = phase_1_outline._frame_ledger_skeleton_text(SKELETON, beat)
    assert scoped_default == manifest_language.manifest_skeleton_beat_ledger(SKELETON, beat)
    assert len(scoped_default) < len(SKELETON)

    monkeypatch.setenv("MORPHEUSWIRE_MANIFEST_FRAME_LEDGER", "scoped")
    assert phase_1_outline._frame_ledger_skeleton_text(SKELETON, beat) == scoped_default
