"""Wave 8 — what the remade document must show, and what it must never do to show it.

The wiki is the artifact a person opens to read what a run produced, and every
test here is about a fact the graph already knows that a reader could otherwise
not see: whether the run worked, what the piece is and in what order, what fell
out of the cut, which line was invented and which extracted, which mode a saying
reached the page in, which medium declares a node the scenes cite, and what the
document is not printing.

Four of them are refusals rather than features.

**A finding is in two places and neither substitutes for the other.** The tally
at the front answers *how bad is it*; the sentence inside the container's card
answers *what do I do about it*. `Item.flags` is a field of the record, so the
second cannot be lost by a renderer forgetting to add it.

**Nothing is flattened into prose the renderer has to parse back.** A field value
holding a pipe or a middle dot reaches the page whole, because the model emits
typed blocks and the renderer dispatches on the type.

**A partial run renders.** A store where wave 6 never happened, one with a single
node, one with none: each produces a document that says what is missing rather
than implying it is empty. A person runs this mid-pipeline and that is the common
case.

**Every field is accounted for.** The old promise was that every key reaches the
page exactly once. A frame namespace carrying a million characters makes that
promise a lie or an unreadable document, so the new one is that every key is
printed, folded into a richer block, or named as held — and the ledger is on the
page.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom import canon  # noqa: E402
from storyatom.package.rehydrate import AUTHORED_MARK  # noqa: E402
from storyatom.package.scoped import scoped  # noqa: E402
from storyatom.store import Store  # noqa: E402
from storyatom.wiki.model import (  # noqa: E402
    MODEL_FORMAT,
    PAGE_REF,
    PARTS,
    build_wiki_document,
    build_wiki_model,
)

RUN = "r_0007"


# --------------------------------------------------------------------------- #
# Reading the model back
# --------------------------------------------------------------------------- #

def section(model: dict[str, Any], section_id: str) -> dict[str, Any]:
    return next(s for s in model["sections"] if s.get("id") == section_id)


def has_section(model: dict[str, Any], section_id: str) -> bool:
    return any(s.get("id") == section_id for s in model["sections"])


def items(sec: dict[str, Any]) -> list[dict[str, Any]]:
    return list(sec.get("items") or [])


def blocks(item: dict[str, Any], kind: str = "") -> list[dict[str, Any]]:
    found = [b for b in item.get("blocks") or [] if isinstance(b, dict)]
    return [b for b in found if not kind or b.get("type") == kind]


def text_of(value: Any) -> str:
    """Every string anywhere inside a section, item or block, joined.

    Deliberately blunt: a test that asked for one key would keep passing when the
    builder moved the value to a different key and stopped printing it.
    """
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return "\n".join(text_of(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return "\n".join(text_of(v) for v in value)
    return ""


class WikiCase(unittest.TestCase):
    """One store per test, closed before its directory is removed.

    Windows holds a lock on an open SQLite file, so a leaked connection has to
    fail in teardown rather than in the assertion that matters.
    """

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="storyatom-wiki-"))
        self.store = Store.open(self.dir, "harbour")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(self.store.close)

    def write(self, cid: str, wave: str, agent: str, **kwargs: Any) -> None:
        kwargs.setdefault("fields", {})
        ns = canon.namespace_for(cid)
        # Multi-underscore prefixes (state_trigger_) must not become type "state".
        node_type = ns.prefix.rstrip("_") if ns is not None else cid.split("_")[0]
        self.store.write_node(
            cid=cid,
            type=node_type,
            wave=wave,
            authored_by=agent,
            run=RUN,
            **kwargs,
        )


# --------------------------------------------------------------------------- #
# A piece, small enough to reason about and wide enough to exercise the page
# --------------------------------------------------------------------------- #

def _populate(case: WikiCase) -> None:
    """One project holding two cuts over one shared spine.

    Both media are written because that is the shape the document now has to
    handle: waves 1 to 2.5 are scope-independent and serve every cut, and a
    document that read them as the medium's own would say the comic has its own
    cast.
    """
    case.write("cast_ren", "2", "cast_agent", fields={
        "name": "Ren", "station": "harbour master", "pitch": "low", "timbre": "dry",
        "tone": "flat", "delivery": "clipped", "wants": "the ledger closed",
    })
    case.write("cast_ilsa", "2", "cast_agent", fields={"name": "Ilsa"})
    case.write("age_ren_adult", "2", "cast_agent", fields={"stage": "adult"})
    case.write("state_ren_oilskin", "3.5", "states_agent", fields={
        "cast_id": "cast_ren", "age_id": "age_ren_adult", "name": "in oilskin",
        "cause": "the rain came in over the wall",
    })
    case.write("loc_harbour", "2", "location_agent", fields={
        "name": "the harbour", "facing": "the sea wall at 000",
        "orbital": {"000": "the wall", "060": "the crane", "120": "the sheds"},
    })
    case.write("subloc_harbour_office", "2", "location_agent", fields={"name": "the office"})
    case.write("prop_ledger", "2", "prop_agent", fields={"name": "the ledger"})
    case.write("mode_ledger_open", "2", "prop_agent", fields={"cause": "opened on the counter"})

    # Four lines, four modes, and two of them reached by the agent's own reading.
    case.write("dlg_0001", "2.5", "dialogue_agent", fields={
        "speaker": "cast_ren", "line": "Close the ledger.",
        "mode": "quoted", "attribution": "tagged", "extent": "r0001-r0002",
    })
    case.write("dlg_0002", "2.5", "dialogue_agent", fields={
        "speaker": "cast_ilsa", "line": "She told him the tide would not wait.",
        "mode": "indirect", "attribution": "inferred", "extent": "r0004-r0005",
    })
    case.write("dlg_0003", "2.5", "dialogue_agent", fields={
        "speaker": "", "line": "Somebody in the crowd called the count.",
        "mode": "implied", "attribution": "unnamed", "speaker_gap": "the source names nobody",
        "extent": "r0007-r0008",
    })
    case.write("dlg_0004", "2.5", "dialogue_agent", fields={
        "speaker": "cast_ren", "line": "A line nothing ever draws.",
        "mode": "quoted", "attribution": "tagged", "extent": "r0010-r0011",
    })
    case.write(
        "dlgx_chr_0001_0001", "3.2", "dlgx_agent",
        fields={
            "speaker": "cast_ren", "text": "Then close it yourself.",
            "chr_id": "chr_0001", "rewords": "dlg_0001", "mode": "quoted",
            "warrant": "the exchange needs an answer the source withheld",
            "evidence": ["r0001-r0002"],
        },
        scope="film",
        tags={"freedom": "balanced"},
    )

    # The index, with an audit field on it — the one surface allowed to see it.
    case.write("lane_1", "3", "chrono_agent", fields={"name": "the present"})
    case.write("chr_0001", "3", "chrono_agent", fields={
        "line": "cast_ren refuses to close prop_ledger",
        "extent": "r0001-r0002", "lane": "lane_1", "lane_seq": 1,
        "grain_check": "2.0 rows per event so far against 2.0 since the last check",
    })
    case.write("chr_0002", "3", "chrono_agent", fields={
        "line": "the tide turns", "extent": "r0009-r0010", "lane": "lane_1", "lane_seq": 2,
    })

    # The film cut: two scenes, one of them titled with a line it delivers.
    case.write("scene_0001", "4", "scene_agent", scope="film", fields={
        "title": "the ledger", "summary": "Ren refuses.", "location": "loc_harbour",
        "cast_present": ["cast_ren"], "props_present": ["prop_ledger"],
        "dialogue": ["dlg_0001"], "events": ["chr_0001"],
        "disclosure": "vw_0001",
        "act_position": "setup", "delivery_order": 1,
        # A value carrying both separators the old boundary used as syntax.
        "atmosphere_intent": "rain | wind · and the wall",
    })
    case.write("scene_0002", "4", "scene_agent", scope="film", fields={
        "title": "the tide would not wait", "summary": "Ilsa answers.",
        "location": "loc_harbour", "cast_present": ["cast_ilsa"],
        "dialogue": ["dlg_0002"], "delivery_order": 2,
    })
    case.write("beat_scene_0001_0001", "5", "beat_agent", scope="film", fields={
        "scene_id": "scene_0001", "intent": "the refusal lands",
        "events": ["evt_beat_scene_0001_0001_0001"], "cast_present": ["cast_ren"],
        "dialogue": ["dlg_0001"], "delivery_order": 1,
    })
    case.write("evt_beat_scene_0001_0001_0001", "5", "beat_agent", scope="film", fields={
        "description": "Ren sets a hand on prop_ledger.",
        "cast_age_state": "cast_ren at age_ren_adult in state_ren_oilskin",
        "location": "loc_harbour", "delivery_order": 1,
    })
    case.write("frame_scene_0001_0001", "6", "frame_agent", scope="film", fields={
        "evt_id": "evt_beat_scene_0001_0001_0001", "view": "orb_060",
        "location": "loc_harbour", "shot": "medium", "angle": "level",
        "subjects": ["cast_ren at age_ren_adult"], "dialogue": ["dlg_0001"],
        "composition": "Ren over the counter, the ledger between them.",
        "position": {
            "positions": ["cast_ren at the counter, frame-left"],
            "facing": "frame-right, toward Ilsa",
            "screen_direction": "left to right",
        },
        "state": {"subject_states": [
            {"cast_id": "cast_ren", "age_id": "age_ren_adult", "state_id": "state_ren_oilskin"}
        ]},
        "light": {"mood": "cold", "hour": "dusk",
                  "inherited_from": {"hour": "the room", "mood": "the frame"}},
        "weather": {"weather": "rain", "inherited_from": {"weather": "the chunk"}},
        "delivery_order": 1,
    })
    case.write("frame_scene_0001_0002", "6", "frame_agent", scope="film", fields={
        "evt_id": "evt_beat_scene_0001_0001_0001", "view": "spiral_090",
        "location": "loc_harbour", "shot": "wide", "angle": "high",
        "composition": "The office door, closed.", "delivery_order": 2,
    })
    # A frame naming a scene this medium does not declare — the comic's.
    case.write("frame_scene_0009_0001", "6", "frame_agent", scope="film", fields={
        "view": "orb_000", "composition": "Nothing in this cut holds this.",
        "delivery_order": 1,
    })

    # Viewer disclosure, declared under the comic and cited by the film's scene.
    # The live run's identity fault in miniature: the pointer resolves, it is a
    # real pointer, and this cut does not hold what is at the other end.
    case.write("vw_0001", "3.5", "viewer_agent", scope="comic", fields={
        "chr_id": "chr_0001", "tension": "the ledger is not yet closed",
    })

    # The comic cut, over the same cast and the same lines.
    case.write("page_0009", "4", "page_agent", scope="comic", fields={
        "turn_hook": "Ren reaches for the ledger.", "dialogue": ["dlg_0001"],
        "events": ["chr_0001"],
        "number": 9,
    })
    case.write("panel_page_0009_0001", "5", "panel_agent", scope="comic", fields={
        "page_id": "page_0009", "size": "the top third", "shape": "wide",
        "gutter_jump": "none", "source_events": ["chr_0001"], "delivery_order": 1,
    })
    case.write("frame_page_0009_0001", "6", "frame_agent", scope="comic", fields={
        "evt_id": "panel_page_0009_0001", "view": "orb_000",
        "location": "loc_harbour", "shot": "wide", "angle": "level",
        "composition": "Ren's hand on the ledger, panel top third.",
        "position": {"positions": ["cast_ren frame-left"]},
        "delivery_order": 1,
    })

    # The trailer cut — no wave-5; frames hang on the cut.
    case.write("cut_0001", "4", "cuts_agent", scope="trailer", fields={
        "title": "the refusal", "events": ["chr_0001"],
        "hook": "Ren will not close it", "delivery_order": 1,
    })
    case.write("frame_cut_0001_0001", "6", "frame_agent", scope="trailer", fields={
        "view": "orb_120", "location": "loc_harbour", "shot": "close", "angle": "low",
        "composition": "The ledger, and the hand that will not close it.",
        "subjects": ["cast_ren"], "delivery_order": 1,
    })


class ThePieceIsTheDocument(WikiCase):
    """Part Two is the spine walked, and it is the bulk of the document."""

    def setUp(self) -> None:
        super().setUp()
        _populate(self)

    def model(self, scope: str | None = "film") -> dict[str, Any]:
        return build_wiki_model(scoped(self.store, scope), scope=scope)

    def test_the_containers_are_in_delivery_order(self) -> None:
        cut = section(self.model(), "cut")
        containers = [i["cid"] for i in items(cut) if i.get("kind") == "container"]
        self.assertEqual(containers, ["scene_0001", "scene_0002"])

    def test_story_events_come_before_scene_containers(self) -> None:
        """`chr_` cards open the piece; scenes stage them after."""
        model = self.model()
        events = section(model, "events")
        cut = section(model, "cut")
        self.assertTrue(any(i.get("kind") == "story_event" for i in items(events)))
        self.assertEqual(
            [i["cid"] for i in items(events) if i.get("kind") == "story_event"],
            ["chr_0001", "chr_0002"],
        )
        # Section order in the document: events before cut.
        ids = [s["id"] for s in model["sections"] if s.get("id") in ("events", "cut")]
        self.assertEqual(ids, ["events", "cut"])
        # Scenes still exist as containers in the cut.
        self.assertIn("scene_0001", [i.get("cid") for i in items(cut)])

    def test_a_scene_has_legend_then_in_order_graphic(self) -> None:
        """Legend (chr_), then in-order walk — no separate shot-list table."""
        cut = section(self.model(), "cut")
        order = [i.get("cid") or i.get("title") for i in items(cut)]
        scene = order.index("scene_0001")
        legend = next(
            i for i, t in enumerate(order)
            if isinstance(t, str) and t.startswith("Legend ·") and i > scene
        )
        graphic = next(
            i for i, t in enumerate(order)
            if isinstance(t, str) and t.startswith("In order ·") and i > scene
        )
        beat = order.index("beat_scene_0001_0001")
        second = order.index("scene_0002")
        self.assertLess(scene, legend)
        self.assertLess(legend, graphic)
        self.assertLess(graphic, beat)
        self.assertLess(beat, second)
        # The old shot-list table is gone — camera lives on frame cards.
        self.assertFalse(
            any(isinstance(t, str) and "Shot list" in t for t in order)
        )

    def test_the_units_come_under_their_container(self) -> None:
        """A beat, its event and its frames follow the scene and precede the next."""
        order = [i.get("cid") or i.get("title") for i in items(section(self.model(), "cut"))]
        scene = order.index("scene_0001")
        beat = order.index("beat_scene_0001_0001")
        event = order.index("evt_beat_scene_0001_0001_0001")
        frame = order.index("frame_scene_0001_0001")
        second = order.index("scene_0002")
        self.assertLess(scene, beat)
        self.assertLess(beat, event)
        self.assertLess(event, frame)
        self.assertLess(frame, second)

    def test_the_shape_of_the_cut_is_one_table(self) -> None:
        shape = section(self.model(), "shape")
        [entry] = items(shape)
        [table] = blocks(entry, "table")
        self.assertEqual(len(table["rows"]), 2)
        self.assertEqual(table["rows"][0][1], "scene_0001")
        # The last column is a cross-reference, resolved by the renderer.
        self.assertEqual(table["align"][-1], PAGE_REF)
        self.assertEqual(table["rows"][0][-1], "scene_0001")

    def test_a_container_with_no_title_says_so(self) -> None:
        """A comic page carries no title field; the hook stands in, labelled."""
        cut = section(self.model("comic"), "cut")
        [page] = [i for i in items(cut) if i.get("kind") == "container"]
        rendered = text_of(page)
        self.assertIn("turn_hook", rendered)
        self.assertIn("hook and not a title", rendered)

    def test_frame_cards_carry_camera_instead_of_a_shot_list(self) -> None:
        """Shot / angle / view print on the frame, not in a separate table."""
        cut = section(self.model(), "cut")
        self.assertFalse(
            any("Shot list" in str(i.get("title") or "") for i in items(cut))
        )
        [frame] = [i for i in items(cut) if i.get("cid") == "frame_scene_0001_0001"]
        rendered = text_of(frame)
        self.assertIn("camera", rendered)
        self.assertIn("medium", rendered)  # shot
        self.assertIn("level", rendered)   # angle

    def test_a_view_this_layer_cannot_read_is_printed_as_written(self) -> None:
        cut = section(self.model(), "cut")
        rendered = text_of([i for i in items(cut) if i.get("cid") == "frame_scene_0001_0002"])
        self.assertIn("spiral_090", rendered)
        self.assertIn("not one of the six slices", rendered)

    def test_an_undeclared_wrap_slice_is_reported_rather_than_omitted(self) -> None:
        """`loc_harbour` declares no radial wrap and 060 is orbital; 300 is absent."""
        loc = section(self.model(), "loc")
        rendered = text_of(loc)
        self.assertIn("no slice declared", rendered)

    def test_blocking_is_unpacked_into_labelled_runs(self) -> None:
        cut = section(self.model(), "cut")
        [frame] = [i for i in items(cut) if i.get("cid") == "frame_scene_0001_0001"]
        [runs] = [b for b in blocks(frame, "runs") if b.get("label") == "blocking"]
        self.assertTrue(any("positions —" in line for line in runs["items"]))
        self.assertTrue(any("facing —" in line for line in runs["items"]))

    def test_only_the_keys_this_frame_authored_are_printed(self) -> None:
        """`hour` was inherited from the room; `mood` was set here."""
        cut = section(self.model(), "cut")
        [frame] = [i for i in items(cut) if i.get("cid") == "frame_scene_0001_0001"]
        [light] = [b for b in blocks(frame, "fields") if b.get("label") == "light"]
        self.assertEqual([row["label"] for row in light["rows"]], ["mood"])

    def test_a_field_holding_a_pipe_and_a_middle_dot_survives_whole(self) -> None:
        """The old boundary used both as syntax and read them back apart."""
        cut = section(self.model(), "cut")
        [scene] = [i for i in items(cut) if i.get("cid") == "scene_0001"]
        values = [
            row["value"]
            for block in blocks(scene, "fields")
            for row in block["rows"]
        ]
        self.assertIn("rain | wind · and the wall", values)


class WhereThisRunStands(WikiCase):
    """The verdict page, and the findings that are also beside the thing they name."""

    def setUp(self) -> None:
        super().setUp()
        _populate(self)
        self.model = build_wiki_model(scoped(self.store, "film"), scope="film")

    def test_the_cut_in_numbers_names_what_is_not_in_the_tree(self) -> None:
        stand = section(self.model, "stand")
        rendered = text_of(stand)
        self.assertIn("not in the tree", rendered)

    def test_the_tally_counts_findings_by_kind(self) -> None:
        stand = section(self.model, "stand")
        [tally] = [i for i in items(stand) if str(i["title"]).startswith("Findings")]
        [table] = blocks(tally, "table")
        kinds = {row[0]: row[1] for row in table["rows"]}
        self.assertIn("title_is_a_line", kinds)
        self.assertIn("unattached", kinds)
        # Sorted by count, which is arithmetic. Nothing is scored or ranked.
        counts = [row[1] for row in table["rows"]]
        self.assertEqual(counts, sorted(counts, reverse=True))
        self.assertNotIn("severity", json.dumps(table))

    def test_the_same_finding_is_inside_the_card_it_names(self) -> None:
        cut = section(self.model, "cut")
        [scene] = [i for i in items(cut) if i.get("cid") == "scene_0002"]
        kinds = [flag["kind"] for flag in scene["flags"]]
        self.assertIn("title_is_a_line", kinds)
        detail = " ".join(flag["detail"] for flag in scene["flags"])
        self.assertIn("dlg_0002", detail + json.dumps(scene["flags"]))

    def test_no_budget_is_said_out_loud(self) -> None:
        stand = section(self.model, "stand")
        self.assertIn("no frame budget was submitted", text_of(stand).lower())

    def test_the_four_coverage_reads_are_on_the_page(self) -> None:
        rendered = text_of(section(self.model, "stand"))
        for label in ("Dialogue placed", "Blocking", "Reads into another cut", "Grain audit"):
            self.assertIn(label, rendered)

    def test_an_audit_field_reaches_the_page(self) -> None:
        """`canon.is_audit_field` is held out of every payload; the wiki sees it."""
        stand = section(self.model, "stand")
        self.assertIn("1", text_of(stand))
        index = section(self.model, "chr")
        rows = [
            row
            for item in items(index)
            for block in blocks(item, "fields")
            for row in block["rows"]
        ]
        audit = [row for row in rows if row.get("audit")]
        self.assertTrue(audit, "no audit field reached the index")
        self.assertEqual({row["label"] for row in audit}, {"grain_check"})

    def test_a_finding_carries_no_severity_and_is_never_called_an_error(self) -> None:
        """`report` deliberately carries no severity and this must not add one."""
        flags = [
            flag
            for sec in self.model["sections"]
            for item in items(sec)
            for flag in item.get("flags") or []
        ]
        self.assertTrue(flags)
        for flag in flags:
            self.assertEqual(
                set(flag) & {"severity", "rank", "score", "level"},
                set(),
                f"{flag['kind']} was given a rank the graph package refuses to carry",
            )
            for word in ("error", "critical", "warning", "invalid"):
                self.assertNotIn(word, flag["detail"].lower())


class NotInThisCut(WikiCase):
    """A unit under nothing is inside Part Two, immediately after the piece."""

    def setUp(self) -> None:
        super().setUp()
        _populate(self)

    def test_an_orphan_is_reported_with_the_sentence_saying_why(self) -> None:
        model = build_wiki_model(scoped(self.store, "film"), scope="film")
        loose = section(model, "unattached")
        cids = [i["cid"] for i in items(loose)]
        self.assertIn("frame_scene_0009_0001", cids)
        self.assertIn("scene_0009", text_of(loose))

    def test_the_section_is_printed_at_zero(self) -> None:
        """A section that only appeared when it had rows reads like a check that
        never ran."""
        model = build_wiki_model(scoped(self.store, "comic"), scope="comic")
        loose = section(model, "unattached")
        self.assertIn("0", loose["heading"])
        self.assertTrue(items(loose))


class OneProjectFourCuts(WikiCase):
    """Each document holds one medium's material plus the shared spine."""

    def setUp(self) -> None:
        super().setUp()
        _populate(self)

    def test_the_film_document_holds_no_comic_container(self) -> None:
        rendered = json.dumps(build_wiki_model(scoped(self.store, "film"), scope="film"))
        self.assertIn("scene_0001", rendered)
        self.assertNotIn("panel_page_0009_0001", rendered)

    def test_the_comic_document_holds_no_film_container(self) -> None:
        rendered = json.dumps(build_wiki_model(scoped(self.store, "comic"), scope="comic"))
        self.assertIn("page_0009", rendered)
        self.assertNotIn("beat_scene_0001_0001", rendered)

    def test_the_comic_cut_uses_page_form_not_scene_form(self) -> None:
        """Comic PDF branch: legend/table/graphic speak in pages and panels."""
        cut = section(
            build_wiki_model(scoped(self.store, "comic"), scope="comic"), "cut"
        )
        lead = " ".join(cut.get("body") or [])
        self.assertIn("pages", lead.lower())
        self.assertNotIn("Film **scenes**", lead)
        titles = [i.get("title") for i in items(cut)]
        self.assertTrue(any(str(t).startswith("Legend · story events in this page") for t in titles))
        self.assertTrue(any(str(t).startswith("In order · panels through wave 7") for t in titles))
        self.assertFalse(any(isinstance(t, str) and "Shot list" in t for t in titles))
        self.assertFalse(any(isinstance(t, str) and "Panel / frame list" in t for t in titles))
        containers = [i["cid"] for i in items(cut) if i.get("kind") == "container"]
        self.assertEqual(containers, ["page_0009"])

    def test_the_trailer_cut_uses_cut_form_not_scene_form(self) -> None:
        """Trailer PDF branch: cuts and frames; no beat layer in the lead."""
        cut = section(
            build_wiki_model(scoped(self.store, "trailer"), scope="trailer"), "cut"
        )
        lead = " ".join(cut.get("body") or [])
        self.assertIn("trailer", lead.lower())
        self.assertIn("no beat", lead.lower())
        titles = [i.get("title") for i in items(cut)]
        self.assertTrue(any(str(t).startswith("Legend · story events in this trailer cut") for t in titles))
        self.assertTrue(any(str(t).startswith("In order · frames through wave 7") for t in titles))
        self.assertFalse(any(isinstance(t, str) and "Shot list" in t for t in titles))
        containers = [i["cid"] for i in items(cut) if i.get("kind") == "container"]
        self.assertEqual(containers, ["cut_0001"])
        # No film beats under a trailer cut.
        self.assertFalse(any(str(i.get("cid") or "").startswith("beat_") for i in items(cut)))

    def test_both_documents_hold_the_shared_spine(self) -> None:
        for scope in ("film", "comic"):
            rendered = json.dumps(build_wiki_model(scoped(self.store, scope), scope=scope))
            self.assertIn("cast_ren", rendered)
            self.assertIn("prop_ledger", rendered)
            self.assertIn("dlg_0001", rendered)

    def test_the_cover_names_the_medium_and_the_others(self) -> None:
        cover = build_wiki_model(scoped(self.store, "film"), scope="film")["cover"]
        self.assertEqual(cover["medium"], "FILM")
        self.assertIn("comic", cover["siblings"])
        self.assertIn("film", cover["siblings"])

    def test_every_shared_entity_carries_a_cut_band(self) -> None:
        model = build_wiki_model(scoped(self.store, "film"), scope="film")
        [ren] = [i for i in items(section(model, "cast")) if i["cid"] == "cast_ren"]
        [band] = blocks(ren, "band")
        media = {cell["label"] for cell in band["rows"]}
        self.assertEqual(media, {"comic", "film", "trailer"})

    def test_a_pointer_into_another_medium_is_counted_and_named(self) -> None:
        """`scene_0001` cites `vw_0001`, which only the comic declares.

        It resolves, it is a real pointer, and this document does not contain
        what is at the other end. That has to be a row rather than a silence.
        """
        model = build_wiki_model(scoped(self.store, "film"), scope="film")
        cross = section(model, "cross")
        [entry] = items(cross)
        [table] = blocks(entry, "table")
        landing = {(row[0], row[1]) for row in table["rows"]}
        self.assertIn(("disclosure", "vw_"), landing)

    def test_a_cut_that_crosses_nothing_says_zero(self) -> None:
        model = build_wiki_model(scoped(self.store, "comic"), scope="comic")
        cross = section(model, "cross")
        self.assertIn("(0)", cross["heading"])

    def test_the_census_is_by_namespace_and_scope(self) -> None:
        model = build_wiki_model(scoped(self.store, "film"), scope="film")
        [entry] = items(section(model, "census"))
        [table] = blocks(entry, "table")
        self.assertIn("shared", table["columns"])
        self.assertIn("comic", table["columns"])
        rows = {row[0]: row for row in table["rows"]}
        self.assertIn("cast_", rows)
        self.assertIn("panel_", rows)


class TheDialogue(WikiCase):
    """Modes, attribution and the authored mark all survive to the page."""

    def setUp(self) -> None:
        super().setUp()
        _populate(self)
        self.model = build_wiki_model(scoped(self.store, "film"), scope="film")

    def rows(self) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        for sid in ("speakers", "dlgx"):
            for item in items(section(self.model, sid)):
                found.extend(item.get("dialogue_block") or [])
        return found

    def test_the_distribution_counts_mode_and_attribution(self) -> None:
        [entry] = items(section(self.model, "dlg"))
        [table] = blocks(entry, "table")
        pairs = {(row[0], row[1]): row[2] for row in table["rows"]}
        self.assertEqual(pairs[("mode", "quoted")], "2")
        self.assertEqual(pairs[("mode", "indirect")], "1")
        self.assertEqual(pairs[("attribution", "inferred")], "1")

    def test_a_reported_mode_is_named_and_never_set_as_speech(self) -> None:
        [indirect] = [row for row in self.rows() if row["cid"] == "dlg_0002"]
        self.assertEqual(indirect["mode"], "indirect")
        self.assertTrue(indirect["reported"])

    def test_an_uncertain_attribution_is_marked_rather_than_flattened(self) -> None:
        marked = {row["cid"]: row for row in self.rows()}
        self.assertTrue(marked["dlg_0002"]["uncertain"])
        self.assertEqual(marked["dlg_0002"]["attribution"], "inferred")
        self.assertTrue(marked["dlg_0003"]["uncertain"])
        self.assertEqual(marked["dlg_0003"]["attribution"], "unnamed")
        self.assertIn("speaker_gap", marked["dlg_0003"])
        # A tagged line carries no column of its own: that is the ordinary case.
        self.assertFalse(marked["dlg_0001"]["uncertain"])
        self.assertEqual(marked["dlg_0001"]["attribution"], "")

    def test_an_extra_who_speaks_gets_a_sheet_of_their_own(self) -> None:
        speakers = section(self.model, "speakers")
        names = [i.get("cid", "") for i in items(speakers)]
        self.assertIn("cast_ren", names)
        self.assertIn("", names, "a line with no speaker must still be reachable")

    def test_an_authored_line_is_marked_and_carries_its_warrant(self) -> None:
        [entry] = items(section(self.model, "dlgx"))
        self.assertIn(AUTHORED_MARK, entry["title"])
        self.assertIn("rewords dlg_0001", entry["title"])
        rendered = text_of(blocks(entry))
        self.assertIn("the exchange needs an answer", rendered)
        rows = entry["dialogue_block"]
        self.assertFalse(rows[0]["authored"])
        self.assertTrue(rows[1]["authored"])

    def test_the_lead_compares_authored_against_source(self) -> None:
        lead = " ".join(section(self.model, "dlgx")["body"])
        self.assertIn("authored lines project-wide", lead)
        self.assertIn("balanced", lead)

    def test_the_lines_this_cut_never_draws_are_listed(self) -> None:
        unused = section(self.model, "dlg_unused")
        rendered = text_of(unused)
        self.assertIn("dlg_0004", rendered)
        self.assertIn("A line nothing ever draws.", rendered)


class TheIndexBehindIt(WikiCase):
    """`chr_` in both orders — and the page that says when it is somewhere else."""

    def setUp(self) -> None:
        super().setUp()
        _populate(self)

    def test_the_index_runs_in_source_order_with_its_lane_in_the_margin(self) -> None:
        model = build_wiki_model(scoped(self.store, "film"), scope="film")
        index = section(model, "chr")
        events = [i for i in items(index) if i.get("kind") == "indexed"]
        self.assertEqual([i["cid"] for i in events], ["chr_0001", "chr_0002"])
        self.assertEqual([i["number"] for i in events], ["1", "2"])
        self.assertEqual(events[0]["margin"], ["the present"])

    def test_a_gap_between_events_is_read_off_the_extents(self) -> None:
        model = build_wiki_model(scoped(self.store, "film"), scope="film")
        rendered = text_of(section(model, "chr"))
        self.assertIn("gap ·", rendered)

    def test_where_the_index_is_another_medium_s_the_page_says_so(self) -> None:
        """The identity fault, stated where a reader looking for it will look.

        A whole project whose index is declared under one medium and cited by
        another's containers. The part is one sentence naming which medium holds
        it and how many pointers from this cut land in it — not filler, and not
        an omission either.
        """
        with Store.open(self.dir / "split", "split") as store:
            store.write_node(cid="chr_0001", type="chr", wave="3",
                             authored_by="chrono_agent", run=RUN, scope="comic",
                             fields={"line": "the ledger is refused"})
            store.write_node(cid="scene_0001", type="scene", wave="4",
                             authored_by="scene_agent", run=RUN, scope="film",
                             fields={"title": "the ledger", "events": ["chr_0001"],
                                     "delivery_order": 1})
            model = build_wiki_model(scoped(store, "film"), scope="film")
        rendered = text_of(section(model, "chr"))
        self.assertIn("declares no story index", rendered)
        self.assertIn("comic", rendered)


class TheRecord(WikiCase):
    """Provenance, pointers at nothing, the flags, the census and the ledger."""

    def setUp(self) -> None:
        super().setUp()
        _populate(self)
        self.model = build_wiki_model(scoped(self.store, "film"), scope="film")

    def test_provenance_groups_by_the_tier_that_permitted_it(self) -> None:
        provenance = section(self.model, "provenance")
        rendered = text_of(provenance)
        self.assertIn("balanced", rendered)
        self.assertIn("dlgx_chr_0001_0001", rendered)

    def test_provenance_is_printed_empty_under_strict(self) -> None:
        with Store.open(self.dir / "strict", "strict") as store:
            store.write_node(cid="cast_ren", type="cast", wave="2",
                             authored_by="cast_agent", run=RUN, fields={"name": "Ren"})
            model = build_wiki_model(store)
            rendered = text_of(section(model, "provenance"))
        self.assertIn("emptiness is the proof", rendered)

    def test_pointers_at_nothing_are_values_only(self) -> None:
        """`query.dangling` walks dict keys and reads every `evt_id` field NAME as
        a pointer. This is the same question asked of values."""
        unresolved = section(self.model, "unresolved")
        rows = [
            row
            for item in items(unresolved)
            for block in blocks(item, "table")
            for row in block["rows"]
        ]
        named = {row[2] for row in rows}
        self.assertNotIn("evt_id", named)
        self.assertNotIn("chr_id", named)

    def test_the_flags_are_printed_at_zero(self) -> None:
        flags = section(self.model, "flags")
        headings = [i["title"] for i in items(flags)]
        self.assertTrue(any("Marked stale (0)" in h for h in headings))
        self.assertTrue(any("Human-locked fields (0)" in h for h in headings))

    def test_unclaimed_source_says_when_it_was_not_measured(self) -> None:
        unclaimed = section(self.model, "unclaimed")
        self.assertIn("not measured", text_of(unclaimed))

    def test_the_invoice_arrives_as_columns_rather_than_a_sentence(self) -> None:
        model = build_wiki_model(
            scoped(self.store, "film"),
            scope="film",
            usage={
                "by_wave_agent": {
                    "2": {"subtotal": {"calls": 3, "input_tokens": 90,
                                       "output_tokens": 12, "cached_input_share": 0.5,
                                       "total_cost_usd": 0.25},
                          "agents": {"cast_agent": {"calls": 3, "input_tokens": 90,
                                                    "output_tokens": 12,
                                                    "cached_input_share": 0.5,
                                                    "total_cost_usd": 0.25}}},
                },
                "totals": {"calls": 3, "input_tokens": 90, "output_tokens": 12,
                           "cached_input_share": 0.5, "total_cost_usd": 0.25},
            },
        )
        [entry] = items(section(model, "run"))
        [table] = blocks(entry, "table")
        self.assertEqual(
            table["columns"][:6],
            ["wave / agent", "calls", "input tok", "cached", "output tok", "cost"],
        )
        self.assertIn("50.0%", [row[3] for row in table["rows"]])

    def test_an_unpriced_run_says_it_is_unpriced(self) -> None:
        self.assertIn("unpriced one", text_of(section(self.model, "run")))

    def test_every_field_in_the_store_is_accounted_for(self) -> None:
        """Printed, folded into a richer block, or named as held. No fourth."""
        accounting = section(self.model, "accounting")
        [entry] = items(accounting)
        [table] = blocks(entry, "table")
        counted: dict[str, int] = {}
        for row in table["rows"]:
            counted[row[0]] = int(row[1]) + int(row[2]) + int(row[3])
        for node in self.store.nodes():
            if node.scope not in (None, "film"):
                continue
            prefix = f"{node.type}_"
            self.assertIn(prefix, counted, f"{prefix} is on no accounting row")
            self.assertGreaterEqual(counted[prefix], len(node.fields or {}))

    def test_a_held_field_is_named_rather_than_merely_absent(self) -> None:
        """A held field is spelled out in its own column, not merely missing."""
        accounting = section(self.model, "accounting")
        [entry] = items(accounting)
        [table] = blocks(entry, "table")
        held = {row[0]: row[4] for row in table["rows"]}
        self.assertIn("weather", held["frame_"])
        self.assertNotEqual(held["dlg_"], "—")


class ThePackageBundles(WikiCase):
    """Part Seven — generation packages at the end of the document."""

    def setUp(self) -> None:
        super().setUp()
        _populate(self)

    def test_packages_part_is_last(self) -> None:
        model = build_wiki_model(scoped(self.store, "film"), scope="film")
        self.assertIn("packages", model["parts"])
        self.assertEqual(model["parts"][-1], "packages")
        self.assertTrue(has_section(model, "packages"))

    def test_media_passes_are_image_then_video_then_dialogue(self) -> None:
        """Three batch passes — not interleaved image/sound/video per frame."""
        model = build_wiki_model(scoped(self.store, "film"), scope="film")
        self.assertTrue(has_section(model, "packages"))
        self.assertTrue(has_section(model, "packages_image"))
        self.assertTrue(has_section(model, "packages_video"))
        self.assertTrue(has_section(model, "packages_dialogue"))
        # Document section order: glossary, then IMAGE, VIDEO, DIALOGUE.
        ids = [
            s["id"]
            for s in model["sections"]
            if str(s.get("id") or "").startswith("packages")
        ]
        self.assertEqual(
            ids,
            ["packages", "packages_image", "packages_video", "packages_dialogue"],
        )

        image = section(model, "packages_image")
        video = section(model, "packages_video")
        dialogue = section(model, "packages_dialogue")
        image_titles = [i.get("title") or "" for i in items(image)]
        video_titles = [i.get("title") or "" for i in items(video)]
        dlg_titles = [i.get("title") or "" for i in items(dialogue)]
        self.assertTrue(any("Pass · IMAGE" in t for t in image_titles))
        self.assertTrue(any("frame_scene_0001_0001 · image" in t for t in image_titles))
        self.assertTrue(any("frame_scene_0001_0001 · video" in t for t in video_titles))
        self.assertTrue(any("frame_scene_0001_0001 · dialogue" in t for t in dlg_titles))
        # No interleaved package cards that mix all three leaves.
        self.assertFalse(any("· package" in t and "Pass" not in t for t in image_titles))
        body = text_of(dialogue)
        self.assertIn("Close the ledger", body)
        self.assertIn("§SOUND§", text_of(dialogue))
        self.assertIn("§IMAGE§", text_of(image))
        self.assertIn("§VIDEO§", text_of(video))


class APartialRun(WikiCase):
    """A person runs this mid-pipeline, and that is the common case."""

    def test_an_empty_store_renders(self) -> None:
        model = build_wiki_model(self.store)
        self.assertEqual(model["format"], MODEL_FORMAT)
        self.assertTrue(model["sections"])
        self.assertIn("holds no cut yet", model["cover"]["siblings"])

    def test_one_node_renders(self) -> None:
        self.write("cast_ren", "2", "cast_agent", fields={"name": "Ren"})
        model = build_wiki_model(self.store)
        self.assertIn("cast_ren", json.dumps(model))

    def test_scenes_with_no_frames_render_and_say_so(self) -> None:
        """Wave 6 never happened. The document must not imply it is empty."""
        self.write("scene_0001", "4", "scene_agent",
                   fields={"title": "the ledger", "delivery_order": 1})
        model = build_wiki_model(self.store)
        cut = section(model, "cut")
        self.assertTrue(items(cut))
        self.assertFalse([i for i in items(cut) if i.get("kind") == "frame"])
        stand = text_of(section(model, "stand"))
        self.assertIn("no frame in this cut", stand)

    def test_a_store_with_no_container_says_there_is_no_piece(self) -> None:
        self.write("cast_ren", "2", "cast_agent", fields={"name": "Ren"})
        model = build_wiki_model(self.store)
        self.assertFalse(has_section(model, "cut"))
        self.assertIn("no piece here yet", text_of(section(model, "stand")))

    def test_a_dangling_pointer_does_not_raise(self) -> None:
        self.write("scene_0001", "4", "scene_agent", fields={
            "title": "the ledger", "location": "loc_nobody_declared",
            "cast_present": ["cast_nobody"], "delivery_order": 1,
        })
        model = build_wiki_model(self.store)
        rendered = json.dumps(model)
        self.assertIn("loc_nobody_declared", rendered)
        self.assertIn("cast_nobody", rendered)

    def test_a_node_whose_fields_are_not_a_dict_does_not_raise(self) -> None:
        self.store.write_node(cid="lore_odd", type="lore", wave="3",
                              authored_by="lore_agent", run=RUN, fields={},
                              body="a body and no fields")
        build_wiki_model(self.store)

    def test_no_scope_renders_the_whole_project_and_says_so(self) -> None:
        _populate(self)
        model = build_wiki_model(self.store)
        self.assertIsNone(model["scope"])
        self.assertIn("not a deliverable", model["cover"]["medium_note"])


class TheDocumentIsDeterministic(WikiCase):
    """Same store, same bytes. A view nobody can diff is a view nobody checks."""

    def setUp(self) -> None:
        super().setUp()
        _populate(self)

    def test_two_builds_agree(self) -> None:
        first = json.dumps(build_wiki_model(scoped(self.store, "film"), scope="film"))
        second = json.dumps(build_wiki_model(scoped(self.store, "film"), scope="film"))
        self.assertEqual(first, second)

    def test_the_typed_document_and_the_dict_agree(self) -> None:
        document = build_wiki_document(scoped(self.store, "film"), scope="film")
        self.assertEqual(
            document.to_dict(), build_wiki_model(scoped(self.store, "film"), scope="film")
        )
        self.assertTrue(all(s.title for s in document.sections))

    def test_the_parts_are_in_the_order_a_reader_needs_them(self) -> None:
        model = build_wiki_model(scoped(self.store, "film"), scope="film")
        self.assertEqual(model["parts"], [part for part, _ in PARTS])

    def test_the_scope_is_read_off_a_scoped_store_when_none_is_named(self) -> None:
        model = build_wiki_model(scoped(self.store, "film"))
        self.assertEqual(model["scope"], "film")


class ItDoesNotTouchTheStore(WikiCase):
    """The store keeps pointers and the views resolve them. Both halves."""

    def test_building_the_model_changes_nothing(self) -> None:
        _populate(self)
        before = _snapshot(self.store)
        patches = len(self.store.patches_for("chr_0001"))

        build_wiki_model(scoped(self.store, "film"), scope="film", total_rows=500)

        self.assertEqual(_snapshot(self.store), before)
        self.assertEqual(len(self.store.patches_for("chr_0001")), patches)
        stored = self.store.node("chr_0001")
        assert stored is not None
        self.assertIn("prop_ledger", stored.fields["line"])
        self.assertNotIn("the ledger", stored.fields["line"])

    def test_the_body_reads_as_english_on_the_page(self) -> None:
        self.write("cast_ren", "2", "cast_agent", fields={"name": "Ren"})
        self.write("prop_ledger", "2", "prop_agent", fields={"name": "the ledger"})
        self.write("chr_0007", "3", "chrono_agent",
                   fields={"extent": "(r0412-r0428)"},
                   body="cast_ren refuses cast_nobody over prop_ledger")
        rendered = text_of(section(build_wiki_model(self.store), "chr"))
        self.assertIn("Ren refuses cast_nobody over the ledger", rendered)


class EveryNamespaceReachesThePage(WikiCase):
    """A node type added tomorrow must not silently vanish from the document."""

    def setUp(self) -> None:
        super().setUp()
        for prefix, namespace in canon.NAMESPACES.items():
            cid = _sample_cid(prefix, namespace)
            self.write(cid, namespace.wave, namespace.agent, fields=_sample_fields(prefix))

    def test_every_namespace_is_accounted_for(self) -> None:
        model = build_wiki_model(self.store)
        [entry] = items(section(model, "accounting"))
        [table] = blocks(entry, "table")
        listed = {row[0] for row in table["rows"]}
        for prefix in canon.NAMESPACES:
            self.assertIn(prefix, listed, f"{prefix} is on no accounting row")

    def test_every_node_reaches_the_page_somewhere(self) -> None:
        """A namespace this outline never learned still gets a heading."""
        model = build_wiki_model(self.store)
        rendered = json.dumps(model, ensure_ascii=False)
        for prefix, namespace in canon.NAMESPACES.items():
            cid = _sample_cid(prefix, namespace)
            self.assertIn(cid, rendered, f"{prefix} never reached the page")

    def test_a_prefix_canon_does_not_own_is_printed_under_elsewhere(self) -> None:
        """It belongs to no registry, so a registry walk would drop it entirely."""
        self.write("zzz_something", "3", "lore_agent",
                   fields={"name": "the thing nobody minted"})
        model = build_wiki_model(self.store)
        stray = section(model, "unnamespaced")
        self.assertIn("the thing nobody minted", text_of(stray))
        self.assertIn("belongs to no registry", text_of(stray))

    def test_every_namespace_is_in_the_census(self) -> None:
        model = build_wiki_model(self.store)
        [entry] = items(section(model, "census"))
        [table] = blocks(entry, "table")
        listed = {row[0] for row in table["rows"]}
        for prefix in canon.NAMESPACES:
            self.assertIn(prefix, listed, f"{prefix} is in no census row")


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _sample_cid(prefix: str, namespace: canon.Namespace) -> str:
    """One well-formed id in this namespace, minted through canon rather than typed.

    Minted rather than spelled here because §6 is the file that changes: a
    namespace that becomes owner-scoped tomorrow should produce a different id
    tomorrow, and a test that hardcoded `mov_0001` would keep asserting the wiki
    renders an id the pipeline no longer writes.
    """
    if namespace.form == canon.ORDINAL:
        return canon.mint_ordinal(prefix, 1)
    if namespace.form == canon.OWNED:
        owner_prefix = namespace.owner_prefix or "scene_"
        owner = _sample_cid(owner_prefix, canon.NAMESPACES[owner_prefix])
        if getattr(namespace, "owned_sequence", False):
            return canon.mint_owned_ordinal(prefix, owner, 1)
        return canon.mint_owned(prefix, owner, "sample")
    return canon.mint_named(prefix, "sample")


def _sample_fields(prefix: str) -> dict[str, Any]:
    """Enough of a node to be recognisable, and nothing a builder depends on."""
    fields: dict[str, Any] = {"name": f"a {prefix.rstrip('_')} node"}
    if prefix in ("dlg_", "dlgx_"):
        fields = {"speaker": "cast_sample", "line": "a line", "text": "a line"}
    if prefix == "chr_":
        fields = {"extent": "r0001-r0002", "lane": "lane_1", "lane_seq": 1}
    if prefix == "frame_":
        fields["view"] = "orb_000"
    return fields


def _snapshot(store: Store) -> str:
    return json.dumps(
        {
            "nodes": [
                [n.guid, n.cid, n.type, n.wave, n.scope, n.authored_by, n.run,
                 n.version, n.fields, n.body, n.locked, n.stale, n.stale_reason,
                 n.cid_history]
                for n in store.nodes()
            ],
            "edges": [
                [e.id, e.from_cid, e.to_cid, e.type, e.evidence, e.span_from, e.span_to]
                for e in store.edges()
            ],
        },
        ensure_ascii=False,
        sort_keys=True,
    )


if __name__ == "__main__":  # pragma: no cover - convenience
    unittest.main()
