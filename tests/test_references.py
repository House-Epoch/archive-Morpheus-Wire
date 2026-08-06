"""Reference images as graph nodes.

An image is a source, not a prompt attachment. It is read once by the phases
that turn source into graph, becomes a node naming what it shows and which
entities it depicts, and travels from there as text — so it reaches the agent
that needs it, on any provider, without a pixel being re-sent.
"""

import unittest

from storyatom.graph.references import (
    index_references,
    normalize_references,
    reference_block,
)

WORLD = {
    "cast": [{"id": "cast_mei"}, {"id": "cast_lin"}],
    "locations": [{"id": "loc_shop"}],
    "props": [{"id": "prop_board"}],
    "references": [
        {
            "id": "ref_001",
            "asset": "mei.png",
            "depicts": ["cast_mei"],
            "kind": "cast",
            "description": "red satin qipao, gold crane embroidery, long straight black hair",
        },
        {
            "id": "ref_002",
            "asset": "mood.jpg",
            "depicts": [],
            "kind": "style",
            "description": "lantern gold against night indigo",
        },
    ],
}


class NormalizeTests(unittest.TestCase):
    def test_a_reference_becomes_a_node(self):
        nodes, remarks = normalize_references(WORLD["references"], {"cast_mei"})
        self.assertEqual(nodes[0]["id"], "ref_001")
        self.assertEqual(nodes[0]["depicts"], ["cast_mei"])
        self.assertEqual(nodes[0]["kind"], "cast")
        self.assertEqual(remarks, [])

    def test_kind_is_inferred_from_the_id_it_names(self):
        nodes, _ = normalize_references(
            [{"depicts": ["prop_board"], "description": "a mahogany board"}], {"prop_board"}
        )
        self.assertEqual(nodes[0]["kind"], "prop")

    def test_an_unknown_node_is_unlinked_not_discarded(self):
        """The observation is still true; it just has nothing to attach to."""
        nodes, remarks = normalize_references(
            [{"depicts": ["cast_ghost"], "description": "a woman in red"}], {"cast_mei"}
        )
        self.assertEqual(nodes[0]["depicts"], [])
        self.assertEqual([r["code"] for r in remarks], ["reference_unknown_node", "reference_unassigned"])
        self.assertEqual(nodes[0]["description"], "a woman in red")

    def test_a_reference_naming_nothing_is_flagged(self):
        _, remarks = normalize_references([{"description": "something"}], set())
        self.assertIn("reference_unassigned", [r["code"] for r in remarks])

    def test_a_style_reference_naming_nothing_is_fine(self):
        nodes, remarks = normalize_references(
            [{"kind": "style", "description": "lantern gold"}], set()
        )
        self.assertEqual(nodes[0]["kind"], "style")
        self.assertEqual(remarks, [])

    def test_an_empty_description_is_dropped(self):
        nodes, _ = normalize_references([{"depicts": ["cast_mei"], "description": "  "}], None)
        self.assertEqual(nodes, [])

    def test_ids_are_assigned_when_missing(self):
        nodes, _ = normalize_references(
            [{"description": "a"}, {"description": "b"}], None
        )
        self.assertEqual([n["id"] for n in nodes], ["ref_001", "ref_002"])


class AssetAssignmentTests(unittest.TestCase):
    """An uploaded image has to end up assigned to the nodes it depicts.

    The world phase is the only one that sees the pixels, so an image it does
    not write down produces nothing anywhere: the file sits in the sandbox, the
    call carried it, and every later phase behaves exactly as it would have on a
    run with no images at all. From the artifacts an unread image and an
    unsupplied one are identical, which is what these remarks exist to break.
    """

    ASSETS = [
        {"id": "asset_001", "path": "source/assets/asset_001.png", "source_file": "mei.png"},
        {"id": "asset_002", "path": "source/assets/asset_002.jpg", "source_file": "shop.jpg"},
    ]

    def test_a_named_asset_resolves_to_its_id(self):
        nodes, remarks = normalize_references(
            [{"asset": "asset_001", "depicts": ["cast_mei"], "description": "red qipao"}],
            {"cast_mei"},
            self.ASSETS,
        )
        self.assertEqual(nodes[0]["asset"], "asset_001")
        self.assertEqual([r["code"] for r in remarks], ["reference_asset_unread"])
        self.assertEqual(remarks[0]["path"], "asset_002")

    def test_the_original_filename_resolves_too(self):
        """A model writes back whichever handle it was shown."""
        for token in ("shop.jpg", "shop", "SHOP.JPG", "source/assets/asset_002.jpg"):
            with self.subTest(token=token):
                nodes, _ = normalize_references(
                    [{"asset": token, "depicts": ["loc_shop"], "description": "a shopfront"}],
                    {"loc_shop"},
                    self.ASSETS,
                )
                self.assertEqual(nodes[0]["asset"], "asset_002")

    def test_every_image_read_is_silent(self):
        _, remarks = normalize_references(
            [
                {"asset": "asset_001", "depicts": ["cast_mei"], "description": "red qipao"},
                {"asset": "asset_002", "depicts": ["loc_shop"], "description": "a shopfront"},
            ],
            {"cast_mei", "loc_shop"},
            self.ASSETS,
        )
        self.assertEqual(remarks, [])

    def test_an_image_no_reference_describes_is_reported(self):
        _, remarks = normalize_references([], {"cast_mei"}, self.ASSETS)
        self.assertEqual(
            [r["code"] for r in remarks],
            ["reference_asset_unread", "reference_asset_unread"],
        )

    def test_an_asset_this_run_never_uploaded_is_reported(self):
        nodes, remarks = normalize_references(
            [{"asset": "lin.png", "depicts": ["cast_mei"], "description": "a figure"}],
            {"cast_mei"},
            self.ASSETS,
        )
        self.assertIn("reference_asset_unknown", [r["code"] for r in remarks])
        # Kept, because the observation is still true — it just says nothing
        # about which picture it came off.
        self.assertEqual(nodes[0]["asset"], "lin.png")

    def test_a_reference_naming_no_image_is_reported(self):
        """Without it, no image can be reported as read or unread."""
        _, remarks = normalize_references(
            [{"depicts": ["cast_mei"], "description": "red qipao"}], {"cast_mei"}, self.ASSETS
        )
        self.assertIn("reference_asset_unnamed", [r["code"] for r in remarks])

    def test_nothing_is_checked_when_no_assets_are_supplied(self):
        """A run with no images must not report every reference as unnamed."""
        _, remarks = normalize_references(
            [{"depicts": ["cast_mei"], "description": "red qipao"}], {"cast_mei"}
        )
        self.assertEqual(remarks, [])

    def test_one_image_can_depict_several_cast(self):
        nodes, remarks = normalize_references(
            [
                {
                    "asset": "asset_001",
                    "depicts": ["cast_mei", "cast_lin"],
                    "description": "two women at a board",
                },
                {"asset": "asset_002", "kind": "style", "description": "lantern gold"},
            ],
            {"cast_mei", "cast_lin"},
            self.ASSETS,
        )
        self.assertEqual(nodes[0]["kind"], "cast")
        self.assertEqual(nodes[0]["depicts"], ["cast_mei", "cast_lin"])
        self.assertEqual(remarks, [])

    def test_the_dataclass_form_is_accepted(self):
        """The caller hands over whatever the source grid is already holding."""
        from storyatom.ingest.grid import AssetRef

        nodes, remarks = normalize_references(
            [{"asset": "mei.png", "depicts": ["cast_mei"], "description": "red qipao"}],
            {"cast_mei"},
            [
                AssetRef(
                    id="asset_001",
                    kind="image",
                    path="source/assets/asset_001.png",
                    mime="image/png",
                    source_file="mei.png",
                )
            ],
        )
        self.assertEqual(nodes[0]["asset"], "asset_001")
        self.assertEqual(remarks, [])


class RoutingTests(unittest.TestCase):
    """The point of the node is that it reaches the right agent and no other."""

    def setUp(self):
        self.index = index_references(WORLD)

    def test_a_reference_reaches_the_entity_it_depicts(self):
        block = reference_block(self.index, "cast_mei")
        self.assertIn("qipao", block)
        self.assertIn("cast_mei", block)

    def test_it_does_not_reach_an_unrelated_entity(self):
        """A call about a go board is never handed a description of a dress."""
        self.assertEqual(reference_block(self.index, "prop_board"), "")

    def test_style_references_are_opt_in(self):
        self.assertEqual(reference_block(self.index, "cast_lin"), "")
        self.assertIn("lantern gold", reference_block(self.index, "cast_lin", include_style=True))

    def test_a_reference_is_not_repeated_when_two_targets_share_it(self):
        world = dict(WORLD)
        world["references"] = [
            {"id": "ref_x", "depicts": ["cast_mei", "cast_lin"], "description": "two figures"}
        ]
        block = reference_block(index_references(world), "cast_mei", "cast_lin")
        self.assertEqual(block.count("two figures"), 1)

    def test_the_block_states_a_reference_is_one_state(self):
        """Taken as the whole character it collapsed every other state in live output."""
        block = reference_block(self.index, "cast_mei")
        self.assertIn("ONE state", block)
        self.assertIn("Observed, not inferred", block)

    def test_nothing_depicted_produces_no_block(self):
        self.assertEqual(reference_block({}, "cast_mei"), "")




class LocationScaffoldSurvivalTests(unittest.TestCase):
    """A failed sub_location enrich must not erase the location's geography.

    The enrich phase deliberately seeds id/name for every world-declared
    sub_location so that a failed call still leaves the space on the graph. The
    normalizer then dropped those seeds as "empty shells with no views", which
    erased the whole zone — every downstream call was left staging against a
    location with no inside. Losing the views to a failure is expected; losing
    the identity of the room is not.
    """

    WORLD_LOC = {
        "id": "loc_001",
        "name": "Lu Xian brothel",
        "interior": {
            "sub_locations": [
                {"id": "subloc_001", "name": "Mei's bedroom"},
                {"id": "subloc_002", "name": "game room"},
            ]
        },
        "exterior": {"sub_locations": [{"id": "subloc_004", "name": "street entrance"}]},
    }

    def normalized(self, enriched):
        from storyatom.graph.normalize import normalize_location_enrichment

        return normalize_location_enrichment(enriched, self.WORLD_LOC)

    def sub_ids(self, zone):
        return [s["id"] for s in (zone or {}).get("sub_locations") or []]

    def test_every_call_failing_still_leaves_the_rooms_on_the_graph(self):
        out = self.normalized(
            {
                "location_id": "loc_001",
                "interior": {"sub_locations": [{"id": "subloc_001", "name": "Mei's bedroom"}]},
                "exterior": None,
            }
        )
        self.assertEqual(self.sub_ids(out["interior"]), ["subloc_001", "subloc_002"])
        self.assertEqual(self.sub_ids(out["exterior"]), ["subloc_004"])

    def test_the_gap_is_legible_rather_than_silent(self):
        out = self.normalized({"location_id": "loc_001", "interior": None, "exterior": None})
        view = out["interior"]["sub_locations"][0]["north_view"]
        self.assertIn("not detailed", view)

    def test_a_successful_enrich_is_not_overwritten(self):
        enriched = {
            "location_id": "loc_001",
            "interior": {
                "sub_locations": [
                    {
                        "id": "subloc_001",
                        "name": "Mei's bedroom",
                        "north_view": "A lacquered screen stands against the north wall.",
                    }
                ]
            },
            "exterior": None,
        }
        out = self.normalized(enriched)
        self.assertEqual(self.sub_ids(out["interior"]), ["subloc_001"])
        self.assertIn("lacquered screen", out["interior"]["sub_locations"][0]["north_view"])

    def test_a_zone_the_world_declared_absent_stays_absent(self):
        from storyatom.graph.normalize import normalize_location_enrichment

        road = {"id": "loc_003", "name": "pressed dirt road", "interior": None,
                "exterior": {"sub_locations": [{"id": "subloc_007", "name": "road center"}]}}
        out = normalize_location_enrichment(
            {"location_id": "loc_003", "interior": None, "exterior": None}, road
        )
        self.assertIsNone(out["interior"])
        self.assertEqual(self.sub_ids(out["exterior"]), ["subloc_007"])

    def test_the_singular_and_bare_string_shapes_survive_too(self):
        # The world phase writes `sub_locations` or `sub_location`, one dict or a
        # list, and bare strings. A rescue that reads only the list-of-dicts shape
        # erases the zone in exactly the cases it exists to save.
        from storyatom.graph.normalize import normalize_location_enrichment

        house = {
            "id": "loc_002",
            "name": "tea house",
            "interior": {"sub_location": {"id": "subloc_010", "name": "back room"}},
            "exterior": {"sub_locations": ["the lane outside"]},
        }
        out = normalize_location_enrichment(
            {"location_id": "loc_002", "interior": None, "exterior": None}, house
        )
        self.assertEqual(self.sub_ids(out["interior"]), ["subloc_010"])
        self.assertEqual(
            [s["name"] for s in out["exterior"]["sub_locations"]], ["the lane outside"]
        )

if __name__ == "__main__":
    unittest.main()
