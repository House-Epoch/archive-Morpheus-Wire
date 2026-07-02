"""Scene-scoped Stage-2 context files (audit B4).

Pins `_scene_scoped_context_files` and its per-format scopers:

* manifest.md — target-scene entities stay FULL, every other entity block
  reduces to id/name/summary + id-resolvable child stubs, and only the
  scene's own ///Beats block survives when the scene id maps to a beat id;
* manifest_frame_projection.md — the scene's ///BEAT: block stays full,
  other scenes reduce to their header line, unmatched scene ids pass the
  file through unchanged;
* derived_outline_from_manifest.md — same keep-full/reduce split on the
  legacy ///CAST//LOCATION//PROP skeleton dialect, unknown dialects pass
  through unchanged;
* unknown paths always pass through, and `MORPHEUSWIRE_STAGE2_CONTEXT_SCOPE=full`
  is an identity.
"""

from __future__ import annotations

import hashlib

from pipeline.graph.phase2_node_rep import (
    _context_file_record,
    _scene_scoped_context_files,
    _scoped_manifest_marker_text,
    _scoped_outline_text,
    _scoped_projection_text,
    _stage2_context_scope_mode,
)


# ─── Synthetic Stage-1 artifacts ─────────────────────────────────────────────

MANIFEST_TEXT = """///Project
/:id=proj_demo
/:title=Demo Project
///World
/:era=1200s
//:Principles
/:id=prin_wind
/:description=Wind carries fate
///VisualDirection
/:media_style=watercolor
///Cast
/:id=cast_hero
/:name=Hero
/:summary=The determined lead
/:description=Tall with a scarred brow and storm-grey eyes
//:Age
/:parent_cast_id=cast_hero
/:id=default
//:State
/:parent_cast_id=cast_hero
/:parent_age_id=default
/:id=base
/:name=Base
///Cast
/:id=cast_extra
/:name=Extra
/:summary=A passing merchant
/:description=Round-faced merchant in saffron robes with jingling bracelets
//:State
/:parent_cast_id=cast_extra
/:parent_age_id=default
/:id=dusty
/:name=Dusty
///Locations
/:id=loc_hall
/:name=Great Hall
/:summary=Vaulted stone hall
/:description=Vaulted ceilings with banners and a long oak table
//:Sub_Locations
/:parent_location_id=loc_hall
/:id=loc_hall_altar
/:name=Altar Nook
///Locations
/:id=loc_field
/:name=Barley Field
/:summary=Open field
/:description=Golden barley swaying to the horizon under larks
///Props
/:id=prop_sword
/:name=Sword
/:summary=Heirloom blade
/:description=Etched fuller with bronze pommel
///Props
/:id=prop_lantern
/:name=Lantern
/:summary=Iron lantern
/:description=Soot-darkened iron lantern with a cracked pane
//:State
/:parent_prop_id=prop_lantern
/:id=lit
/:name=Lit
///Beats
/:id=beat_01
/:title=Arrival
/:cast_present::cast_hero
/:primary_location::loc_hall
/:props_present::prop_sword
///Beats
/:id=beat_02
/:title=Departure
/:cast_present::cast_extra
/:primary_location::loc_field
/:props_present::prop_lantern
"""

PROJECTION_TEXT = """///BEAT: id=scene_beat_01 | title=Arrival | location=loc_hall | time_of_day=dawn | int_ext=INT | cast=cast_hero | props=prop_sword
/// cast:cast_hero | cam:north | loc:loc_hall | cast_states:cast_hero=base
Hero crosses beneath the banners.
///FRAME_CONTRACT: beat_id=scene_beat_01 | local_frame=1
/:action_summary=Hero crosses the hall
///BEAT: id=scene_beat_02 | title=Departure | location=loc_field | time_of_day=dusk | int_ext=EXT | cast=cast_extra | props=prop_lantern
/// cast:cast_extra | cam:south | loc:loc_field | cast_states:cast_extra=dusty
The merchant trudges into the barley.
///FRAME_CONTRACT: beat_id=scene_beat_02 | local_frame=1
/:action_summary=Merchant departs at dusk
"""

OUTLINE_TEXT = """///SETTING: world_description=A windswept duchy | era=1200s
[//:principles
/:description=Wind carries fate
/:visuals=Streaming pennants
]
///CAST: id=cast_hero | name=Hero | age=27 | summary=The determined lead | description=Tall with a scarred brow | role=protagonist
[//:age
/:tag=default
/:summary=prime adulthood
]
[//:age_state
/:parent_age=default
/:tag=base
/:top=Wool cloak
]
///CAST: id=cast_extra | name=Extra | age=44 | summary=A passing merchant | description=Saffron robes and bracelets | role=supporting
[//:age
/:tag=default
/:summary=merchant middle age
]
///LOCATION: id=loc_hall | name=Great Hall | summary=Vaulted stone hall | structures=long oak table | description=Banners and torchlight
[//:sublocations
/:id=loc_hall_altar
/:name=Altar Nook
/:appearance=Wax-spotted altar stone
]
///LOCATION: id=loc_field | name=Barley Field | summary=Open field | structures=dry-stone wall | description=Golden barley to the horizon
///PROP: id=prop_sword | name=Sword | summary=Heirloom blade | description=Etched fuller and bronze pommel
///PROP: id=prop_lantern | name=Lantern | summary=Iron lantern | description=Cracked pane and soot
///BEAT: id=scene_beat_01 | title=Arrival | location=loc_hall | time_of_day=dawn | int_ext=INT | cast=cast_hero | props=prop_sword
///BEAT: id=scene_beat_02 | title=Departure | location=loc_field | time_of_day=dusk | int_ext=EXT | cast=cast_extra | props=prop_lantern
"""


def _scene() -> dict:
    """A scene dict shaped like `_parse_scene_blocks` output."""
    return {
        "scene_id": "scene_beat_01",
        "title": "Arrival",
        "location": "loc_hall",
        "cast_in_scene": ["cast_hero"],
        "prop_in_scene": ["prop_sword"],
        "frame_blueprints": [],
    }


def _context_files() -> list[dict[str, str]]:
    return [
        _context_file_record("creative_output/manifest.md", MANIFEST_TEXT, source="stage1_manifest"),
        _context_file_record(
            "creative_output/derived_outline_from_manifest.md", OUTLINE_TEXT, source="derived_from_manifest"
        ),
        _context_file_record(
            "creative_output/manifest_frame_projection.md", PROJECTION_TEXT, source="derived_from_manifest"
        ),
    ]


# ─── manifest.md scoping ─────────────────────────────────────────────────────


def test_manifest_scope_keeps_target_entities_full() -> None:
    scoped = _scoped_manifest_marker_text(MANIFEST_TEXT, _scene())
    assert len(scoped) < len(MANIFEST_TEXT)
    # Global grounding sections stay full.
    assert "/:title=Demo Project" in scoped
    assert "/:era=1200s" in scoped
    assert "Wind carries fate" in scoped
    assert "/:media_style=watercolor" in scoped
    # Scene entities stay FULL.
    assert "storm-grey eyes" in scoped
    assert "banners and a long oak table" in scoped
    assert "/:id=loc_hall_altar" in scoped
    assert "Etched fuller with bronze pommel" in scoped


def test_manifest_scope_reduces_offscene_entities_but_keeps_ids() -> None:
    scoped = _scoped_manifest_marker_text(MANIFEST_TEXT, _scene())
    # Off-scene entities reduce: descriptions drop...
    assert "saffron robes" not in scoped
    assert "swaying to the horizon" not in scoped
    assert "cracked pane" not in scoped
    # ...but every declared id (incl. nested state ids) stays resolvable.
    assert "/:id=cast_extra" in scoped
    assert "/:id=dusty" in scoped
    assert "/:id=loc_field" in scoped
    assert "/:id=prop_lantern" in scoped
    assert "/:id=lit" in scoped


def test_manifest_scope_keeps_only_own_beat_when_derivable() -> None:
    scoped = _scoped_manifest_marker_text(MANIFEST_TEXT, _scene())
    assert "/:id=beat_01" in scoped
    assert "/:id=beat_02" not in scoped
    assert "/:title=Departure" not in scoped


def test_manifest_scope_keeps_all_beats_when_scene_id_unmappable() -> None:
    scene = dict(_scene(), scene_id="scene_07")  # no declared beat maps to it
    scoped = _scoped_manifest_marker_text(MANIFEST_TEXT, scene)
    assert "/:id=beat_01" in scoped
    assert "/:id=beat_02" in scoped


# ─── manifest_frame_projection.md scoping ────────────────────────────────────


def test_projection_scope_keeps_scene_block_and_header_stubs() -> None:
    scoped = _scoped_projection_text(PROJECTION_TEXT, "scene_beat_01")
    assert "Hero crosses beneath the banners." in scoped
    assert "beat_id=scene_beat_01" in scoped
    # The other scene reduces to its header line only.
    assert "///BEAT: id=scene_beat_02" in scoped
    assert "The merchant trudges into the barley." not in scoped
    assert "beat_id=scene_beat_02" not in scoped
    assert len(scoped) < len(PROJECTION_TEXT)


def test_projection_scope_passes_through_when_scene_id_unmatched() -> None:
    assert _scoped_projection_text(PROJECTION_TEXT, "scene_zzz") == PROJECTION_TEXT
    assert _scoped_projection_text(PROJECTION_TEXT, "") == PROJECTION_TEXT


# ─── derived outline scoping ─────────────────────────────────────────────────


def test_outline_scope_keeps_scene_entities_and_reduces_others() -> None:
    scoped = _scoped_outline_text(OUTLINE_TEXT, _scene())
    # World grounding stays full.
    assert "A windswept duchy" in scoped
    assert "Wind carries fate" in scoped
    # Scene entities stay full (header detail + bracketed children).
    assert "Tall with a scarred brow" in scoped
    assert "/:top=Wool cloak" in scoped
    assert "Banners and torchlight" in scoped
    assert "Wax-spotted altar stone" in scoped
    assert "Etched fuller and bronze pommel" in scoped
    # Off-scene entities reduce to id/name/summary + id-bearing child stubs.
    assert "id=cast_extra" in scoped
    assert "Saffron robes and bracelets" not in scoped
    assert "age=44" not in scoped
    assert "merchant middle age" not in scoped
    assert "id=loc_field" in scoped
    assert "Golden barley to the horizon" not in scoped
    assert "id=prop_lantern" in scoped
    assert "Cracked pane and soot" not in scoped
    # Only this scene's ///BEAT: line survives.
    assert "id=scene_beat_01" in scoped
    assert "id=scene_beat_02" not in scoped
    assert len(scoped) < len(OUTLINE_TEXT)


def test_outline_scope_matches_sublocation_owner_block() -> None:
    scene = dict(_scene(), location="loc_hall_altar")
    scoped = _scoped_outline_text(OUTLINE_TEXT, scene)
    # The owning root block stays full because a nested /:id matches.
    assert "Banners and torchlight" in scoped
    assert "Wax-spotted altar stone" in scoped


def test_outline_scope_passes_through_unknown_dialect() -> None:
    unknown = "///FRAME: id=frame_01 | action=wave\nsome free text\n"
    assert _scoped_outline_text(unknown, _scene()) == unknown


# ─── dispatcher: _scene_scoped_context_files ─────────────────────────────────


def test_scene_mode_scopes_known_files_and_passes_unknown(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_STAGE2_CONTEXT_SCOPE", raising=False)
    assert _stage2_context_scope_mode() == "scene"
    files = _context_files() + [
        _context_file_record("creative_output/notes.md", "free-form operator notes", source="operator")
    ]
    scoped = _scene_scoped_context_files(files, _scene())
    assert [item["path"] for item in scoped] == [item["path"] for item in files]
    by_path = {item["path"]: item for item in scoped}
    # Known artifacts shrink; unknown files pass through byte-identical.
    assert len(by_path["creative_output/manifest.md"]["text"]) < len(MANIFEST_TEXT)
    assert len(by_path["creative_output/derived_outline_from_manifest.md"]["text"]) < len(OUTLINE_TEXT)
    assert len(by_path["creative_output/manifest_frame_projection.md"]["text"]) < len(PROJECTION_TEXT)
    assert by_path["creative_output/notes.md"]["text"] == "free-form operator notes"
    # Scoped records carry honest fingerprints of what is actually sent.
    for item in scoped:
        assert item["sha256"] == hashlib.sha256(item["text"].encode("utf-8")).hexdigest()
    # Source labels survive the rebuild.
    assert by_path["creative_output/manifest.md"]["source"] == "stage1_manifest"


def test_full_mode_is_identity(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STAGE2_CONTEXT_SCOPE", "full")
    assert _stage2_context_scope_mode() == "full"
    files = _context_files()
    scoped = _scene_scoped_context_files(files, _scene())
    assert [item["text"] for item in scoped] == [item["text"] for item in files]
    assert [item["sha256"] for item in scoped] == [item["sha256"] for item in files]


def test_unrecognized_mode_falls_back_to_scene(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STAGE2_CONTEXT_SCOPE", "half")
    assert _stage2_context_scope_mode() == "scene"


def test_scoping_never_returns_empty_text(monkeypatch) -> None:
    """A scene with no matching entities still receives usable (full) files."""
    monkeypatch.delenv("MORPHEUSWIRE_STAGE2_CONTEXT_SCOPE", raising=False)
    scene = {
        "scene_id": "scene_unknown",
        "location": "loc_nowhere",
        "cast_in_scene": ["cast_ghost"],
        "prop_in_scene": [],
        "frame_blueprints": [],
    }
    scoped = _scene_scoped_context_files(_context_files(), scene)
    for item in scoped:
        assert item["text"].strip(), item["path"]
