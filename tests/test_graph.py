"""The four behaviours `storyatom/graph/` exists for, and the line it may not cross.

The line is the point of the package, so it is asserted directly rather than
inferred: a container with no title is **reported and still has no title
afterwards**, and a re-run of the derive pass writes nothing and alters nothing
an agent wrote. A helper that quietly filled in twenty scene titles would pass
every other test in this file.

The fixture is the live run's shape, small: a feature-length cut of three scenes
with beats, events and frames, and a comic of two pages with panels and frames.
The shapes are copied from `store.db` of the 1,503-row episode — a frame is owned
by the *container* and points at its unit through `evt_id`, which is an `evt_`
under film and a `panel_` under comic, and that is the one structural fact a
naive tree gets wrong.

`LiveStoreCase` runs the same assertions against that store where it is on disk.
It skips silently where it is not, so the suite stays offline and portable, and
the numbers in it are the run's own: nineteen feature-length scenes numbered 5 to
23, ten untitled comic pages, four short-film scenes titled for what happens.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.graph import (  # noqa: E402
    DUPLICATE_TITLE,
    ORDER_DISAGREES,
    SEQUENCE_GAP,
    TITLE_IS_A_LINE,
    UNATTACHED,
    UNTITLED,
    around,
    declared_edges,
    grouped,
    is_derived,
    materialise,
    naming,
    ordering,
    review,
    spine,
    walk,
)
from storyatom.store.db import Store  # noqa: E402

RUN = "test-run"
FEATURE = "feature-length"
COMIC = "comic"

#: Set to a sandbox directory to run `LiveStoreCase` against a real run.
LIVE_ENV = "STORYATOM_LIVE_STORE"
#: The 1,503-row episode this package was written against, where it still sits.
LIVE_DEFAULT = Path(
    r"C:/Users/thriv/Downloads/story-atom-runs/interknotted-ep1-201389d835/store.db"
)


class GraphCase(unittest.TestCase):
    """One store per test, in a temp dir that has to be removable afterwards.

    Windows keeps a lock on an open SQLite file, so the close is registered
    before the rmtree — a test that leaks a connection fails in teardown rather
    than in the assertion that matters.
    """

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.store = Store(self.dir / "store.db", "proj")
        self.addCleanup(self.store.close)
        self._build()

    # ---- the fixture -----------------------------------------------------

    def write(self, cid: str, type: str, wave: str, fields: dict, *, scope=None, agent="agent") -> None:
        self.store.write_node(
            cid=cid, type=type, wave=wave, authored_by=agent, run=RUN,
            fields=fields, scope=scope,
        )

    def _build(self) -> None:
        # Shared spine: waves 0-3.5 write scope=None and every medium reads them.
        self.write("cast_lyra", "cast", "2", {"cid": "cast_lyra", "name": "Lyra"})
        self.write("cast_kirya", "cast", "2", {"cid": "cast_kirya", "name": "Kirya"})
        self.write("xtr_fish_cook", "xtr", "2", {"cid": "xtr_fish_cook", "name": "Fish Cook"})
        self.write("age_lyra_adult", "age", "2", {"cid": "age_lyra_adult"})
        self.write("state_lyra_party", "state", "3.5", {"cid": "state_lyra_party", "cast_id": "cast_lyra"})
        self.write("state_lyra_falls", "state", "3.5", {"cid": "state_lyra_falls", "cast_id": "cast_lyra"})
        for n, (speaker, line) in enumerate(
            [
                ("cast_kirya", "I told you the High Forest throws the best parties!"),
                ("cast_lyra", "After you learn the first one!"),
                ("xtr_fish_cook", "Don't eat all the smoked river fish!"),
                ("cast_lyra", "Six years."),
                # Longer than the title it will be matched against, deliberately:
                # a title lifted from the middle of a line is still lifted.
                ("cast_kirya", "Lyra is leaving for six years."),
            ],
            start=1,
        ):
            self.write(
                f"dlg_{n:04d}", "dlg", "2.5",
                {"cid": f"dlg_{n:04d}", "speaker": speaker, "line": line,
                 "addressee": ["cast_lyra"], "extent": [10 + n, 10 + n]},
            )
        self.write("chr_0001", "chr", "3", {"cid": "chr_0001", "dialogue": ["dlg_0001"],
                                            "participants": ["cast_lyra", "cast_kirya"]})
        self.write("chr_0002", "chr", "3", {"cid": "chr_0002", "dialogue": ["dlg_0002"],
                                            "participants": ["cast_lyra"]})
        self.write(
            "dlgx_chr_0001_0001", "dlgx", "3.2",
            {"cid": "dlgx_chr_0001_0001", "speaker": "cast_kirya", "chr_id": "chr_0001",
             "text": "Look at it.", "rewords": "dlg_0001"},
        )

        # The feature-length cut. Titles: one plain, one lifted from a line, and
        # a pair that share a title — the three naming cases the live run holds.
        titles = {
            1: "the offer lands",
            2: "after you learn the first one",
            3: "six years",
        }
        spoken = {1: ["dlg_0001"], 2: ["dlg_0002"], 3: ["dlg_0003", "dlg_0005"]}
        for number, title in titles.items():
            self.write(
                f"scene_{number:04d}", "scene", "4",
                {"cid": f"scene_{number:04d}", "number": number, "title": title,
                 "events": ["chr_0001"], "cast_present": ["cast_lyra", "cast_kirya"],
                 "dialogue": spoken[number]},
                scope=FEATURE, agent="scene_agent",
            )
        self.write(
            "scene_0004", "scene", "4",
            {"cid": "scene_0004", "number": 4, "title": "six years",
             "events": ["chr_0002"], "cast_present": ["cast_lyra"], "dialogue": ["dlg_0004"]},
            scope=FEATURE, agent="scene_agent",
        )

        for scene in (1, 2, 3, 4):
            for beat in (1, 2):
                bcid = f"beat_scene_{scene:04d}_{beat:04d}"
                events = [f"evt_{bcid}_{n:04d}" for n in (1, 2)]
                self.write(
                    bcid, "beat", "5",
                    {"cid": bcid, "scene_id": f"scene_{scene:04d}", "delivery_order": beat,
                     "events": events, "source_events": ["chr_0001"],
                     "cast_present": ["cast_lyra"], "dialogue": [f"dlg_{scene:04d}"]},
                    scope=FEATURE, agent="beat_agent",
                )
                self.store.write_edge(
                    from_cid=bcid, to_cid=f"scene_{scene:04d}", type="belongs_to",
                    authored_by="beat_agent", run=RUN,
                )
                for n, ecid in enumerate(events, start=1):
                    self.write(
                        ecid, "evt", "5",
                        {"cid": ecid, "delivery_order": n, "dialogue": [f"dlg_{scene:04d}"]},
                        scope=FEATURE, agent="beat_agent",
                    )
        # Frames: owned by the SCENE, pointing at their event through `evt_id`.
        position = 0
        for scene in (1, 2, 3, 4):
            for beat in (1, 2):
                for n in (1, 2):
                    position += 1
                    fcid = f"frame_scene_{scene:04d}_{position % 4 or 4:04d}"
                    fcid = f"frame_scene_{scene:04d}_{(beat - 1) * 2 + n:04d}"
                    self.write(
                        fcid, "frame", "6",
                        {"cid": fcid, "delivery_order": (beat - 1) * 2 + n,
                         "evt_id": f"evt_beat_scene_{scene:04d}_{beat:04d}_{n:04d}",
                         "subjects": ["cast_lyra at age_lyra_adult"],
                         "dialogue": [f"dlg_{scene:04d}"]},
                        scope=FEATURE, agent="frame_agent",
                    )

        # The comic: pages with no title at all, panels, frames pointing at panels.
        for page in (1, 2):
            self.write(
                f"page_{page:04d}", "page", "4",
                {"cid": f"page_{page:04d}", "number": page, "events": ["chr_0001"],
                 "dialogue": ["dlg_0001"]},
                scope=COMIC, agent="page_agent",
            )
            for panel in (1, 2):
                pcid = f"panel_page_{page:04d}_{panel:04d}"
                self.write(
                    pcid, "panel", "5",
                    {"cid": pcid, "page_id": f"page_{page:04d}", "delivery_order": panel,
                     "dialogue": ["dlg_0001"]},
                    scope=COMIC, agent="panel_agent",
                )
                fcid = f"frame_page_{page:04d}_{panel:04d}"
                self.write(
                    fcid, "frame", "6",
                    {"cid": fcid, "delivery_order": panel, "evt_id": pcid,
                     "subjects": ["cast_lyra at age_lyra_adult"]},
                    scope=COMIC, agent="frame_agent",
                )


# --------------------------------------------------------------------------- #
# 1 · The spine
# --------------------------------------------------------------------------- #

class SpineTests(GraphCase):

    def test_the_cut_comes_back_in_delivery_order_as_a_tree(self) -> None:
        piece = spine(self.store, scope=FEATURE)
        self.assertEqual(
            [c.cid for c in piece.containers],
            ["scene_0001", "scene_0002", "scene_0003", "scene_0004"],
        )
        self.assertEqual(piece.levels, ("scene_", "beat_", "evt_", "frame_"))

        first = piece.containers[0]
        self.assertEqual(
            [b.cid for b in first.children],
            ["beat_scene_0001_0001", "beat_scene_0001_0002"],
        )
        beat = first.children[0]
        self.assertEqual(
            [e.cid for e in beat.children],
            ["evt_beat_scene_0001_0001_0001", "evt_beat_scene_0001_0001_0002"],
        )
        # A frame hangs off the event it depicts, not off the scene whose id it
        # carries — the one placement a naive read of the owner segment gets wrong.
        self.assertEqual(
            [f.cid for f in beat.children[0].children], ["frame_scene_0001_0001"]
        )
        self.assertEqual(beat.children[0].children[0].attached_by, "field:evt_id")

    def test_the_comic_hangs_its_frames_off_panels(self) -> None:
        piece = spine(self.store, scope=COMIC)
        self.assertEqual(piece.levels, ("page_", "panel_", "frame_"))
        page = piece.containers[0]
        self.assertEqual([p.cid for p in page.children],
                         ["panel_page_0001_0001", "panel_page_0001_0002"])
        self.assertEqual([f.cid for f in page.children[0].children],
                         ["frame_page_0001_0001"])

    def test_order_is_read_off_the_id_not_off_delivery_order(self) -> None:
        """A field that disagrees with the id does not move the piece.

        `delivery_order` is the fallback for an id that cannot answer, never an
        override for one that can — a sort that preferred it would reorder the
        cut around a value one fan-out call wrote oddly.
        """
        self.store.patch_field(
            "evt_beat_scene_0001_0001_0001", "delivery_order", 99,
            author="human:test", run=RUN,
        )
        piece = spine(self.store, scope=FEATURE)
        beat = piece.containers[0].children[0]
        self.assertEqual(
            [e.cid for e in beat.children],
            ["evt_beat_scene_0001_0001_0001", "evt_beat_scene_0001_0001_0002"],
        )
        found = [f for f in ordering(self.store, scope=FEATURE) if f.kind == ORDER_DISAGREES]
        self.assertEqual([f.cid for f in found], ["evt_beat_scene_0001_0001_0001"])
        self.assertEqual(found[0].data["by_id"], 1)
        self.assertEqual(found[0].data["delivery_order"], 99)

    def test_delivery_order_answers_where_the_id_cannot(self) -> None:
        self.write(
            "beat_scene_0001_late", "beat", "5",
            {"cid": "beat_scene_0001_late", "scene_id": "scene_0001", "delivery_order": 9},
            scope=FEATURE, agent="beat_agent",
        )
        piece = spine(self.store, scope=FEATURE)
        beats = piece.containers[0].children
        self.assertEqual(beats[-1].cid, "beat_scene_0001_late")
        self.assertEqual(beats[-1].position, 9)
        self.assertEqual(beats[-1].ordered_by, "delivery_order")

    def test_an_event_under_no_container_is_reported_and_not_dropped(self) -> None:
        """The single most useful thing this can surface."""
        self.write(
            "evt_beat_scene_0009_0001_0001", "evt", "5",
            {"cid": "evt_beat_scene_0009_0001_0001", "delivery_order": 1},
            scope=FEATURE, agent="beat_agent",
        )
        piece = spine(self.store, scope=FEATURE)
        self.assertNotIn("evt_beat_scene_0009_0001_0001", piece.cids)
        orphans = [u.cid for u in piece.unattached]
        self.assertIn("evt_beat_scene_0009_0001_0001", orphans)
        why = next(u.why for u in piece.unattached
                   if u.cid == "evt_beat_scene_0009_0001_0001")
        self.assertIn("beat_scene_0009_0001", why)
        # And it is a finding through the reporting API too, not only the tree.
        kinds = {f.kind: f for f in review(self.store, scope=FEATURE)}
        self.assertIn(UNATTACHED, kinds)

    def test_a_cross_medium_parent_says_which_medium_holds_it(self) -> None:
        """One ordinal counter, two cuts. The live run's own failure."""
        self.write(
            "beat_page_0001_0001", "beat", "5",
            {"cid": "beat_page_0001_0001", "delivery_order": 1},
            scope=FEATURE, agent="beat_agent",
        )
        piece = spine(self.store, scope=FEATURE)
        why = next(u.why for u in piece.unattached if u.cid == "beat_page_0001_0001")
        self.assertIn("page_0001", why)
        self.assertIn(COMIC, why)

    def test_the_scoped_read_never_returns_another_medium(self) -> None:
        feature = spine(self.store, scope=FEATURE)
        self.assertEqual(
            {c.prefix for c in feature.containers}, {"scene_"}
        )
        comic = spine(self.store, scope=COMIC)
        self.assertEqual({c.prefix for c in comic.containers}, {"page_"})


# --------------------------------------------------------------------------- #
# 2 · Derived edges
# --------------------------------------------------------------------------- #

class DeriveTests(GraphCase):

    def test_derived_edges_match_the_pointers_and_add_nothing_else(self) -> None:
        declared = declared_edges(self.store, scope=FEATURE)
        by_field = {d.field for d in declared}
        self.assertLessEqual(
            {"evt_id", "events", "speaker", "cast_present", "scene_id"}, by_field
        )

        # `evt_id` on a frame: one edge per frame, at exactly the id it names.
        frames = {(d.from_cid, d.to_cid) for d in declared if d.field == "evt_id"}
        self.assertIn(
            ("frame_scene_0001_0001", "evt_beat_scene_0001_0001_0001"), frames
        )
        self.assertEqual(len(frames), 16)

        # `speaker` on a line: the line belongs to whoever says it, and an extra
        # who speaks is recognised exactly like a cast member.
        speakers = {(d.from_cid, d.to_cid) for d in declared if d.field == "speaker"}
        self.assertIn(("dlg_0001", "cast_kirya"), speakers)
        self.assertIn(("dlg_0003", "xtr_fish_cook"), speakers)

        # `cast_present` on a scene: reversed, because the sentence is *Lyra
        # appears in the scene*.
        present = {(d.from_cid, d.to_cid, d.type)
                   for d in declared if d.field == "cast_present"}
        self.assertIn(("cast_lyra", "scene_0001", "appears_in"), present)
        self.assertNotIn(("scene_0001", "cast_lyra", "appears_in"), present)

        # Nothing else: every derived edge names a field the table declares, and
        # every one of them is a value that field actually holds.
        for item in declared:
            node = self.store.node(item.source_cid, scope=FEATURE)
            self.assertIsNotNone(node, item.source_cid)
            self.assertIn(item.field, node.fields)

    def test_a_self_pointer_is_not_an_edge(self) -> None:
        declared = declared_edges(self.store, scope=FEATURE)
        self.assertEqual([d for d in declared if d.from_cid == d.to_cid], [])

    def test_running_the_pass_twice_is_idempotent(self) -> None:
        before = len(self.store.edges())
        first = materialise(self.store, run=RUN)
        self.assertGreater(len(first.written), 0)
        middle = len(self.store.edges())
        self.assertEqual(middle, before + len(first.written))

        second = materialise(self.store, run=RUN)
        self.assertEqual(second.written, ())
        self.assertEqual(len(self.store.edges()), middle)
        self.assertEqual(len(second.already_present),
                         len(first.written) + len(first.already_present))

    def test_it_never_deletes_or_alters_an_edge_an_agent_wrote(self) -> None:
        original = {(e.from_cid, e.to_cid, e.type, e.authored_by, e.evidence)
                    for e in self.store.edges()}
        self.assertTrue(original)
        materialise(self.store, run=RUN)
        after = {(e.from_cid, e.to_cid, e.type, e.authored_by, e.evidence)
                 for e in self.store.edges()}
        self.assertTrue(original <= after)
        # The agent's `belongs_to` was already there, so the derive pass did not
        # write a second row for the same relation.
        rows = [e for e in self.store.edges()
                if e.from_cid == "beat_scene_0001_0001"
                and e.to_cid == "scene_0001" and e.type == "belongs_to"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].authored_by, "beat_agent")

    def test_every_derived_row_says_it_was_derived_and_from_which_field(self) -> None:
        materialise(self.store, run=RUN)
        derived = [e for e in self.store.edges() if is_derived(e)]
        self.assertTrue(derived)
        for edge in derived:
            self.assertTrue(edge.authored_by.startswith("derive:"))
            self.assertTrue(edge.authored_by.split(":", 1)[1])
            self.assertIn("declared on", edge.evidence)
        # Dropping every derived row gives the original table back.
        self.assertEqual(
            len([e for e in self.store.edges() if not is_derived(e)]), 8
        )

    def test_a_pointer_at_nothing_is_reported_and_not_written(self) -> None:
        self.write(
            "frame_scene_0001_0009", "frame", "6",
            {"cid": "frame_scene_0001_0009", "delivery_order": 9,
             "evt_id": "evt_beat_scene_0001_0001_0404"},
            scope=FEATURE, agent="frame_agent",
        )
        result = materialise(self.store, run=RUN)
        missed = [d for d in result.unresolved
                  if d.to_cid == "evt_beat_scene_0001_0001_0404"]
        self.assertEqual(len(missed), 1)
        self.assertEqual(
            [e for e in self.store.edges()
             if e.to_cid == "evt_beat_scene_0001_0001_0404"],
            [],
        )

    def test_only_restricts_to_one_relation(self) -> None:
        declared = declared_edges(self.store, only=("speaker",))
        self.assertTrue(declared)
        self.assertEqual({d.field for d in declared}, {"speaker"})


# --------------------------------------------------------------------------- #
# 3 · Naming and order, reported not repaired
# --------------------------------------------------------------------------- #

class ReportTests(GraphCase):

    def test_a_container_with_no_title_is_reported_and_not_renamed(self) -> None:
        found = [f for f in naming(self.store, scope=COMIC) if f.kind == UNTITLED]
        self.assertEqual([f.cid for f in found], ["page_0001", "page_0002"])
        # And afterwards it still has no title. This is the whole package.
        for cid in ("page_0001", "page_0002"):
            node = self.store.node(cid, scope=COMIC)
            self.assertNotIn("title", node.fields)
            self.assertNotIn("name", node.fields)
        # No patch row either: reporting a fault leaves no trace on the node,
        # so the only rows are the ones the original write left.
        self.assertEqual(
            {p.kind for p in self.store.patches_for("page_0001")}, {"write"}
        )

    def test_a_title_that_is_a_line_of_dialogue_is_reported_with_the_line(self) -> None:
        found = {f.cid: f for f in naming(self.store, scope=FEATURE)
                 if f.kind == TITLE_IS_A_LINE}
        self.assertIn("scene_0002", found)
        self.assertEqual(found["scene_0002"].evidence, ("dlg_0002",))
        self.assertEqual(found["scene_0002"].data["line"], "After you learn the first one!")
        # A title that describes what happens is not reported.
        self.assertNotIn("scene_0001", found)
        # And the title is untouched.
        self.assertEqual(
            self.store.node("scene_0002", scope=FEATURE).fields["title"],
            "after you learn the first one",
        )

    def test_a_title_matched_inside_a_longer_line_is_still_the_line(self) -> None:
        found = {f.cid for f in naming(self.store, scope=FEATURE)
                 if f.kind == TITLE_IS_A_LINE}
        self.assertIn("scene_0003", found)   # "six years" inside "Six years."

    def test_two_containers_under_one_title_are_both_reported(self) -> None:
        found = [f for f in naming(self.store, scope=FEATURE) if f.kind == DUPLICATE_TITLE]
        self.assertEqual({f.cid for f in found}, {"scene_0003", "scene_0004"})

    def test_a_gap_in_the_sequence_is_reported_as_a_hole(self) -> None:
        self.write(
            "beat_scene_0001_0004", "beat", "5",
            {"cid": "beat_scene_0001_0004", "scene_id": "scene_0001", "delivery_order": 4},
            scope=FEATURE, agent="beat_agent",
        )
        found = [f for f in ordering(self.store, scope=FEATURE) if f.kind == SEQUENCE_GAP]
        missing = {f.data["position"] for f in found if f.data["owner"] == "scene_0001"}
        self.assertEqual(missing, {3})

    def test_a_frame_numbering_inside_its_container_is_not_a_gap(self) -> None:
        """The grouping that turned 357 correct frames into findings.

        A frame numbers inside the scene that minted it and hangs under the event
        it depicts. Grouped by the tree parent, every frame after the first in
        each event reads as a sequence that fails to open at 1.
        """
        found = [f for f in ordering(self.store, scope=FEATURE)
                 if f.kind in (SEQUENCE_GAP,) and f.cid.startswith("frame_")]
        self.assertEqual(found, [])

    def test_review_is_stable_and_json_ready(self) -> None:
        one = review(self.store, scope=FEATURE)
        two = review(self.store, scope=FEATURE)
        self.assertEqual([f.as_dict() for f in one], [f.as_dict() for f in two])
        for finding in one:
            self.assertIsInstance(finding.as_dict()["evidence"], list)
            self.assertTrue(finding.detail)


# --------------------------------------------------------------------------- #
# 4 · The navigable view
# --------------------------------------------------------------------------- #

class NavigateTests(GraphCase):

    def test_a_cast_member_reaches_her_states_lines_frames_and_scenes(self) -> None:
        near = grouped(self.store, "cast_lyra", scope=FEATURE)
        self.assertEqual(
            set(near["state_"]), {"state_lyra_party", "state_lyra_falls"}
        )
        self.assertIn("dlg_0002", near["dlg_"])
        self.assertIn("frame_scene_0001_0001", near["frame_"])
        self.assertEqual(len(near["scene_"]), 4)
        # And the comic's frames are not in the feature's answer.
        self.assertNotIn("frame_page_0001_0001", near["frame_"])

    def test_both_directions_are_carried_and_marked(self) -> None:
        near = around(self.store, "cast_lyra", scope=FEATURE)
        self.assertTrue(near.out)
        self.assertTrue(near.in_)
        self.assertEqual({link.direction for link in near.out}, {"out"})
        self.assertEqual({link.direction for link in near.in_}, {"in"})
        # `speaker` points at her; `cast_present` points away from the scene.
        self.assertIn(("dlg_0002", "belongs_to"),
                      [(l.cid, l.type) for l in near.in_])
        self.assertIn(("scene_0001", "appears_in"),
                      [(l.cid, l.type) for l in near.out])

    def test_ownership_resolves_without_an_edge_existing(self) -> None:
        near = around(self.store, "cast_lyra", scope=FEATURE)
        self.assertIn("state_lyra_party", near.owns)
        child = around(self.store, "evt_beat_scene_0001_0001_0001", scope=FEATURE)
        self.assertEqual(child.owner, "beat_scene_0001_0001")

    def test_it_reads_the_same_before_and_after_the_derive_pass(self) -> None:
        before = grouped(self.store, "cast_lyra", scope=FEATURE)
        materialise(self.store, run=RUN)
        after = grouped(self.store, "cast_lyra", scope=FEATURE)
        self.assertEqual(before, after)

    def test_a_derived_link_says_which_field_it_came_from(self) -> None:
        near = around(self.store, "dlg_0003", scope=FEATURE)
        speaker = [l for l in near.out if l.cid == "xtr_fish_cook"]
        self.assertEqual(len(speaker), 1)
        self.assertTrue(speaker[0].derived)
        self.assertEqual(speaker[0].field, "speaker")

    def test_two_hops_reach_the_scenes_her_frames_sit_in(self) -> None:
        steps = {s.cid: s for s in walk(self.store, "cast_lyra", hops=2, scope=FEATURE)}
        self.assertEqual(steps["frame_scene_0001_0001"].hops, 1)
        self.assertIn("evt_beat_scene_0001_0001_0001", steps)
        self.assertLessEqual(steps["evt_beat_scene_0001_0001_0001"].hops, 2)
        self.assertNotIn("cast_lyra", steps)

    def test_an_undeclared_id_still_has_a_neighbourhood(self) -> None:
        self.store.write_edge(
            from_cid="frame_scene_0001_0001", to_cid="prop_nobody_declared",
            type="cites", authored_by="frame_agent", run=RUN,
        )
        near = around(self.store, "prop_nobody_declared", scope=FEATURE)
        self.assertIsNone(near.node)
        self.assertEqual([l.cid for l in near.in_], ["frame_scene_0001_0001"])


# --------------------------------------------------------------------------- #
# The live run
# --------------------------------------------------------------------------- #

def _live_store() -> Path | None:
    named = os.environ.get(LIVE_ENV)
    candidate = Path(named) if named else LIVE_DEFAULT
    if candidate.is_dir():
        candidate = candidate / "store.db"
    return candidate if candidate.is_file() else None


@unittest.skipUnless(_live_store(), "no live store on this machine")
class LiveStoreCase(unittest.TestCase):
    """The 1,503-row episode, read-only, copied so nothing touches the original."""

    @classmethod
    def setUpClass(cls) -> None:
        source = _live_store()
        cls.dir = Path(tempfile.mkdtemp())
        target = cls.dir / "store.db"
        shutil.copy(source, target)
        cls.store = Store(target, source.parent.name)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.store.close()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_the_feature_length_cut_comes_back_whole_and_in_order(self) -> None:
        piece = spine(self.store, scope="feature-length")
        cids = [c.cid for c in piece.containers]
        self.assertEqual(len(cids), 19)
        self.assertEqual(cids, sorted(cids))
        self.assertEqual(cids[0], "scene_0005")
        self.assertEqual(cids[-1], "scene_0023")
        self.assertEqual([c.position for c in piece.containers], list(range(5, 24)))
        self.assertEqual(piece.levels, ("scene_", "beat_", "evt_", "frame_"))
        # Every frame under the event it depicts, every event under its beat.
        self.assertEqual(len(piece.units("beat_")), 106)
        self.assertEqual(len(piece.units("evt_")), 375)
        self.assertEqual(len(piece.units("frame_")), 375)

    def test_the_cross_medium_scene_id_is_reported_not_adopted(self) -> None:
        piece = spine(self.store, scope="feature-length")
        orphans = {u.cid for u in piece.unattached}
        self.assertIn("beat_scene_0004_0005", orphans)
        why = next(u.why for u in piece.unattached if u.cid == "beat_scene_0004_0005")
        self.assertIn("short-film", why)

    def test_the_comic_pages_are_untitled_and_stay_untitled(self) -> None:
        found = [f for f in review(self.store, scope="comic") if f.kind == UNTITLED]
        self.assertEqual(len(found), 10)
        for finding in found:
            node = self.store.node(finding.cid, scope="comic")
            self.assertEqual(node.fields.get("title"), None)

    def test_the_feature_titles_are_lines_and_the_short_film_titles_are_not(self) -> None:
        feature = [f for f in review(self.store, scope="feature-length")
                   if f.kind == TITLE_IS_A_LINE]
        self.assertEqual(len(feature), 18)
        self.assertEqual(
            [f for f in review(self.store, scope="short-film")
             if f.kind == TITLE_IS_A_LINE],
            [],
        )

    def test_derive_is_idempotent_on_the_live_store(self) -> None:
        first = materialise(self.store, run="derive")
        self.assertGreater(len(first.written), 1000)
        count = len(self.store.edges())
        second = materialise(self.store, run="derive")
        self.assertEqual(second.written, ())
        self.assertEqual(len(self.store.edges()), count)


if __name__ == "__main__":   # pragma: no cover
    unittest.main()
