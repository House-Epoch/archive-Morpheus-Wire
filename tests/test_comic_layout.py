"""Page layout — the whole-issue view a per-scene beat call cannot have.

A comic is chronological, so unlike a trailer it keeps the scene/beat cascade.
What it lacks is the physical object: pages arrive in spreads and a turn happens
only after a recto, so whether a reveal is withheld depends on which page it
prints on. That is decidable only once every page exists.
"""

import unittest

from storyatom.graph.layout import page_side, paginate, spread_of
from storyatom.policy import resolve_policy


def policy(freedom="balanced", scope="comic"):
    return resolve_policy(freedom, scope, line_count=400)


def issue(panel_counts_per_scene):
    """Build (scenes, beats_doc) with the given panels per page, per scene."""
    scenes, by_scene = [], {}
    for s, counts in enumerate(panel_counts_per_scene, start=1):
        sid = f"scene_{s:03d}"
        scenes.append({"id": sid, "number": s})
        by_scene[sid] = {
            "parent_scene_id": sid,
            "beats": [
                {
                    "id": f"beat_{sid}_{b:03d}",
                    "order": b,
                    "events": [{"id": f"evt_{sid}_{b}_{e}"} for e in range(n)],
                }
                for b, n in enumerate(counts, start=1)
            ],
        }
    return scenes, {"by_scene": by_scene}


class PageGeometryTests(unittest.TestCase):
    def test_odd_pages_are_rectos(self):
        self.assertEqual([page_side(p) for p in (1, 2, 3, 4)], ["recto", "verso", "recto", "verso"])

    def test_page_one_is_seen_alone(self):
        self.assertIsNone(spread_of(1))

    def test_spreads_pair_verso_with_the_recto_after_it(self):
        self.assertEqual(spread_of(2), (2, 3))
        self.assertEqual(spread_of(3), (2, 3))
        self.assertEqual(spread_of(4), (4, 5))


class PaginationTests(unittest.TestCase):
    def test_pages_run_continuously_across_scenes(self):
        scenes, beats = issue([[3, 4], [2, 5]])
        profile, _ = paginate(scenes, beats, policy())
        pages = [
            b["layout"]["page"]
            for v in beats["by_scene"].values()
            for b in v["beats"]
        ]
        self.assertEqual(sorted(pages), [1, 2, 3, 4])
        self.assertEqual(profile["pages"], 4)
        self.assertEqual(profile["panels"], 14)

    def test_layout_is_stamped_onto_the_beat_for_the_frame_phase(self):
        scenes, beats = issue([[3, 4]])
        paginate(scenes, beats, policy())
        layout = beats["by_scene"]["scene_001"]["beats"][1]["layout"]
        self.assertEqual(layout["page"], 2)
        self.assertEqual(layout["side"], "verso")
        self.assertEqual(layout["spread"], [2, 3])
        self.assertEqual(layout["panels"], 4)
        self.assertTrue(layout["carries_turn"])

    def test_only_a_sequences_last_page_carries_its_turn(self):
        scenes, beats = issue([[3, 4, 2]])
        paginate(scenes, beats, policy())
        turns = [b["layout"]["carries_turn"] for b in beats["by_scene"]["scene_001"]["beats"]]
        self.assertEqual(turns, [False, False, True])


class LayoutFlagTests(unittest.TestCase):
    def codes(self, flags):
        return [f["code"] for f in flags]

    def test_a_turn_on_a_recto_is_spent(self):
        """Page 3 faces page 2, so the reader sees the reveal beside its setup."""
        scenes, beats = issue([[3, 4, 2]])
        _, flags = paginate(scenes, beats, policy())
        self.assertIn("layout_turn_spent_on_recto", self.codes(flags))

    def test_a_turn_on_a_verso_is_protected(self):
        scenes, beats = issue([[3, 4, 2, 5]])
        profile, flags = paginate(scenes, beats, policy())
        self.assertEqual(profile["turns_protected"], 1)
        self.assertNotIn("layout_turn_spent_on_recto", self.codes(flags))

    def test_a_run_of_identical_pages_reads_as_a_grid(self):
        """The live comic failure: every page of a sequence on the same count."""
        scenes, beats = issue([[3, 3, 3, 3]])
        profile, flags = paginate(scenes, beats, policy())
        self.assertIn("layout_flat_grid", self.codes(flags))
        self.assertEqual(profile["flat_runs"][0], {"from_page": 1, "to_page": 4, "panels": 3})

    def test_two_pages_at_one_count_is_a_repeat_not_a_grid(self):
        scenes, beats = issue([[3, 3, 5, 2]])
        _, flags = paginate(scenes, beats, policy())
        self.assertNotIn("layout_flat_grid", self.codes(flags))

    def test_a_flat_run_is_caught_across_a_scene_boundary(self):
        """The reader does not see scene boundaries — only consecutive pages."""
        scenes, beats = issue([[4, 4], [4, 2]])
        _, flags = paginate(scenes, beats, policy())
        self.assertIn("layout_flat_grid", self.codes(flags))

    def test_an_empty_page_is_an_error(self):
        scenes, beats = issue([[3, 0, 4, 5]])
        _, flags = paginate(scenes, beats, policy())
        empty = [f for f in flags if f["code"] == "layout_empty_page"]
        self.assertEqual(len(empty), 1)
        self.assertEqual(empty[0]["severity"], "error")

    def test_page_count_is_held_to_the_signature(self):
        scenes, beats = issue([[3, 5, 2, 4] * 12])
        profile, flags = paginate(scenes, beats, policy())
        self.assertEqual(profile["pages"], 48)
        self.assertIn("layout_off_signature", self.codes(flags))

    def test_formats_without_pages_are_not_paginated_against_a_budget(self):
        scenes, beats = issue([[3, 5, 2, 4] * 12])
        profile, flags = paginate(scenes, beats, policy(scope="short-film"))
        self.assertIsNone(profile["page_budget"])
        self.assertNotIn("layout_off_signature", [f["code"] for f in flags])


class ComicPipelineShapeTests(unittest.TestCase):
    def test_comic_authors_pages_rather_than_paginating_afterwards(self):
        """Superseded by the `pages` phase.

        `layout` numbered pages *after* the beats existed, so it could only
        report that a turn had landed on the wrong side. Pages author their own
        numbering, so the call knows the side before it composes — and the
        geometry checks moved with it, into `graph/pages.py`. What survives here
        is the page arithmetic (`page_side`, `spread_of`) and the flat-run
        detection, both of which `pages` reuses.
        """
        plan = policy().scope.phase_plan
        self.assertIn("scenes", plan)
        self.assertIn("pages", plan)
        self.assertNotIn("layout", plan)
        self.assertNotIn("cut", plan)

    def test_page_brief_is_silent_for_formats_without_pages(self):
        for scope in ("full-feature", "short-film", "trailer"):
            self.assertEqual(resolve_policy("balanced", scope).page_brief(0, 5), "")

    def test_page_brief_names_the_side_the_turn_lands_on(self):
        brief = policy().page_brief(0, 10)
        self.assertIn("22-page issue", brief)
        self.assertIn("verso", brief)
        self.assertIn("Vary panel count", brief)


if __name__ == "__main__":
    unittest.main()
