"""The id grammar is the protocol, so a quiet mistake here is a system-wide one.

Three of these tests are load-bearing far past their size.

`cast_ren` is a prefix of `cast_ren_smith`. A scanner that takes the shorter
match rehydrates every mention of Ren Smith into "Ren" plus a stray `smith`, in
every rendered page, with nothing anywhere to report it — so longest match is
tested directly rather than assumed from the regex.

`state_ren_oilskin` on `cast_sett` is self-evidently wrong on sight, and only
because the owner segment is the parent's slug **without** its prefix. Get it to
`state_cast_ren_oilskin` or `state_oilskin` and the whole defence evaporates, so
both wrong forms are asserted against by name.

An id that does not resolve stays visible exactly as written. That is what makes
a dropped node findable by reading, which is the replacement for the deleted
validation layer.
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.canon import (  # noqa: E402
    AUDIT_FIELDS,
    AUDIT_MARKER,
    DELIVERY,
    DELIVERY_ORDER_FIELD,
    EVENT,
    NAMED,
    NAMESPACES,
    ORDINAL,
    OWNED,
    SLUG_MAX,
    SOURCE,
    TAG_VOCABULARY,
    find_cids,
    is_audit_field,
    is_owned_by,
    mint_named,
    mint_ordinal,
    mint_owned,
    mint_owned_ordinal,
    namespace_for,
    new_guid,
    owner_of,
    owner_slug_of,
    parse,
    rehydrate,
    slugify,
    validate,
)

# Canon and Naming v1.5 §6, read back off the document rather than off the code:
# prefix -> (form, minting agent, wave).
SIX = {
    # The one namespace with no coordinate and no id in it: one claim about what
    # the story IS, upstream of every namespace that says what it contains.
    "syn_": (NAMED, "synopsis_agent", "1"),
    "aes_": (NAMED, "aesthetic_agent", "1"),
    "vis_": (NAMED, "visuals_agent", "1"),
    "cul_": (NAMED, "cultures_agent", "1"),
    "spc_": (NAMED, "species_agent", "1"),
    "cast_": (NAMED, "cast_agent", "2"),
    "age_": (OWNED, "cast_agent", "2"),
    "xtr_": (NAMED, "presence_agent", "3.5"),
    "crd_": (NAMED, "presence_agent", "3.5"),
    "loc_": (NAMED, "location_agent", "2"),
    "subloc_": (OWNED, "location_agent", "2"),
    "prop_": (NAMED, "prop_agent", "2"),
    "mode_": (OWNED, "prop_agent", "2"),
    "dlg_": (ORDINAL, "dialogue_agent", "2.5"),
    # Story-space continuity, minted before the index rather than reconstructed
    # after it. Source-ordered, and a global ordinal because its fan-out is none.
    "cho_": (ORDINAL, "choreography_agent", "2.7"),
    "chr_": (ORDINAL, "chrono_agent", "3"),
    "lane_": (ORDINAL, "chrono_agent", "3"),
    "rel_": (ORDINAL, "relation_agent", "3"),
    "fac_": (NAMED, "faction_agent", "3"),
    # One reading, four graph facts. narrative_agent was merged into
    # thematic_agent and the pair moved to 2.7, before the index that consumes them.
    "nar_": (NAMED, "thematic_agent", "2.7"),
    "ke_": (NAMED, "thematic_agent", "2.7"),
    "cfl_": (NAMED, "thematic_agent", "2.7"),
    "thm_": (NAMED, "thematic_agent", "2.7"),
    "lore_": (NAMED, "lore_agent", "3"),
    "arc_": (NAMED, "arc_agent", "3.5"),
    "vw_": (ORDINAL, "viewer_agent", "3.5"),
    "mov_": (OWNED, "movement_action_agent", "3.5"),
    "state_": (OWNED, "states_agent", "3.5"),
    "state_trigger_": (OWNED, "states_agent", "3.5"),
    "scene_": (ORDINAL, "scene_agent", "4"),
    "cut_": (ORDINAL, "cuts_agent", "4"),
    "page_": (ORDINAL, "page_agent", "4"),
    "beat_": (OWNED, "beat_agent", "5"),
    "evt_": (OWNED, "beat_agent", "5"),
    "panel_": (OWNED, "panel_agent", "5"),
    "frame_": (OWNED, "frame_agent", "6"),
    "media_": (NAMED, "package_agent", "8"),
    "image_": (NAMED, "package_agent", "8"),
    "sound_": (NAMED, "package_agent", "8"),
    "video_": (NAMED, "package_agent", "8"),
    "comic_page_": (NAMED, "package_agent", "8"),
    "dlgx_": (OWNED, "dlgx_agent", "3.2"),
}

# `frame_` is the one owned namespace with no parent prefix in the table, and
# that is the roster's answer rather than an omission: its parent is the scope's
# wave-4 container, a `scene_` under film, a `page_` under comic, a `cut_` under
# trailer. Naming one of the three here would be a table right for one medium.
OWNER_PREFIXES = {
    "age_": "cast_", "subloc_": "loc_", "mode_": "prop_", "state_": "cast_",
    "state_trigger_": "chr_",
    "mov_": "chr_", "dlgx_": "chr_", "beat_": "scene_", "evt_": "beat_",
    "panel_": "page_", "frame_": None,
}

# The six namespaces minted INSIDE a fan-out. Every one of them was a global
# ordinal, and a global ordinal is a number each blind call counts to on its own
# — 212 frames emitted and 70 kept, `frame_0001` written eleven times. They are
# owned sequences now: the id carries the unit the call was handed.
OWNED_SEQUENCES = {"mov_", "dlgx_", "beat_", "evt_", "panel_", "frame_"}

# §2: source order for what is read out of the source, delivery order for what
# the cut authors — and event order for the one namespace that is neither.
# `dlgx_` is authored at 3.2, where containers do not exist yet, so it is ordered
# by the `chr_` its line attaches to rather than by a delivery order nothing can
# yet supply — and that `chr_` is now its owner, so the ordering is the id.
SOURCE_ORDERED = {"dlg_", "cho_", "chr_", "lane_", "rel_", "mov_", "vw_"}
EVENT_ORDERED = {"dlgx_"}


class NamespaceTableTests(unittest.TestCase):
    def test_every_prefix_in_section_six_is_present(self) -> None:
        self.assertEqual(set(NAMESPACES), set(SIX))

    def test_form_owner_and_wave_match_the_document(self) -> None:
        for prefix, (form, agent, wave) in SIX.items():
            with self.subTest(prefix=prefix):
                ns = NAMESPACES[prefix]
                self.assertEqual(ns.form, form)
                self.assertEqual(ns.agent, agent)
                self.assertEqual(ns.wave, wave)

    def test_prefixes_carry_their_trailing_underscore(self) -> None:
        for prefix, ns in NAMESPACES.items():
            with self.subTest(prefix=prefix):
                self.assertTrue(prefix.endswith("_"))
                self.assertEqual(ns.prefix, prefix)

    def test_owned_namespaces_name_their_parent_and_others_do_not(self) -> None:
        for prefix, ns in NAMESPACES.items():
            with self.subTest(prefix=prefix):
                if ns.form == OWNED:
                    self.assertEqual(ns.owner_prefix, OWNER_PREFIXES[prefix])
                    if ns.owner_prefix is not None:
                        self.assertIn(ns.owner_prefix, NAMESPACES)
                else:
                    self.assertIsNone(ns.owner_prefix)

    def test_a_sequence_declares_its_order_and_a_name_does_not(self) -> None:
        for prefix, ns in NAMESPACES.items():
            with self.subTest(prefix=prefix):
                if ns.form == NAMED or (ns.form == OWNED and prefix not in OWNED_SEQUENCES):
                    self.assertIsNone(ns.order)
                elif prefix in SOURCE_ORDERED:
                    self.assertEqual(ns.order, SOURCE)
                elif prefix in EVENT_ORDERED:
                    self.assertEqual(ns.order, EVENT)
                else:
                    self.assertEqual(ns.order, DELIVERY)

    def test_owned_sequences_are_exactly_the_fanout_minted_namespaces(self) -> None:
        """The property the whole change rests on, asserted rather than trusted.

        An agent whose fan-out is not `none` cannot mint a global ordinal: its
        calls cannot see each other, so every one of them counts to 0001. This
        walks the roster and holds the canon table to it.
        """
        from storyatom.waves.spec import AGENTS, FANOUT_NONE

        exposed = {
            prefix
            for spec in AGENTS.values()
            if spec.fanout != FANOUT_NONE
            for prefix in spec.namespaces
            if NAMESPACES[prefix].order is not None
        }
        self.assertEqual(exposed, OWNED_SEQUENCES)
        for prefix in OWNED_SEQUENCES:
            with self.subTest(prefix=prefix):
                self.assertTrue(NAMESPACES[prefix].owned_sequence)

    def test_only_delivered_sequences_carry_an_order_field(self) -> None:
        """`mov_` and `dlgx_` are authored before any cut exists to deliver in."""
        carried = {p for p, ns in NAMESPACES.items() if ns.order_field}
        self.assertEqual(carried, {"beat_", "evt_", "panel_", "frame_"})
        for prefix in carried:
            self.assertEqual(NAMESPACES[prefix].order_field, DELIVERY_ORDER_FIELD)

    def test_namespace_for_takes_the_longest_prefix(self) -> None:
        self.assertEqual(namespace_for("subloc_harbour_office").prefix, "subloc_")
        self.assertEqual(namespace_for("loc_harbour").prefix, "loc_")
        self.assertEqual(namespace_for("dlgx_0004").prefix, "dlgx_")
        self.assertEqual(namespace_for("dlg_0042").prefix, "dlg_")

    def test_namespace_for_refuses_what_no_namespace_owns(self) -> None:
        for token in ("foo_bar", "", "  ", "CAST_ren", None, 7):
            with self.subTest(token=token):
                self.assertIsNone(namespace_for(token))

    def test_owner_of_names_the_single_minting_agent(self) -> None:
        self.assertEqual(owner_of("state_"), "states_agent")
        self.assertEqual(owner_of("frame_"), "frame_agent")

    def test_owner_of_answers_the_stores_bare_type_spelling(self) -> None:
        # nodes.type holds "cast", not "cast_".
        self.assertEqual(owner_of("cast"), "cast_agent")

    def test_owner_of_raises_rather_than_naming_nobody(self) -> None:
        with self.assertRaises(KeyError):
            owner_of("nope_")


class SlugifyTests(unittest.TestCase):
    def test_articles_honorifics_and_titles_are_dropped(self) -> None:
        self.assertEqual(slugify("the Harbour Office"), "harbour_office")
        self.assertEqual(slugify("Dr. Ren"), "ren")
        self.assertEqual(slugify("Commander Lyron Alsire"), "lyron_alsire")
        self.assertEqual(slugify("Ren the Harbourmaster"), "ren_harbourmaster")

    def test_a_name_made_only_of_furniture_still_gets_a_handle(self) -> None:
        self.assertEqual(slugify("The The"), "the_the")

    def test_apostrophes_join_and_other_punctuation_separates(self) -> None:
        self.assertEqual(slugify("Sally's Party"), "sallys_party")
        self.assertEqual(slugify("Harbour  --  Office!!"), "harbour_office")
        self.assertEqual(slugify("salt-bleached procedural"), "salt_bleached_procedural")

    def test_non_ascii_transliterates_rather_than_crashing(self) -> None:
        self.assertEqual(slugify("Café Ñoño"), "cafe_nono")
        self.assertEqual(slugify("Straße"), "strasse")
        self.assertEqual(slugify("Ægir"), "aegir")
        self.assertEqual(slugify("Łódź"), "lodz")

    def test_a_name_with_no_ascii_at_all_returns_empty_not_an_exception(self) -> None:
        self.assertEqual(slugify("日本語"), "")
        self.assertEqual(slugify("・—…"), "")

    def test_empty_and_missing_names(self) -> None:
        self.assertEqual(slugify(""), "")
        self.assertEqual(slugify("   "), "")
        self.assertEqual(slugify(None), "")

    def test_digits_survive_because_an_extra_is_named_with_one(self) -> None:
        # §6's own example: xtr_news_reporter_1.
        self.assertEqual(slugify("News Reporter 1"), "news_reporter_1")

    def test_truncation_cuts_at_a_word_boundary(self) -> None:
        slug = slugify("The Grand Harbour Office of Perpetual Reconciliation")
        self.assertEqual(slug, "grand_harbour_office_of_perpetual")
        self.assertLessEqual(len(slug), SLUG_MAX)
        self.assertFalse(slug.endswith("_"))

    def test_truncation_lands_exactly_on_a_boundary(self) -> None:
        # The fortieth character is the separator, so the word before it is
        # whole and the cut takes the full forty rather than backing off a word.
        slug = slugify("aaaa bbbb aaaa bbbb aaaa bbbb aaaa bbbbb cccc")
        self.assertEqual(slug, "aaaa_bbbb_aaaa_bbbb_aaaa_bbbb_aaaa_bbbbb")
        self.assertEqual(len(slug), SLUG_MAX)

    def test_a_single_word_past_the_ceiling_takes_the_hard_cut(self) -> None:
        slug = slugify("Q" * 60)
        self.assertEqual(len(slug), SLUG_MAX)
        self.assertEqual(slug, "q" * SLUG_MAX)

    def test_case_and_separators_normalise(self) -> None:
        self.assertEqual(slugify("HARBOUR OFFICE"), "harbour_office")
        self.assertEqual(slugify("harbour_office"), "harbour_office")
        self.assertEqual(slugify("Harbour\tOffice\n"), "harbour_office")


class MintingTests(unittest.TestCase):
    def test_mint_named_drops_the_article(self) -> None:
        self.assertEqual(mint_named("cast_", "the Ren"), "cast_ren")
        self.assertEqual(mint_named("loc_", "The Harbour Office"), "loc_harbour_office")

    def test_mint_ordinal_pads_to_four(self) -> None:
        self.assertEqual(mint_ordinal("dlg_", 42), "dlg_0042")
        self.assertEqual(mint_ordinal("chr_", 117), "chr_0117")
        self.assertEqual(mint_ordinal("scene_", 12), "scene_0012")
        self.assertEqual(mint_ordinal("dlg_", 0), "dlg_0000")
        self.assertEqual(mint_ordinal("dlg_", 9999), "dlg_9999")

    def test_mint_ordinal_extends_past_four_digits(self) -> None:
        self.assertEqual(mint_ordinal("dlg_", 10000), "dlg_10000")
        self.assertEqual(mint_ordinal("dlg_", 12345), "dlg_12345")
        self.assertEqual(mint_ordinal("dlg_", 123456), "dlg_123456")

    def test_mint_ordinal_refuses_a_namespace_a_fanout_mints(self) -> None:
        """The refusal that stops 142 of 212 frames being overwritten again.

        `frame_`, `beat_`, `evt_`, `panel_`, `mov_` and `dlgx_` are minted one
        call per unit, and none of those calls can see the others. A bare
        ordinal is a number all of them arrive at, so there is no such mint.
        """
        for prefix in ("frame_", "beat_", "evt_", "panel_", "mov_", "dlgx_"):
            with self.subTest(prefix=prefix):
                with self.assertRaises(ValueError):
                    mint_ordinal(prefix, 1)

    def test_padded_ordinals_sort_as_text(self) -> None:
        minted = [mint_ordinal("dlg_", n) for n in (1, 2, 10, 99, 100, 1000, 9999)]
        self.assertEqual(minted, sorted(minted))

    def test_mint_owned_takes_the_parents_slug_without_its_prefix(self) -> None:
        cid = mint_owned("state_", "cast_ren", "oilskin")
        self.assertEqual(cid, "state_ren_oilskin")
        # Both wrong forms, named so a regression cannot be read as a near miss.
        self.assertNotEqual(cid, "state_cast_ren_oilskin")
        self.assertNotEqual(cid, "state_oilskin")

    def test_mint_owned_across_the_other_owned_namespaces(self) -> None:
        self.assertEqual(mint_owned("mode_", "prop_lantern", "broken"), "mode_lantern_broken")
        self.assertEqual(mint_owned("subloc_", "loc_harbour", "the Office"), "subloc_harbour_office")
        self.assertEqual(mint_owned("age_", "cast_ren", "adult"), "age_ren_adult")

    def test_an_owned_sequence_keeps_the_owners_whole_cid(self) -> None:
        """`frame_0002_0001` would name no owner; four prefixes share that number."""
        self.assertEqual(mint_owned_ordinal("frame_", "scene_0002", 1), "frame_scene_0002_0001")
        self.assertEqual(mint_owned_ordinal("panel_", "page_0021", 3), "panel_page_0021_0003")
        self.assertEqual(mint_owned_ordinal("mov_", "chr_0114", 2), "mov_chr_0114_0002")
        self.assertEqual(mint_owned_ordinal("dlgx_", "chr_0031", 1), "dlgx_chr_0031_0001")

    def test_an_owned_sequence_nests(self) -> None:
        beat = mint_owned_ordinal("beat_", "scene_0012", 3)
        self.assertEqual(beat, "beat_scene_0012_0003")
        self.assertEqual(
            mint_owned_ordinal("evt_", beat, 1), "evt_beat_scene_0012_0003_0001"
        )

    def test_frame_hangs_off_whichever_container_the_scope_named(self) -> None:
        """`frame_` declares no owner prefix, so all three media are legal."""
        self.assertEqual(mint_owned_ordinal("frame_", "scene_0012", 1), "frame_scene_0012_0001")
        self.assertEqual(mint_owned_ordinal("frame_", "page_0021", 1), "frame_page_0021_0001")
        self.assertEqual(mint_owned_ordinal("frame_", "cut_0003", 1), "frame_cut_0003_0001")

    def test_two_calls_of_one_fanout_cannot_collide(self) -> None:
        """The whole point, stated as the property rather than as an example.

        Two calls of one fan-out differ only in the unit they were handed, and
        each of them counts from 1 with no knowledge of the other. Under the old
        bare ordinal they produced the same ids; under owner scoping they cannot.
        """
        for prefix, owners in (
            ("frame_", ("scene_0001", "scene_0002")),
            ("beat_", ("scene_0001", "scene_0002")),
            ("panel_", ("page_0001", "page_0002")),
            ("mov_", ("chr_0001", "chr_0002")),
            ("dlgx_", ("chr_0001", "chr_0002")),
        ):
            with self.subTest(prefix=prefix):
                first = {mint_owned_ordinal(prefix, owners[0], n) for n in range(1, 20)}
                second = {mint_owned_ordinal(prefix, owners[1], n) for n in range(1, 20)}
                self.assertEqual(first & second, set())

    def test_an_owned_sequence_refuses_a_malformed_owner(self) -> None:
        with self.assertRaises(ValueError):
            mint_owned_ordinal("frame_", "scene_12", 1)      # the owner is unpadded
        with self.assertRaises(ValueError):
            mint_owned_ordinal("beat_", "page_0021", 1)      # the wrong family
        with self.assertRaises(ValueError):
            mint_owned_ordinal("frame_", "harbour", 1)       # not an id at all

    def test_mint_owned_ordinal_refuses_a_namespace_that_names_rather_than_counts(self) -> None:
        with self.assertRaises(ValueError):
            mint_owned_ordinal("state_", "cast_ren", 1)

    def test_mint_owned_keeps_a_two_word_owner_whole(self) -> None:
        self.assertEqual(mint_owned("state_", "cast_ren_smith", "oilskin"), "state_ren_smith_oilskin")

    def test_mint_owned_refuses_the_wrong_family_of_parent(self) -> None:
        with self.assertRaises(ValueError):
            mint_owned("state_", "prop_ledger", "oilskin")
        with self.assertRaises(ValueError):
            mint_owned("state_", "ren", "oilskin")

    def test_the_form_is_a_property_of_the_namespace_not_a_choice(self) -> None:
        with self.assertRaises(ValueError):
            mint_named("dlg_", "Ren")
        with self.assertRaises(ValueError):
            mint_ordinal("cast_", 1)
        with self.assertRaises(ValueError):
            mint_owned("cast_", "cast_ren", "oilskin")

    def test_minting_refuses_an_unknown_namespace(self) -> None:
        with self.assertRaises(ValueError):
            mint_named("nope_", "Ren")
        with self.assertRaises(ValueError):
            mint_ordinal("nope_", 1)

    def test_minting_refuses_a_name_that_slugifies_to_nothing(self) -> None:
        with self.assertRaises(ValueError):
            mint_named("cast_", "   ")
        with self.assertRaises(ValueError):
            mint_owned("state_", "cast_ren", "・")

    def test_mint_ordinal_refuses_a_negative(self) -> None:
        with self.assertRaises(ValueError):
            mint_ordinal("dlg_", -1)


class ParseTests(unittest.TestCase):
    def test_named(self) -> None:
        got = parse("cast_ren_smith")
        self.assertEqual((got.prefix, got.form, got.slug), ("cast_", NAMED, "ren_smith"))
        self.assertIsNone(got.owner_slug)
        self.assertIsNone(got.ordinal)

    def test_ordinal_keeps_the_padding_and_reads_the_number(self) -> None:
        got = parse("dlg_0042")
        self.assertEqual((got.prefix, got.form, got.slug, got.ordinal), ("dlg_", ORDINAL, "0042", 42))

    def test_an_underpadded_ordinal_still_reads(self) -> None:
        # §6 writes lane_2. The padding is validate's business to report, not
        # parse's to refuse.
        got = parse("lane_2")
        self.assertEqual((got.form, got.slug, got.ordinal), (ORDINAL, "2", 2))

    def test_owned_splits_owner_from_slug(self) -> None:
        got = parse("state_ren_oilskin")
        self.assertEqual((got.prefix, got.form, got.owner_slug, got.slug),
                         ("state_", OWNED, "ren", "oilskin"))

    def test_an_owned_sequence_reads_its_owner_back_whole(self) -> None:
        got = parse("frame_scene_0012_0003")
        self.assertEqual((got.prefix, got.form), ("frame_", OWNED))
        self.assertEqual((got.owner_cid, got.slug, got.ordinal), ("scene_0012", "0003", 3))

    def test_a_nested_owned_sequence_splits_at_the_right_underscore(self) -> None:
        """Not at the first one: the boundary is found by walking the owner's form."""
        got = parse("evt_beat_scene_0012_0003_0001")
        self.assertEqual(got.owner_cid, "beat_scene_0012_0003")
        self.assertEqual((got.slug, got.ordinal), ("0001", 1))

    def test_owner_slugs_disambiguate_a_two_word_parent(self) -> None:
        blind = parse("state_ren_smith_oilskin")
        self.assertEqual((blind.owner_slug, blind.slug), ("ren", "smith_oilskin"))
        told = parse("state_ren_smith_oilskin", owner_slugs=["ren", "ren_smith"])
        self.assertEqual((told.owner_slug, told.slug), ("ren_smith", "oilskin"))
        # Either way the id itself is untouched.
        self.assertEqual(blind.cid, told.cid)
        self.assertEqual(told.cid, "state_ren_smith_oilskin")

    def test_what_does_not_parse(self) -> None:
        for token in (
            "foo_bar",          # no namespace owns it
            "cast_",            # a bare prefix
            "cast_Ren",         # not lowercase ASCII
            "cast_ren smith",   # a space is not an id character
            "dlg_abc",          # an ordinal namespace holding a word
            "state_oilskin",    # owned, with no owner segment
            "frame_0913",       # an owned sequence written as a bare ordinal
            "frame_scene_0012_wide",   # a position that is not a number
            "frame_harbour_0001",      # an owner in no namespace
            "cast__ren",        # doubled underscore
            "cast_ren_",        # trailing underscore
            "",
            None,
            42,
        ):
            with self.subTest(token=token):
                self.assertIsNone(parse(token))

    def test_mint_then_parse_round_trips(self) -> None:
        names = ["the Ren", "Harbour Office", "Sally's Party", "Café Ñoño", "News Reporter 1"]
        for name in names:
            with self.subTest(name=name):
                cid = mint_named("cast_", name)
                got = parse(cid)
                self.assertIsNotNone(got)
                self.assertEqual(got.cid, cid)
                self.assertEqual(got.prefix + got.slug, cid)
                self.assertEqual(validate(cid), [])

        for n in (1, 42, 9999, 10000):
            with self.subTest(n=n):
                cid = mint_ordinal("dlg_", n)
                got = parse(cid)
                self.assertEqual(got.ordinal, n)
                self.assertEqual(validate(cid), [])

        for prefix, owner in (
            ("frame_", "scene_0012"),
            ("panel_", "page_0021"),
            ("evt_", "beat_scene_0012_0003"),
            ("mov_", "chr_0114"),
        ):
            for n in (1, 42, 9999):
                with self.subTest(prefix=prefix, n=n):
                    cid = mint_owned_ordinal(prefix, owner, n)
                    got = parse(cid)
                    self.assertEqual(got.owner_cid, owner)
                    self.assertEqual(got.ordinal, n)
                    self.assertEqual(validate(cid), [])

        for owner, name in (("cast_ren", "oilskin"), ("cast_sett", "the harbour coat")):
            with self.subTest(owner=owner, name=name):
                cid = mint_owned("state_", owner, name)
                got = parse(cid)
                self.assertEqual(got.prefix + got.owner_slug + "_" + got.slug, cid)
                self.assertEqual(validate(cid), [])


class IsOwnedByTests(unittest.TestCase):
    """*Is this node one of mine?* — asked by a caller that already holds the parent.

    The parent is handed in rather than inferred, which is the whole point: a
    blind split at the first underscore reads `subloc_high_forest_sunroot_shelf`
    as owner `high`, and every caller comparing that against `loc_high_forest`
    would read a two-word place's own rooms as somebody else's.
    """

    def test_the_owner_segment_is_the_parents_slug(self) -> None:
        self.assertEqual(owner_slug_of("loc_high_forest"), "high_forest")
        self.assertEqual(owner_slug_of("cast_ren"), "ren")
        self.assertEqual(owner_slug_of("scene_0012"), "0012")

    def test_a_string_in_no_namespace_contributes_no_segment(self) -> None:
        self.assertEqual(owner_slug_of("nope_harbour"), "")
        self.assertEqual(owner_slug_of("cast_"), "")
        self.assertEqual(owner_slug_of(""), "")

    def test_a_one_token_parent_owns_its_child(self) -> None:
        self.assertTrue(is_owned_by("subloc_harbour_office", "loc_harbour"))
        self.assertTrue(is_owned_by("state_ren_oilskin", "cast_ren"))

    def test_a_multi_token_parent_owns_its_child(self) -> None:
        """The case a blind split gets wrong, and the reason the parent is passed."""
        self.assertEqual(parse("subloc_high_forest_sunroot_shelf").owner_cid, "loc_high")
        self.assertTrue(
            is_owned_by("subloc_high_forest_sunroot_shelf", "loc_high_forest")
        )
        self.assertTrue(is_owned_by("state_ren_smith_oilskin", "cast_ren_smith"))

    def test_a_child_that_dropped_its_owner_segment_belongs_to_nobody(self) -> None:
        """`subloc_sunroot_shelf` says `loc_sunroot`, which is not the place it sits in."""
        self.assertFalse(is_owned_by("subloc_sunroot_shelf", "loc_high_forest"))
        self.assertFalse(is_owned_by("subloc_lyra_home", "loc_lyra_village"))

    def test_another_parents_child_is_not_owned(self) -> None:
        self.assertFalse(is_owned_by("subloc_harbour_office", "loc_river_town"))
        self.assertFalse(is_owned_by("state_ren_oilskin", "cast_sett"))

    def test_an_owned_sequence_carries_its_parent_whole(self) -> None:
        self.assertTrue(is_owned_by("frame_scene_0012_0003", "scene_0012"))
        self.assertFalse(is_owned_by("frame_scene_0012_0003", "scene_0013"))
        self.assertTrue(
            is_owned_by("evt_beat_scene_0012_0003_0001", "beat_scene_0012_0003")
        )
        # Not the grandparent. One hop, read off the id.
        self.assertFalse(is_owned_by("evt_beat_scene_0012_0003_0001", "scene_0012"))

    def test_an_id_that_is_not_owned_is_owned_by_nothing(self) -> None:
        self.assertFalse(is_owned_by("cast_ren", "loc_harbour"))
        self.assertFalse(is_owned_by("scene_0012", "scene_0012"))

    def test_it_never_raises_on_rubbish(self) -> None:
        for cid, owner in (
            (None, "loc_harbour"), ("subloc_a_b", None), ("", ""),
            ("subloc_", "loc_harbour"), ("subloc_a_b", "nope_x"), (7, 9),
        ):
            self.assertFalse(is_owned_by(cid, owner), (cid, owner))


class ValidateTests(unittest.TestCase):
    def test_clean_ids_report_nothing(self) -> None:
        for cid in (
            "cast_ren", "cast_ren_smith", "xtr_news_reporter_1", "loc_harbour",
            "dlg_0042", "dlg_10000", "state_ren_oilskin", "mode_lantern_broken",
            "subloc_harbour_office", "age_ren_adult", "vw_0117", "lore_the_wall",
            "frame_scene_0012_0003", "frame_page_0021_0001", "frame_cut_0003_0001",
            "beat_scene_0012_0003", "evt_beat_scene_0012_0003_0001",
            "panel_page_0021_0001", "mov_chr_0114_0002", "dlgx_chr_0031_0001",
        ):
            with self.subTest(cid=cid):
                self.assertEqual(validate(cid), [])

    def test_an_unpadded_ordinal_is_reported(self) -> None:
        problems = validate("dlg_42")
        self.assertEqual(len(problems), 1)
        self.assertIn("four digits", problems[0])

    def test_an_overpadded_ordinal_is_reported(self) -> None:
        problems = validate("dlg_00042")
        self.assertEqual(len(problems), 1)
        self.assertIn("9,999", problems[0])

    def test_a_bare_number_in_a_named_namespace_is_reported(self) -> None:
        problems = validate("cast_2")
        self.assertTrue(problems)
        self.assertIn("bare number", problems[0])

    def test_an_owned_id_with_no_owner_segment_is_reported(self) -> None:
        problems = validate("state_oilskin")
        self.assertTrue(problems)
        self.assertIn("owner-scoped", problems[0])

    def test_an_owner_segment_carrying_its_prefix_is_reported(self) -> None:
        problems = validate("state_cast_ren_oilskin")
        self.assertTrue(any("carries its prefix" in p for p in problems))

    def test_an_unknown_namespace_is_reported(self) -> None:
        problems = validate("foo_bar")
        self.assertTrue(any("no namespace" in p for p in problems))

    def test_characters_outside_the_grammar_are_reported(self) -> None:
        self.assertTrue(validate("cast_Ren"))
        self.assertTrue(validate("cast_ren smith"))
        self.assertTrue(validate("cast_rén"))

    def test_expect_prefix_reports_a_mismatch_and_passes_a_match(self) -> None:
        self.assertEqual(validate("cast_ren", expect_prefix="cast_"), [])
        problems = validate("prop_ledger", expect_prefix="cast_")
        self.assertTrue(any("expected an id in cast_" in p for p in problems))

    def test_an_unknown_expected_prefix_is_itself_reported(self) -> None:
        problems = validate("cast_ren", expect_prefix="nope_")
        self.assertTrue(any("not a namespace" in p for p in problems))

    def test_an_overlong_slug_is_reported(self) -> None:
        problems = validate("cast_" + "q" * 41)
        self.assertTrue(any("truncates at 40" in p for p in problems))

    def test_it_never_raises_whatever_it_is_handed(self) -> None:
        for token in (None, "", "   ", 42, b"cast_ren", "cast_", "__", "🙂",
                      "cast_" + "q" * 500, ["cast_ren"], "dlg_-1"):
            with self.subTest(token=token):
                problems = validate(token)
                self.assertIsInstance(problems, list)
                for problem in problems:
                    self.assertIsInstance(problem, str)

    def test_it_reports_and_never_hands_back_a_corrected_id(self) -> None:
        # The fixed id is exactly what a caller would apply, and applying it is
        # code correcting an agent. Constraint 1.
        joined = " ".join(validate("dlg_42"))
        self.assertNotIn("dlg_0042", joined)
        joined = " ".join(validate("state_cast_ren_oilskin"))
        self.assertNotIn("state_ren_oilskin", joined)


class FindCidsTests(unittest.TestCase):
    def test_the_longest_id_wins_at_each_position(self) -> None:
        text = "cast_ren_smith arrives"
        self.assertEqual(find_cids(text), [(0, 14, "cast_ren_smith")])

    def test_the_short_id_and_the_long_one_are_both_found_whole(self) -> None:
        text = "cast_ren refuses cast_ren_smith"
        self.assertEqual(
            find_cids(text),
            [(0, 8, "cast_ren"), (17, 31, "cast_ren_smith")],
        )

    def test_an_owned_id_is_not_cut_at_its_owner(self) -> None:
        self.assertEqual(find_cids("state_ren_oilskin"), [(0, 17, "state_ren_oilskin")])
        self.assertEqual(find_cids("subloc_harbour_office"), [(0, 21, "subloc_harbour_office")])

    def test_the_span_always_slices_back_to_the_id(self) -> None:
        text = ("cast_sett refuses to open prop_ledger · dlg_0014 dlg_0015 "
                "(r0456-r0470) with state_ren_oilskin and mode_lantern_broken")
        hits = find_cids(text)
        self.assertTrue(hits)
        for start, end, cid in hits:
            self.assertEqual(text[start:end], cid)
        self.assertEqual(
            [cid for _, _, cid in hits],
            ["cast_sett", "prop_ledger", "dlg_0014", "dlg_0015",
             "state_ren_oilskin", "mode_lantern_broken"],
        )

    def test_an_id_inside_a_word_is_not_an_id(self) -> None:
        self.assertEqual(find_cids("broadcast_ren"), [])
        self.assertEqual(find_cids("_cast_ren"), [])
        self.assertEqual(find_cids("Xcast_ren"), [])
        self.assertEqual(find_cids("9cast_ren"), [])

    def test_a_half_match_is_left_alone_rather_than_taken(self) -> None:
        self.assertEqual(find_cids("cast_renSmith"), [])

    def test_punctuation_ends_an_id(self) -> None:
        self.assertEqual(find_cids("cast_ren."), [(0, 8, "cast_ren")])
        self.assertEqual(find_cids("(cast_ren)"), [(1, 9, "cast_ren")])
        self.assertEqual(find_cids("cast_ren's ledger"), [(0, 8, "cast_ren")])
        self.assertEqual(find_cids("cast_ren, cast_sett"), [(0, 8, "cast_ren"), (10, 19, "cast_sett")])

    def test_a_trailing_underscore_belongs_to_the_prose(self) -> None:
        self.assertEqual(find_cids("cast_ren_ was"), [(0, 8, "cast_ren")])

    def test_a_bare_prefix_is_not_an_id(self) -> None:
        self.assertEqual(find_cids("cast_ said"), [])
        self.assertEqual(find_cids("cast___"), [])

    def test_an_unknown_prefix_is_not_an_id(self) -> None:
        self.assertEqual(find_cids("foo_bar and thing_0042"), [])

    def test_ordinals_and_the_unpadded_lane(self) -> None:
        self.assertEqual(
            [cid for _, _, cid in find_cids("dlg_0042 dlg_0043 lane_2 frame_10000")],
            ["dlg_0042", "dlg_0043", "lane_2", "frame_10000"],
        )

    def test_nothing_in_nothing_out(self) -> None:
        self.assertEqual(find_cids(""), [])
        self.assertEqual(find_cids(None), [])


class RehydrateTests(unittest.TestCase):
    TEXT = {
        "cast_ren": "Ren",
        "cast_ren_smith": "Ren Smith",
        "prop_ledger": "the harbour ledger",
        "dlg_0042": '"You never signed it."',
    }

    def resolver(self, cid: str) -> str | None:
        return self.TEXT.get(cid)

    def test_ids_become_their_text(self) -> None:
        got = rehydrate("cast_ren opens prop_ledger.", self.resolver)
        self.assertEqual(got, "Ren opens the harbour ledger.")

    def test_the_longest_id_is_the_one_substituted(self) -> None:
        got = rehydrate("cast_ren_smith waits for cast_ren.", self.resolver)
        self.assertEqual(got, "Ren Smith waits for Ren.")

    def test_an_unresolved_id_survives_exactly_as_written(self) -> None:
        got = rehydrate("cast_wren opens prop_ledger.", self.resolver)
        self.assertEqual(got, "cast_wren opens the harbour ledger.")

    def test_a_resolver_that_knows_nothing_changes_nothing(self) -> None:
        text = "cast_ren opens prop_ledger · dlg_0042 (r0456-r0470)"
        self.assertEqual(rehydrate(text, lambda cid: None), text)

    def test_substituted_text_is_not_rescanned(self) -> None:
        # A display name that happens to contain an id is not expanded again,
        # or a rename could loop a document through two entities.
        got = rehydrate("cast_ren waits.", lambda cid: "cast_sett" if cid == "cast_ren" else "Sett")
        self.assertEqual(got, "cast_sett waits.")

    def test_surrounding_text_is_preserved_byte_for_byte(self) -> None:
        text = "  cast_ren\t· dlg_0042\n(r0456-r0470)\n"
        got = rehydrate(text, self.resolver)
        self.assertEqual(got, '  Ren\t· "You never signed it."\n(r0456-r0470)\n')

    def test_an_empty_document(self) -> None:
        self.assertEqual(rehydrate("", self.resolver), "")


class GuidTests(unittest.TestCase):
    SHAPE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

    def test_shape_version_and_variant(self) -> None:
        for _ in range(200):
            guid = new_guid()
            self.assertRegex(guid, self.SHAPE)
            self.assertEqual(guid[14], "7", f"{guid} is not version 7")
            self.assertIn(guid[19], "89ab", f"{guid} has the wrong variant bits")

    def test_successive_guids_sort_ascending(self) -> None:
        made = [new_guid() for _ in range(2000)]
        self.assertEqual(made, sorted(made))
        self.assertEqual(len(set(made)), len(made))

    def test_the_timestamp_is_the_current_millisecond(self) -> None:
        import time

        before = int(time.time() * 1000)
        guid = new_guid()
        after = int(time.time() * 1000)
        stamp = int(guid.replace("-", "")[:12], 16)
        self.assertGreaterEqual(stamp, before - 1000)
        self.assertLessEqual(stamp, after + 1000)


class TagVocabularyTests(unittest.TestCase):
    def test_the_closed_vocabulary_is_the_contracts(self) -> None:
        self.assertEqual(TAG_VOCABULARY, {
            "wave": ("1", "2", "2.5", "2.7", "3", "3.2", "3.5", "4", "5", "6", "7", "8", "9"),
            "kind": ("declare", "extract", "index", "interpret", "compose", "judge", "render", "edit"),
            "scope": ("full-feature", "feature-length", "short-film", "comic", "trailer"),
            "attested": ("stated", "implied", "required"),
            "dress_source": ("stated", "cultural", "factional"),
            "tier": ("cast", "extra", "crowd"),
            "freedom": ("balanced", "creative"),
        })

    def test_freedom_is_separate_from_tier(self) -> None:
        # They were nearly one namespace. `tier/extra` and `tier/creative` would
        # have read the same index, so a query for every extra in the piece would
        # come back holding authored dialogue — silently, with nothing erroring.
        self.assertNotEqual(TAG_VOCABULARY["tier"], TAG_VOCABULARY["freedom"])
        self.assertFalse(set(TAG_VOCABULARY["tier"]) & set(TAG_VOCABULARY["freedom"]))

    def test_there_is_no_freedom_strict(self) -> None:
        # STRICT grants no additions, so it has nothing to sit on. A value that can
        # never appear would read as though the tier were recorded somewhere it is
        # not — under STRICT the record is the emptiness of the gated namespace.
        self.assertNotIn("strict", TAG_VOCABULARY["freedom"])

    def test_the_values_are_tuples_so_a_caller_cannot_edit_the_vocabulary(self) -> None:
        for namespace, values in TAG_VOCABULARY.items():
            with self.subTest(namespace=namespace):
                self.assertIsInstance(values, tuple)

    def test_every_wave_a_namespace_declares_is_in_the_vocabulary(self) -> None:
        for prefix, ns in NAMESPACES.items():
            with self.subTest(prefix=prefix):
                # Every namespace now carries a wave, `dlgx_` included. The
                # `if` stays so a prefix added without one is reported by the
                # test that owns waves rather than crashing this one.
                if ns.wave:
                    self.assertIn(ns.wave, TAG_VOCABULARY["wave"])

    def test_every_namespace_declares_a_wave(self) -> None:
        # `dlgx_` was the last waveless prefix; dlgx_agent at 3.2 closed it.
        for prefix, ns in NAMESPACES.items():
            with self.subTest(prefix=prefix):
                self.assertTrue(ns.wave, f"{prefix} declares no wave")


if __name__ == "__main__":
    unittest.main()


class LaneIsUnpaddedTests(unittest.TestCase):
    """`lane_` is the one ordinal that is not zero-padded.

    Padding exists so ids sort correctly as text, which is what lets a registry
    be read in order without parsing it. A piece has two or three lanes, so
    there is no sort to protect — and a lane is only ever legible through the
    name declared beside it, because `[2]` is uninterpretable three waves
    downstream. Every worked example in the design writes `lane_1`.

    This was live for one run: `validate("lane_1")` flagged every lane the
    pipeline was instructed to mint, and by constraint 1 neither side could
    correct the other, so the run shipped lanes the gate report would have
    listed forever.
    """

    def test_a_single_digit_lane_is_valid(self) -> None:
        self.assertEqual(validate("lane_1"), [])
        self.assertEqual(validate("lane_2"), [])

    def test_lanes_mint_unpadded(self) -> None:
        self.assertEqual(mint_ordinal("lane_", 2), "lane_2")

    def test_every_other_ordinal_still_pads(self) -> None:
        self.assertEqual(mint_ordinal("chr_", 117), "chr_0117")
        self.assertTrue(validate("chr_1"), "an unpadded chr_ must still be reported")
        self.assertTrue(validate("dlg_42"))

    def test_lane_is_the_only_unpadded_namespace(self) -> None:
        # If a second one is ever added, this is the line that should make
        # someone justify it — the sort property is real everywhere else.
        unpadded = sorted(p for p, ns in NAMESPACES.items() if not ns.padded)
        self.assertEqual(unpadded, ["lane_"])


class OwnedSequenceValidationTests(unittest.TestCase):
    """A bare ordinal in a fan-out namespace is a protocol failure, not a typo.

    Refusing it is enforcing the identity protocol rather than normalising
    content: nothing here renames the id, and every one of these reports leaves
    the id exactly as the agent wrote it.
    """

    def test_a_bare_ordinal_is_reported_for_every_fanout_namespace(self) -> None:
        for cid in (
            "frame_0913", "beat_0044", "evt_0187", "panel_0092",
            "mov_0114", "dlgx_0004",
        ):
            with self.subTest(cid=cid):
                problems = validate(cid)
                self.assertEqual(len(problems), 1)
                self.assertIn("owner-scoped", problems[0])
                self.assertIn("bare ordinal", problems[0])
                # Reported, never corrected: the id is quoted, not replaced.
                self.assertIn(cid, problems[0])

    def test_the_wrong_family_of_owner_is_reported(self) -> None:
        problems = validate("beat_page_0021_0001")
        self.assertTrue(any("hangs off a scene_ node" in p for p in problems), problems)

    def test_an_unpadded_position_is_reported(self) -> None:
        problems = validate("frame_scene_0012_3")
        self.assertTrue(any("zero-padded to four digits" in p for p in problems), problems)

    def test_an_over_padded_position_is_reported(self) -> None:
        problems = validate("panel_page_0021_00012")
        self.assertTrue(any("padding extends past four" in p for p in problems), problems)
        # And a genuine five-digit position is not.
        self.assertEqual(validate("frame_scene_0012_10000"), [])

    def test_a_position_that_is_not_a_number_is_reported(self) -> None:
        problems = validate("frame_scene_0012_wide")
        self.assertTrue(any("so it is a number" in p for p in problems), problems)

    def test_frame_accepts_all_three_wave_four_containers(self) -> None:
        for cid in ("frame_scene_0012_0001", "frame_page_0021_0001", "frame_cut_0003_0001"):
            with self.subTest(cid=cid):
                self.assertEqual(validate(cid), [])

    def test_an_owned_sequence_sorts_into_delivery_order_as_text(self) -> None:
        """Which is why `registry` needs no field to read a piece in order."""
        ids = [
            mint_owned_ordinal("frame_", f"scene_{scene:04d}", n)
            for scene in (1, 2, 10)
            for n in (1, 2, 11)
        ]
        self.assertEqual(ids, sorted(ids))

    def test_find_cids_reads_an_owned_sequence_whole(self) -> None:
        text = "frame_scene_0012_0003 draws evt_beat_scene_0012_0003_0001"
        self.assertEqual(
            [cid for _, _, cid in find_cids(text)],
            ["frame_scene_0012_0003", "evt_beat_scene_0012_0003_0001"],
        )

    def test_delivery_order_is_named_once_and_only_where_a_cut_exists(self) -> None:
        self.assertEqual(DELIVERY_ORDER_FIELD, "delivery_order")
        self.assertIsNone(NAMESPACES["mov_"].order_field)
        self.assertIsNone(NAMESPACES["dlgx_"].order_field)


class TestAuditFields(unittest.TestCase):
    """Audit versus content, as a rule a caller can check rather than a list.

    An audit field is arithmetic an agent did about its own work; a content
    field is something it found in the source. Renderers ask this predicate
    before forwarding a field into another agent's payload, so the interesting
    property is not what it catches — it is what it refuses to catch.
    """

    def test_the_two_registered_names(self) -> None:
        self.assertTrue(is_audit_field("grain_check"))
        self.assertTrue(is_audit_field("sweep_close"))
        self.assertEqual(AUDIT_FIELDS, frozenset({"grain_check", "sweep_close"}))

    def test_the_marker_declares_a_field_without_registering_it(self) -> None:
        """A new agent's self-check is covered by naming it, not by editing here."""
        self.assertEqual(AUDIT_MARKER, "audit_")
        for name in ("audit_edges", "audit_rows_examined", "audit_"):
            with self.subTest(name=name):
                self.assertTrue(is_audit_field(name))
                self.assertNotIn(name, AUDIT_FIELDS)

    def test_an_undeclared_field_is_content(self) -> None:
        """The failure that must not exist: quietly swallowing what an agent found.

        `continuity_check` and `sweep` read like self-audits and are not declared
        as any, so they render. A suffix or substring rule would have eaten both,
        and the loss would look exactly like an agent that never wrote them.
        """
        for name in (
            "line", "extent", "participants", "grain", "delivery_order",
            "continuity_check", "sweep", "check", "close", "audit",
            "grain_checked", "my_grain_check", "preaudit_rows",
        ):
            with self.subTest(name=name):
                self.assertFalse(is_audit_field(name))

    def test_it_answers_about_a_name_and_never_raises(self) -> None:
        """Handed anything at all, because field keys are whatever was written."""
        for value in (None, "", 0, 3.5, [], {}, b"grain_check", True):
            with self.subTest(value=value):
                self.assertFalse(is_audit_field(value))

    def test_no_namespace_prefix_collides_with_the_marker(self) -> None:
        """`audit_rows` must never be readable as an id in some namespace."""
        for prefix in NAMESPACES:
            self.assertFalse(prefix.startswith(AUDIT_MARKER))
            self.assertFalse(AUDIT_MARKER.startswith(prefix))
