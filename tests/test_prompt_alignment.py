"""Prompt Fix Pack P1–P9 — documents and dispatch agree with the vault.

These tests hold the *intended* agent-facing prose after the northstar alignment:
policy dialogue cites both dialogue namespaces, density bands name their wave
addressees, chrono's role opens without a band, beat load-bearing includes `nar_`,
worked examples teach uneven beats and earned second frames, and the dead comic
scene overlay is gone.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from storyatom.agents.roles import default_prompts, example_document
from storyatom.policy import SCOPE_KEYS, resolve_policy
from storyatom.waves.spec import AGENTS

ROOT = Path(__file__).resolve().parents[1]
AGENTS_DIR = ROOT / "agent_prompts" / "agents"
SHARED_SCOPE = ROOT / "agent_prompts" / "shared_context" / "scope"


def _pack(name: str) -> str:
    folder = AGENTS_DIR / name
    return "\n".join(
        path.read_text(encoding="utf-8")
        for path in (
            folder / "1_role.md",
            folder / "3_thinking.md",
            folder / "2_emit.md",
        )
        if path.is_file()
    )


class MadeThingDescriptionTests(unittest.TestCase):
    """Wave-2/3.5 entity prose is a made thing, not a type-word or a named era."""

    def test_prop_and_location_forbid_type_words_and_named_looks(self) -> None:
        prop = _pack("prop_agent")
        loc = _pack("location_agent")
        self.assertIn("A type-word is not an object", prop)
        self.assertIn("Not *a jacket*", prop)
        self.assertIn("A type-word is not a place", loc)
        self.assertIn("Not *a bridge*", loc)
        self.assertIn("never the sentence", prop)
        self.assertIn("never the sentence", loc)

    def test_location_agent_requires_radial_on_entered_building_without_rooms(self) -> None:
        loc = _pack("location_agent")
        self.assertIn("Flags bind bags", loc)
        self.assertIn("empty `sub_locations[]`", loc)
        self.assertIn("Decide the wraps before you write a slice", loc)
        self.assertIn("rooms-carry rule only applies to rooms you actually mint", loc)
        self.assertIn("Identify every place the story uses, and describe that place", loc)
        self.assertIn("Mandatory interiors and exteriors", loc)
        self.assertIn("Do not omit `orbital{}` or `radial{}` when this node owes that bag", loc)

    def test_wardrobe_and_culture_registers_are_made_garments(self) -> None:
        states = _pack("states_agent")
        cultures = _pack("cultures_agent")
        presence = _pack("presence_agent")
        self.assertIn("A type-word is not a garment", states)
        self.assertIn("Not *a jacket*", states)
        self.assertIn("never a type-word", cultures)
        self.assertIn("made thing", states)
        self.assertIn("`applies`", presence)


class PageLetteringCapTests(unittest.TestCase):
    def test_page_agent_claims_dialogue_at_200_characters(self) -> None:
        text = _pack("page_agent")
        raw = example_document("page_agent")
        assert raw is not None
        example = json.loads(raw)
        self.assertIn("200 characters", text)
        self.assertIn("`dialogue[]` is **required**", text)
        self.assertNotIn("optional legacy", text)
        page = example["nodes"][0]
        self.assertEqual(page["balloon_budget"], 200)
        self.assertIn("lettering_chars", page)
        self.assertTrue(page["dialogue"])

    def test_comic_policy_states_the_200_character_page_claim(self) -> None:
        text = resolve_policy("balanced", "comic").scope.dialogue_directive
        self.assertIn("200 characters", text)
        self.assertIn("`dlg_`", text)
        self.assertIn("`dlgx_`", text)


class DialogueDirectiveAlignmentTests(unittest.TestCase):
    def test_every_scope_dialogue_directive_cites_both_namespaces(self) -> None:
        for key in SCOPE_KEYS:
            with self.subTest(scope=key):
                text = resolve_policy("balanced", key).scope.dialogue_directive
                self.assertIn("`spk_`", text)
                self.assertIn("`dlg_`", text)
                self.assertIn("`dlgx_`", text)
                self.assertNotRegex(
                    text,
                    r"Cite `dlg_` ids[^.]*\.",
                    msg="old dlg-only citation line must not remain",
                )


class DensityAddresseeTests(unittest.TestCase):
    def test_density_heading_names_container_authors_only(self) -> None:
        block = resolve_policy("balanced", "feature-length").directive_block(
            source_rows=1503
        )
        self.assertIn(
            "## Density band — for container authors only (waves 4–6)",
            block,
        )
        self.assertIn(
            "### For scene_agent / page_agent / cuts_agent (wave 4)",
            block,
        )
        self.assertIn("### For beat_agent / panel_agent (wave 5)", block)
        self.assertIn("### For frame_agent (wave 6)", block)
        self.assertIn(
            "If you are chrono_agent or any index / extract / registry lens",
            block,
        )
        self.assertIn("chrono_agent has no count ceiling", block)

    def test_merge_until_fits_is_scoped_to_container_authors(self) -> None:
        block = resolve_policy("balanced", "feature-length").directive_block(
            source_rows=1503
        )
        # The merge instruction must sit after the wave-4/5/6 author gate.
        merge_at = block.index("merge or cut until it fits")
        gate_at = block.index(
            "If you are a wave-4, wave-5 or wave-6 container author"
        )
        self.assertLess(gate_at, merge_at)


class ChronoRoleAlignmentTests(unittest.TestCase):
    def test_role_opens_with_no_band_is_yours(self) -> None:
        text = _pack("chrono_agent")
        self.assertIn("No density band, scene count, beat count, frame count", text)
        self.assertIn("dividing the source by a scene band", text)
        self.assertIn("| 2.5 |", text)
        self.assertIn("| 4.5 |", text)
        self.assertIn("| 9.5 |", text)


class DialogueAgentSegmentCapTests(unittest.TestCase):
    def test_emit_and_thinking_cap_performable_segments_at_fifteen_words(self) -> None:
        prompts_dir = default_prompts().prompts_dir / "agents" / "dialogue_agent"
        emit = (prompts_dir / "2_emit.md").read_text(encoding="utf-8")
        thinking = (prompts_dir / "3_thinking.md").read_text(encoding="utf-8")
        self.assertIn("fifteen words", emit)
        self.assertIn("fifteen words", thinking)
        self.assertIn("additional consecutive `dlg_` ids", emit)


class BeatLoadBearingTests(unittest.TestCase):
    def test_beat_load_bearing_includes_nar(self) -> None:
        row = AGENTS["beat_agent"]
        self.assertIn("nar_", row.load_bearing)
        self.assertIn("scene_", row.load_bearing)
        self.assertIn("chr_", row.load_bearing)
        self.assertIn("spk_", row.load_bearing)
        self.assertIn("dlgx_", row.load_bearing)
        self.assertNotIn("dlg_", row.load_bearing)
        self.assertIn("mov_", row.load_bearing)


class BeatExampleUnevenWeightTests(unittest.TestCase):
    def test_example_has_thin_and_heavy_beats(self) -> None:
        raw = example_document("beat_agent")
        assert raw is not None
        doc = json.loads(raw)
        beats = [n for n in doc["nodes"] if n["cid"].startswith("beat_")]
        self.assertGreaterEqual(len(beats), 2)
        evt_counts = [len(b.get("events") or []) for b in beats]
        self.assertTrue(
            min(evt_counts) <= 2 and max(evt_counts) >= 4,
            msg=f"expected uneven weight, got evt counts {evt_counts}",
        )
        # Peer nodes: every events[] id has a top-level evt_ node.
        evt_ids = {
            n["cid"] for n in doc["nodes"] if n["cid"].startswith("evt_")
        }
        for beat in beats:
            for eid in beat["events"]:
                self.assertIn(eid, evt_ids)


class FrameExampleEmphasisTests(unittest.TestCase):
    def test_example_earns_a_second_frame_on_one_event(self) -> None:
        raw = example_document("frame_agent")
        assert raw is not None
        doc = json.loads(raw)
        frames = [n for n in doc["nodes"] if n["cid"].startswith("frame_")]
        self.assertTrue(frames)
        self.assertEqual({fr.get("container_id") for fr in frames}, {"scene_0012"})
        self.assertEqual(
            [fr.get("delivery_order") for fr in frames],
            list(range(1, len(frames) + 1)),
        )
        by_evt: dict[str, list] = {}
        for fr in frames:
            by_evt.setdefault(fr["evt_id"], []).append(fr)
        multi = {k: v for k, v in by_evt.items() if len(v) >= 2}
        self.assertTrue(multi, msg="example must include at least one earned second")
        pair = next(iter(multi.values()))
        pair = sorted(pair, key=lambda n: n["delivery_order"])
        self.assertNotEqual(pair[0]["motion_phase"], pair[1]["motion_phase"])
        for fr in pair:
            self.assertTrue(
                any(e.get("type") == "views" for e in fr.get("edges") or []),
                msg=f"{fr['cid']} missing views edge",
            )
        # Reason for emphasis lives in composition or focus of the second.
        second = pair[1]
        prose = f"{second.get('composition', '')} {second.get('focus', '')}".lower()
        self.assertTrue(
            "earn" in prose or "reaction" in prose or "portrait" in prose
            or "test" in prose or "answer" in prose,
            msg="second frame must state why it was earned",
        )

    def test_example_presence_names_extra_band_and_state(self) -> None:
        raw = example_document("frame_agent")
        assert raw is not None
        doc = json.loads(raw)
        rows = [
            row
            for fr in doc["nodes"]
            for row in fr.get("presence") or []
        ]
        extras = [row for row in rows if isinstance(row, dict) and row.get("xtr_id")]
        self.assertTrue(extras, msg="worked frame must show an extra with age and state")
        for row in extras:
            self.assertTrue(row["xtr_id"].startswith("xtr_"))
            self.assertTrue(row.get("band"))
            self.assertTrue(row.get("state"))

    def test_cast_thinking_requires_the_same_field_set(self) -> None:
        text = default_prompts().role_text("cast_agent") or ""
        self.assertIn("Every featured person gets the same field set", text)
        self.assertIn("band", text)
        self.assertIn("contradiction", text)

    def test_cast_thinking_requires_crowd_demographics(self) -> None:
        text = default_prompts().role_text("cast_agent") or ""
        self.assertIn("See the crowd as a demographic", text)
        self.assertIn("Sex mix", text)
        self.assertIn("Age grouping", text)
        self.assertIn("Appearance", text)

    def test_frame_thinking_requires_extra_age_and_state(self) -> None:
        text = default_prompts().role_text("frame_agent") or ""
        self.assertIn("Extras carry age and state", text)
        self.assertIn("xtr_id", text)
        self.assertIn("band", text)

    def test_frame_thinking_requires_stateless_name_and_tag_prompts(self) -> None:
        text = default_prompts().role_text("frame_agent") or ""
        self.assertIn("Each picture is a stateless prompt", text)
        self.assertIn("Names and tags for people and props", text)
        self.assertIn("unused specification", text)
        self.assertIn("as before", text)


class DeadOverlayTests(unittest.TestCase):
    def test_comic_scene_agent_overlay_is_gone(self) -> None:
        path = SHARED_SCOPE / "comic" / "scene_agent.md"
        self.assertFalse(
            path.exists(),
            msg="dead overlay shared_context/scope/comic/scene_agent.md must stay gone (P8)",
        )
        self.assertTrue((SHARED_SCOPE / "comic.md").is_file())


class BlockingFacingLookingTests(unittest.TestCase):
    """Every person mark in blocking's example carries facing + looking."""

    FACING = frozenset({"front", "side", "profile", "back", "partial"})

    def test_role_requires_facing_vocabulary(self) -> None:
        text = _pack("blocking_agent")
        self.assertIn("Facing and looking", text)
        for token in self.FACING:
            self.assertIn(f"`{token}`", text)
        self.assertIn("`looking`", text)

    def test_role_is_a_solver_not_a_captioner(self) -> None:
        text = _pack("blocking_agent")
        self.assertIn("the shot list is a path", text)
        self.assertIn("SHOT TOUR", text)
        self.assertIn("Pass A", text)
        self.assertIn("Pass B", text)
        self.assertIn("Pass C", text)
        self.assertIn("Re-emit the view", text)
        self.assertIn("screen-left", text)
        self.assertIn("screen-right", text)
        self.assertIn("Write the camera's truth", text)
        self.assertIn("See the whole environment", text)
        self.assertIn("Presence is not visibility", text)
        self.assertIn("75%", text)
        self.assertIn("last known moment", text)
        self.assertIn("`reuse`", text)
        self.assertIn("Each picture is stateless downstream", text)
        self.assertIn("Each staging paragraph is a stateless prompt", text)
        self.assertIn("Names and tags, not bodies or objects", text)
        self.assertIn("as before", text)
        self.assertIn("A change of `view` is a **camera move**", text)
        self.assertNotIn("Scene company stays on the mark", text)
        self.assertNotIn(
            "Use frame-left / camera-right as a substitute for `facing` — orientation is to the camera as body aspect, not image-lateral continuity",
            text,
        )

    def test_example_person_marks_carry_facing_and_looking(self) -> None:
        raw = example_document("blocking_agent")
        assert raw is not None
        doc = json.loads(raw)
        people = 0
        for patch in doc.get("patches") or []:
            if patch.get("field") != "position":
                continue
            for entry in (patch.get("value") or {}).get("mark") or []:
                sub = str(entry.get("subject") or "")
                if not (sub.startswith("cast_") or sub.startswith("xtr_")):
                    continue
                people += 1
                self.assertIn(
                    entry.get("facing"),
                    self.FACING,
                    msg=f"{sub} facing={entry.get('facing')!r}",
                )
                looking = entry.get("looking")
                self.assertIsInstance(looking, str)
                self.assertTrue(looking.strip(), msg=f"{sub} empty looking")
        self.assertGreaterEqual(people, 4, msg="example should show several person marks")

    def test_example_staging_re_emits_view_and_writes_only_the_visible(self) -> None:
        raw = example_document("blocking_agent")
        assert raw is not None
        doc = json.loads(raw)
        stagings = []
        for patch in doc.get("patches") or []:
            if patch.get("field") != "position":
                continue
            value = patch.get("value") or {}
            staging = str(value.get("staging") or "")
            stagings.append(staging)
            self.assertTrue(
                staging.startswith("This picture faces "),
                msg=f"{patch.get('cid')} staging must re-emit view",
            )
            lower = staging.lower()
            self.assertNotIn("as before", lower)
            self.assertNotIn("unchanged", lower)
            self.assertNotIn("out of this wedge", lower)
            for entry in value.get("mark") or []:
                placement = str(entry.get("placement") or "").lower()
                self.assertNotIn("unchanged", placement)
                self.assertNotIn("out of this wedge", placement)
                self.assertNotIn("out of this place", placement)
        self.assertGreaterEqual(len(stagings), 4)

    def test_example_reuses_the_nearest_earlier_frame_above_the_gate(self) -> None:
        raw = example_document("blocking_agent")
        assert raw is not None
        doc = json.loads(raw)
        reused = False
        seen: list[str] = []
        for patch in doc.get("patches") or []:
            cid = str(patch.get("cid") or "")
            if patch.get("field") != "position":
                continue
            reuse = (patch.get("value") or {}).get("reuse")
            if not reuse:
                seen.append(cid)
                continue
            reused = True
            of = str(reuse.get("of") or "")
            same = int(reuse.get("same") or 0)
            difference = str(reuse.get("difference") or "")
            self.assertGreaterEqual(same, 75)
            self.assertTrue(difference.strip())
            self.assertIn(of, seen)
            self.assertIn(of, str((patch.get("value") or {}).get("staging") or ""))
            seen.append(cid)
        self.assertTrue(reused, msg="example should show one legal reuse")
    def test_synopsis_forbids_ordered_event_lists(self) -> None:
        text = _pack("synopsis_agent")
        self.assertIn("List what happens in order", text)
        self.assertIn("chrono_agent", text)


class PerAgentRoleProseSmokeTests(unittest.TestCase):
    """Every dispatched agent has a role that names cid and a must-not section."""

    def test_every_agent_role_is_present_and_shaped(self) -> None:
        prompts = default_prompts()
        for name, agent in AGENTS.items():
            with self.subTest(agent=name):
                for filename in ("1_role.md", "2_emit.md", "3_thinking.md"):
                    path = prompts.agent_dir(name) / filename
                    self.assertTrue(path.is_file(), msg=f"missing {name}/{filename}")
                text = prompts.authored_pack(name)
                self.assertTrue(text.strip(), msg=f"empty assembled pack {name}")
                if name in {"thematic_agent", "movement_action_agent"}:
                    continue
                # Envelope id key must be cid in emit guidance or body.
                self.assertIn("cid", text.lower())


if __name__ == "__main__":
    unittest.main()
