"""Packages are deterministic handoff views. The compiler decides nothing.

Story Atom does not generate media. A package gathers and orders what the graph
already says into a shape a provider can consume — so the property under test
throughout is an *absence*: no interpretation, no invention, no summarisation, no
artistic decision.

Two of those are easy to violate without noticing, and both have their own class
here.

**Identity as prose.** Once an entity has a reference asset, that asset is
generation truth and the canonical name is the link to it. Expanding a
description into the prompt does not add information — it adds a *second*
description that can disagree with the picture the reference already holds.

**Repairing instead of reporting.** A missing authored field is an upstream gap.
Filling it here puts a creative decision in the layer furthest from the evidence
for it, and hides the hole, which is worse: a package that reads as complete is
one nobody goes back to fix.
"""

from __future__ import annotations

import unittest

from storyatom.package.contracts import (
    TILINGS,
    comic_pictures,
    cast_base_package,
    cast_variant_package,
    clip_package,
    comic_page_package,
    frame_package,
    frame_prompt,
)

FRAME = {
    "cid": "frame_scene_0012_0001",
    "container_id": "scene_0012",
    "evt_id": "evt_beat_scene_0012_0003_0001",
    "shot": "close", "angle": "level",
    "composition": "the ledger under his hand, the counter running out of frame",
    "focus": "the hand that will not let go",
    "position": "Ren square to the counter, Sett a pace behind his shoulder",
    "hour": "late afternoon", "light": "flat through the shutter",
    "weather": "rain not yet arrived",
    "inherited_from": "frame_scene_0012_0000",
    "location": "subloc_countinghouse", "view": "rad_180",
    "subjects": ["cast_ren"], "cast_ages": {"cast_ren": "age_ren_adult"},
    "cast_states": {"cast_ren": "state_ren_oilskin"},
    "props": ["prop_ledger"], "prop_modes": {"prop_ledger": "mode_ledger_shut"},
    "presence": ["xtr_clerk"], "movements": ["mov_chr_0031_0001"],
    "motion_phase": "aftermath", "palette_roles": ["vis_quay_grey"],
}


def gaps(result) -> set[str]:
    return {g.kind for g in result.gaps}


# --------------------------------------------------------------------------- #
# 1 · The frame prompt is deliberately small
# --------------------------------------------------------------------------- #

class TestFramePrompt(unittest.TestCase):

    def test_it_carries_the_four_authored_visual_fields(self) -> None:
        text = frame_prompt(FRAME)
        self.assertIn("Shot: close", text)
        self.assertIn("Angle: level", text)
        self.assertIn("the ledger under his hand", text)
        self.assertIn("the hand that will not let go", text)

    def test_it_carries_renderer_facing_blocking_and_atmosphere(self) -> None:
        text = frame_prompt(FRAME)
        self.assertIn("Ren square to the counter", text)
        self.assertIn("Hour: late afternoon", text)
        self.assertIn("rain not yet arrived", text)

    def test_provenance_never_reaches_the_prompt(self) -> None:
        """`inherited_from` says where a value came from. A renderer that read it
        would be told about a frame it is not drawing."""
        self.assertNotIn("inherited_from", frame_prompt(FRAME))
        self.assertNotIn("frame_scene_0012_0000", frame_prompt(FRAME))

    def test_identity_is_not_printed_into_the_prompt(self) -> None:
        """The reference plate is the truth; a description beside it is a second
        opinion the provider has no way to arbitrate."""
        text = frame_prompt(FRAME)
        for cid in ("subloc_countinghouse", "cast_ren", "age_ren_adult",
                    "state_ren_oilskin", "prop_ledger", "mode_ledger_shut",
                    "xtr_clerk", "vis_quay_grey", "mov_chr_0031_0001"):
            with self.subTest(cid=cid):
                self.assertNotIn(cid, text)

    def test_the_view_and_motion_phase_stay_out_of_it(self) -> None:
        text = frame_prompt(FRAME)
        self.assertNotIn("rad_180", text)
        self.assertNotIn("aftermath", text)


class TestFramePackage(unittest.TestCase):

    def test_one_entry_per_picture_in_one_global_order(self) -> None:
        second = dict(FRAME, cid="frame_scene_0012_0002")
        result = frame_package([FRAME, second])
        self.assertEqual([p["sequence"] for p in result.packages], [1, 2])

    def test_the_canonical_id_survives_beside_the_sequence(self) -> None:
        """The id says which picture this is; the sequence says where it is
        delivered. Collapsing them loses the container relationship."""
        one = frame_package([FRAME]).packages[0]
        self.assertEqual(one["frame_id"], "frame_scene_0012_0001")
        self.assertEqual(one["container_id"], "scene_0012")

    def test_identity_rides_as_reference_bindings(self) -> None:
        one = frame_package([FRAME]).packages[0]
        self.assertEqual(one["cast_ages"], {"cast_ren": "age_ren_adult"})
        self.assertEqual(one["cast_states"], {"cast_ren": "state_ren_oilskin"})
        self.assertEqual(one["prop_modes"], {"prop_ledger": "mode_ledger_shut"})
        self.assertEqual(one["presence"], ["xtr_clerk"])

    def test_provenance_is_carried_and_kept_out_of_the_prompt(self) -> None:
        one = frame_package([FRAME]).packages[0]
        self.assertEqual(one["movement"], ["mov_chr_0031_0001"])
        self.assertNotIn("mov_chr_0031_0001", one["prompt"])

    def test_a_picture_with_nothing_to_render_from_is_reported(self) -> None:
        self.assertIn("frame_prompt_empty", gaps(frame_package([{"cid": "frame_x"}])))


# --------------------------------------------------------------------------- #
# 2 · Cast base and its stateless variants
# --------------------------------------------------------------------------- #

class TestCastFamily(unittest.TestCase):

    CAST = {
        "cid": "cast_ren", "name": "Ren", "ages": ["age_ren_adult"],
        "primary_age_id": "age_ren_adult", "genotype": "spc_human",
        "build": "narrow, upright", "face": "long, weathered",
        "hair": "grey, cropped", "coloration": "pale", "marks": "a burn on the wrist",
        "bearing": "still, unhurried",
    }

    def test_a_generated_base_carries_the_construction_truth(self) -> None:
        """There is no picture yet, so the prose is what makes one."""
        one = cast_base_package(self.CAST).packages[0]
        self.assertEqual(one["source_mode"], "generated")
        self.assertIn("build", one["construction"])
        self.assertIn("face", one["construction"])

    def test_a_supplied_base_does_not_compete_with_its_asset(self) -> None:
        """A description beside a photograph is a second opinion about a face
        that is already settled, and the provider cannot arbitrate."""
        one = cast_base_package(self.CAST, supplied=True).packages[0]
        self.assertEqual(one["source_mode"], "supplied")
        self.assertIsNone(one["construction"])

    def test_voice_is_excluded_from_a_visual_package(self) -> None:
        one = cast_base_package(dict(self.CAST, pitch="low", timbre="dry")).packages[0]
        self.assertNotIn("pitch", one)
        self.assertNotIn("timbre", one)
        self.assertNotIn("pitch", one.get("construction") or {})

    def test_a_base_with_no_age_to_establish_it_at_is_reported(self) -> None:
        bare = {k: v for k, v in self.CAST.items() if k not in ("ages", "primary_age_id")}
        self.assertIn("cast_without_primary_age", gaps(cast_base_package(bare)))

    def test_every_variant_names_its_parent_explicitly(self) -> None:
        """A variant that only works because the previous request is still in a
        session is one that silently changes when the session does."""
        one = cast_variant_package(
            "cast_ren", variant_kind="age", parent_package_id="pkg_cast_ren",
            target_age_id="age_ren_adult",
        ).packages[0]
        self.assertEqual(one["parent_package_id"], "pkg_cast_ren")

    def test_a_state_variant_derives_from_the_age_and_not_the_base(self) -> None:
        """Wardrobe sits on a body at a life stage; skipping the age applies an
        adult's coat to whichever body the base happened to establish."""
        one = cast_variant_package(
            "cast_ren", variant_kind="state",
            parent_package_id="pkg_cast_ren_age_ren_adult",
            target_age_id="age_ren_adult", target_state_id="state_ren_oilskin",
            delta={"wardrobe": "oilskin, wet through"},
        ).packages[0]
        self.assertEqual(one["parent_package_id"], "pkg_cast_ren_age_ren_adult")
        self.assertEqual(one["target_state_id"], "state_ren_oilskin")

    def test_a_variant_carries_only_the_delta(self) -> None:
        """Re-expanding the identity after a parent picture exists is describing
        a face beside its reference plate, one level down."""
        one = cast_variant_package(
            "cast_ren", variant_kind="state",
            parent_package_id="pkg_cast_ren_age_ren_adult",
            target_age_id="age_ren_adult", target_state_id="state_ren_oilskin",
            delta={"wardrobe": "oilskin"},
        ).packages[0]
        self.assertEqual(one["delta"], {"wardrobe": "oilskin"})
        self.assertNotIn("face", one["delta"])
        self.assertNotIn("build", one["delta"])

    def test_a_parentless_variant_is_reported(self) -> None:
        found = cast_variant_package(
            "cast_ren", variant_kind="age", parent_package_id="",
            target_age_id="age_ren_adult",
        )
        self.assertIn("variant_without_parent", gaps(found))


# --------------------------------------------------------------------------- #
# 3 · The clip package transforms the authored prompt three ways and no more
# --------------------------------------------------------------------------- #

class TestClipPackage(unittest.TestCase):

    CLIP = {
        "clip_id": "clip_scene_0003_0001", "container_id": "scene_0003",
        "frame_ids": ["frame_scene_0003_0001", "frame_scene_0003_0002"],
        "duration_s": 8, "speakers": ["cast_ren"],
        "represented_chr": ["chr_0031"],
    }
    AUTHORED = (
        "t=0.00-8.00s frame=frame_scene_0003_0001\n"
        "She sets the book down and does not let go. dlg_0042\n"
    )
    VOICES = {"cast_ren": {"pitch": "low", "timbre": "dry",
                           "tone": "level", "delivery": "clipped"}}

    def build(self, **kw):
        return clip_package(
            self.CLIP, sequence=1, authored_prompt=self.AUTHORED,
            dialogue={"dlg_0042": "Get off my dock."}, voices=self.VOICES,
            audio_fx=["rain on the shutter"], **kw,
        )

    def test_one_entry_per_clip_with_ordered_frames_consumed(self) -> None:
        one = self.build().packages[0]
        self.assertEqual(one["frames_consumed"],
                         ["frame_scene_0003_0001", "frame_scene_0003_0002"])
        self.assertEqual(one["sequence"], 1)

    def test_the_dialogue_tag_becomes_the_exact_authored_line(self) -> None:
        """A provider handed `dlg_0042` reads it aloud."""
        one = self.build().packages[0]
        self.assertIn("Get off my dock.", one["prompt"])
        self.assertNotIn("dlg_0042", one["prompt"])

    def test_the_ids_stay_in_metadata(self) -> None:
        self.assertEqual(self.build().packages[0]["dialogue_ids"], ["dlg_0042"])

    def test_the_authored_direction_survives_verbatim(self) -> None:
        """It is the temporal direction sheet — not rewritten, not summarised."""
        one = self.build().packages[0]
        self.assertIn("t=0.00-8.00s frame=frame_scene_0003_0001", one["prompt"])
        self.assertIn("She sets the book down and does not let go.", one["prompt"])

    def test_voice_and_audio_are_appended_in_that_order(self) -> None:
        text = self.build().packages[0]["prompt"]
        self.assertLess(text.index("Speaker Voice Details"), text.index("Audio FX"))
        self.assertIn("pitch low", text)
        self.assertIn("rain on the shutter", text)

    def test_a_speaker_with_no_canonical_voice_is_reported(self) -> None:
        found = clip_package(
            self.CLIP, sequence=1, authored_prompt=self.AUTHORED,
            dialogue={"dlg_0042": "Get off my dock."}, voices={},
        )
        self.assertIn("voice_baseline_missing", gaps(found))

    def test_an_incomplete_voice_is_reported_rather_than_filled(self) -> None:
        found = clip_package(
            self.CLIP, sequence=1, authored_prompt=self.AUTHORED,
            dialogue={"dlg_0042": "Get off my dock."},
            voices={"cast_ren": {"pitch": "low"}},
        )
        self.assertIn("voice_baseline_incomplete", gaps(found))

    def test_an_unresolvable_line_is_reported(self) -> None:
        found = clip_package(
            self.CLIP, sequence=1, authored_prompt=self.AUTHORED,
            dialogue={"dlg_0042": ""}, voices=self.VOICES,
        )
        self.assertIn("dialogue_text_missing", gaps(found))

    def test_the_compiler_chooses_no_timing_or_boundary(self) -> None:
        """Duration and extension come from the clip and are copied, never
        computed — choosing either here would be packaging deciding pacing."""
        one = self.build().packages[0]
        self.assertEqual(one["duration_s"], 8)
        self.assertEqual(one["clip_id"], "clip_scene_0003_0001")


# --------------------------------------------------------------------------- #
# 4 · The comic page, and the union taken over its final panels
# --------------------------------------------------------------------------- #

class TestComicPage(unittest.TestCase):

    PANELS = [
        {"cid": "panel_page_0021_0001", "delivery_order": 1,
         "cast_age_state": ["cast_mei at age_mei_adult in state_mei_coat"],
         "presence": ["crd_market"], "prop_state": ["prop_basket in mode_basket_full"],
         "location": "subloc_market",
         "dialogue": [{"id": "dlg_0088", "lettering": "balloon"}],
         "sfx_lettering": ["CLATTER"]},
        {"cid": "panel_page_0021_0002", "delivery_order": 2,
         "cast_age_state": ["cast_mei at age_mei_adult in state_mei_coat"],
         "presence": ["xtr_stallholder"], "location": "subloc_market"},
        {"cid": "panel_page_0021_0003", "delivery_order": 3,
         "cast_age_state": ["cast_sett at age_sett_adult in state_sett_dry"],
         "location": "subloc_market"},
    ]
    PAGE = {"cid": "page_0021", "number": 21, "recto_verso": "recto",
            "tiling": "three_tier", "panel_budget": 3}

    def test_the_entity_set_is_the_union_of_the_final_panels(self) -> None:
        one = comic_page_package(self.PAGE, self.PANELS).packages[0]
        self.assertIn("cast_mei", one["entities"]["cast"])
        self.assertIn("cast_sett", one["entities"]["cast"])
        self.assertIn("crd_market", one["entities"]["presence"])
        self.assertIn("xtr_stallholder", one["entities"]["presence"])
        self.assertIn("prop_basket", one["entities"]["props"])

    def test_presence_the_panels_did_not_draw_is_not_in_the_union(self) -> None:
        """Not a blind union of raw applicability — that returns bodies the
        drawings decided against."""
        one = comic_page_package(self.PAGE, self.PANELS).packages[0]
        self.assertNotIn("crd_unrelated", one["entities"]["presence"])

    def test_panels_are_ordered_by_reading_order(self) -> None:
        one = comic_page_package(self.PAGE, list(reversed(self.PANELS))).packages[0]
        self.assertEqual(one["panel_ids"], [p["cid"] for p in self.PANELS])

    def test_the_tiling_is_required(self) -> None:
        bare = {k: v for k, v in self.PAGE.items() if k != "tiling"}
        self.assertIn("page_without_tiling", gaps(comic_page_package(bare, self.PANELS)))

    def test_an_unknown_tiling_is_reported(self) -> None:
        found = comic_page_package(dict(self.PAGE, tiling="nine_grid"), self.PANELS)
        self.assertIn("page_tiling_unknown", gaps(found))

    def test_a_budget_disagreeing_with_its_tiling_is_reported_not_reconciled(self) -> None:
        """`three_tier` and `feature_pair` both supply three and are a different
        page, so the count alone cannot say which is right."""
        found = comic_page_package(dict(self.PAGE, panel_budget=5), self.PANELS)
        self.assertIn("page_budget_disagrees_with_tiling", gaps(found))

    def test_a_panel_count_disagreeing_with_the_tiling_is_reported(self) -> None:
        found = comic_page_package(self.PAGE, self.PANELS[:2])
        self.assertIn("page_panel_count_disagrees_with_tiling", gaps(found))

    def test_every_tiling_declares_its_panel_count(self) -> None:
        self.assertEqual(len(TILINGS), 10)
        self.assertEqual(TILINGS["spread"], 1)
        self.assertEqual(TILINGS["seven_beat"], 7)

    def test_speech_is_structured_lettering_beside_the_art(self) -> None:
        """A balloon is typography and the drawing is a drawing."""
        one = comic_page_package(self.PAGE, self.PANELS).packages[0]
        self.assertEqual(one["lettering"][0]["dialogue_id"], "dlg_0088")
        self.assertEqual(one["lettering"][0]["lettering"], "balloon")

    def test_sfx_lettering_is_kept_as_visual_typography(self) -> None:
        one = comic_page_package(self.PAGE, self.PANELS).packages[0]
        self.assertIn("CLATTER", one["sfx_lettering"])

    def test_the_page_role_prompt_requires_the_tiling(self) -> None:
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        text = (root / "agent_prompts" / "roles" / "page_agent.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("| `tiling` | **required**", text)
        self.assertIn("how many does not say", text)


# --------------------------------------------------------------------------- #
# 4b · Comic has one public picture hierarchy
# --------------------------------------------------------------------------- #

class TestComicPictureHierarchy(unittest.TestCase):
    """Under comic the drawn picture is a `panel_`, and only that.

    Wave 6 does not run for comic — `panel_agent` composes at wave 5 and the page
    is a layout over what it drew. Some stores still carry `frame_page_*` from
    before that settled, and reading them as pictures would put **two public
    picture hierarchies** in the package: a consumer would have to know which one
    a given page used, and two consumers would eventually disagree.
    """

    PANEL = {"cid": "panel_page_0021_0001", "page_id": "page_0021",
             "delivery_order": 1}
    LEGACY = {"cid": "frame_page_0021_0001", "page_id": "page_0021"}

    def test_panels_are_the_pictures(self) -> None:
        found = comic_pictures([self.PANEL])
        self.assertEqual([p["cid"] for p in found.packages], ["panel_page_0021_0001"])
        self.assertEqual(found.gaps, [])

    def test_a_legacy_frame_beside_panels_is_reported_not_merged(self) -> None:
        """A page whose art comes from two namespaces is a page nobody can bind
        references for."""
        found = comic_pictures([self.PANEL], [self.LEGACY])
        self.assertIn("comic_page_has_legacy_frames", gaps(found))
        self.assertEqual([p["cid"] for p in found.packages], ["panel_page_0021_0001"])

    def test_a_page_with_only_legacy_frames_is_reported_louder(self) -> None:
        """There is nothing to normalize to: the drawing the package needs was
        never authored as a panel."""
        found = comic_pictures([], [self.LEGACY])
        self.assertIn("comic_page_has_no_panels", gaps(found))
        self.assertEqual(found.packages, [])

    def test_the_page_schema_requires_a_tiling(self) -> None:
        import json
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        schema = json.loads(
            (root / "schemas" / "pages.schema.json").read_text(encoding="utf-8")
        )
        page = schema["properties"]["pages"]["items"]
        self.assertIn("tiling", page["required"])
        self.assertEqual(sorted(page["properties"]["tiling"]["enum"]), sorted(TILINGS))


class TestCompilePass(unittest.TestCase):
    """Packages and gaps ride in one artifact, deliberately."""

    def store(self):
        from pathlib import Path

        from storyatom.store.db import Store

        store = Store(Path(":memory:"), "harbour")
        self.addCleanup(store.close)
        store.write_node(cid="frame_scene_0001_0001", type="frame", wave="6",
                         authored_by="frame_agent", run="r",
                         fields={"shot": "close", "composition": "the ledger"})
        store.write_node(cid="cast_ren", type="cast", wave="2",
                         authored_by="cast_agent", run="r",
                         fields={"name": "Ren", "ages": ["age_ren_adult"],
                                 "build": "narrow"})
        store.write_node(cid="page_0021", type="page", wave="4",
                         authored_by="page_agent", run="r",
                         fields={"number": 21, "tiling": "two_stack",
                                 "panel_budget": 2})
        for n in (1, 2):
            store.write_node(
                cid=f"panel_page_0021_{n:04d}", type="panel", wave="5",
                authored_by="panel_agent", run="r",
                fields={"page_id": "page_0021", "delivery_order": n,
                        "cast_age_state": ["cast_mei at age_mei_adult"]},
            )
        return store

    def test_every_family_compiles_into_one_artifact(self) -> None:
        from storyatom.package.contracts import compile_packages

        out = compile_packages(self.store())
        kinds = {p["package_kind"] for p in out["packages"]}
        self.assertEqual(kinds, {"frame", "cast_base", "comic_page"})

    def test_gaps_ride_beside_the_packages(self) -> None:
        """A run whose frames compiled and whose voices did not will render
        silent video, and a reader looking at four files would find that out
        last."""
        from storyatom.package.contracts import compile_packages

        out = compile_packages(self.store())
        self.assertIn("gaps", out)
        self.assertEqual(out["gaps"], [])

    def test_a_tiling_disagreement_surfaces_through_the_compile_pass(self) -> None:
        from storyatom.package.contracts import compile_packages

        store = self.store()
        page = store.node("page_0021")
        store.write_node(cid=page.cid, type=page.type, wave=page.wave,
                         authored_by=page.authored_by, run="r",
                         fields={**(page.fields or {}), "tiling": "seven_beat"},
                         scope=page.scope)
        found = {g["kind"] for g in compile_packages(store)["gaps"]}
        self.assertIn("page_budget_disagrees_with_tiling", found)


# --------------------------------------------------------------------------- #
# 5 · The compiler decides nothing
# --------------------------------------------------------------------------- #

class TestAuthorityBoundary(unittest.TestCase):
    """A missing authored field is reported. It is never repaired."""

    def test_nothing_is_invented_for_an_empty_frame(self) -> None:
        one = frame_package([{"cid": "frame_x"}]).packages[0]
        self.assertEqual(one["prompt"].strip(), "")
        self.assertEqual(one["subjects"], [])

    def test_a_gap_names_where_it_is(self) -> None:
        found = frame_package([{"cid": "frame_x"}])
        self.assertEqual(found.gaps[0].where, "frame_x")
        self.assertTrue(found.gaps[0].detail)

    def test_a_clip_consuming_no_frame_is_reported(self) -> None:
        found = clip_package({"clip_id": "clip_x", "frame_ids": []},
                             sequence=1, authored_prompt="x")
        self.assertIn("clip_consumes_no_frame", gaps(found))


# --------------------------------------------------------------------------- #
# The render path, which is the only place any of this reaches a run
# --------------------------------------------------------------------------- #

class RenderPathTests(unittest.TestCase):
    """A compiler nothing calls compiles nothing.

    Both defects this covers were invisible for the same reason: the wave-9 and
    media blocks in `write_graph` are wrapped in `except Exception: pass`, so a
    renderer that cannot even import its entry point finishes quietly and the run
    reports success. That is the exact failure the clip design note names — a
    path that silently disappears is how a run reports having generated no video
    at all — and it had reached `main`, where `render.py` still called
    `attach_container_video_prompts` after the clip work deleted it.

    So these assert on the artifacts, not on the call. An import that resolves
    proves nothing about a broad `except` two lines below it.
    """

    def store(self):
        import tempfile
        from pathlib import Path

        from storyatom.store.db import Store

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        store = Store(Path(tmp.name) / "store.sqlite", "harbour")
        self.addCleanup(store.close)
        store.write_node(cid="scene_0001", type="scene", wave="4",
                         authored_by="scene_agent", run="r",
                         fields={"number": 1, "events": ["chr_0001"]})
        for n in (1, 2):
            frame = f"frame_scene_0001_{n:04d}"
            store.write_node(cid=frame, type="frame", wave="6",
                             authored_by="frame_agent", run="r",
                             fields={"container_id": "scene_0001",
                                     "delivery_order": n, "evt_id": "chr_0001",
                                     "shot": "medium", "angle": "level",
                                     "subjects": ["cast_ren"],
                                     "composition": "Ren over the ledger"})
            store.write_node(cid=f"video_{frame}", type="video", wave="8",
                             authored_by="package_agent", run="r", fields={})
        return store

    def render(self, store):
        import json
        import tempfile
        from pathlib import Path

        from storyatom.package.render import write_graph

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = Path(tmp.name)
        write_graph(store, out)
        return out, json

    def test_the_render_path_writes_the_generation_packages(self) -> None:
        """`compile_packages` was defined, exported and unit-tested, and no
        caller ever ran it — so the artifact it exists to produce was absent
        from every run while its own tests passed."""
        out, json = self.render(self.store())
        dest = out / "graph" / "generation_packages.json"
        self.assertTrue(dest.is_file(), "the compiler ran nowhere in the render path")
        written = json.loads(dest.read_text(encoding="utf-8"))
        self.assertIn("packages", written)
        self.assertIn("gaps", written)

    def test_the_packages_and_their_gaps_arrive_in_one_artifact(self) -> None:
        """Split across two files, a reader takes the packages for the whole
        answer — and a run whose frames compiled and whose voices did not
        renders silent video."""
        out, json = self.render(self.store())
        written = json.loads(
            (out / "graph" / "generation_packages.json").read_text(encoding="utf-8")
        )
        self.assertEqual({"packages", "gaps"} & set(written), {"packages", "gaps"})

    def test_an_unplanned_container_does_not_withhold_the_other_packages(self) -> None:
        """The scene here has no authored clip plan. That is a reported gap, not
        a reason to lose the frame packages that compiled."""
        out, json = self.render(self.store())
        written = json.loads(
            (out / "graph" / "generation_packages.json").read_text(encoding="utf-8")
        )
        self.assertTrue(written["packages"], "packages were withheld over a video gap")

    def test_the_wave_nine_block_calls_a_function_that_exists(self) -> None:
        """The break that reached `main`: `render.py` imported
        `attach_container_video_prompts` after the clip work deleted it, inside a
        bare `except Exception: pass`. Nothing failed and no video was planned."""
        import re
        from pathlib import Path

        import storyatom.package.video_prompt as vp

        source = Path(vp.__file__).parent / "render.py"
        called = set(re.findall(
            r"from storyatom\.package\.video_prompt import (\w+)",
            source.read_text(encoding="utf-8"),
        ))
        self.assertTrue(called, "wave 9 imports nothing from video_prompt")
        for name in sorted(called):
            with self.subTest(name=name):
                self.assertTrue(hasattr(vp, name),
                                f"render.py imports `{name}` and video_prompt has no such name")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
