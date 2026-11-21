"""Regression coverage for deterministic generation handoff contracts."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from storyatom.package.compiler import compile_packages
from storyatom.package.contracts import (
    cast_base_package,
    cast_identity_fields,
    cast_variant_package,
    entity_base_package,
    clip_package,
    comic_page_package,
    frame_package,
    frame_prompt,
    picture_reference_bindings,
)
from storyatom.package.handoff import (
    compile_generation_handoff,
    compile_generation_handoff_from_graph,
    current_authoring_revision,
    write_cast_checkpoint,
    write_generation_handoff,
)
from storyatom.package.rehydrate import rehydrate_graph
from storyatom.package.render import write_graph
from storyatom.store.db import Store


REAL_FRAME = {
    "cid": "frame_scene_0001_0001",
    "container_id": "scene_0001",
    "delivery_order": 1,
    "chr_ids": ["chr_0001"],
    "shot": "medium",
    "angle": "level",
    "composition": "Ren over the ledger, the clerk held at the far edge of frame.",
    "focus": "Ren's hand on the closed book",
    "position": "Ren square to the counter, the clerk visible behind his shoulder.",
    "location": "subloc_counting_house",
    "subjects": ["cast_ren at age_ren_adult", "xtr_second_clerk"],
    "presence": ["xtr_second_clerk"],
    "props": ["prop_ledger"],
    "movements": ["mov_chr_0001_0001"],
    "light": {
        "hour": "about four in the afternoon",
        "light": "A brass lamp is the warm key and a high window gives cold fill.",
        "shadow": "Short and hard under the fingers.",
        "temperature": "Cold on wet skin.",
        "air": "Clear.",
        "mood": "Interrogative.",
        "palette_shift": "One warm brass point against the cold ground.",
        "inherited_from": {"light": "the room"},
        "continuity_from": "the previous chunk's fading window light",
        "chunk": {
            "scene_condition": "Late afternoon indoors after a squall.",
            "progression": "The daylight fades and the lamp gradually wins.",
        },
    },
    "weather": {
        "weather": "The squall is felt as wet surfaces and cold air.",
        "inherited_from": {"weather": "the chunk"},
        "continuity_from": "the exterior squall",
    },
}


class PrimitiveTests(unittest.TestCase):
    def test_structured_frame_binding_is_preserved_without_reconstruction(self) -> None:
        frame = dict(REAL_FRAME)
        frame.pop("subjects", None)
        frame["cast_age_state"] = [{
            "cast_id": "cast_ren",
            "age_id": "age_ren_adult",
            "state_id": "state_ren_oilskin",
            "condition_state_ids": ["state_ren_bleeding"],
        }]
        frame["prop_state"] = [{
            "prop_id": "prop_ledger", "mode_id": "mode_ledger_closed",
        }]
        package = frame_package([frame]).packages[0]
        self.assertEqual(package["reference_bindings"]["cast"], frame["cast_age_state"])
        self.assertEqual(package["reference_bindings"]["props"], frame["prop_state"])

    def test_resolved_surface_drives_reference_bindings(self) -> None:
        frame = dict(REAL_FRAME)
        frame["resolved_surface"] = {
            "wardrobe": [{
                "cid": "state_ren_oilskin", "cast_id": "cast_ren",
                "age_id": "age_ren_adult", "carried": ["prop_ledger"],
            }],
            "conditions": [], "triggers": [], "conflicts": [],
        }
        package = frame_package([frame]).packages[0]
        self.assertEqual(package["reference_bindings"]["cast"], [{
            "cast_id": "cast_ren", "age_id": "age_ren_adult",
            "state_id": "state_ren_oilskin", "condition_state_ids": [],
        }])
        self.assertEqual(package["reference_bindings"]["carried"], ["prop_ledger"])
        self.assertEqual(package["reference_bindings"]["presence"], ["xtr_second_clerk"])

    def test_nested_atmosphere_serializes_renderer_fields_only(self) -> None:
        prompt = frame_prompt(REAL_FRAME)
        self.assertIn("Hour: about four in the afternoon", prompt)
        self.assertIn("Light: A brass lamp", prompt)
        self.assertIn("Weather:\nThe squall", prompt)
        self.assertIn("Late afternoon indoors after a squall.", prompt)
        self.assertNotIn("inherited_from", prompt)
        self.assertNotIn("continuity_from", prompt)

    def test_flat_atmosphere_keeps_light_before_shadow_without_hour(self) -> None:
        prompt = frame_prompt({
            "cid": "frame_scene_0001_0009", "composition": "A hand on the rail.",
            "light": "cold side light", "shadow": "long rail shadow",
        })
        self.assertLess(prompt.index("Light:"), prompt.index("Shadow:"))

    def test_empty_frame_fails_closed_per_item(self) -> None:
        found = frame_package([{"cid": "frame_scene_0001_0009"}])
        self.assertFalse(found.packages[0]["provider_ready"])
        self.assertIsNone(found.packages[0]["prompt"])
        self.assertEqual(found.gaps[0].kind, "frame_prompt_empty")

    def _positioned(self, **position: object) -> dict[str, object]:
        frame = dict(REAL_FRAME)
        frame["position"] = {
            "staging": "Ren square to the counter, the clerk behind his shoulder.",
            "mark": [{
                "subject": "cast_ren", "placement": "square to the counter",
                "facing": "front", "looking": "the closed ledger",
                "mark": "attested", "from": "mov_chr_0001_0001 description",
            }],
            **position,
        }
        return frame

    def test_dict_blocking_is_prose_not_a_python_repr(self) -> None:
        """Live frames rendered from prompts holding ``str(position_dict)``.

        The provider received braces, quotes and the authoring provenance this
        contract says is never stringified into a prompt.
        """
        prompt = frame_prompt(self._positioned())
        self.assertIn("Ren square to the counter, the clerk behind his shoulder.", prompt)
        self.assertIn("cast_ren: square to the counter; facing front", prompt)
        for leak in ("{'", "'staging'", "'mark'", "attested", "mov_chr_0001_0001 description"):
            self.assertNotIn(leak, prompt)

    def test_reuse_binds_the_earlier_picture_and_names_the_edit(self) -> None:
        frame = self._positioned(reuse={
            "of": "frame_scene_0001_0002", "same": 90,
            "difference": "Ren now looks up from the ledger.",
        })
        package = frame_package([frame]).packages[0]
        self.assertEqual(package["reference_bindings"]["reuse"], {
            "of": "frame_scene_0001_0002", "same": 90,
            "difference": "Ren now looks up from the ledger.",
        })
        # the edit instruction leads the prompt; the renderer reads it first
        self.assertTrue(package["prompt"].startswith("EDIT IMAGE: Ren now looks up from the ledger."))
        self.assertIn("edit the provided previous frame frame_scene_0001_0002", package["prompt"])

    def test_reuse_at_the_gate_is_bound(self) -> None:
        package = frame_package([self._positioned(reuse={
            "of": "frame_scene_0001_0002", "same": 50, "difference": "he looks up",
        })]).packages[0]
        self.assertEqual(package["reference_bindings"]["reuse"]["same"], 50)
        self.assertTrue(package["prompt"].startswith("EDIT IMAGE: he looks up"))

    def test_reuse_below_the_gate_or_unnamed_is_not_bound(self) -> None:
        """Blocking's own gate: >=50% the same picture, and name the change."""
        for reuse in (
            {"of": "frame_scene_0001_0002", "same": 40, "difference": "he looks up"},
            {"of": "frame_scene_0001_0002", "same": 90, "difference": ""},
            {"of": "", "same": 90, "difference": "he looks up"},
        ):
            package = frame_package([self._positioned(reuse=reuse)]).packages[0]
            self.assertNotIn("reuse", package["reference_bindings"])
            self.assertNotIn("EDIT IMAGE", package["prompt"])

    def test_a_frame_without_reuse_keeps_its_binding_shape(self) -> None:
        """An unconditional key would rewrite every existing frame's hash."""
        package = frame_package([self._positioned()]).packages[0]
        self.assertNotIn("reuse", package["reference_bindings"])

    def test_extra_in_cast_age_state_stays_presence_not_featured_cast(self) -> None:
        """Live Bauxum: beat/frame agents named xtr_publisher inside cast_age_state[].

        Extras have no age/wardrobe graph. Treating that row as featured cast
        emitted frame_cast_age_missing + frame_surface_missing and blanked the
        only not-ready frame, blocking the whole consume-only stills job.
        """
        frame = {
            "cid": "frame_scene_0001_0002",
            "container_id": "scene_0001",
            "delivery_order": 2,
            "shot": "medium",
            "angle": "level",
            "composition": "Bowen's fist drives toward the publisher.",
            "cast_age_state": [
                {
                    "cast_id": "cast_bowen",
                    "age_id": "age_bowen_adult",
                    "state_id": "state_bowen_industry_gathering",
                    "condition_state_ids": [],
                },
                {
                    "cast_id": "xtr_publisher",
                    "age_id": "",
                    "state_id": "",
                    "condition_state_ids": [],
                },
            ],
            "presence": [{"xtr_id": "xtr_publisher", "band": "adult", "state": ""}],
            "resolved_surface": {
                "wardrobe": [{
                    "cid": "state_bowen_industry_gathering",
                    "cast_id": "cast_bowen",
                    "age_id": "age_bowen_adult",
                }],
                "conditions": [],
                "conflicts": [],
            },
        }
        bindings = picture_reference_bindings(frame)
        self.assertEqual(bindings["cast"], [{
            "cast_id": "cast_bowen",
            "age_id": "age_bowen_adult",
            "state_id": "state_bowen_industry_gathering",
            "condition_state_ids": [],
        }])
        self.assertEqual(bindings["presence"], ["xtr_publisher"])
        found = frame_package([frame])
        self.assertTrue(found.packages[0]["provider_ready"])
        self.assertTrue(found.packages[0]["prompt"])
        self.assertEqual(found.gaps, [])

    def test_explicit_extras_and_crowds_reach_frame_presence_bindings(self) -> None:
        frame = {
            "cid": "frame_festival_0001",
            "subjects": ["cast_mira"],
            "extras": [{"xtr_id": "xtr_lantern_vendor"}],
            "crowds": ["crd_festival_parade"],
            "cast_age_state": [{
                "cast_id": "cast_mira",
                "age_id": "age_mira_adult",
                "state_id": "state_mira_raincoat",
            }],
        }

        bindings = picture_reference_bindings(frame)

        self.assertEqual(
            bindings["presence"],
            ["xtr_lantern_vendor", "crd_festival_parade"],
        )
        self.assertEqual([row["cast_id"] for row in bindings["cast"]], ["cast_mira"])

    def test_living_world_prose_and_subject_tags_reach_frame_package(self) -> None:
        frame = {
            "cid": "frame_festival_0002",
            "shot": "wide",
            "presence": ["xtr_lantern_vendor", "crd_festival_parade"],
            "living_world": {
                "world_condition": "The lantern market continues around the reunion.",
                "social_context": "A public festival nearing its closing hour.",
                "population_density": "busy",
                "background_activity": [{
                    "subjects": ["xtr_lantern_vendor", "crd_festival_parade"],
                    "activity": "The vendor serves the parade as it streams past.",
                    "depth": "middle_background",
                    "area": "subloc_lantern_lane",
                    "attention": "the passing customers",
                    "event_relation": "ordinary work continues around the foreground",
                    "continuity": "continues",
                    "prominence": "readable",
                }],
            },
        }

        package = frame_package([frame]).packages[0]

        self.assertEqual(
            package["reference_bindings"]["presence"],
            ["xtr_lantern_vendor", "crd_festival_parade"],
        )
        self.assertIn("Living environment:", package["prompt"])
        self.assertIn("xtr_lantern_vendor, crd_festival_parade", package["prompt"])
        self.assertIn("The vendor serves the parade", package["prompt"])

    def test_dialogue_without_canonical_speaker_cannot_be_provider_ready(self) -> None:
        found = clip_package(
            {"clip_id": "clip_1", "frame_ids": ["frame_scene_0001_0001"]},
            sequence=1, authored_prompt="dlg_0001", dialogue={"dlg_0001": "Stay."},
            dialogue_speakers={"dlg_0001": ""}, voices={},
        )
        self.assertFalse(found.packages[0]["provider_ready"])
        self.assertIsNone(found.packages[0]["prompt"])
        self.assertIn("dialogue_speaker_missing", {gap.kind for gap in found.gaps})

    def test_cast_base_does_not_choose_the_first_declared_age(self) -> None:
        found = cast_base_package({
            "cid": "cast_ren",
            "ages": ["age_ren_young", "age_ren_old"],
            "build": "lean",
        })
        self.assertFalse(found.packages[0]["provider_ready"])
        self.assertEqual(found.packages[0]["primary_age_id"], "")
        self.assertIn("primary_age_binding_missing", {gap.kind for gap in found.gaps})

    def test_cast_variant_carries_exact_authored_fields_without_instruction_prose(self) -> None:
        delta = {"build": "stooped", "hair": "silver at the temples"}
        found = cast_variant_package(
            "cast_ren",
            variant_kind="age",
            parent_package_id="pkg_cast_ren",
            target_age_id="age_ren_old",
            delta=delta,
        )
        package = found.packages[0]
        self.assertEqual(package["delta"], delta)
        self.assertNotIn("instruction", package)

    def test_cast_variant_without_renderer_fields_fails_closed(self) -> None:
        found = cast_variant_package(
            "cast_ren",
            variant_kind="age",
            parent_package_id="pkg_cast_ren",
            target_age_id="age_ren_old",
            delta={},
        )
        self.assertFalse(found.packages[0]["provider_ready"])
        self.assertIn("variant_without_renderer_fields", {gap.kind for gap in found.gaps})

    def test_unspecified_dress_cannot_become_provider_ready_bare_body(self) -> None:
        found = cast_variant_package(
            "cast_mara", variant_kind="state",
            parent_package_id="pkg_cast_mara_age_mara_adult",
            target_age_id="age_mara_adult",
            target_state_id="state_mara_dawn_lantern_practice",
            delta={"wardrobe": {
                "headware": "bare head", "top": "bare", "bottoms": "bare",
                "footware": "bare", "register": "everyday",
            }},
        )
        self.assertFalse(found.packages[0]["provider_ready"])
        self.assertEqual(found.packages[0]["delta"]["wardrobe"]["top"], "bare")
        self.assertIn("state_variant_uncovered_body_unsupported", {gap.kind for gap in found.gaps})

    def test_inferred_clothed_wardrobe_is_provider_ready(self) -> None:
        found = cast_variant_package(
            "cast_mara", variant_kind="state",
            parent_package_id="pkg_cast_mara_age_mara_adult",
            target_age_id="age_mara_adult", target_state_id="state_mara_worktable",
            delta={"wardrobe": {
                "headware": "bare head", "top": "plain linen work shirt",
                "bottoms": "loose cotton work trousers", "footware": "flat leather shoes",
                "register": "everyday",
            }},
        )
        self.assertTrue(found.packages[0]["provider_ready"])

    def test_cast_base_exposes_both_reference_branches_with_exact_description(self) -> None:
        description = "White left eye; dark green right eye; three diagonal scars; silver waist-length braid; prosthetic right forearm; unusually tall narrow build."
        found = cast_base_package({
            "cid": "cast_lyra", "ages": ["age_lyra_adult"],
            "primary_age_id": "age_lyra_adult", "description": description,
        })
        package = found.packages[0]
        contract = package["reference_contract"]
        self.assertEqual(contract["gen_reference"]["generation"]["description"], description)
        self.assertIn("supplied_reference", contract)
        self.assertIsNone(contract["supplied_reference"]["asset_binding"])
        self.assertEqual(package["selected_branch"], "gen_reference")
        self.assertNotIn("construction", contract["gen_reference"])

    def test_cast_base_packages_exact_ordered_identity_fields(self) -> None:
        found = cast_base_package({
            "cid": "cast_lyra",
            "ages": ["age_lyra_adult"],
            "primary_age_id": "age_lyra_adult",
            "name": "Lyra",
            "label": "The navigator",
            "description": "An unusually tall, narrow woman.",
            "appearance": "A silver waist-length braid.",
            "physical_description": "A prosthetic right forearm.",
            "color": {"left_eye": "white", "right_eye": "dark green"},
            "phenotype": {"ignored_when_color_exists": True},
            "build": "cast fallback build",
            "face": "cast fallback face",
            "hair": "cast fallback hair",
            "marks": "cast fallback marks",
            "genotype": "spc_human",
            "species": "ignored_when_genotype_exists",
            "gender": "female",
            "wardrobe": "must not enter the permanent base",
            "condition": "must not enter the permanent base",
        }, primary_age={
            "cid": "age_lyra_adult",
            "build": "unusually tall and narrow",
            "face": "three diagonal scars",
            "hair": "silver waist-length braid",
            "marks": "three diagonal scars",
        }, species={
            "cid": "spc_human",
            "name": "Human",
            "general": "A terrestrial bipedal species.",
        })
        fields = found.packages[0]["reference_contract"]["gen_reference"]["generation"]["fields"]
        self.assertEqual(list(fields), [
            "name", "label", "description", "appearance", "physical_description",
            "color", "build", "face", "hair", "marks", "genotype", "gender",
            "spc_name", "spc_general",
        ])
        self.assertNotIn("wardrobe", fields)
        self.assertNotIn("condition", fields)
        self.assertNotIn("phenotype", fields)
        self.assertNotIn("species", fields)
        self.assertEqual(fields["build"], "unusually tall and narrow")
        self.assertEqual(fields["face"], "three diagonal scars")
        self.assertEqual(fields["spc_name"], "Human")
        self.assertEqual(fields["spc_general"], "A terrestrial bipedal species.")

    def test_crowd_packages_cast_equivalent_fields_without_rewriting(self) -> None:
        entity = {
            "cid": "crd_qinbing",
            "name": "Qinbing",
            "label": "the qinbing",
            "description": "The emperor's bodyguard corps.",
            "appearance": "Six officers in quilted training armor.",
            "physical_description": "Disciplined adult soldiers.",
            "phenotype": "warm brown skin",
            "build": "athletic",
            "face": "varied faces",
            "hair": "bound hair",
            "marks": "no shared permanent marks",
            "genotype": "spc_human",
            "gender": "mixed",
            "sex_mix": "Five men, one woman.",
            "age_mix": "Adult; no children.",
            "how_many": "six",
        }
        fields = cast_identity_fields(
            entity,
            species={"name": "Human", "general": "A terrestrial bipedal species."},
            include_how_many=True,
        )
        found = entity_base_package(
            entity,
            entity_kind="cast",
            description_field="appearance",
            generation_fields=fields,
            reference_role="crowd",
        )
        package = found.packages[0]
        self.assertEqual(package["reference_role"], "crowd")
        self.assertEqual(
            package["reference_contract"]["gen_reference"]["generation"]["role"],
            "crowd_identity",
        )
        self.assertEqual(
            list(package["reference_contract"]["gen_reference"]["generation"]["fields"]),
            [
                "name", "label", "description", "appearance", "physical_description",
                "phenotype", "build", "face", "hair", "marks", "genotype",
                "gender", "sex_mix", "age_mix", "how_many", "spc_name", "spc_general",
            ],
        )

    def test_supplied_reference_is_explicit_and_disallows_silent_fallback(self) -> None:
        found = entity_base_package({
            "cid": "prop_orchid_shears",
            "description": "Blackened steel florist shears with an ivory orchid inlay.",
            "reference_assets": ["uploads/shears.png"],
        }, entity_kind="prop")
        contract = found.packages[0]["reference_contract"]
        self.assertEqual(contract["fallback_policy"], "none")
        self.assertEqual(
            contract["supplied_reference"]["asset_binding"]["asset_id"],
            "uploads/shears.png",
        )

    def test_comic_page_requires_exact_authored_identity_number_and_side(self) -> None:
        base = {
            "tiling": "splash",
            "panel_budget": 1,
            "spread": False,
        }
        for patch, kind in (
            ({"cid": "", "number": 1, "recto_verso": "recto"}, "page_id_missing"),
            ({"cid": "page_0001", "number": "1", "recto_verso": "recto"}, "page_number_missing"),
            ({"cid": "page_0001", "number": 1, "recto_verso": "right"}, "page_recto_verso_invalid"),
        ):
            found = comic_page_package({**base, **patch}, [{"cid": "panel_0001"}])
            self.assertFalse(found.packages[0]["provider_ready"])
            self.assertIn(kind, {gap.kind for gap in found.gaps})

    def test_comic_page_preserves_exact_valid_page_fields(self) -> None:
        found = comic_page_package({
            "cid": "page_0003",
            "number": 3,
            "recto_verso": "recto",
            "tiling": "splash",
            "panel_budget": 1,
            "spread": False,
        }, [{"cid": "panel_page_0003_0001"}])
        package = found.packages[0]
        self.assertTrue(package["provider_ready"])
        self.assertEqual(
            (package["page_id"], package["number"], package["recto_verso"]),
            ("page_0003", 3, "recto"),
        )


class CompilerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "store.sqlite", "handoff"); self.addCleanup(self.store.close)
        self._write_graph()

    def write(self, cid: str, type_: str, wave: str, author: str, fields: dict, *, scope=None) -> None:
        self.store.write_node(cid=cid, type=type_, wave=wave, authored_by=author,
                              run="test", fields=fields, scope=scope)

    def _write_graph(self) -> None:
        self.write("spc_human", "species", "1", "world_agent", {
            "name": "Human", "general": "A terrestrial bipedal species.",
        })
        self.write("cast_ren", "cast", "2", "cast_agent", {
            "name": "Ren", "genotype": "spc_human", "color": {"eyes": "grey"},
            "description": "A tall human adult with a long weathered face, grey eyes, and heavy shoulders.",
            "ages": ["age_ren_adult"], "primary_age_id": "age_ren_adult",
            "pitch": "low", "timbre": "gravelled",
            "tone": "level", "delivery": "unhurried",
        })
        self.write("age_ren_adult", "age", "2", "cast_agent", {
            "build": "heavy through the shoulders", "face": "long and weathered",
        })
        for scope in ("short-film", "comic"):
            self.write("state_ren_oilskin", "state", "3.5", "states_agent", {
                "cast_id": "cast_ren", "age_id": "age_ren_adult", "kind": "wardrobe",
                "wardrobe": {"top": "tarred oilskin"}, "condition": "wet at the shoulders",
                "carried": ["prop_ledger"], "applies": ["chr_0001"],
            }, scope=scope)
        self.write("dlg_0001", "dlg", "2.5", "dialogue_agent", {"speaker": "cast_ren", "line": "Stay."})
        self.write("xtr_second_clerk", "xtr", "2.2", "body_roster_agent", {
            "genotype": "spc_human",
            "label": "the second clerk",
            "appearance": "Narrow-shouldered, ink to the second knuckle, in a short dark wool coat.",
        })
        self.write("crd_qinbing", "crd", "2.2", "body_roster_agent", {
            "genotype": "spc_human",
            "label": "qīnbīng",
            "appearance": "Six bodyguard officers in quilted training armor practicing dao forms.",
            "how_many": "six",
        })
        self.write("loc_counting_house", "location", "2", "location_agent", {
            "name": "Counting House",
            "label": "The Counting House",
            "description": "A salt-stained counting room overlooking the quay.",
        })

        self.write("scene_0001", "scene", "4", "scene_agent", {"number": 1}, scope="short-film")
        self.write("scene_0001", "scene", "4", "scene_agent", {"number": 1}, scope="full-feature")

        frame = dict(REAL_FRAME)
        self.write(frame["cid"], "frame", "6", "frame_agent", frame, scope="short-film")
        second = dict(REAL_FRAME)
        second.update({"cid": "frame_scene_0001_0002", "delivery_order": 2,
                       "composition": "Ren releases the ledger while the clerk remains at the edge."})
        self.write(second["cid"], "frame", "6", "frame_agent", second, scope="short-film")
        other = dict(REAL_FRAME); other["composition"] = "Feature-only wrong branch."
        self.write(REAL_FRAME["cid"], "frame", "6", "frame_agent", other, scope="full-feature")

        plan = {
            "format": "storyatom.clip_plan.v1", "clip_count": 1,
            "clips": [{
                "clip_id": "clip_scene_0001_0001", "container_id": "scene_0001",
                "sequence": 1,
                "frame_ids": ["frame_scene_0001_0001", "frame_scene_0001_0002"],
                "represented_chr": ["chr_0001"], "duration_s": 4,
                "timeline": [
                    {"kind": "frame_hold", "start": 0.0, "end": 2.0, "frame_ids": ["frame_scene_0001_0001"]},
                    {"kind": "dialogue", "start": 0.5, "end": 1.5,
                     "frame_ids": ["frame_scene_0001_0001"], "dialogue_id": "dlg_0001",
                     "speaker": "cast_ren", "text": "Stay."},
                    {"kind": "frame_reached", "start": 2.0, "end": 4.0, "frame_ids": ["frame_scene_0001_0002"]},
                ],
                "extension": None, "tail_visible_cast": ["cast_ren"],
                "voices": [{"cast_id": "cast_ren", "age_id": "age_ren_adult", "pitch": "low",
                            "timbre": "gravelled", "tone": "level", "delivery": "unhurried"}],
                "active_arc": ["arc_ren"], "manifested_presence": ["xtr_second_clerk"],
                "movements": ["mov_chr_0001_0001"], "audio_fx": ["knock", "knock"],
            }],
        }
        self.write("video_frame_scene_0001_0001", "video", "8", "assemble", {
            "video_prompt_plan": plan, "video_prompt": "t=0.00-4.00s Ren releases the ledger. dlg_0001",
            "video_extension_prompts": [],
        }, scope="short-film")
        self.write("video_frame_scene_0001_0001", "video", "8", "assemble", {
            "video_prompt_plan": {"format": "storyatom.clip_plan.v1", "clip_count": 0, "clips": []},
            "video_prompt": "FEATURE WRONG", "video_extension_prompts": [],
        }, scope="full-feature")

        self.write("page_0001", "page", "4", "page_agent", {
            "number": 1, "recto_verso": "recto", "tiling": "two_stack", "panel_budget": 2,
            "balloon_budget": 200, "lettering_chars": 5, "events": ["chr_0001"],
            "dialogue": ["dlg_0001"], "movements": ["mov_chr_0001_0001"], "spread": False,
        }, scope="comic")
        for order, cid, text, dialogue in (
            (1, "panel_page_0001_0001", "Ren over the ledger.", [{"id": "dlg_0001", "lettering": "balloon"}]),
            (2, "panel_page_0001_0002", "The released ledger under his hand.", []),
        ):
            panel = dict(REAL_FRAME)
            panel.update({"cid": cid, "page_id": "page_0001", "delivery_order": order,
                          "description": text, "dialogue": dialogue,
                          "sfx_lettering": ["KNOCK"] if order == 1 else []})
            self.write(cid, "panel", "5", "panel_agent", panel, scope="comic")

    def test_cast_checkpoint_uses_same_compiler(self) -> None:
        result = compile_packages(self.store, scope="short-film", families={"cast"})
        self.assertEqual(result["families"], ["cast"])
        self.assertEqual(
            {p["package_kind"] for p in result["packages"]},
            {"cast_base", "cast_variant", "location_base"},
        )
        state = next(p for p in result["packages"] if p.get("target_state_id") == "state_ren_oilskin")
        self.assertEqual(state["parent_package_id"], "pkg_cast_ren_age_ren_adult")

    def test_supporting_cast_packages_exact_roster_appearance(self) -> None:
        result = compile_packages(self.store, scope="short-film", families={"cast"})
        by_id = {
            package.get("cast_id"): package
            for package in result["packages"]
            if package.get("package_kind") == "cast_base"
        }
        for cid, description in (
            (
                "xtr_second_clerk",
                "Narrow-shouldered, ink to the second knuckle, in a short dark wool coat.",
            ),
            (
                "crd_qinbing",
                "Six bodyguard officers in quilted training armor practicing dao forms.",
            ),
        ):
            package = by_id[cid]
            self.assertTrue(package["provider_ready"])
            self.assertEqual(package["description"], description)
            self.assertEqual(
                package["reference_contract"]["gen_reference"]["generation"]["description"],
                description,
            )
            self.assertEqual(package["primary_age_id"], None)
            self.assertEqual(
                package["reference_contract"]["gen_reference"]["derivative_plan"],
                {"ages": [], "states": []},
            )
            fields = package["reference_contract"]["gen_reference"]["generation"]["fields"]
            self.assertEqual(fields["spc_name"], "Human")
            self.assertEqual(fields["spc_general"], "A terrestrial bipedal species.")
        self.assertEqual(by_id["xtr_second_clerk"]["reference_role"], "cast")
        self.assertEqual(by_id["crd_qinbing"]["reference_role"], "crowd")
        self.assertEqual(
            by_id["crd_qinbing"]["reference_contract"]["gen_reference"]["generation"]["fields"]["how_many"],
            "six",
        )

    def test_location_base_packages_exact_legacy_identity_fields(self) -> None:
        result = compile_packages(self.store, scope="short-film", families={"cast"})
        package = next(
            item for item in result["packages"]
            if item.get("location_id") == "loc_counting_house"
        )
        fields = package["reference_contract"]["gen_reference"]["generation"]["fields"]
        self.assertEqual(fields, {
            "name": "Counting House",
            "label": "The Counting House",
            "description": "A salt-stained counting room overlooking the quay.",
        })

    def test_malformed_authored_state_is_preserved_as_blocked_package(self) -> None:
        self.write("state_ghost_uniform", "state", "3.5", "states_agent", {
            "cast_id": "cast_ghost", "age_id": "age_ghost_adult",
            "wardrobe": {"top": "grey uniform"}, "applies": ["chr_0001"],
        }, scope="short-film")

        result = compile_packages(self.store, scope="short-film", families={"cast"})
        package = next(
            item for item in result["packages"]
            if item.get("target_state_id") == "state_ghost_uniform"
        )
        self.assertFalse(package["provider_ready"])
        self.assertEqual(package["cast_id"], "cast_ghost")
        self.assertEqual(package["target_age_id"], "age_ghost_adult")
        self.assertEqual(package["parent_package_id"], "pkg_cast_ghost_age_ghost_adult")
        self.assertIn("state_cast_missing", {gap["kind"] for gap in result["gaps"]})

    def test_unlisted_authored_mode_is_indexed_from_the_owned_cid(self) -> None:
        self.write("prop_signal_bell", "prop", "2", "prop_agent", {
            "description": "A palm-sized bronze signal bell.", "modes": [],
        })
        self.write("mode_signal_bell_rung", "mode", "2", "prop_agent", {
            "appearance": "The bronze bell vibrating after one strike.",
            "cause": "rung at the gate",
        })

        result = compile_packages(self.store, scope="short-film", families={"cast"})
        package = next(
            item for item in result["packages"]
            if item.get("variant_id") == "mode_signal_bell_rung"
        )
        self.assertTrue(package["provider_ready"])
        self.assertEqual(package["prop_id"], "prop_signal_bell")
        self.assertEqual(package["parent_package_id"], "pkg_prop_signal_bell")
        parent = next(
            item for item in result["packages"]
            if item.get("package_kind") == "prop_base"
            and item.get("prop_id") == "prop_signal_bell"
        )
        self.assertIn(
            "mode_signal_bell_rung",
            parent["reference_contract"]["gen_reference"]["derivative_plan"]["modes"],
        )
        self.assertNotIn(
            "prop_mode_not_declared_by_parent",
            {gap["kind"] for gap in result["gaps"]},
        )

    def test_state_cited_age_is_packaged_when_omitted_from_cast_ages(self) -> None:
        self.write("cast_mei", "cast", "2", "cast_agent", {
            "name": "Mei", "genotype": "spc_human",
            "description": "A young woman with a still face.",
            "ages": ["age_mei_adolescent"], "primary_age_id": "age_mei_adolescent",
        })
        self.write("age_mei_adolescent", "age", "2", "cast_agent", {
            "build": "slight", "face": "unpainted",
        })
        self.write("age_mei_adult", "age", "2", "cast_agent", {
            "build": "slight", "face": "still",
        })
        self.write("state_mei_escape_bridal", "state", "3.5", "states_agent", {
            "cast_id": "cast_mei", "age_id": "age_mei_adult",
            "wardrobe": {"robe": "bridal red"},
            "applies": ["chr_0001"],
        }, scope="short-film")

        result = compile_packages(self.store, scope="short-film", families={"cast"})
        age_ids = {
            item.get("target_age_id")
            for item in result["packages"]
            if item.get("package_kind") == "cast_variant"
            and item.get("variant_kind") == "age"
            and item.get("cast_id") == "cast_mei"
        }
        self.assertEqual(age_ids, {"age_mei_adolescent", "age_mei_adult"})
        state = next(
            item for item in result["packages"]
            if item.get("target_state_id") == "state_mei_escape_bridal"
        )
        self.assertTrue(state["provider_ready"])
        self.assertEqual(state["parent_package_id"], "pkg_cast_mei_age_mei_adult")
        self.assertNotIn(
            "state_age_variant_missing",
            {gap["kind"] for gap in result["gaps"]},
        )

    def test_scoped_clip_compilation_uses_short_film_branch_and_resolved_surface(self) -> None:
        result = compile_packages(self.store, scope="short-film", families={"clip"})
        clip = next(p for p in result["packages"] if p["package_kind"] == "clip")
        self.assertTrue(clip["provider_ready"])
        self.assertIn("Stay.", clip["prompt"]); self.assertNotIn("FEATURE WRONG", clip["prompt"])
        self.assertEqual(clip["prompt"].count("knock"), 2)
        self.assertEqual(clip["reference_bindings"]["cast"][0]["state_id"], "state_ren_oilskin")

    def test_comic_is_page_to_ordered_panels_with_exact_lettering(self) -> None:
        result = compile_packages(self.store, scope="comic", families={"comic"})
        page = next(p for p in result["packages"] if p["package_kind"] == "comic_page")
        self.assertTrue(page["provider_ready"])
        self.assertEqual([p["delivery_order"] for p in page["panels"]], [1, 2])
        self.assertEqual(page["panels"][0]["dialogue"][0]["text"], "Stay.")
        self.assertEqual(page["panels"][0]["dialogue"][0]["speaker"], "cast_ren")
        self.assertNotIn("dlg_0001", page["panels"][0]["visual_prompt"])

    def test_explicit_handoff_writers_emit_packages_and_gaps(self) -> None:
        out = Path(self.tmp.name) / "out"
        for path in (
            write_cast_checkpoint(self.store, out, scope="short-film"),
            write_generation_handoff(self.store, out, scope="short-film"),
        ):
            self.assertTrue(path.is_file())
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertIn("packages", payload); self.assertIn("gaps", payload)
            self.assertEqual(payload["scope"], "short-film")
            self.assertRegex(payload["authoring_revision"], r"^sha256:[0-9a-f]{64}$")

    def test_unchanged_repackaging_keeps_one_revision(self) -> None:
        first = compile_generation_handoff(self.store, scope="short-film")
        second = compile_generation_handoff(self.store, scope="short-film")
        self.assertEqual(first, second)
        self.assertEqual(first["authoring_revision"], second["authoring_revision"])

    def test_durable_graph_projection_repackages_exactly_after_store_loss(self) -> None:
        out = Path(self.tmp.name) / "projected"
        graph_path = write_graph(self.store, out, scope="short-film")
        live = compile_generation_handoff(self.store, scope="short-film")
        hydrated = compile_generation_handoff_from_graph(
            graph_path, scope="short-film",
        )
        self.assertEqual(hydrated, live)
        self.assertEqual(
            next(p for p in hydrated["packages"] if p.get("cast_id") == "crd_qinbing")["description"],
            "Six bodyguard officers in quilted training armor practicing dao forms.",
        )

    def test_renderer_relevant_authored_change_moves_the_revision(self) -> None:
        before = current_authoring_revision(self.store, scope="short-film")
        changed = dict(REAL_FRAME)
        changed["composition"] = "Ren opens the ledger under the clerk's fixed stare."
        self.write(
            changed["cid"], "frame", "6", "frame_agent", changed,
            scope="short-film",
        )
        after = current_authoring_revision(self.store, scope="short-film")
        self.assertNotEqual(before, after)

    def test_cast_checkpoint_and_full_handoff_name_the_same_store_revision(self) -> None:
        out = Path(self.tmp.name) / "out"
        cast = json.loads(
            write_cast_checkpoint(self.store, out, scope="short-film").read_text(encoding="utf-8")
        )
        full = json.loads(
            write_generation_handoff(self.store, out, scope="short-film").read_text(encoding="utf-8")
        )
        self.assertEqual(cast["authoring_revision"], full["authoring_revision"])

    def test_write_graph_uses_the_canonical_handoff_writer(self) -> None:
        out = Path(self.tmp.name) / "rendered"
        before = json.dumps(
            [[n.guid, n.cid, n.scope, n.version, n.fields, n.body] for n in self.store.nodes()],
            ensure_ascii=False,
            sort_keys=True,
        )
        write_graph(self.store, out, scope="short-film")
        after = json.dumps(
            [[n.guid, n.cid, n.scope, n.version, n.fields, n.body] for n in self.store.nodes()],
            ensure_ascii=False,
            sort_keys=True,
        )
        self.assertEqual(before, after)
        payload = json.loads(
            (out / "graph" / "generation_packages.short-film.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            payload["authoring_revision"],
            current_authoring_revision(self.store, scope="short-film"),
        )


class PageSchemaTests(unittest.TestCase):
    def test_page_schema_requires_explicit_tiling_in_current_envelope(self) -> None:
        root = Path(__file__).resolve().parents[1]
        schema = json.loads((root / "schemas" / "pages.schema.json").read_text(encoding="utf-8"))
        self.assertIn("tiling", schema["properties"]["nodes"]["items"]["required"])


if __name__ == "__main__":
    unittest.main()
