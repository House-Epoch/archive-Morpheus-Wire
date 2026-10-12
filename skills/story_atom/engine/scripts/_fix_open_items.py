"""One-shot: rebaseline frame-budget hashes + fix P10 test/prompt leftovers."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def rebaseline_hashes() -> None:
    from storyatom.policy import FREEDOM_KEYS, SCOPE_KEYS, resolve_policy

    path = ROOT / "tests" / "test_frame_budget.py"
    text = path.read_text(encoding="utf-8")
    lines = ["BEFORE_THE_BUDGET: dict[str, str] = {"]
    for freedom in FREEDOM_KEYS:
        for scope in SCOPE_KEYS:
            for rows in (0, 1503):
                key = f"{freedom}|{scope}|{rows}"
                body = resolve_policy(freedom, scope).directive_block(source_rows=rows)
                h = hashlib.sha256(body.encode("utf-8")).hexdigest()
                lines.append(f'    "{key}": "{h}",')
    lines.append("}")
    new_dict = "\n".join(lines)
    updated, n = re.subn(
        r"BEFORE_THE_BUDGET: dict\[str, str\] = \{.*?\n\}",
        new_dict,
        text,
        count=1,
        flags=re.S,
    )
    if n != 1:
        raise SystemExit(f"hash dict replace failed (n={n})")
    # annotate fourth rebaseline note
    note = (
        "#:\n"
        "#: RE-BASELINED A FOURTH TIME (2026-08-09). Density addressee headers "
        "(P2) and dialogue_directive cites dlg_ + dlgx_ (P1) changed every "
        "scope's directive_block. All thirty hashes re-pinned; no-budget runs "
        "are deliberately the new block.\n"
    )
    if "RE-BASELINED A FOURTH TIME" not in updated:
        updated = updated.replace(
            "BEFORE_THE_BUDGET: dict[str, str] = {",
            note + "BEFORE_THE_BUDGET: dict[str, str] = {",
            1,
        )
    path.write_text(updated, encoding="utf-8")
    print(f"rebaselined {path.name}")


def fix_who_is_told() -> None:
    path = ROOT / "tests" / "test_frame_budget.py"
    text = path.read_text(encoding="utf-8")
    old = 'self.assertIn("a truncated index looks exactly like a finished one", text)'
    new = 'self.assertIn("truncated index looks exactly like a finished one", text)'
    if old not in text:
        print("who-is-told: already fixed or missing")
        return
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    print("fixed WhoIsToldWhat truncated-index phrase")


def fix_scene_canon_heading() -> None:
    path = ROOT / "agent_prompts" / "roles" / "scene_agent.md"
    text = path.read_text(encoding="utf-8")
    if "## Canon — the ids you mint" in text:
        print("scene_agent canon heading already ok")
        return
    # Scene hub uses bare "## Canon" — restore the section title diagnose expects.
    if re.search(r"^## Canon\s*$", text, re.M):
        text = re.sub(r"^## Canon\s*$", "## Canon — the ids you mint", text, count=1, flags=re.M)
        path.write_text(text, encoding="utf-8")
        print("fixed scene_agent Canon heading")
        return
    raise SystemExit("scene_agent: no ## Canon heading to rename")


def fix_scene_coordinates_mode() -> None:
    """Scene hub bags chr_; extent is composed from the bag, not authored.

    diagnose was reading bold 'extents' in the prose as MODE_EXTENT and then
    flagging the example for coordinates_extent_absent. Mode is **none**.
    """
    path = ROOT / "agent_prompts" / "roles" / "scene_agent.md"
    text = path.read_text(encoding="utf-8")
    old = (
        "## Coordinates\n\n"
        "A scene's extent is the **union of the extents of the `chr_` ids in `events[]`**. You\n"
        "inherit those ranges; you never invent a range the events do not cover.\n"
    )
    new = (
        "## Coordinates\n\n"
        "You emit **none**. A scene's extent is the union of the extents of the `chr_` ids\n"
        "in `events[]` — composed downstream from the bag, never re-stated as a field on the\n"
        "scene node. You never invent a range the events do not cover.\n"
    )
    if "You emit **none**" in text and "## Coordinates" in text:
        # already has a bold mode claim
        if old in text:
            path.write_text(text.replace(old, new, 1), encoding="utf-8")
            print("rewrote scene Coordinates mode to none")
        else:
            print("scene Coordinates already has mode claim")
        return
    if old in text:
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
        print("rewrote scene Coordinates mode to none")
        return
    raise SystemExit("scene Coordinates block mismatch")

def fix_wave_runner_tests() -> None:
    path = ROOT / "tests" / "test_wave_runner.py"
    text = path.read_text(encoding="utf-8")

    text = text.replace(
        'self.assertTrue(any("frame_ nodes only" in problem for problem in report.problems))',
        'self.assertTrue(any("nodes only" in problem for problem in report.problems))',
    )

    # Rewrite the chained state_tracker block into P10 notes + parallel-only wave 7.
    old_chained = '''    # ---- the chained lens ------------------------------------------------

    def test_state_tracker_runs_its_chunks_one_after_another(self) -> None:
        """The one serial fan-out in the system, and it is serial on purpose."""
        self.seed()
        runner = self.runner(self.patcher("state", {"chunk": {"exit_states": "wet"}}))

        report = self.run_async(runner.run_agent(AGENTS["state_tracker_agent"]))

        self.assertEqual([call.target for call in report.calls],
                         ["scene_0001", "scene_0002", "scene_0003"])
        # Never two at once. The priming guard alone would only prove it of the
        # first call; this is the property for every call after it.
        self.assertEqual(self.client.peak, 1)
        self.assertEqual(self.client.entry_in_flight, [1, 1, 1])

    def test_the_chained_lens_is_handed_the_previous_chunks_own_answer(self) -> None:
        self.seed()
        runner = self.runner(
            self.patcher("state", {"chunk": {"exit_states": "the oilskin, soaked"}})
        )

        self.run_async(runner.run_agent(AGENTS["state_tracker_agent"]))

        first, second, third = (self.slice_of(user) for _, user in self.client.prompts)
        # The opening chunk has no predecessor and is told so rather than left
        # to read an absence as a gap.
        self.assertIn("THE CHUNK BEFORE YOURS — none", first)
        # The two behind it carry the state the call before them wrote, which is
        # only true because the call before them had already returned.
        self.assertIn("THE CHUNK BEFORE YOURS — scene_0001", second)
        self.assertIn("the oilskin, soaked", second)
        self.assertIn("THE CHUNK BEFORE YOURS — scene_0002", third)

    def test_the_handoff_is_this_lenss_field_and_never_a_siblings(self) -> None:
        """A sibling's write is withheld even where it happens to have landed."""
        self.seed()
        self.store.patch_field(
            "frame_0001", "sound", "gulls", author="sfx_agent", run="run1",
            kind="write",
        )
        runner = self.runner(self.patcher("state", {"chunk": {"exit_states": "dry"}}))

        self.run_async(runner.run_agent(AGENTS["state_tracker_agent"]))

        second = self.slice_of(self.client.prompts[1][1])
        self.assertIn("dry", second)
        self.assertNotIn("gulls", second)

    # ---- the boundary-frame lens ----------------------------------------
'''
    new_chained = '''    # ---- P10: state_tracker removed --------------------------------------

    def test_state_tracker_is_no_longer_on_the_roster(self) -> None:
        """Appearance continuity is a graph walk (state → chr), not a chained lens."""
        self.assertNotIn("state_tracker_agent", AGENTS)
        self.assertNotIn("exit_state", {s.chunk_handoff for s in AGENTS.values()})

    # ---- the boundary-frame lens ----------------------------------------
'''
    if old_chained not in text:
        # try softer match
        if "test_state_tracker_runs_its_chunks_one_after_another" not in text:
            print("wave_runner: state_tracker tests already gone")
        else:
            raise SystemExit("wave_runner: chained block text mismatch")
    else:
        text = text.replace(old_chained, new_chained, 1)
        print("removed state_tracker chained tests")

    old_both = '''    def test_a_wave_runs_both_schedules_at_once(self) -> None:
        """One chained lens beside three parallel ones, in one wave."""
        self.seed()
        runner = self.runner(self.patcher("position", "frame-left"))

        report = self.run_async(runner.run_wave("7"))

        self.assertEqual(len(report.agents), 4)
        # Twelve calls: four lenses, three chunks each, one call per chunk.
        self.assertEqual(sum(len(a.calls) for a in report.agents), 12)
        self.assertGreater(self.client.peak, 1)
        for agent in report.agents:
            with self.subTest(agent=agent.agent):
                self.assertEqual(len({c.prefix_hash for c in agent.calls}), 1)
'''
    new_both = '''    def test_wave_seven_runs_three_parallel_lenses(self) -> None:
        """P10: three patch lenses, all parallel — no chained state_tracker."""
        self.seed()
        runner = self.runner(self.patcher("position", "frame-left"))

        report = self.run_async(runner.run_wave("7"))

        self.assertEqual(len(report.agents), 3)
        self.assertEqual(
            sorted(a.agent for a in report.agents),
            ["atmosphere_agent", "blocking_agent", "sfx_agent"],
        )
        # Nine calls: three lenses, three chunks each, one call per chunk.
        self.assertEqual(sum(len(a.calls) for a in report.agents), 9)
        self.assertGreater(self.client.peak, 1)
        for agent in report.agents:
            with self.subTest(agent=agent.agent):
                self.assertEqual(len({c.prefix_hash for c in agent.calls}), 1)
'''
    if old_both in text:
        text = text.replace(old_both, new_both, 1)
        print("updated wave-7 schedule test")
    elif "test_wave_seven_runs_three_parallel_lenses" in text:
        print("wave-7 schedule test already updated")
    else:
        raise SystemExit("wave_runner: both-schedules block mismatch")

    # Docstring still says four lenses
    text = text.replace(
        "The four lenses patch disjoint fields, which is why they may all write at\n"
        "    once — and it was read as though it also settled the schedule. It does not.\n"
        "    Three of the four role prompts promised material from the chunk before:\n"
        "    `state_tracker_agent` said its slice held the previous chunk's `exit_states`,\n"
        "    `atmosphere_agent` emitted `continuity_from`, and `blocking_agent` claimed to\n"
        "    check screen direction across boundaries that are other chunks. Every chunk\n"
        "    ran in parallel and the slice carried only its own frames, so all three were\n"
        "    causally impossible.\n\n"
        "    `AgentSpec.chunk_handoff` is the second axis and these are its three answers.",
        "Wave 7 patches three disjoint fields (position/bearing, light/weather, sound).\n"
        "    P10 removed `state_tracker_agent`; appearance continuity is derived via\n"
        "    `state_.cause` / `applies` → `applies_over` → `chr_`. Blocking still gets a\n"
        "    boundary-frame handoff; atmosphere and sfx remain pure-parallel.",
    )

    path.write_text(text, encoding="utf-8")
    print(f"wrote {path.name}")


def fix_end_to_end() -> None:
    path = ROOT / "tests" / "test_end_to_end.py"
    text = path.read_text(encoding="utf-8")
    text = text.replace(
        "    # ---- wave 7 — four lenses, four disjoint fields ---------------------\n",
        "    # ---- wave 7 — three lenses, three disjoint fields --------------------\n",
    )
    # drop state_tracker responder
    text = re.sub(
        r"\n    def state_tracker_agent\(self, target\):.*?(?=\n    @staticmethod|\n    def )",
        "\n",
        text,
        count=1,
        flags=re.S,
    )
    old = '''    def test_wave_7_patches_four_disjoint_fields_on_one_frame(self) -> None:
        self.run_all()

        frame = self.store.node("frame_scene_0001_0001")
        assert frame is not None
        for field in ("position", "light", "weather", "sound", "state"):
            self.assertIn(field, frame.fields, f"{field} was never patched on")
        # frame_agent's own field is untouched by the four lenses.
        self.assertEqual(frame.fields["of"], "evt_beat_scene_0001_0001_0001")
'''
    new = '''    def test_wave_7_patches_three_disjoint_fields_on_one_frame(self) -> None:
        self.run_all()

        frame = self.store.node("frame_scene_0001_0001")
        assert frame is not None
        for field in ("position", "light", "weather", "sound"):
            self.assertIn(field, frame.fields, f"{field} was never patched on")
        # state is no longer a wave-7 patch field (P10).
        self.assertNotIn("state", frame.fields)
        # frame_agent's own field is untouched by the three lenses.
        self.assertEqual(frame.fields["of"], "evt_beat_scene_0001_0001_0001")
'''
    if old not in text:
        if "test_wave_7_patches_three_disjoint_fields_on_one_frame" in text:
            print("e2e already updated")
        else:
            raise SystemExit("e2e: wave7 test mismatch")
    else:
        text = text.replace(old, new, 1)
        print("updated e2e wave-7 test")
    path.write_text(text, encoding="utf-8")


def fix_context_state_tracker_anchor() -> None:
    path = ROOT / "tests" / "test_context.py"
    text = path.read_text(encoding="utf-8")
    old = '''        for name, wave in (("lore_agent", "3"), ("beat_agent", "5"),
                           ("location_agent", "2"), ("state_tracker_agent", "7")):'''
    new = '''        for name, wave in (("lore_agent", "3"), ("beat_agent", "5"),
                           ("location_agent", "2"), ("blocking_agent", "7")):'''
    if old in text:
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
        print("context: state_tracker anchor -> blocking_agent")
    else:
        print("context: already fixed or different")


def main() -> None:
    rebaseline_hashes()
    fix_who_is_told()
    fix_scene_canon_heading()
    fix_scene_coordinates_mode()
    fix_wave_runner_tests()
    fix_end_to_end()
    fix_context_state_tracker_anchor()
    print("done")

if __name__ == "__main__":
    main()
