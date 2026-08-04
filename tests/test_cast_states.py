"""Whether appearance states earn their place.

A state answers one question: where in this story would this person visibly look
different, and why? Both failure modes are invisible to a count — inventing
appearances the story never shows *raises* the state total while describing less
of the piece, and two states carrying one wardrobe are two rows and one drawing.
"""

import unittest

from storyatom.graph.slice import shared_state_names, thin_cast_states


class SharedStateNameTests(unittest.TestCase):
    """States are named for moments, and characters share moments.

    A live issue put one character in another's `state_post_falls` because that
    id described the moment better than his own `state_confession_moment` did.
    The per-character listing is correct and still allows the borrow, so the
    overlaps are named explicitly in the prompt.
    """

    ENRICH = {
        "cast": {
            "cast_bok": {"ages": [{"age_id": "age_bok", "states": [
                {"id": "state_party_attendee", "name": "at the party"},
                {"id": "state_confession_moment", "name": "at the falls"},
            ]}]},
            "cast_kirya": {"ages": [{"age_id": "age_kirya", "states": [
                {"id": "state_party_dancer", "name": "at the party"},
                {"id": "state_post_falls", "name": "after the falls"},
            ]}]},
        }
    }

    def test_a_name_two_characters_share_is_reported_with_both_ids(self):
        shared = shared_state_names(thin_cast_states(self.ENRICH))
        self.assertIn("at the party", shared)
        self.assertEqual(
            sorted(shared["at the party"]),
            ["cast_bok:state_party_attendee", "cast_kirya:state_party_dancer"],
        )

    def test_a_name_only_one_character_uses_is_not_reported(self):
        shared = shared_state_names(thin_cast_states(self.ENRICH))
        self.assertNotIn("after the falls", shared)
        self.assertNotIn("at the falls", shared)

    def test_no_cast_sheet_is_not_a_finding(self):
        self.assertEqual(shared_state_names(thin_cast_states({})), {})

    def test_one_character_across_two_ages_is_not_a_collision(self):
        """A child and an adult who are both "at the party" are one person.

        Counting owner *strings* rather than characters made that a collision,
        which would hand the agent a warning about "different characters"
        naming the same person twice.
        """
        one = {
            "cast": {
                "cast_lyra": {
                    "ages": [
                        {"age_id": "age_child", "states": [{"id": "state_child_party", "name": "at the party"}]},
                        {"age_id": "age_adult", "states": [{"id": "state_adult_party", "name": "at the party"}]},
                    ]
                }
            }
        }
        self.assertEqual(shared_state_names(thin_cast_states(one)), {})

from storyatom.graph.cast_states import (
    settle_permanent_features,
    state_flags,
    state_summary,
)


def state(sid, top, cause="runs barefoot across the road after buying her freedom", **kw):
    node = {
        "id": sid,
        "name": sid.replace("state_", "").replace("_", " "),
        "cause": cause,
        "physiological": {"hair": {"style": kw.get("hair", "tied back with cloth ribbon"),
                                   "length": "long"}},
        "wardrobe": {
            "custom": {
                "headware": kw.get("headware", "bare head"),
                "top": top,
                "bottoms": kw.get("bottoms", "matching silk skirt"),
                "footware": kw.get("footware", "bare feet"),
            },
            "faction_attire": False,
        },
    }
    if kw.get("no_cause"):
        node.pop("cause")
    return node


def cast(*states, cast_id="cast_mei"):
    return {"cast_id": cast_id, "ages": [{"age_id": "age_adult", "states": list(states)}]}


class CauseTests(unittest.TestCase):
    def test_a_state_naming_no_story_moment_is_flagged(self):
        flags = state_flags(cast(state("state_a", "red qipao", no_cause=True)))
        self.assertEqual([f["code"] for f in flags], ["cast_state_uncaused"])
        self.assertEqual(flags[0]["path"], "cast_mei/age_adult/state_a")

    def test_a_caused_state_passes(self):
        self.assertEqual(state_flags(cast(state("state_a", "red qipao"))), [])

    def test_an_empty_cause_counts_as_none(self):
        node = state("state_a", "red qipao")
        node["cause"] = "   "
        self.assertEqual([f["code"] for f in state_flags(cast(node))], ["cast_state_uncaused"])


class DuplicateAppearanceTests(unittest.TestCase):
    """Two states that would be drawn identically are one state."""

    def test_the_live_case_is_caught(self):
        """Real output: one character, two states, one outfit, different names."""
        flags = state_flags(
            cast(
                state("state_tending", "simple cream linen tunic with rolled sleeves"),
                state("state_reading", "simple cream linen tunic with rolled sleeves"),
            )
        )
        self.assertEqual([f["code"] for f in flags], ["cast_state_duplicate_appearance"])
        self.assertIn("state_tending", flags[0]["message"])

    def test_a_real_progression_survives(self):
        """Work clothes, evening robe, the same robe re-tied — genuinely different."""
        flags = state_flags(
            cast(
                state("state_work", "plain undyed cotton work shirt, sleeves rolled to the elbow"),
                state("state_evening", "soft grey linen robe, loosely belted, open at the collar"),
                state("state_startled", "grey linen robe hastily re-tied, collar askew and rumpled"),
            )
        )
        self.assertEqual([f["code"] for f in flags], [])

    def test_a_near_reword_is_still_one_outfit(self):
        flags = state_flags(
            cast(
                state("state_a", "form-fitting red satin qipao with white crane embroidery"),
                state("state_b", "red satin qipao, form-fitting, white crane embroidery"),
            )
        )
        self.assertEqual([f["code"] for f in flags], ["cast_state_duplicate_appearance"])

    def test_the_same_clothes_with_different_hair_are_different_states(self):
        """The pivotal image of the live source: same qipao, ribbon untied."""
        flags = state_flags(
            cast(
                state("state_game", "form-fitting red silk qipao with golden cranes",
                      hair="long straight black hair secured by ribbon"),
                state("state_ploy", "form-fitting red silk qipao with golden cranes",
                      hair="long straight black hair cascading loose over shoulder"),
            )
        )
        self.assertEqual([f["code"] for f in flags], [])

    def test_wardrobes_are_compared_within_an_age_not_across_cast(self):
        one = state_flags(cast(state("state_a", "grey robe"), cast_id="cast_lin"))
        two = state_flags(cast(state("state_b", "grey robe"), cast_id="cast_min"))
        self.assertEqual(one + two, [])


class SummaryTests(unittest.TestCase):
    def test_caused_is_reported_beside_the_bare_count(self):
        """A count alone is not a quality signal; the cheapest way up is invention."""
        summary = state_summary(
            {
                "cast_mei": cast(
                    state("state_a", "red qipao"),
                    state("state_b", "blue robe", no_cause=True),
                ),
                "cast_lin": cast(state("state_c", "cream tunic"), cast_id="cast_lin"),
            }
        )
        self.assertEqual(summary["cast"], 2)
        self.assertEqual(summary["states"], 3)
        self.assertEqual(summary["caused"], 2)
        self.assertEqual(summary["by_code"]["cast_state_uncaused"], 1)

    def test_an_empty_cast_does_not_crash(self):
        summary = state_summary({})
        self.assertEqual((summary["cast"], summary["states"], summary["caused"]), (0, 0, 0))

    def test_malformed_entries_are_skipped(self):
        summary = state_summary({"cast_x": "not a dict", "cast_y": cast(state("state_a", "robe"))})
        self.assertEqual(summary["states"], 1)


class WardrobeIsTheGarmentTests(unittest.TestCase):
    """A wardrobe slot describes one thing worn, not the person wearing it.

    The body is already described in `physiological` and `genotype`, so saying
    it again in wardrobe gives one fact two sources that are free to contradict.
    Live output had "bare head, silver-streaked hair loose" in a wardrobe slot
    while the hair field said something else.
    """

    def flags(self, **slots):
        node = state("state_a", slots.pop("top", "a plain robe"))
        node["wardrobe"]["custom"].update(slots)
        return [f for f in state_flags(cast(node)) if f["code"] == "wardrobe_describes_the_body"]

    def test_hair_in_a_wardrobe_slot_is_flagged(self):
        found = self.flags(headware="bare head, silver-streaked hair loose")
        self.assertEqual(len(found), 1)
        self.assertIn("wardrobe.headware", found[0]["path"])

    def test_the_body_a_garment_reveals_is_flagged(self):
        self.assertTrue(self.flags(top="crimson silk kimono, low collar hinting at collarbone"))

    def test_colouring_is_flagged(self):
        self.assertTrue(self.flags(top="a linen shift over olive skin"))

    def test_garment_cut_is_not_anatomy(self):
        """`wide-leg`, `shoulder panels`, `high collar` make a description specific."""
        self.assertEqual(
            self.flags(
                top="indigo silk robe with gold-threaded shoulder panels and a high collar",
                bottoms="dark grey wide-leg trousers",
            ),
            [],
        )

    def test_a_hairpin_is_headwear_not_hair(self):
        self.assertEqual(self.flags(headware="silver hairpins with dangling jade beads"), [])

    def test_a_clean_wardrobe_passes(self):
        self.assertEqual(
            self.flags(
                headware="bare head",
                top="form-fitting red satin qipao with gold crane embroidery, short capped sleeves",
                bottoms="matching satin skirt, slit to the knee",
                footware="bare feet",
            ),
            [],
        )


class PermanentFeatureTests(unittest.TestCase):
    """A face does not change between two moments of one age.

    Permanent features were re-authored on every state, and the base fact agreed
    while the moment got appended to it — "softly squared, clean-shaven" became
    "softly squared, slightly dropped" one state later. A dropped jaw is an
    expression. Across sixteen live runs this produced 107 disagreements.
    """

    def cast_with(self, *facials):
        states = []
        for i, jaw in enumerate(facials, start=1):
            node = state(f"state_{i}", f"robe {i}")
            node["physiological"]["facial"] = {"jaw": jaw} if jaw is not None else {}
            node["physiological"]["stature"] = {"height": "5'4\"", "build": "slender"}
            states.append(node)
        return cast(*states)

    def test_a_drifted_permanent_feature_is_reported_and_settled(self):
        c = self.cast_with("softly squared, clean-shaven", "softly squared, slightly dropped")
        remarks = settle_permanent_features(c)
        self.assertEqual([r["code"] for r in remarks], ["cast_permanent_feature_drifted"])
        jaws = [s["physiological"]["facial"]["jaw"] for s in c["ages"][0]["states"]]
        self.assertEqual(jaws, ["softly squared, clean-shaven"] * 2)

    def test_an_omitted_permanent_feature_is_inherited(self):
        c = self.cast_with("softly squared, clean-shaven", None)
        self.assertEqual(settle_permanent_features(c), [])
        self.assertEqual(
            c["ages"][0]["states"][1]["physiological"]["facial"]["jaw"],
            "softly squared, clean-shaven",
        )

    def test_agreeing_states_are_left_alone(self):
        c = self.cast_with("softly squared", "softly squared")
        self.assertEqual(settle_permanent_features(c), [])

    def test_what_a_state_legitimately_changes_is_untouched(self):
        """Hair style and voice delivery are the point of a state."""
        a = state("state_1", "work shirt", hair="tied back with a cloth cord")
        b = state("state_2", "evening robe", hair="loose over the shoulders")
        a["physiological"]["voice"] = {"timbre": "low and warm", "delivery": "measured"}
        b["physiological"]["voice"] = {"timbre": "low and warm", "delivery": "cracking"}
        c = cast(a, b)
        self.assertEqual(settle_permanent_features(c), [])
        styles = [s["physiological"]["hair"]["style"] for s in c["ages"][0]["states"]]
        self.assertEqual(styles, ["tied back with a cloth cord", "loose over the shoulders"])
        self.assertEqual(
            [s["physiological"]["voice"]["delivery"] for s in c["ages"][0]["states"]],
            ["measured", "cracking"],
        )

    def test_features_are_held_per_age_not_across_ages(self):
        """A child and an adult are different people to draw."""
        young = state("state_young", "school tunic")
        young["physiological"]["stature"] = {"height": "4'2\"", "build": "slight"}
        old = state("state_old", "work coat")
        old["physiological"]["stature"] = {"height": "5'11\"", "build": "broad"}
        c = {
            "cast_id": "cast_x",
            "ages": [
                {"age_id": "age_child", "states": [young]},
                {"age_id": "age_adult", "states": [old]},
            ],
        }
        self.assertEqual(settle_permanent_features(c), [])
        self.assertEqual(c["ages"][1]["states"][0]["physiological"]["stature"]["height"], "5'11\"")


if __name__ == "__main__":
    unittest.main()
