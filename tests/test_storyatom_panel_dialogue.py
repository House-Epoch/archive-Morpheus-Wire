"""A spoken line must reach the panel that says it, not just the beat above it.

Story Atom's dialogue contract has three rules, and the wire was only honouring
one of them.

1. **Point at the source, do not retype it.** A supplied line arrives as
   ``{"speaker_id": …, "excerpt": {"in": [5, 0], "out": [5, 0]}}`` with no
   ``line`` at all, because coordinates cannot drift the way a retyped clause
   can. The translator required ``line`` and skipped anything without it, so an
   un-resolved pointer was dropped in silence.

   Coordinates are line-granular — the second element of ``[line, indent]`` is
   the indent, not a column — so a range brings back whole source lines: the
   speaker tag, the narration around it, and any other voice it swept up.
   Writing that into a balloon letters a character name and somebody else's
   dialogue, which is why story-atom extracts the speech before it fills a line
   in and why the wire has to extract it the same way on its side.

2. **Place every line on the thing that speaks it.** The page phase puts each
   line inside a panel; the beat rollup is built from those, not the reverse.
   The wire read only the rollup, so it knew what a page said and not which
   picture said it — and ``_page_dialogue_lines`` fell through to the beat,
   which is how a whole page's dialogue landed on its first panel.

3. **Every supplied line lands exactly once.** The same line reaches the
   translator bracketed two ways: the scene phase keeps ``KIRYA: "I told
   you…"``, the panel points at the speech alone. Compared literally those are
   two lines, so a correctly-routed piece read as having lost a quarter of its
   dialogue and the rollup materialized a duplicate record for each one.

This is the failure with no trace in the artifact: a silent panel and a panel
that lost its balloon are the same picture, so nothing downstream notices and
the finished piece just reads quieter than it was written.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pipeline.graph.v5.models import NarrativeGraphV5
from pipeline.storyatom.translate import (
    spoken_key,
    _spoken_text,
    dialogue_coverage_losses,
    load_dialogue_coverage,
    translate_stage1,
    translate_stage4,
)


SOURCE_LINES = [
    "Title: The Blue Door",
    "",
    "In the rain-slicked town of Marrow Bay, Lila kept a brass compass.",
    "On a Thursday near dusk, Marco knocked with news.",
    '"The pier lights failed at 6:12," Marco said. "Same minute your compass spun."',
    "",
    "Lila pocketed the compass and followed Marco to the pier.",
    '"It points at the door," Lila whispered.',
    '"Then we map what is behind it," Marco answered.',
    "",
]


def _sandbox(tmp_path: Path, *, beats: dict[str, Any], frames: list[dict[str, Any]]) -> Path:
    """A minimal story-atom sandbox carrying only what the translator reads."""
    root = tmp_path / "sandbox"
    (root / "graph").mkdir(parents=True)
    (root / "source").mkdir(parents=True)
    (root / "intake").mkdir(parents=True)

    (root / "source" / "source_grid.json").write_text(
        json.dumps(
            {
                "files": ["short_story.txt"],
                "lines": [
                    {"line": n, "indent": 0, "text": text, "file": "short_story.txt"}
                    for n, text in enumerate(SOURCE_LINES, start=1)
                ],
            }
        ),
        encoding="utf-8",
    )
    (root / "intake" / "manifest.json").write_text(
        json.dumps({"files": [{"name": "short_story.txt", "sha256": "0" * 64}]}),
        encoding="utf-8",
    )
    (root / "status.json").write_text(json.dumps({"phase": "pages"}), encoding="utf-8")
    (root / "graph" / "world.json").write_text(
        json.dumps(
            {
                "cast": [
                    {"id": "cast_1", "name": "Lila", "ages": [{"id": "age_1", "label": "adult"}]},
                    {"id": "cast_2", "name": "Marco", "ages": [{"id": "age_2", "label": "adult"}]},
                ],
                "locations": [{"id": "loc_1", "name": "The flat"}],
                "props": [],
            }
        ),
        encoding="utf-8",
    )
    (root / "graph" / "story.json").write_text(
        json.dumps(
            {
                "logline": "A compass points at a door.",
                "narratives": [
                    {"id": "nar_1", "title": "Compass", "synopsis": "The compass spins."}
                ],
                "dialogue": [
                    {
                        "excerpt": {"in": [5, 0], "out": [5, 0]},
                        "cast_id": "cast_2",
                        "narrative_ids": ["nar_1"],
                    }
                ],
                "key_events": [
                    {"id": "evt_a", "summary": "Marco knocks.", "narrative_ids": ["nar_1"]}
                ],
            }
        ),
        encoding="utf-8",
    )
    (root / "graph" / "scenes.json").write_text(
        json.dumps(
            {
                "scenes": [
                    {
                        "id": "scene_1",
                        "number": 1,
                        "title": "The flat",
                        "summary": "Marco brings news.",
                        "narrative_edges": ["nar_1"],
                        "entities": {
                            "cast_age_state": [{"cast_id": "cast_1"}, {"cast_id": "cast_2"}],
                            "main_locations": ["loc_1"],
                        },
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (root / "graph" / "entities.json").write_text(json.dumps({}), encoding="utf-8")
    (root / "graph" / "beats.json").write_text(json.dumps(beats), encoding="utf-8")
    (root / "graph" / "frames.json").write_text(
        json.dumps({"frames": frames}), encoding="utf-8"
    )
    return root


def _line(speaker_id: str, *, line: str = "", excerpt: dict | None = None, style: str = "balloon") -> dict[str, Any]:
    row: dict[str, Any] = {
        "order": 1,
        "speaker_id": speaker_id,
        "speaker_name": {"cast_1": "Lila", "cast_2": "Marco"}[speaker_id],
        "style": style,
    }
    if line:
        row["line"] = line
    if excerpt:
        row["excerpt"] = excerpt
    return row


def _comic_sandbox(tmp_path: Path) -> Path:
    """A one-page issue: two panels, one line each, as `pages` projects them.

    Story Atom writes the same ``dialogue_block`` rows onto the event, onto the
    frame and rolled up onto the beat — so this fixture carries all three, which
    is exactly the shape that used to produce duplicate records.
    """
    panel_one = [_line("cast_2", excerpt={"in": [5, 0], "out": [5, 0]})]
    panel_two = [_line("cast_1", line="It points at the door.", style="caption")]
    beats = {
        "by_scene": {
            "scene_1": {
                "parent_scene_id": "scene_1",
                "beats": [
                    {
                        "id": "beat_1",
                        "order": 1,
                        "main_location_id": "loc_1",
                        "time_of_day": "dusk",
                        "layout": {"template": "three_tier", "page": 1},
                        "dialogue_present": True,
                        "dialogue_block": panel_one + panel_two,
                        "events": [
                            {
                                "id": "evt_beat_1_001",
                                "description": "Marco in the doorway.",
                                "entities": {"present": [{"cast_id": "cast_2"}]},
                                "dialogue_block": panel_one,
                            },
                            {
                                "id": "evt_beat_1_002",
                                "description": "The compass in Lila's palm.",
                                "entities": {"present": [{"cast_id": "cast_1"}]},
                                "dialogue_block": panel_two,
                            },
                        ],
                    }
                ],
            }
        }
    }
    frames = [
        {
            "id": "frame_evt_beat_1_001_001",
            "event_id": "evt_beat_1_001",
            "parent_beat_id": "beat_1",
            "parent_scene_id": "scene_1",
            "shot_description": "Marco in the doorway.",
            "panel": {"number": 1, "of": 2},
            "dialogue_block": panel_one,
        },
        {
            "id": "frame_evt_beat_1_002_001",
            "event_id": "evt_beat_1_002",
            "parent_beat_id": "beat_1",
            "parent_scene_id": "scene_1",
            "shot_description": "The compass in Lila's palm.",
            "panel": {"number": 2, "of": 2},
            "dialogue_block": panel_two,
        },
    ]
    return _sandbox(tmp_path, beats=beats, frames=frames)


def _translate(sandbox: Path) -> NarrativeGraphV5:
    stage1 = translate_stage1(
        sandbox,
        project_name="Blue Door",
        project_id="blue_door",
        scope="comic",
        creative_freedom="balanced",
        media_style="illustrated_clear",
        media_style_prefix="comic book",
    )
    return translate_stage4(sandbox, stage1)


# --- rule 1: point at the source ------------------------------------------


def test_the_words_are_extracted_not_the_source_line_they_sit_on() -> None:
    said, voices = _spoken_text(
        'LYRA:  "This place is great!"\nLyra cried.\nKIRYA:  "You say that about anywhere."'
    )

    # The line the range starts on, not the block it swept up.
    assert said == "This place is great!"
    # And the caller is told the range was too coarse to attribute.
    assert voices == 2


def test_an_unquoted_line_keeps_its_words_and_loses_only_the_speaker_tag() -> None:
    assert _spoken_text("MARCO: Same minute your compass spun.") == (
        "Same minute your compass spun.",
        1,
    )


def test_a_line_given_only_as_coordinates_is_resolved_not_dropped(tmp_path: Path) -> None:
    graph = _translate(_comic_sandbox(tmp_path))

    spoken = {line.text for line in graph.dialogue}
    assert "The pier lights failed at 6:12," in spoken, (
        "the panel pointed at line 5 and wrote no text; requiring `line` dropped it"
    )


# --- rule 2: place every line on the thing that speaks it -------------------


def test_each_panel_carries_the_line_it_speaks(tmp_path: Path) -> None:
    graph = _translate(_comic_sandbox(tmp_path))

    by_line = {line.dialogue_id: line for line in graph.dialogue}
    said_by_frame = [
        [by_line[dialogue_id].text for dialogue_id in frame.dialogue_ids]
        for frame in graph.frames
    ]

    assert said_by_frame == [
        ["The pier lights failed at 6:12,"],
        ["It points at the door."],
    ]


def test_the_page_maps_its_lettering_panel_by_panel(tmp_path: Path) -> None:
    graph = _translate(_comic_sandbox(tmp_path))

    (page,) = graph.pages
    assert [(row["panel"], row["speaker"], row["style"]) for row in page.dialogue_map] == [
        (1, "cast_2", "balloon"),
        (2, "cast_1", "caption"),
    ]
    # Each row points back at the record the beat already holds rather than
    # carrying a second copy of the same words.
    assert all(row["dialogue_id"] in {d.dialogue_id for d in graph.dialogue} for row in page.dialogue_map)
    assert [row["frame_id"] for row in page.dialogue_map] == [
        frame.frame_id for frame in graph.frames
    ]


def test_the_lettering_style_survives_because_it_is_a_drawing_instruction(
    tmp_path: Path,
) -> None:
    """`caption` says the speaker is not talking in this panel.

    Lettered as a balloon it puts a tail on a mouth that is not there, so the
    style has to reach the renderer with the line.
    """
    graph = _translate(_comic_sandbox(tmp_path))

    (page,) = graph.pages
    assert [row["style"] for row in page.dialogue_map] == ["balloon", "caption"]


# --- rule 3: exactly once ---------------------------------------------------


def test_one_line_placed_three_ways_becomes_one_record(tmp_path: Path) -> None:
    """The fixture carries each line on its event, its frame and the rollup."""
    graph = _translate(_comic_sandbox(tmp_path))

    beat_lines = [line for line in graph.dialogue if line.dialogue_id.startswith("dlg_beat_")]
    assert len(beat_lines) == 2, [line.text for line in beat_lines]
    # And the panels reference those two, rather than minting their own.
    assert sum(len(frame.dialogue_ids) for frame in graph.frames) == 2


def test_two_phases_bracketing_one_line_differently_still_match() -> None:
    """The scene keeps the tag and the quotes; the panel points at the speech."""
    assert spoken_key("cast_2", 'MARCO:  "I told you already."') == spoken_key(
        "cast_2", "I told you already."
    )


def test_a_reworded_line_is_still_a_different_line() -> None:
    """Normalization touches presentation only — nothing inside the speech."""
    assert spoken_key("cast_2", "I told you already.") != spoken_key(
        "cast_2", "I already told you."
    )


def test_the_same_words_from_two_mouths_are_two_lines() -> None:
    assert spoken_key("cast_1", "Get down!") != spoken_key("cast_2", "Get down!")


# --- the count that makes a loss visible ------------------------------------


def test_coverage_is_read_from_the_phase_that_checked_it(tmp_path: Path) -> None:
    sandbox = _comic_sandbox(tmp_path)
    output = sandbox / "agents" / "phase_05_pages"
    output.mkdir(parents=True)
    (output / "output.json").write_text(
        json.dumps(
            {
                "pages": [],
                "dialogue_coverage": {
                    "stages": [
                        {"name": "panels", "lines": 28},
                        {"name": "above_panels", "lines": 2},
                        {"name": "placed", "lines": 26},
                    ],
                    "hops": [
                        {
                            "name": "scene_to_panel",
                            "severity": "error",
                            "authored": 46,
                            "placed": 28,
                            "dropped": [{"line": "cast_1::x", "authored": 1, "placed": 0}],
                            "duplicated": [],
                        }
                    ],
                    "orphaned_above_container": 2,
                    "unresolved_excerpts": 1,
                    "multi_voice_excerpts": 0,
                },
            }
        ),
        encoding="utf-8",
    )

    coverage = load_dialogue_coverage(sandbox)

    assert coverage["phase"] == "pages"
    assert dialogue_coverage_losses(coverage) == [
        "error: 1 line(s) lost at scene_to_panel (28 placed of 46)",
        "error: 2 line(s) placed above a panel, where nothing letters them",
        "error: 1 excerpt(s) point at source that holds no speech",
    ]


def test_a_sandbox_with_no_coverage_reports_nothing_rather_than_failing(
    tmp_path: Path,
) -> None:
    assert load_dialogue_coverage(_comic_sandbox(tmp_path)) == {}
    assert dialogue_coverage_losses({}) == []


# --- a page is what several beats share ------------------------------------


def _two_beat_page_sandbox(tmp_path: Path) -> Path:
    """One authored page, two beats on it — the shape a comic page normally has.

    Story Atom's `pages` phase lays out the whole issue at once and projects
    each page onto the beats it holds, carrying the number in `layout.page`.
    Nothing says a page is one beat; the page number is precisely what beats
    share when they are panels of the same drawing.
    """
    panel_one = [_line("cast_2", line="The pier lights failed.")]
    panel_two = [_line("cast_1", line="It points at the door.")]
    beats = {
        "by_scene": {
            "scene_1": {
                "parent_scene_id": "scene_1",
                "beats": [
                    {
                        "id": "beat_1",
                        "order": 1,
                        "main_location_id": "loc_1",
                        "time_of_day": "dusk",
                        "layout": {"template": "three_tier", "page": 1},
                        "dialogue_present": True,
                        "dialogue_block": panel_one,
                        "events": [
                            {
                                "id": "evt_beat_1_001",
                                "description": "Marco in the doorway.",
                                "entities": {"present": [{"cast_id": "cast_2"}]},
                                "dialogue_block": panel_one,
                            }
                        ],
                    },
                    {
                        "id": "beat_2",
                        "order": 2,
                        "main_location_id": "loc_1",
                        "time_of_day": "dusk",
                        # Same page. Two beats, one drawing.
                        "layout": {"template": "three_tier", "page": 1},
                        "dialogue_present": True,
                        "dialogue_block": panel_two,
                        "events": [
                            {
                                "id": "evt_beat_2_001",
                                "description": "The compass in Lila's palm.",
                                "entities": {"present": [{"cast_id": "cast_1"}]},
                                "dialogue_block": panel_two,
                            }
                        ],
                    },
                ],
            }
        }
    }
    frames = [
        {
            "id": "frame_evt_beat_1_001_001",
            "event_id": "evt_beat_1_001",
            "parent_beat_id": "beat_1",
            "parent_scene_id": "scene_1",
            "shot_description": "Marco in the doorway.",
            "panel": {"number": 1, "of": 2},
            "dialogue_block": panel_one,
        },
        {
            "id": "frame_evt_beat_2_001_001",
            "event_id": "evt_beat_2_001",
            "parent_beat_id": "beat_2",
            "parent_scene_id": "scene_1",
            "shot_description": "The compass in Lila's palm.",
            "panel": {"number": 2, "of": 2},
            "dialogue_block": panel_two,
        },
    ]
    return _sandbox(tmp_path, beats=beats, frames=frames)


def test_beats_sharing_a_page_number_make_one_page(tmp_path: Path) -> None:
    """One record per page, not per beat.

    Appending per beat produced several `page_001`s, each holding only its own
    beat's panels. They all render to comic/pages/page_001.png, so the first
    wrote the file and the rest were skipped as already-present: the page
    shipped with one beat's panels drawn and the others missing. The paid page
    count and the export index counted every duplicate, so the issue also came
    out longer than it was authored.
    """
    graph = _translate(_two_beat_page_sandbox(tmp_path))

    assert [page.page_id for page in graph.pages] == ["page_001"]
    page = graph.pages[0]
    # Both beats, in authored order, on the one page they declared.
    assert page.beat_ids == [beat.beat_id for beat in graph.beats]
    assert len(page.beat_ids) == 2
    # And every panel either beat contributed.
    assert page.frame_ids == [frame.frame_id for frame in graph.frames]
    assert len(page.frame_ids) == 2


def test_panel_numbers_run_across_the_page_not_per_beat(tmp_path: Path) -> None:
    """Panel N means "the Nth picture on this page", so it cannot restart.

    Restarting at 1 for the page's second beat pointed its balloons back at the
    first beat's panels — the renderer letters where the number says.
    """
    graph = _translate(_two_beat_page_sandbox(tmp_path))

    placed = [
        (row["panel"], row["frame_id"])
        for row in graph.pages[0].dialogue_map
        if row.get("line")
    ]
    first, second = (frame.frame_id for frame in graph.frames)
    assert placed == [(1, first), (2, second)]


def test_every_beat_on_the_page_is_lettered(tmp_path: Path) -> None:
    # The second beat's line used to live on a duplicate record that never
    # rendered, so it was never spoken in the finished issue.
    graph = _translate(_two_beat_page_sandbox(tmp_path))

    spoken = {row.get("line") for row in graph.pages[0].dialogue_map}
    assert "The pier lights failed." in spoken
    assert "It points at the door." in spoken


def test_separate_page_numbers_stay_separate_pages(tmp_path: Path) -> None:
    sandbox = _two_beat_page_sandbox(tmp_path)
    beats = json.loads((sandbox / "graph" / "beats.json").read_text(encoding="utf-8"))
    beats["by_scene"]["scene_1"]["beats"][1]["layout"]["page"] = 2
    (sandbox / "graph" / "beats.json").write_text(json.dumps(beats), encoding="utf-8")

    graph = _translate(sandbox)

    assert [page.page_id for page in graph.pages] == ["page_001", "page_002"]
    assert [page.number for page in graph.pages] == [1, 2]
    # One beat each, and neither page borrowed the other's.
    assert [page.beat_ids for page in graph.pages] == [
        [graph.beats[0].beat_id],
        [graph.beats[1].beat_id],
    ]
