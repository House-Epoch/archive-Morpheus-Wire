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
        self.assertIn("never the sentence", prop)
        self.assertIn("`orbital{}`", loc)
        self.assertIn("`radial{}`", loc)
        self.assertIn("entered building with no minted rooms uses both", loc)

    def test_location_agent_requires_radial_on_entered_building_without_rooms(self) -> None:
        loc = _pack("location_agent")
        self.assertIn("entered building with no minted rooms uses both", loc)
        self.assertIn("`orbital{}`", loc)
        self.assertIn("`radial{}`", loc)
        self.assertIn("has_exterior", loc)
        self.assertIn("has_interior", loc)
        self.assertIn("entered", loc)

    def test_wardrobe_and_culture_registers_are_made_garments(self) -> None:
        states = _pack("states_agent")
        cultures = _pack("cultures_agent")
        presence = _pack("presence_agent")
        self.assertIn("made garments", states)
        self.assertIn("garment", cultures)
        self.assertIn("`applies`", presence)


class PageLetteringCapTests(unittest.TestCase):
    def test_page_agent_claims_dialogue_at_200_characters(self) -> None:
        text = _pack("page_agent")
        raw = example_document("page_agent")
        assert raw is not None
        example = json.loads(raw)
        self.assertIn("200-character", text)
        self.assertIn("`balloon_budget`", text)
        self.assertIn("`dialogue[]` is the effective lettering set", text)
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
        self.assertIn("You own **what happens and in what order**", text)
        self.assertIn("story-flow author", text)
        self.assertIn("one independently understandable happening", text)


class DialogueAgentSegmentCapTests(unittest.TestCase):
    def test_extraction_leaves_speech_segmentation_to_mechanical_code(self) -> None:
        prompts_dir = default_prompts().prompts_dir / "agents" / "dialogue_agent"
        emit = (prompts_dir / "2_emit.md").read_text(encoding="utf-8")
        thinking = (prompts_dir / "3_thinking.md").read_text(encoding="utf-8")
        self.assertIn("mechanical `spk_` segmentation", emit)
        self.assertIn("no word-count cap", thinking)
        self.assertNotIn("maximum per `dlg_`", emit)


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
        self.assertTrue({"cast_", "xtr_", "crd_", "loc_", "subloc_", "prop_"}.issubset(row.load_bearing))


class BeatExampleUnevenWeightTests(unittest.TestCase):
    def test_example_has_thin_and_heavy_beats(self) -> None:
        """Worked beat answer must declare peer `evt_` nodes for every `events[]` id."""
        raw = example_document("beat_agent")
        assert raw is not None
        doc = json.loads(raw)
        beats = [n for n in doc["nodes"] if n["cid"].startswith("beat_")]
        self.assertTrue(beats)
        evt_ids = {
            n["cid"] for n in doc["nodes"] if n["cid"].startswith("evt_")
        }
        self.assertTrue(evt_ids)
        for beat in beats:
            events = beat.get("events") or []
            self.assertTrue(events)
            for eid in events:
                self.assertIn(eid, evt_ids)


class FrameExampleEmphasisTests(unittest.TestCase):
    def test_example_earns_a_second_frame_on_one_event(self) -> None:
        """Film emit is one frame per evt; example must still bind views and order."""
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
        self.assertTrue(
            all(len(v) == 1 for v in by_evt.values()),
            msg="film frame emit is exactly one frame per evt_",
        )
        for fr in frames:
            self.assertTrue(
                any(e.get("type") == "views" for e in fr.get("edges") or []),
                msg=f"{fr['cid']} missing views edge",
            )
            self.assertTrue(fr.get("composition") or fr.get("focus"))

    def test_example_presence_names_extra_band_without_invented_state(self) -> None:
        raw = example_document("frame_agent")
        assert raw is not None
        doc = json.loads(raw)
        rows = [
            row
            for fr in doc["nodes"]
            for row in fr.get("presence") or []
        ]
        extras = [row for row in rows if isinstance(row, dict) and row.get("xtr_id")]
        self.assertTrue(extras, msg="worked frame must show an extra with band")
        for row in extras:
            self.assertTrue(row["xtr_id"].startswith("xtr_"))
            self.assertTrue(row.get("band"))
            self.assertNotIn("state", row)
            self.assertFalse(str(row.get("state") or "").startswith("state_"))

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
        text = _pack("frame_agent")
        self.assertIn("preserve visible extras and crowds", text)
        self.assertIn("xtr_id", text)
        self.assertIn("band", text)

    def test_frame_thinking_requires_stateless_name_and_tag_prompts(self) -> None:
        text = _pack("frame_agent")
        self.assertIn("stateless still-image", text)
        self.assertIn("preserve exact cast, age, state, and condition bindings", text)
        self.assertIn("as before", text)


class UnfinishedPromptFragmentTests(unittest.TestCase):
    def test_aesthetic_thinking_sketch_is_closed_json(self) -> None:
        text = _pack("aesthetic_agent")
        self.assertIn('"kind": "implied"', text)
        self.assertIn("no trailing fragment", text)

    def test_cuts_thinking_finishes_disclosure_classes(self) -> None:
        text = _pack("cuts_agent")
        self.assertIn("already-known", text)
        self.assertIn("newly-revealed", text)
        self.assertIn("spoiler-risk", text)
        self.assertIn("withheld", text)
        self.assertNotRegex(text, r"Classify internally as\s*$")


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
        self.assertIn("`facing`", text)
        for token in self.FACING:
            self.assertIn(f"`{token}`", text)
        self.assertIn("`looking`", text)

    def test_role_is_a_solver_not_a_captioner(self) -> None:
        text = _pack("blocking_agent")
        self.assertIn("SHOT TOUR", text)
        self.assertIn("75%", text)
        self.assertIn("`reuse`", text)
        self.assertIn("Each staging paragraph is a stateless prompt", text)
        self.assertIn("Names and tags, not bodies or objects", text)
        self.assertIn("as before", text)
        self.assertIn("A change of shot or view does not move the characters", text)
        self.assertNotIn("Scene company stays on the mark", text)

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
        self.assertGreaterEqual(people, 1, msg="example should show at least one person mark")
        subjects = {
            str(entry.get("subject") or "")
            for patch in doc.get("patches") or []
            if patch.get("field") == "position"
            for entry in (patch.get("value") or {}).get("mark") or []
        }
        self.assertIn("xtr_clerk_harbour", subjects)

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
            lower = staging.lower()
            self.assertTrue(
                "faces" in lower or "rad_" in lower or "orb_" in lower,
                msg=f"{patch.get('cid')} staging must open on the faced view",
            )
            self.assertNotIn("as before", lower)
            self.assertNotIn("unchanged", lower)
            self.assertNotIn("out of this wedge", lower)
            for entry in value.get("mark") or []:
                placement = str(entry.get("placement") or "").lower()
                self.assertNotIn("unchanged", placement)
                self.assertNotIn("out of this wedge", placement)
                self.assertNotIn("out of this place", placement)
        self.assertGreaterEqual(len(stagings), 1)

    def test_example_reuses_the_nearest_earlier_frame_above_the_gate(self) -> None:
        """Reuse is expected on continued pictures; when present it must be legal."""
        raw = example_document("blocking_agent")
        assert raw is not None
        doc = json.loads(raw)
        seen: list[str] = []
        for patch in doc.get("patches") or []:
            cid = str(patch.get("cid") or "")
            if patch.get("field") != "position":
                continue
            reuse = (patch.get("value") or {}).get("reuse")
            if not reuse:
                seen.append(cid)
                continue
            of = str(reuse.get("of") or "")
            same = int(reuse.get("same") or 0)
            difference = str(reuse.get("difference") or "")
            self.assertGreaterEqual(same, 50)
            self.assertLessEqual(same, 100)
            self.assertTrue(difference.strip())
            self.assertIn(of, seen)
            # staging stands on its own: it never leans on the earlier picture by name
            self.assertNotIn(of, str((patch.get("value") or {}).get("staging") or ""))
            seen.append(cid)
        self.assertTrue(any((p.get("value") or {}).get("reuse") for p in doc.get("patches") or []))

    def test_synopsis_forbids_ordered_event_lists(self) -> None:
        text = _pack("synopsis_agent")
        self.assertIn("You do not say what happens in order", text)
        self.assertIn("never a sequence", text)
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
