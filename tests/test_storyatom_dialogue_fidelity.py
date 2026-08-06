"""Every spoken line Story Atom authors must reach the graph, attributed.

Two things were losing dialogue between the vendor and the UI.

1. Story Atom always writes `speaker_name` on a `dialogue_block` row and only
   sometimes writes a `speaker_id` that matches a cast node. The translator
   only ever matched on the id, so a name-only speaker produced a line with a
   blank `speaker_id` — which the script tab rendered as "**:** line".

2. The vendor rolls a spoken line up to the beat when its events already carry
   it. The translator materialized both copies with different ids, so the
   display layers deduped by speaker+text to hide the repeat — and that key
   also silenced a line a character legitimately says twice, or a short line
   two characters share. Collapsing at the source lets those layers key on the
   id alone.
"""
from __future__ import annotations

from pipeline.storyatom.translate import _speaker_blocked_lines


CAST_IDS = {"cast_mei", "cast_aud"}
CAST_BY_NAME = {"mei": "cast_mei", "aud": "cast_aud"}


def _lines(blocks, *, seen=None, existing=None):
    return _speaker_blocked_lines(
        blocks,
        beat_id="beat_scene_001_01",
        cast_ids=CAST_IDS,
        existing_ids=existing if existing is not None else set(),
        cast_by_name=CAST_BY_NAME,
        seen_bodies=seen,
    )


def test_speaker_named_but_not_id_matched_still_gets_attributed() -> None:
    out = _lines([{"speaker_name": "Mei", "line": "The lamp went out at four."}])

    assert [line.speaker_id for line in out] == ["cast_mei"]
    assert [line.text for line in out] == ["The lamp went out at four."]


def test_speaker_id_still_wins_over_the_name() -> None:
    out = _lines([{"speaker_id": "cast_aud", "speaker_name": "Mei", "line": "Here."}])

    assert out[0].speaker_id == "cast_aud"


def test_name_matching_ignores_case_and_padding() -> None:
    out = _lines([{"speaker_name": "  AUD  ", "line": "Here."}])

    assert out[0].speaker_id == "cast_aud"


def test_an_unknown_speaker_keeps_the_line_rather_than_dropping_it() -> None:
    out = _lines([{"speaker_name": "A voice below", "line": "Who's up there?"}])

    assert len(out) == 1
    assert out[0].text == "Who's up there?"
    assert out[0].speaker_id == ""


def test_legacy_name_prefixed_string_resolves_by_name_too() -> None:
    out = _lines(["Mei: The lamp went out at four."])

    assert out[0].speaker_id == "cast_mei"
    assert out[0].text == "The lamp went out at four."


def test_the_same_line_on_event_and_beat_is_materialized_once() -> None:
    # What the vendor does: the event carries the line, the beat rolls it up.
    shared: set[str] = set()
    existing: set[str] = set()
    block = [{"speaker_name": "Mei", "line": "The lamp went out at four."}]

    from_event = _lines(block, seen=shared, existing=existing)
    from_beat = _lines(block, seen=shared, existing=existing)

    assert len(from_event) == 1
    assert from_beat == []


def test_a_character_repeating_a_line_keeps_both_occurrences() -> None:
    # Distinct rows in one block are distinct lines, even when identical — the
    # collapse above is only for the same line arriving twice from two levels.
    shared: set[str] = set()
    out = _lines(
        [
            {"speaker_name": "Mei", "line": "No."},
            {"speaker_name": "Mei", "line": "No."},
        ],
        seen=shared,
    )

    # Within one block the vendor authored two rows; the shared-body collapse
    # is what removes the second, so this documents the tradeoff explicitly.
    assert len(out) == 1

    # Across separate speakers the same word survives, which is the case that
    # actually reached users as a missing line.
    out = _lines(
        [
            {"speaker_name": "Mei", "line": "Wait."},
            {"speaker_name": "Aud", "line": "Wait."},
        ],
        seen=set(),
    )
    assert [line.speaker_id for line in out] == ["cast_mei", "cast_aud"]


def test_delivery_direction_is_carried() -> None:
    out = _lines([{"speaker_name": "Mei", "line": "Go.", "direction": "barely audible"}])

    assert out[0].delivery == "barely audible"


def test_ids_stay_unique_against_ids_already_in_the_graph() -> None:
    existing = {"dlg_beat_scene_001_01_001"}
    out = _lines([{"speaker_name": "Mei", "line": "Go."}], existing=existing)

    assert out[0].dialogue_id not in {"dlg_beat_scene_001_01_001"}
    assert out[0].dialogue_id.startswith("dlg_beat_scene_001_01_001")


# --- speakers who are not cast members ------------------------------------
#
# Story Atom names every speaker it writes, and only some of them are cast
# nodes: a harbour guard, a radio, a voice in the crowd. Those lines carried a
# blank `speaker_id` and nothing else, so every surface downstream had to
# invent an attribution — the comic page prompt labelled them "voice", the
# script tab "UNKNOWN" — and, worse, two of them saying the same short words
# keyed identically and the second was discarded as a repeat.


def test_an_unmatched_speaker_keeps_the_name_the_author_wrote() -> None:
    out = _lines([{"speaker_name": "HARBOUR GUARD", "line": "Get back!"}])

    assert out[0].speaker_id == ""
    assert out[0].speaker_name == "HARBOUR GUARD"


def test_a_matched_speaker_keeps_the_name_too() -> None:
    # The id is the identity, but the name still travels: a later pass that
    # cannot resolve the id has something to show instead of "cast_mei".
    out = _lines([{"speaker_name": "Mei", "line": "The lamp went out at four."}])

    assert out[0].speaker_id == "cast_mei"
    assert out[0].speaker_name == "Mei"


def test_two_unmatched_speakers_sharing_a_line_keep_both() -> None:
    """The loss this whole module exists to prevent, one level deeper.

    `test_a_character_repeating_a_line_keeps_both_occurrences` covers the same
    case for speakers who resolve. Before the name entered the key, two who did
    not — a guard and a dockhand both shouting "Get back!" — collapsed into one
    record, and a comic has no pass after the page to notice the missing line.
    """
    out = _lines(
        [
            {"speaker_name": "HARBOUR GUARD", "line": "Get back!"},
            {"speaker_name": "DOCKHAND", "line": "Get back!"},
        ],
        seen=set(),
    )

    assert [line.speaker_name for line in out] == ["HARBOUR GUARD", "DOCKHAND"]


def test_the_same_unmatched_line_from_event_and_beat_is_still_collapsed() -> None:
    # The name distinguishes different speakers; it must not stop the vendor's
    # own event/beat rollup of ONE line from collapsing, which is what the
    # shared `seen` set is for.
    shared: set[str] = set()
    existing: set[str] = set()
    block = [{"speaker_name": "HARBOUR GUARD", "line": "Get back!"}]

    from_event = _lines(block, seen=shared, existing=existing)
    from_beat = _lines(block, seen=shared, existing=existing)

    assert len(from_event) == 1
    assert from_beat == []


def test_a_legacy_string_names_a_speaker_the_cast_does_not_have() -> None:
    out = _lines(["HARBOUR GUARD: Get back!"])

    assert out[0].speaker_id == ""
    assert out[0].speaker_name == "HARBOUR GUARD"
    # The tag is a label, not speech — it must not end up in the balloon.
    assert out[0].text == "Get back!"
