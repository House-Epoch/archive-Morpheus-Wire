"""Wave 8 — what the page must show, and what it must never do to show it.

The wiki is the artifact a person opens to read what the pipeline produced, and
every test here is about a fact the graph already knows that a reader could
otherwise not see: which line was invented and which was extracted, which tier
authorised an addition, which of the two orders a chrono event sits in, which
slice of a location's wrap a frame was drawn against, what nobody claimed, and
what the run cost.

Three of them are refusals rather than features. **Provenance is printed empty.**
A section that only appeared when it had rows would be indistinguishable from a
check that never ran, and the emptiness of that section is the only way a STRICT
run is verifiable at all. **A namespace this outline has never heard of still
reaches the page**, because a node type added tomorrow must not silently vanish.
And **nothing is corrected on the way**: a malformed id, a pointer at nothing and
a view this layer cannot parse all arrive on the page exactly as written.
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
from storyatom.store import Store  # noqa: E402
from storyatom.wiki.model import (  # noqa: E402
    MODEL_FORMAT,
    PARTS,
    build_wiki_document,
    build_wiki_model,
)

RUN = "r_0007"
HUMAN = "human:nik"


def section(model: dict[str, Any], section_id: str) -> dict[str, Any]:
    return next(s for s in model["sections"] if s.get("id") == section_id)


def has_section(model: dict[str, Any], section_id: str) -> bool:
    return any(s.get("id") == section_id for s in model["sections"])


def titles(sec: dict[str, Any]) -> list[str]:
    return [item["title"] for item in sec.get("items") or []]


def text_of(sec: dict[str, Any]) -> str:
    return "\n".join(
        [*(sec.get("body") or [])]
        + [
            f"{item.get('title', '')}\n{item.get('text', '')}"
            for item in sec.get("items") or []
        ]
    )


class WikiCase(unittest.TestCase):
    """One store per test, and it is closed before the directory is removed.

    Windows holds a lock on an open SQLite file, so a leaked connection has to
    fail in teardown rather than in the assertion that matters.
    """

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="storyatom-wiki-"))
        self.store = Store.open(self.dir, "harbour")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(self.store.close)

    def write(self, cid: str, wave: str, agent: str, **kwargs: Any) -> None:
        self.store.write_node(
            cid=cid,
            type=cid.split("_")[0],
            wave=wave,
            authored_by=agent,
            run=RUN,
            **kwargs,
        )


class OneOfEach(WikiCase):
    """A store carrying one node in every namespace canon §6 owns.

    The point is coverage of the *outline*, not of the fiction: if a namespace
    exists and the wiki cannot find a heading for it, that is a page with a hole
    in it, and the hole is invisible to anyone who does not already know the
    namespace exists.
    """

    def setUp(self) -> None:
        super().setUp()
        for prefix, namespace in canon.NAMESPACES.items():
            cid = _sample_cid(prefix, namespace)
            self.write(cid, namespace.wave, namespace.agent, fields=_sample_fields(prefix))

    def test_every_namespace_reaches_the_page(self) -> None:
        model = build_wiki_model(self.store)
        rendered = json.dumps(model, ensure_ascii=False)
        for prefix, namespace in canon.NAMESPACES.items():
            cid = _sample_cid(prefix, namespace)
            self.assertIn(cid, rendered, f"{prefix} never reached the page")

    def test_every_part_of_the_outline_is_present(self) -> None:
        model = build_wiki_model(self.store)
        # `elsewhere` is the one part that only appears when something lands in
        # it, and nothing here is outside canon §6.
        expected = [part for part, _ in PARTS if part != "elsewhere"]
        self.assertEqual(model["parts"], expected)
        for part in expected:
            self.assertTrue(has_section(model, f"part_{part}"), f"{part} has no heading")

    def test_the_document_is_deterministic(self) -> None:
        first = json.dumps(build_wiki_model(self.store), ensure_ascii=False, sort_keys=False)
        second = json.dumps(build_wiki_model(self.store), ensure_ascii=False, sort_keys=False)
        self.assertEqual(first, second)
        self.assertEqual(build_wiki_model(self.store)["format"], MODEL_FORMAT)

    def test_the_typed_document_and_the_dict_agree(self) -> None:
        """The renderer consumes the typed shape; the JSON is the same view."""
        document = build_wiki_document(self.store)
        self.assertEqual(document.to_dict(), build_wiki_model(self.store))
        self.assertTrue(all(s.title for s in document.sections))


class TheDialogue(WikiCase):
    """An authored line is legible as authored, beside the line it rewords."""

    def setUp(self) -> None:
        super().setUp()
        self.write("cast_ren", "2", "cast_agent", fields={"name": "Ren"})
        self.write(
            "dlg_0042", "2.5", "dialogue_agent",
            fields={"speaker": "cast_ren", "line": "I never said that.", "mode": "spoken"},
        )
        self.write(
            "dlgx_0004", "3.2", "dlgx_agent",
            fields={
                "speaker": "cast_ren",
                "text": "Then say it again.",
                "rewords": "dlg_0042",
                "mode": "spoken",
            },
            tags={"freedom": "balanced"},
        )

    def test_source_dialogue_is_delivered_blocked_by_speaker(self) -> None:
        model = build_wiki_model(self.store)
        [block] = section(model, "dlg")["items"]
        [row] = block["dialogue_block"]
        self.assertEqual(row["speaker_name"], "Ren")
        self.assertEqual(row["line"], "I never said that.")
        self.assertFalse(row["authored"])

    def test_an_authored_line_is_marked_and_paired_with_its_original(self) -> None:
        model = build_wiki_model(self.store)
        authored = section(model, "dlgx")
        self.assertEqual(authored["heading"], "Authored dialogue (1)")
        [entry] = authored["items"]
        self.assertIn(AUTHORED_MARK, entry["title"])
        self.assertIn("rewords dlg_0042", entry["title"])

        original, rewrite = entry["dialogue_block"]
        # Both lines, both verbatim, and the reader decides.
        self.assertEqual(original["line"], "I never said that.")
        self.assertFalse(original["authored"])
        self.assertEqual(rewrite["line"], f"{AUTHORED_MARK}Then say it again.")
        self.assertTrue(rewrite["authored"])
        self.assertEqual(rewrite["rewords"], "dlg_0042")

    def test_the_two_namespaces_are_never_one_section(self) -> None:
        """Collapse them and a STRICT run can no longer be read off the page."""
        model = build_wiki_model(self.store)
        self.assertTrue(has_section(model, "dlg"))
        self.assertTrue(has_section(model, "dlgx"))

    def test_a_rewords_pointer_at_nothing_stays_visible(self) -> None:
        self.write(
            "dlgx_0005", "3.2", "dlgx_agent",
            fields={"speaker": "cast_ren", "text": "And again.", "rewords": "dlg_9999"},
        )
        model = build_wiki_model(self.store)
        entry = next(
            item for item in section(model, "dlgx")["items"] if item["cid"] == "dlgx_0005"
        )
        self.assertIn("rewords dlg_9999", entry["title"])
        self.assertIn("dlg_9999", [row["cid"] for row in entry["dialogue_block"]])


class Provenance(WikiCase):
    """Which tier authorised what — and the section that is proof when empty."""

    def test_a_strict_store_prints_the_section_and_says_it_is_empty(self) -> None:
        self.write("cast_ren", "2", "cast_agent", fields={"name": "Ren"}, tags={"wave": "2"})
        model = build_wiki_model(self.store)
        provenance = section(model, "provenance")
        self.assertEqual(provenance["heading"], "What the source did not supply (0)")
        [entry] = provenance["items"]
        self.assertEqual(entry["kind"], "empty")
        self.assertIn("emptiness is the proof", entry["text"])

    def test_freedom_tagged_nodes_are_grouped_by_the_tier_that_let_them_in(self) -> None:
        self.write("cast_ren", "2", "cast_agent", fields={"name": "Ren"})
        self.write(
            "cast_invented", "2", "cast_agent",
            fields={"name": "the invented ferryman"},
            tags={"freedom": "creative"},
        )
        self.write(
            "dlgx_0004", "3.2", "dlgx_agent",
            fields={"speaker": "cast_ren", "text": "Then say it again."},
            tags={"freedom": "balanced"},
        )
        model = build_wiki_model(self.store)
        provenance = section(model, "provenance")
        self.assertEqual(provenance["heading"], "What the source did not supply (2)")
        # Grouped by tier, in the canon's own order: balanced, then creative.
        groups = [i["title"] for i in provenance["items"] if i["kind"] == "group"]
        self.assertEqual(groups, ["balanced (1)", "creative (1)"])
        cids = [i["cid"] for i in provenance["items"] if i["kind"] == "node"]
        self.assertEqual(cids, ["dlgx_0004", "cast_invented"])

    def test_the_flattened_tag_spelling_is_read_too(self) -> None:
        """Stores in the wild carry `freedom/creative` -> `true`."""
        self.write(
            "lore_invented", "3", "lore_agent",
            fields={"name": "a history nobody wrote down"},
            tags={"freedom/creative": "true"},
        )
        model = build_wiki_model(self.store)
        self.assertIn(
            "lore_invented", [i.get("cid") for i in section(model, "provenance")["items"]]
        )

    def test_an_authored_node_with_no_tier_is_reported_not_dropped(self) -> None:
        self.write(
            "dlgx_0004", "3.2", "dlgx_agent",
            fields={"speaker": "cast_ren", "text": "Then say it again."},
        )
        model = build_wiki_model(self.store)
        groups = [i["title"] for i in section(model, "provenance")["items"] if i["kind"] == "group"]
        self.assertEqual(groups, ["tier not recorded (1)"])


class TheTwoOrders(WikiCase):
    """Source order down the page, lane order along the thread, both visible."""

    def setUp(self) -> None:
        super().setUp()
        self.write("lane_1", "3", "chrono_agent", fields={"name": "the harbour, forwards"})
        self.write("lane_2", "3", "chrono_agent", fields={"name": "six years earlier"})
        # chr_0002 is the flashback: second on the page, and the source's own
        # sequence puts it first in the lane it belongs to.
        self.write(
            "chr_0001", "3", "chrono_agent",
            fields={"lane": "lane_1", "lane_seq": 1, "extent": "r0001-r0010"},
            body="Ren opens the ledger",
        )
        self.write(
            "chr_0002", "3", "chrono_agent",
            fields={"lane": "lane_2", "lane_seq": 2, "extent": "r0011-r0020"},
            body="Six years earlier, the ferry sinks",
        )
        self.write(
            "chr_0003", "3", "chrono_agent",
            fields={"lane": "lane_2", "lane_seq": 1, "extent": "r0040-r0050"},
            body="Six years earlier, the ferry leaves",
        )

    def test_lanes_are_declared_threads_with_their_events_counted(self) -> None:
        chrono = section(build_wiki_model(self.store), "chr")
        self.assertEqual(chrono["heading"], "Chronology (3)")
        self.assertIn("Lanes declared (2)", titles(chrono))
        self.assertIn("the harbour, forwards · 1 event", titles(chrono))
        self.assertIn("six years earlier · 2 events", titles(chrono))

    def test_the_lane_tag_travels_with_every_event(self) -> None:
        chrono = section(build_wiki_model(self.store), "chr")
        self.assertIn("chr_0001 · on the harbour, forwards", titles(chrono))
        self.assertIn("chr_0002 · on six years earlier", titles(chrono))

    def test_a_flashback_is_named_where_the_two_orders_disagree(self) -> None:
        chrono = section(build_wiki_model(self.store), "chr")
        rendered = text_of(chrono)
        self.assertIn("story order · chr_0003 → chr_0002", rendered)
        self.assertIn("story order and page order disagree at:", rendered)
        # And the lane that runs with the page says so rather than staying silent.
        self.assertIn("story order and page order agree along this lane", rendered)

    def test_the_gap_between_two_events_is_printed(self) -> None:
        """Read out of the extents the agent wrote, never counted."""
        chrono = section(build_wiki_model(self.store), "chr")
        self.assertIn("gap · r0021–r0039 (19 rows between events)", titles(chrono))

    def test_an_event_on_no_declared_lane_is_still_reported(self) -> None:
        self.write("chr_0004", "3", "chrono_agent", fields={"extent": "r0060"}, body="a fourth")
        chrono = section(build_wiki_model(self.store), "chr")
        self.assertIn("On no declared lane (1)", titles(chrono))


class Geometry(WikiCase):
    """A frame carries one view, and the wrap slice is what makes it drawable."""

    def setUp(self) -> None:
        super().setUp()
        self.write(
            "loc_harbour", "2", "location_agent",
            fields={
                "name": "the Harbour",
                "facing": "the seaward end of the jetty",
                "orbital": {
                    "000": "the jetty head, ropes coiled",
                    "060": "the chandlery door",
                    "120": "the slipway",
                    "180": "the harbour office, lit",
                    "240": "the fish dock",
                    # 300 deliberately absent — a gap in a wrap is a fact.
                },
            },
        )
        self.write("cast_ren", "2", "cast_agent", fields={"name": "Ren"})
        self.write(
            "dlg_0042", "2.5", "dialogue_agent",
            fields={"speaker": "cast_ren", "line": "I never said that."},
        )
        self.write("scene_0001", "4", "scene_agent", fields={"title": "The office"})
        self.write(
            "beat_0001", "5", "beat_agent",
            fields={"scene_id": "scene_0001", "events": ["evt_0009"]},
        )
        self.write(
            "frame_0001", "6", "frame_agent",
            fields={
                "evt_id": "evt_0009",
                "location": "loc_harbour",
                "view": "orb_180",
                "subjects": ["cast_ren"],
                "dialogue": ["dlg_0042"],
            },
        )

    def test_the_location_wrap_is_expanded_slice_by_slice(self) -> None:
        loc = section(build_wiki_model(self.store), "loc")
        rendered = text_of(loc)
        self.assertIn("wrap · orbital (from outside), measured from the seaward end", rendered)
        self.assertIn("180° — the harbour office, lit", rendered)
        # The slice nobody declared is reported rather than smoothed over.
        self.assertIn("300° — (no slice declared)", rendered)

    def test_a_frame_shows_its_view_the_place_it_faces_and_the_slice(self) -> None:
        cut = section(build_wiki_model(self.store), "cut")
        frame = next(item for item in cut["items"] if item.get("cid") == "frame_0001")
        self.assertIn("view · orbital 180° (from outside) · facing the Harbour", frame["text"])
        self.assertIn("wrap · loc_harbour orbital 180° — the harbour office, lit", frame["text"])

    def test_a_frame_delivers_its_lines_with_the_speaker(self) -> None:
        cut = section(build_wiki_model(self.store), "cut")
        frame = next(item for item in cut["items"] if item.get("cid") == "frame_0001")
        self.assertIn("delivers · 1 line", frame["text"])
        self.assertIn("REN: I never said that.", frame["text"])

    def test_the_frame_hangs_under_its_beat_through_an_undeclared_event(self) -> None:
        """`evt_0009` is a node nobody declared, and it is still the join."""
        cut = section(build_wiki_model(self.store), "cut")
        order = [item.get("cid") or item["title"] for item in cut["items"]]
        self.assertLess(order.index("beat_0001"), order.index("frame_0001"))
        self.assertNotIn(
            "Not placed under a container (1)", [item["title"] for item in cut["items"]]
        )

    def test_a_view_this_layer_cannot_read_is_printed_as_written(self) -> None:
        self.write(
            "frame_0002", "6", "frame_agent",
            fields={"location": "loc_harbour", "view": "sideways_ish"},
        )
        cut = section(build_wiki_model(self.store), "cut")
        frame = next(item for item in cut["items"] if item.get("cid") == "frame_0002")
        self.assertIn("view · sideways_ish — not one of the six slices", frame["text"])


class Coverage(WikiCase):
    """The honest half, and it belongs in the document rather than only in REPORT.md."""

    def setUp(self) -> None:
        super().setUp()
        self.write("cast_ren", "2", "cast_agent", fields={"name": "Ren"})
        self.write(
            "chr_0007", "3", "chrono_agent",
            fields={"extent": "(r0412-r0428)"},
            body="cast_ren refuses cast_nobody over prop_ledger",
        )

    def test_unclaimed_rows_are_listed_when_the_source_length_is_known(self) -> None:
        absent = section(build_wiki_model(self.store, total_rows=500), "absent")
        rendered = text_of(absent)
        self.assertIn("17 of 500 rows claimed", rendered)
        self.assertIn("r0001–r0411", rendered)
        self.assertIn("r0429–r0500", rendered)

    def test_coverage_says_so_when_it_could_not_be_measured(self) -> None:
        """Silence would read exactly like complete coverage."""
        absent = section(build_wiki_model(self.store), "absent")
        self.assertIn("not measured", titles(absent))

    def test_dangling_ids_are_named_with_the_node_that_wrote_them(self) -> None:
        absent = section(build_wiki_model(self.store), "absent")
        row = next(item for item in absent["items"] if item.get("cid") == "cast_nobody")
        self.assertIn("written on chr_0007", row["text"])

    def test_a_stale_node_is_reported_in_both_places(self) -> None:
        self.store.flag_stale([("chr_0007", "cast_ren changed under it")], author=HUMAN, run=RUN)
        model = build_wiki_model(self.store)
        self.assertIn(
            "cast_ren changed under it", text_of(section(model, "absent"))
        )
        # And on the node itself, because a flag nobody sees is a flag nobody acts on.
        self.assertIn("chr_0007 · stale", titles(section(model, "chr")))


class TheInvoice(WikiCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("cast_ren", "2", "cast_agent", fields={"name": "Ren"})

    def test_the_bill_is_printed_per_wave_and_per_agent_with_the_cached_share(self) -> None:
        usage = {
            "totals": {
                "calls": 3, "input_tokens": 1000, "output_tokens": 100,
                "total_cost_usd": 0.05, "cached_input_share": 0.4, "currency": "USD",
            },
            "by_wave_agent": {
                "2": {
                    "wave": "2",
                    "agents": {
                        "cast_agent": {
                            "calls": 1, "input_tokens": 400, "output_tokens": 40,
                            "total_cost_usd": 0.02, "cached_input_share": 0.25,
                        }
                    },
                    "subtotal": {
                        "calls": 1, "input_tokens": 400, "output_tokens": 40,
                        "total_cost_usd": 0.02, "cached_input_share": 0.25,
                    },
                }
            },
            "calls": [
                {"agent": "cast_agent", "wave": "2", "model": "grok-4.3",
                 "request_meta": {"tier": "grok-4.3"}}
            ],
            "invoice": {"line_count": 3, "grand_total_usd": 0.05, "currency": "USD"},
        }
        run = section(build_wiki_model(self.store, usage=usage), "run")
        rendered = text_of(run)
        self.assertIn("wave 2 · grok-4.3", titles(run))
        self.assertIn("cast_agent · grok-4.3", titles(run))
        self.assertIn("(25.0% cached)", rendered)
        self.assertIn("$0.050000", rendered)
        self.assertIn("Grand total", titles(run))

    def test_an_unpriced_render_says_so_rather_than_printing_zero(self) -> None:
        run = section(build_wiki_model(self.store), "run")
        self.assertIn("not priced", titles(run))
        self.assertIn("not a free run", text_of(run))


class TheFallback(WikiCase):
    """A node type added tomorrow must not silently vanish from the page."""

    def test_a_prefix_no_namespace_owns_still_gets_a_heading(self) -> None:
        self.store.write_node(
            cid="zzz_something", type="zzz", wave="3", authored_by="lore_agent", run=RUN,
            fields={"name": "the thing nobody minted"},
        )
        model = build_wiki_model(self.store)
        stray = section(model, "unnamespaced")
        self.assertEqual(titles(stray), ["the thing nobody minted"])
        self.assertIn("elsewhere", model["parts"])

    def test_a_malformed_id_reaches_the_page_unrepaired(self) -> None:
        self.store.write_node(
            cid="cast_Ren_42", type="cast", wave="2", authored_by="cast_agent", run=RUN,
            fields={"name": "Ren, again"},
        )
        self.assertIn("cast_Ren_42", json.dumps(build_wiki_model(self.store)))

    def test_a_canon_namespace_the_outline_does_not_name_lands_by_its_wave(self) -> None:
        """The outline names `vw_` nowhere; it is minted at 3.5, so it reads as story."""
        self.write("vw_0001", "3.5", "viewer_agent", fields={"title": "what the viewer knows"})
        model = build_wiki_model(self.store)
        self.assertEqual(section(model, "vw")["part"], "story")

    def test_fields_render_in_the_order_the_agent_wrote_them(self) -> None:
        self.write(
            "lore_tide", "3", "lore_agent",
            fields={"name": "the tide", "zeta": "last", "alpha": "first"},
        )
        [entry] = section(build_wiki_model(self.store), "lore")["items"]
        self.assertLess(entry["text"].index("zeta"), entry["text"].index("alpha"))


class NothingIsHidden(WikiCase):
    """Arranging is not hiding: every key a node carries reaches the page once."""

    def test_a_location_prints_every_key_exactly_once(self) -> None:
        self.write(
            "loc_harbour", "2", "location_agent",
            fields={
                "name": "the Harbour",
                "facing": "the jetty",
                "scale": "open ground",
                "orbital": {"000": "the jetty head"},
            },
        )
        [entry] = section(build_wiki_model(self.store), "loc")["items"]
        self.assertEqual(entry["title"], "the Harbour")
        self.assertIn("scale: open ground", entry["text"])
        # Expanded rather than flattened, and flattened nowhere else.
        self.assertIn("000° — the jetty head", entry["text"])
        self.assertNotIn("orbital: ", entry["text"])
        self.assertEqual(entry["text"].count("the jetty head"), 1)

    def test_a_state_is_grouped_under_its_owner_with_its_cause_beside_the_name(self) -> None:
        self.write("cast_ren", "2", "cast_agent", fields={"name": "Ren"})
        self.write(
            "state_ren_oilskin", "3.5", "states_agent",
            fields={
                "cast_id": "cast_ren",
                "name": "soaked at the jetty",
                "cause": "walking back through the squall",
                "wardrobe": {"top": "oilskin"},
            },
        )
        states = section(build_wiki_model(self.store), "state")
        self.assertIn("Ren (1)", titles(states))
        self.assertIn(
            "soaked at the jetty · walking back through the squall", titles(states)
        )
        # Repeated in the title, never moved out of the body.
        entry = next(i for i in states["items"] if i.get("cid") == "state_ren_oilskin")
        self.assertIn("cause: walking back through the squall", entry["text"])

    def test_an_owned_node_whose_owner_is_undeclared_is_still_printed(self) -> None:
        self.write(
            "state_nobody_wet", "3.5", "states_agent",
            fields={"name": "wet", "cause": "the rain"},
        )
        states = section(build_wiki_model(self.store), "state")
        self.assertIn("state_nobody_wet", json.dumps(states))


class ItDoesNotTouchTheStore(WikiCase):
    """The store keeps pointers and the views resolve them. Both halves."""

    def test_building_the_model_changes_nothing(self) -> None:
        self.write("cast_ren", "2", "cast_agent", fields={"name": "Ren"})
        self.write(
            "dlg_0042", "2.5", "dialogue_agent",
            fields={"speaker": "cast_ren", "line": "I never said that."},
        )
        self.write(
            "chr_0007", "3", "chrono_agent",
            fields={"extent": "(r0412-r0428)"},
            body="cast_ren delivers dlg_0042",
        )
        before = _snapshot(self.store)
        patches = len(self.store.patches_for("chr_0007"))

        build_wiki_model(self.store, total_rows=500, usage={"totals": {}})

        self.assertEqual(_snapshot(self.store), before)
        self.assertEqual(len(self.store.patches_for("chr_0007")), patches)
        bullet = self.store.node("chr_0007")
        assert bullet is not None
        self.assertIn("dlg_0042", bullet.body)
        self.assertNotIn("I never said that.", bullet.body)

    def test_the_body_reads_as_english_on_the_page(self) -> None:
        self.write("cast_ren", "2", "cast_agent", fields={"name": "Ren"})
        self.write("prop_ledger", "2", "prop_agent", fields={"name": "the ledger"})
        self.write(
            "chr_0007", "3", "chrono_agent",
            fields={"extent": "(r0412-r0428)"},
            body="cast_ren refuses cast_nobody over prop_ledger",
        )
        chrono = section(build_wiki_model(self.store), "chr")
        rendered = text_of(chrono)
        self.assertIn("Ren refuses cast_nobody over the ledger", rendered)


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
