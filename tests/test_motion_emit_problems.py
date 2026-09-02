"""Motion is validated at emit time like Planner and Acting are.

Until 2026-09-01 `video_agent_emit_problems` returned `[]` for
`video_motion_agent`, so a direction that started late, ended off the
Planner's clock, quoted graph ids (`rad_240 view`, `xtr_ernie_freeman leans`)
or cut between shots was stored and shipped as provider prose.

Timing and coverage faults are blocking: the patch is refused. Ids in prose
and cut vocabulary are advisory: recorded beside the call as notes, the patch
stands. The live run that drew the line refused three of five scenes for
`cast_bowen` in prose and halted the wave; the take was playable, the prompt
was what needed tuning.
"""
from __future__ import annotations

import unittest

from storyatom.package.video_contract import _motion_plan_problems, motion_plan_notes

PLAN = {
    "format": "storyatom.video_clip_plan.v2",
    "container_id": "scene_0001",
    "clips": [
        {"clip_id": "clip_scene_0001_0001", "primary_duration_s": 8, "extension_budget_s": 0},
        {"clip_id": "clip_scene_0001_0002", "primary_duration_s": 6, "extension_budget_s": 4},
    ],
}

GOOD_ONE = (
    "0.00–2.00s Medium shot. Bowen sits upright in the booth, hands flat on the table. "
    "Camera holds.\n2.00–8.00s He rises and walks out through the doorway. Camera drifts with him."
)
GOOD_TWO = "0.00–6.00s Sinatra leans in and holds the look. Camera holds."
GOOD_EXT = "0.00–4.00s He straightens, turns, and settles. Hold."


def _motion(rows):
    return {"format": "storyatom.video_motion_plan.v2", "container_id": "scene_0001", "clips": rows}


def _two(first: str, second: str = GOOD_TWO):
    return _motion([
        {"clip_id": "clip_scene_0001_0001", "primary": {"direction": first}, "extension": None},
        {"clip_id": "clip_scene_0001_0002", "primary": {"direction": second},
         "extension": {"direction": GOOD_EXT}},
    ])


class MotionEmitTests(unittest.TestCase):
    def test_a_complete_answer_is_clean(self) -> None:
        motion = _two(GOOD_ONE)
        self.assertEqual(_motion_plan_problems(motion, PLAN, advisory=[]), [])
        self.assertEqual(motion_plan_notes(motion, PLAN), [])

    def test_graph_ids_and_bearings_in_prose_are_advisory(self) -> None:
        leaky = "0.00–8.00s Medium shot, rad_240 view. xtr_ernie_freeman leans over the jacket. Camera holds."
        motion = _two(leaky)
        self.assertEqual(_motion_plan_problems(motion, PLAN, advisory=[]), [])
        notes = "\n".join(motion_plan_notes(motion, PLAN))
        self.assertIn("xtr_ernie_freeman", notes)
        self.assertIn("rad_240", notes)

    def test_without_an_advisory_list_the_checker_sees_everything(self) -> None:
        leaky = "0.00–8.00s Medium shot, rad_240 view. Camera holds."
        joined = "\n".join(_motion_plan_problems(_two(leaky), PLAN))
        self.assertIn("rad_240", joined)

    def test_clock_and_start_are_blocking(self) -> None:
        late = "1.00–5.00s He waits. Camera holds."
        joined = "\n".join(_motion_plan_problems(_two(late), PLAN, advisory=[]))
        self.assertIn("starts at 1.00s", joined)
        self.assertIn("ends at 5.00s; the authored clock is 8s", joined)

    def test_cut_vocabulary_is_advisory(self) -> None:
        cutty = "0.00–4.00s He stands. Cut to: the door.\n4.00–8.00s He leaves."
        motion = _two(cutty)
        self.assertEqual(_motion_plan_problems(motion, PLAN, advisory=[]), [])
        self.assertIn("cut vocabulary", "\n".join(motion_plan_notes(motion, PLAN)))

    def test_coverage_of_planner_clips_is_blocking(self) -> None:
        motion = _motion([
            {"clip_id": "clip_scene_0001_0001", "primary": {"direction": GOOD_ONE}, "extension": None},
            {"clip_id": "clip_scene_0001_0001", "primary": {"direction": GOOD_ONE}, "extension": None},
            {"clip_id": "clip_scene_0001_0009", "primary": {"direction": GOOD_ONE}, "extension": None},
        ])
        joined = "\n".join(_motion_plan_problems(motion, PLAN, advisory=[]))
        self.assertIn("clip_scene_0001_0001: Motion authored 2 rows", joined)
        self.assertIn("clip_scene_0001_0009 is not a clip the Planner emitted", joined)
        self.assertIn("clip_scene_0001_0002: Motion authored no row", joined)

    def test_extension_follows_the_planner_budget(self) -> None:
        motion = _motion([
            {"clip_id": "clip_scene_0001_0001", "primary": {"direction": GOOD_ONE},
             "extension": {"direction": GOOD_EXT}},
            {"clip_id": "clip_scene_0001_0002", "primary": {"direction": GOOD_TWO}, "extension": None},
        ])
        joined = "\n".join(_motion_plan_problems(motion, PLAN, advisory=[]))
        self.assertIn("clip_scene_0001_0001: extension authored but the Planner budgeted no extension", joined)
        self.assertIn("clip_scene_0001_0002: Planner budgeted a 4s extension and Motion authored none", joined)

    def test_plain_hyphen_stamps_are_accepted(self) -> None:
        motion = _two("0.00-8.00s He waits. Camera holds.")
        self.assertEqual(_motion_plan_problems(motion, PLAN, advisory=[]), [])


if __name__ == "__main__":
    unittest.main()
