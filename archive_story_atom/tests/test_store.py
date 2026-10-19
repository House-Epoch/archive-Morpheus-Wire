"""The store's five load-bearing behaviours, tested against real SQLite.

The first one is the reason the module exists. A human patches `cast_ren`'s age,
locks it, and `cast_agent` re-runs and writes the old value back. If the re-run
wins, conversational editing is theatre — nobody edits a document that forgets —
so a locked field surviving a re-run is asserted directly rather than inferred
from the presence of a `locked` column.

The second is renaming. Prose and edges written before a rename still say the old
handle, and they are never rewritten; the read resolves through `cid_history`
instead. A test that only checked `node(new_cid)` would pass on a store that had
quietly broken every pointer in the graph, so the old handle is looked up, an
edge written against it is followed, and prose written in it is rehydrated.

`blast_radius` is checked against the design's own worked example — make Ren late
thirties — because the classification is only worth having if that example comes
out right: her states possibly wrong, the frames citing those states stale, her
arc possibly wrong, and two relations unaffected.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom import canon  # noqa: E402
from storyatom.store import (  # noqa: E402
    LockedFieldError,
    Reference,
    Store,
    blast_radius,
    dangling,
    mark_stale,
    orphan_parents,
    owner_slugs,
    project_all,
    project_node,
    reference_targets,
    registry,
    resolve_references,
    unclaimed_rows,
)

HUMAN = "human:nik"


class StoreCase(unittest.TestCase):
    """One store per test, in a temp dir that has to be removable afterwards.

    Windows keeps a lock on an open SQLite file, so the close is registered
    before the rmtree — a test that leaks a connection here fails in teardown
    rather than in the assertion that matters.
    """

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="storyatom-store-"))
        self.store = Store.open(self.dir, "proj")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(self.store.close)

    def write(self, cid: str, **kw: object) -> str:
        params = {
            "type": cid.split("_")[0],
            "wave": "2",
            "authored_by": "cast_agent",
            "run": "r_0001",
            "fields": {},
        }
        params.update(kw)
        return self.store.write_node(cid=cid, **params)  # type: ignore[arg-type]


class LockedFields(StoreCase):
    def setUp(self) -> None:
        super().setUp()
        self.guid = self.write(
            "cast_ren",
            fields={"age": "late twenties", "station": "harbourmaster's daughter"},
            body="She comes in out of the rain.",
        )
        self.store.patch_field("cast_ren", "age", "late thirties", author=HUMAN, run="r_0002")
        self.store.lock("cast_ren", "age", author=HUMAN, run="r_0002")

    def rerun(self) -> str:
        """cast_agent re-runs and writes exactly what it wrote the first time."""
        return self.write(
            "cast_ren",
            run="r_0003",
            fields={"age": "late twenties", "station": "harbour clerk"},
            body="She comes in out of the rain.",
        )

    def test_locked_field_survives_a_rerun(self) -> None:
        self.rerun()
        node = self.store.node("cast_ren")
        assert node is not None
        self.assertEqual(node.fields["age"], "late thirties")
        self.assertEqual(node.version, 2)
        self.assertIn("age", node.locked)

    def test_unlocked_field_is_replaced_by_the_rerun(self) -> None:
        self.rerun()
        node = self.store.node("cast_ren")
        assert node is not None
        self.assertEqual(node.fields["station"], "harbour clerk")

    def test_the_rerun_holds_the_guid_and_keeps_the_old_version(self) -> None:
        self.assertEqual(self.rerun(), self.guid)
        rows = self.store._select(  # noqa: SLF001 - versions have no public reader
            "SELECT version, is_current FROM nodes WHERE project = ? AND cid = ? ORDER BY version",
            ("proj", "cast_ren"),
        )
        self.assertEqual([(r["version"], r["is_current"]) for r in rows], [(1, 0), (2, 1)])

    def test_patches_record_both_the_carried_field_and_the_replaced_one(self) -> None:
        self.rerun()
        writes = [(p.field, p.before, p.after) for p in self.store.patches_for("cast_ren")
                  if p.kind == "write" and p.run == "r_0003"]
        # The carried field did not move, so it has no write row; the field the
        # re-run actually changed has one, with both sides of the change.
        self.assertNotIn("age", [f for f, _, _ in writes])
        self.assertIn(("station", "harbourmaster's daughter", "harbour clerk"), writes)

    def test_the_human_edit_and_the_lock_are_both_on_the_record(self) -> None:
        kinds = [(p.kind, p.field, p.author) for p in self.store.patches_for("cast_ren")]
        self.assertIn(("edit", "age", HUMAN), kinds)
        self.assertIn(("lock", "age", HUMAN), kinds)

    def test_an_agent_may_not_patch_a_locked_field(self) -> None:
        with self.assertRaises(LockedFieldError):
            self.store.patch_field("cast_ren", "age", "ageless",
                                   author="agent:states_agent", run="r_0003")
        node = self.store.node("cast_ren")
        assert node is not None
        self.assertEqual(node.fields["age"], "late thirties")

    def test_a_human_may_still_edit_a_locked_field(self) -> None:
        self.store.patch_field("cast_ren", "age", "forty", author=HUMAN, run="r_0004")
        self.assertEqual(self.store.node("cast_ren").fields["age"], "forty")  # type: ignore[union-attr]

    def test_unlocking_hands_the_field_back(self) -> None:
        self.store.unlock("cast_ren", "age", author=HUMAN, run="r_0004")
        self.rerun()
        self.assertEqual(self.store.node("cast_ren").fields["age"], "late twenties")  # type: ignore[union-attr]

    def test_a_locked_body_survives_a_rerun_too(self) -> None:
        self.store.patch_field("cast_ren", "body", "She never mentions the rain.",
                               author=HUMAN, run="r_0002")
        self.store.lock("cast_ren", "body", author=HUMAN, run="r_0002")
        self.rerun()
        self.assertEqual(self.store.node("cast_ren").body,  # type: ignore[union-attr]
                         "She never mentions the rain.")

    def test_staleness_does_not_survive_a_rerun(self) -> None:
        self.write("state_ren_oilskin", type="state", wave="3.5", authored_by="states_agent")
        self.store.write_edge(from_cid="state_ren_oilskin", to_cid="cast_ren",
                              type="belongs_to", authored_by="states_agent", run="r_0002")
        mark_stale(self.store, "cast_ren", reason="Ren is older", run="r_0002")
        self.assertTrue(self.store.node("state_ren_oilskin").stale)  # type: ignore[union-attr]
        self.write("state_ren_oilskin", type="state", wave="3.5", authored_by="states_agent",
                   run="r_0003", fields={"garment": "oilskin"})
        self.assertFalse(self.store.node("state_ren_oilskin").stale)  # type: ignore[union-attr]


class VerbatimStorage(StoreCase):
    def test_a_malformed_cid_is_held_exactly_as_written(self) -> None:
        self.write("cast__Ren ", fields={"note": "x"})
        self.assertIsNotNone(self.store.node("cast__Ren "))
        self.assertIn("cast__Ren ", self.store.all_cids())

    def test_fields_keep_their_own_order_and_their_own_lists(self) -> None:
        written = {"z": [3, 1, 2], "a": {"b": None}, "m": ""}
        self.write("prop_ledger", type="prop", fields=written)
        node = self.store.node("prop_ledger")
        assert node is not None
        self.assertEqual(list(node.fields), ["z", "a", "m"])
        self.assertEqual(node.fields["z"], [3, 1, 2])
        self.assertEqual(node.fields, written)

    def test_the_caller_s_dict_is_not_mutated_by_the_carry_forward(self) -> None:
        self.write("cast_sett", fields={"age": "sixty"})
        self.store.lock("cast_sett", "age", author=HUMAN, run="r")
        supplied = {"age": "thirty"}
        self.write("cast_sett", run="r_0002", fields=supplied)
        self.assertEqual(supplied, {"age": "thirty"})

    def test_two_identical_edges_are_two_rows(self) -> None:
        for _ in range(2):
            self.store.write_edge(from_cid="chr_0001", to_cid="cast_ren", type="participates_in",
                                  authored_by="chrono_agent", run="r")
        self.assertEqual(len(self.store.edges_to("cast_ren")), 2)


class Renaming(StoreCase):
    def setUp(self) -> None:
        super().setUp()
        self.guid = self.write("cast_ren", fields={"name": "Ren"})
        self.write("chr_0117", type="chr", wave="3", authored_by="chrono_agent",
                   fields={"summary": "cast_ren comes in out of the rain"},
                   body="cast_ren sets prop_ledger down (r0412-r0428)")
        self.store.write_edge(from_cid="chr_0117", to_cid="cast_ren", type="participates_in",
                              authored_by="chrono_agent", run="r_0001")
        self.new_cid = self.store.rename("cast_ren", "Wren", author=HUMAN, run="r_0002")

    def test_the_cid_reslugs_and_the_guid_holds(self) -> None:
        self.assertEqual(self.new_cid, "cast_wren")
        node = self.store.node("cast_wren")
        assert node is not None
        self.assertEqual(node.guid, self.guid)
        self.assertEqual(node.cid_history, ["cast_ren"])

    def test_the_old_handle_still_finds_the_node(self) -> None:
        found = self.store.node("cast_ren")
        assert found is not None
        self.assertEqual(found.cid, "cast_wren")
        self.assertEqual(found.guid, self.guid)

    def test_an_edge_written_against_the_old_handle_is_not_rewritten_and_still_resolves(self) -> None:
        edges = self.store.edges_to("cast_wren")
        self.assertEqual([e.from_cid for e in edges], ["chr_0117"])
        self.assertEqual(edges[0].to_cid, "cast_ren")

    def test_prose_written_in_the_old_id_still_rehydrates(self) -> None:
        def resolver(cid: str) -> str | None:
            node = self.store.node(cid)
            return None if node is None else node.fields.get("name", node.cid)

        body = self.store.node("chr_0117").body  # type: ignore[union-attr]
        self.assertEqual(
            canon.rehydrate(body, resolver),
            "Ren sets prop_ledger down (r0412-r0428)",
        )

    def test_the_rename_is_on_the_record_and_the_history_is_readable(self) -> None:
        renames = [(p.before, p.after) for p in self.store.patches_for("cast_wren")
                   if p.kind == "rename"]
        self.assertEqual(renames, [("cast_ren", "cast_wren")])

    def test_a_rerun_of_the_old_handle_supersedes_rather_than_forking(self) -> None:
        self.write("cast_ren", run="r_0003", fields={"name": "Ren"})
        self.assertEqual(self.store.all_cids(), {"cast_wren", "chr_0117"})
        self.assertEqual(self.store.node("cast_wren").version, 2)  # type: ignore[union-attr]

    def test_renaming_onto_a_taken_handle_is_reported_not_merged(self) -> None:
        self.write("cast_sett", fields={"name": "Sett"})
        with self.assertRaises(ValueError):
            self.store.rename("cast_sett", "Wren", author=HUMAN, run="r_0003")

    def test_an_ordinal_has_no_name_to_reslug(self) -> None:
        with self.assertRaises(ValueError):
            self.store.rename("chr_0117", "the arrival", author=HUMAN, run="r_0003")

    def test_a_new_name_already_in_the_namespace_is_taken_at_its_word(self) -> None:
        # `cast_wren` is not a name anybody has, so reading it as one and minting
        # `cast_cast_wren` would be a trap rather than a service.
        self.write("cast_sett", fields={"name": "Sett"})
        self.assertEqual(
            self.store.rename("cast_sett", "cast_settler", author=HUMAN, run="r_0003"),
            "cast_settler",
        )

    def test_an_owned_id_keeps_its_owner(self) -> None:
        self.write("state_ren_dry", type="state", wave="3.5", authored_by="states_agent")
        self.assertEqual(
            self.store.rename("state_ren_dry", "soaked", author=HUMAN, run="r_0003"),
            "state_ren_soaked",
        )


class Dangling(StoreCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("cast_ren", fields={"name": "Ren"})
        self.write(
            "chr_0117", type="chr", wave="3", authored_by="chrono_agent",
            fields={"participants": ["cast_ren", "cast_sett"], "place": "loc_harbour"},
            body="cast_ren refuses cast_sett at the door (r0412-r0428)",
        )
        self.store.write_edge(from_cid="rel_0031", to_cid="cast_sett", type="participates_in",
                              authored_by="relation_agent", run="r_0001")

    def test_an_inline_id_with_no_node_is_reported(self) -> None:
        found = dangling(self.store)
        bodies = [d for d in found if d.where == "body"]
        self.assertEqual([(d.cid, d.source_cid) for d in bodies], [("cast_sett", "chr_0117")])

    def test_an_id_inside_a_field_is_reported_with_its_path(self) -> None:
        fields = {(d.cid, d.detail) for d in dangling(self.store) if d.where == "field"}
        self.assertIn(("cast_sett", "participants[1]"), fields)
        self.assertIn(("loc_harbour", "place"), fields)
        self.assertNotIn(("cast_ren", "participants[0]"), fields)

    def test_both_ends_of_an_edge_are_checked(self) -> None:
        found = {(d.cid, d.where) for d in dangling(self.store)}
        self.assertIn(("cast_sett", "edge_to"), found)
        self.assertIn(("rel_0031", "edge_from"), found)

    def test_a_pointer_at_a_retired_handle_is_not_dangling(self) -> None:
        self.store.rename("cast_ren", "Wren", author=HUMAN, run="r_0002")
        self.assertNotIn("cast_ren", {d.cid for d in dangling(self.store)})

    def test_declaring_the_missing_node_clears_it(self) -> None:
        self.write("cast_sett", fields={"name": "Sett"})
        self.assertNotIn("cast_sett", {d.cid for d in dangling(self.store)})

    def test_schema_field_names_are_not_pointers(self) -> None:
        self.write(
            "frame_0001", type="frame", wave="6", authored_by="frame_agent",
            fields={
                "evt_id": "chr_missing",
                "chr_id": "chr_missing",
                "cast_identity": "cast_jones_implied",
                "beat_agent": "unused",
            },
        )
        found = {d.cid for d in dangling(self.store)}
        self.assertNotIn("evt_id", found)
        self.assertNotIn("chr_id", found)
        self.assertNotIn("cast_identity", found)
        self.assertNotIn("beat_agent", found)
        self.assertIn("chr_missing", found)
        self.assertIn("cast_jones_implied", found)

    def test_a_map_keyed_by_an_instance_cid_is_still_a_pointer(self) -> None:
        self.write(
            "mov_0001", type="mov", wave="3.5", authored_by="movement_action_agent",
            fields={"states": {"state_ren_dry": {"wet": False}}},
        )
        self.assertIn("state_ren_dry", {d.cid for d in dangling(self.store)})


class OrphanParents(StoreCase):
    """The one pointer `dangling` cannot see: the parent written *inside* an id.

    Ten sub-locations were minted without an owner segment on the live run.
    `subloc_sunroot_shelf` says *the shelf belonging to `loc_sunroot`*, and
    `loc_sunroot` is in no edge, no field and no body — so there is nothing for
    a scan to find, and `canon.validate` passes the string because the string is
    well-formed.
    """

    def setUp(self) -> None:
        super().setUp()
        self.place("loc_high_forest")
        self.place("loc_lyra_village")

    def place(self, cid: str, **kw: object) -> str:
        return self.write(cid, type="loc", authored_by="location_agent", **kw)

    def room(self, cid: str) -> str:
        return self.write(cid, type="subloc", authored_by="location_agent")

    def test_a_room_that_names_its_place_is_silent(self) -> None:
        self.room("subloc_high_forest_sunroot_shelf")
        self.assertEqual(orphan_parents(self.store), [])

    def test_a_room_that_dropped_its_place_is_reported(self) -> None:
        self.room("subloc_sunroot_shelf")
        found = orphan_parents(self.store)
        self.assertEqual(
            [(row.cid, row.owner_cid, row.authored_by) for row in found],
            [("subloc_sunroot_shelf", "loc_sunroot", "location_agent")],
        )

    def test_the_reported_id_is_one_canon_validate_passes(self) -> None:
        """Which is why the question is put to the graph and not to the string."""
        self.room("subloc_sunroot_shelf")
        self.assertEqual(canon.validate("subloc_sunroot_shelf"), [])
        self.assertEqual(len(orphan_parents(self.store)), 1)

    def test_a_multi_token_place_is_not_reported_for_being_multi_token(self) -> None:
        """The split is read off the declared places, never at the first underscore."""
        self.room("subloc_lyra_village_home")
        self.assertEqual(canon.parse("subloc_lyra_village_home").owner_cid, "loc_lyra")
        self.assertEqual(orphan_parents(self.store), [])

    def test_the_id_that_reads_as_its_own_name_is_the_one_caught(self) -> None:
        """`subloc_lyra_home` under `loc_lyra_village` claims a place nobody declared."""
        self.room("subloc_lyra_home")
        self.assertEqual(
            [row.owner_cid for row in orphan_parents(self.store)], ["loc_lyra"]
        )

    def test_an_owned_sequence_names_its_parent_whole(self) -> None:
        self.write("scene_0002", type="scene", wave="4", authored_by="scene_agent")
        self.write("frame_scene_0002_0001", type="frame", wave="6",
                   authored_by="frame_agent")
        self.write("frame_scene_0099_0001", type="frame", wave="6",
                   authored_by="frame_agent")
        self.assertEqual(
            [row.cid for row in orphan_parents(self.store)], ["frame_scene_0099_0001"]
        )

    def test_a_parent_that_was_renamed_still_answers(self) -> None:
        self.room("subloc_high_forest_sunroot_shelf")
        self.store.rename("loc_high_forest", "the upper forest",
                          author=HUMAN, run="r_0002")
        self.assertEqual(orphan_parents(self.store), [])

    def test_declaring_the_place_clears_it(self) -> None:
        self.room("subloc_sunroot_shelf")
        self.place("loc_sunroot")
        self.assertEqual(orphan_parents(self.store), [])

    def test_it_reports_and_never_repairs(self) -> None:
        self.room("subloc_sunroot_shelf")
        orphan_parents(self.store)
        self.assertIsNotNone(self.store.node("subloc_sunroot_shelf"))
        self.assertEqual(
            self.store.node("subloc_sunroot_shelf").cid, "subloc_sunroot_shelf"
        )
        self.assertIsNone(self.store.node("loc_sunroot"))

    def test_the_owner_registry_is_per_namespace(self) -> None:
        """A `subloc_` is never split at a slug that belongs to some other prefix."""
        self.write("cast_high_forest_ranger", type="cast", authored_by="cast_agent")
        slugs = owner_slugs(self.store)
        self.assertIn("high_forest", slugs["loc_"])
        self.assertIn("high_forest_ranger", slugs["cast_"])
        self.assertNotIn("high_forest_ranger", slugs["loc_"])


class DeferredReferences(StoreCase):
    """The two wave-2 fields whose id space did not exist when they were written.

    `cast_agent` and `location_agent` run blind beside each other, so an extra's
    `place` cannot hold a `loc_` and a place's `account_of` cannot hold a
    `cast_`. Both carry the source's expression and its first-use coordinate
    instead, and this is the join that turns one into an id afterwards. Every
    test here also asserts the other half of the contract: the node is not
    touched.
    """

    def setUp(self) -> None:
        super().setUp()
        self.write(
            "cast_ren",
            fields={
                "name": "Ren",
                "first_seen": "r0009",
                "aliases": [
                    {"expression": "Ren", "first_seen": "r0009"},
                    {"expression": "the harbourmaster", "first_seen": "r0014"},
                ],
            },
        )
        self.write(
            "loc_harbour", type="loc", authored_by="location_agent",
            fields={
                "name": "the harbour",
                "first_seen": "r0006",
                "aliases": [{"expression": "the quay", "first_seen": "r0011"}],
            },
        )

    def crowd(self, place: object) -> None:
        self.write("crd_quay_morning", fields={"label": "the quay at morning", "place": place})

    def only(self, **kw: object) -> Reference:
        found = [
            ref for ref in resolve_references(self.store)
            if all(getattr(ref, key) == value for key, value in kw.items())
        ]
        self.assertEqual(len(found), 1, found)
        return found[0]

    def test_an_expression_that_names_one_place_resolves_to_it(self) -> None:
        self.crowd({"expression": "the quay", "first_seen": "r0011"})
        ref = self.only(source_cid="crd_quay_morning")
        self.assertEqual(ref.cid, "loc_harbour")
        self.assertEqual(ref.matched_on, "expression")
        self.assertEqual(ref.why, "")

    def test_the_join_never_writes_the_id_back(self) -> None:
        claim = {"expression": "the quay", "first_seen": "r0011"}
        self.crowd(claim)
        resolve_references(self.store)
        self.assertEqual(self.store.node("crd_quay_morning").fields["place"], claim)

    def test_an_account_names_a_person_by_an_alias(self) -> None:
        self.write(
            "loc_river_town", type="loc", authored_by="location_agent",
            fields={
                "name": "the town upriver",
                "entered": False,
                "account_of": {"expression": "the harbourmaster", "first_seen": "r0014"},
            },
        )
        ref = self.only(field="account_of")
        self.assertEqual(ref.cid, "cast_ren")
        self.assertEqual(ref.targets, ("cast_",))

    def test_case_and_spacing_are_folded_for_the_comparison_only(self) -> None:
        self.crowd({"expression": "The  Quay", "first_seen": "r0011"})
        ref = self.only(source_cid="crd_quay_morning")
        self.assertEqual(ref.cid, "loc_harbour")
        self.assertEqual(ref.expression, "The  Quay")

    def test_an_expression_nobody_declared_is_reported_not_guessed(self) -> None:
        self.crowd({"expression": "the harbour front", "first_seen": "r0011"})
        ref = self.only(source_cid="crd_quay_morning")
        self.assertFalse(ref.resolved)
        self.assertEqual(ref.candidates, ())
        self.assertIn("the harbour front", ref.why)

    def test_two_places_answering_to_one_expression_are_split_by_the_coordinate(self) -> None:
        self.write(
            "loc_east_quay", type="loc", authored_by="location_agent",
            fields={
                "name": "the quay",
                "aliases": [{"expression": "the quay", "first_seen": "r0800"}],
            },
        )
        self.crowd({"expression": "the quay", "first_seen": "r0800"})
        ref = self.only(source_cid="crd_quay_morning")
        self.assertEqual(ref.cid, "loc_east_quay")
        self.assertEqual(ref.matched_on, "coordinate")
        self.assertEqual(set(ref.candidates), {"loc_harbour", "loc_east_quay"})

    def test_an_ambiguity_the_coordinate_cannot_settle_resolves_to_nothing(self) -> None:
        self.write(
            "loc_east_quay", type="loc", authored_by="location_agent",
            fields={"name": "the quay"},
        )
        self.crowd({"expression": "the quay", "first_seen": "r9999"})
        ref = self.only(source_cid="crd_quay_morning")
        self.assertFalse(ref.resolved)
        self.assertEqual(len(ref.candidates), 2)
        self.assertIn("loc_east_quay", ref.why)

    def test_an_id_written_where_a_reference_belongs_is_reported_either_way(self) -> None:
        self.crowd("loc_harbour")
        landed = self.only(source_cid="crd_quay_morning")
        self.assertEqual(landed.cid, "loc_harbour")
        self.assertEqual(landed.matched_on, "written_as_id")
        self.assertIn("could not have had one", landed.why)

        self.crowd("loc_harbour_front")
        missed = self.only(source_cid="crd_quay_morning")
        self.assertFalse(missed.resolved)
        self.assertIn("No node declares it", missed.why)

    def test_a_reference_with_no_expression_says_so(self) -> None:
        self.crowd({"first_seen": "r0011"})
        ref = self.only(source_cid="crd_quay_morning")
        self.assertFalse(ref.resolved)
        self.assertIn("expression", ref.why)

    def test_a_field_that_is_not_a_reference_field_is_never_read(self) -> None:
        self.write("cast_sett", fields={"name": "Sett", "place": {"expression": "the quay"}})
        self.assertEqual([ref.source_cid for ref in resolve_references(self.store)], [])

    def test_the_table_says_which_namespaces_a_field_points_into(self) -> None:
        self.assertEqual(reference_targets("xtr_", "place"), ("loc_", "subloc_"))
        self.assertEqual(reference_targets("loc_", "account_of"), ("cast_",))
        self.assertEqual(reference_targets("cast_", "place"), ())


class Registry(StoreCase):
    def test_ordinal_namespaces_order_by_ordinal(self) -> None:
        for n in (10, 2, 1):
            self.write(f"dlg_{n:04d}", type="dlg", wave="2.5", authored_by="dialogue_agent")
        self.assertEqual([n.cid for n in registry(self.store, "dlg_")],
                         ["dlg_0001", "dlg_0002", "dlg_0010"])

    def test_a_malformed_ordinal_sorts_last_and_is_never_dropped(self) -> None:
        self.write("dlg_0002", type="dlg", wave="2.5", authored_by="dialogue_agent")
        self.write("dlg_seven", type="dlg", wave="2.5", authored_by="dialogue_agent")
        self.assertEqual([n.cid for n in registry(self.store, "dlg_")],
                         ["dlg_0002", "dlg_seven"])

    def test_named_namespaces_order_by_cid(self) -> None:
        for name in ("cast_sett", "cast_ada", "cast_ren"):
            self.write(name)
        self.assertEqual([n.cid for n in registry(self.store, "cast_")],
                         ["cast_ada", "cast_ren", "cast_sett"])

    def test_a_scoped_registry_still_carries_the_scope_independent_nodes(self) -> None:
        self.write("cast_ren")                       # scope-independent, wave 2
        self.write("cast_extra_comic", scope="comic")
        self.write("cast_extra_trailer", scope="trailer")
        cids = [n.cid for n in registry(self.store, "cast_", scope="comic")]
        self.assertEqual(cids, ["cast_extra_comic", "cast_ren"])


class UnclaimedRows(StoreCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("chr_0001", type="chr", wave="3", authored_by="chrono_agent",
                   fields={"extent": "(r0001-r0040)"})
        self.write("dlg_0042", type="dlg", wave="2.5", authored_by="dialogue_agent",
                   fields={}, body="cast_ren speaks (r0060-r0070)")
        # Evidence, not extent: a theme resting on a stretch of source does not
        # make that stretch claimed.
        self.write("thm_ledger_debt", type="thm", wave="3", authored_by="thematic_agent",
                   fields={"evidence": ["r0080-r0090"]})

    def test_the_gaps_are_what_no_extent_claims(self) -> None:
        self.assertEqual(unclaimed_rows(self.store, 100), [(41, 59), (71, 100)])

    def test_an_edge_span_claims_its_rows(self) -> None:
        self.store.write_edge(from_cid="mov_0114", to_cid="cast_ren", type="participates_in",
                              authored_by="movement_action_agent", run="r", span=(41, 59))
        self.write("mov_0114", type="mov", wave="3.5", authored_by="movement_action_agent")
        self.assertEqual(unclaimed_rows(self.store, 100), [(71, 100)])

    def test_a_source_nobody_claimed_is_one_whole_gap(self) -> None:
        empty = Store.open(self.dir / "second", "other")
        self.addCleanup(empty.close)
        self.assertEqual(unclaimed_rows(empty, 12), [(1, 12)])


class RenExample(StoreCase):
    """The design's worked example, built once: "make Ren late thirties".

    Every edge points from the node that was minted at the node it read, which is
    the direction agents write them and the direction both the walk and the flag
    follow.
    """

    def setUp(self) -> None:
        super().setUp()
        self.write("cast_ren", fields={"age": "late twenties"})
        for state in ("state_ren_dry", "state_ren_oilskin"):
            self.write(state, type="state", wave="3.5", authored_by="states_agent")
            self.store.write_edge(from_cid=state, to_cid="cast_ren", type="belongs_to",
                                  authored_by="states_agent", run="r_0001")
        self.write("frame_0913", type="frame", wave="6", authored_by="frame_agent")
        self.store.write_edge(from_cid="frame_0913", to_cid="state_ren_oilskin", type="cites",
                              authored_by="frame_agent", run="r_0001")
        self.write("arc_ren", type="arc", wave="3.5", authored_by="arc_agent")
        self.store.write_edge(from_cid="arc_ren", to_cid="cast_ren", type="describes",
                              authored_by="arc_agent", run="r_0001")
        for rel in ("rel_0031", "rel_0044"):
            self.write(rel, type="rel", wave="3", authored_by="relation_agent")
            self.store.write_edge(from_cid=rel, to_cid="cast_ren", type="participates_in",
                                  authored_by="relation_agent", run="r_0001")
        # Hangs off an unaffected node, and must not be reached through it.
        self.write("thm_ledger_debt", type="thm", wave="3", authored_by="thematic_agent")
        self.store.write_edge(from_cid="thm_ledger_debt", to_cid="rel_0031", type="cites",
                              authored_by="thematic_agent", run="r_0001")


class BlastRadius(RenExample):
    def test_the_worked_example_comes_out_right(self) -> None:
        impacts = {i.cid: (i.hops, i.verdict) for i in blast_radius(self.store, "cast_ren")}
        self.assertEqual(impacts["state_ren_dry"], (1, "possibly_wrong"))
        self.assertEqual(impacts["state_ren_oilskin"], (1, "possibly_wrong"))
        self.assertEqual(impacts["arc_ren"], (1, "possibly_wrong"))
        self.assertEqual(impacts["rel_0031"], (1, "unaffected"))
        self.assertEqual(impacts["rel_0044"], (1, "unaffected"))
        self.assertEqual(impacts["frame_0913"], (2, "stale"))

    def test_nothing_is_reached_through_an_unaffected_node(self) -> None:
        self.assertNotIn("thm_ledger_debt",
                         {i.cid for i in blast_radius(self.store, "cast_ren")})

    def test_the_changed_node_is_not_its_own_impact(self) -> None:
        self.assertNotIn("cast_ren", {i.cid for i in blast_radius(self.store, "cast_ren")})

    def test_max_hops_bounds_the_walk(self) -> None:
        self.assertNotIn("frame_0913",
                         {i.cid for i in blast_radius(self.store, "cast_ren", max_hops=1)})

    def test_an_old_handle_finds_the_same_radius(self) -> None:
        self.store.rename("cast_ren", "Wren", author=HUMAN, run="r_0002")
        self.assertEqual(
            {i.cid for i in blast_radius(self.store, "cast_ren")},
            {"state_ren_dry", "state_ren_oilskin", "arc_ren", "rel_0031", "rel_0044", "frame_0913"},
        )


class MarkStale(RenExample):
    def snapshot(self) -> dict[str, tuple]:
        return {
            node.cid: (node.version, node.fields == {} or tuple(sorted(node.fields.items())),
                       node.body, node.guid)
            for node in self.store.nodes()
        }

    def test_it_flags_the_dependents_and_leaves_the_relations_alone(self) -> None:
        flagged = mark_stale(self.store, "cast_ren", reason="Ren is late thirties", run="r_0002")
        self.assertEqual(
            sorted(flagged),
            ["arc_ren", "frame_0913", "state_ren_dry", "state_ren_oilskin"],
        )
        self.assertFalse(self.store.node("rel_0031").stale)  # type: ignore[union-attr]
        self.assertFalse(self.store.node("cast_ren").stale)  # type: ignore[union-attr]

    def test_the_reason_says_how_the_node_was_reached(self) -> None:
        mark_stale(self.store, "cast_ren", reason="Ren is late thirties", run="r_0002")
        reason = self.store.node("frame_0913").stale_reason  # type: ignore[union-attr]
        self.assertIn("Ren is late thirties", reason)
        self.assertIn("stale", reason)
        self.assertIn("cast_ren", reason)
        self.assertIn("cites", reason)

    def test_it_edits_no_content_and_writes_no_version(self) -> None:
        before = self.snapshot()
        mark_stale(self.store, "cast_ren", reason="Ren is late thirties", run="r_0002")
        self.assertEqual(self.snapshot(), before)

    def test_the_flag_is_on_the_record(self) -> None:
        mark_stale(self.store, "cast_ren", reason="Ren is late thirties", run="r_0002")
        kinds = [(p.kind, p.author) for p in self.store.patches_for("frame_0913")]
        self.assertIn(("stale", "store:mark_stale"), kinds)

    def test_marking_never_triggers_a_rerun(self) -> None:
        mark_stale(self.store, "cast_ren", reason="Ren is late thirties", run="r_0002")
        self.assertEqual(self.store.node("frame_0913").version, 1)  # type: ignore[union-attr]


class Projection(StoreCase):
    def setUp(self) -> None:
        super().setUp()
        self.write(
            "cast_ren",
            fields={
                "species": "spc_human",
                "station": "harbourmaster's daughter",
                "role": "protagonist",
                "voice": {"pitch": "low", "timbre": "gravelled"},
                "states": ["state_ren_dry", "state_ren_oilskin"],
                "evidence": ["r0412-r0428", "r0466"],
            },
            body="She comes in out of the rain and does not mention it.",
        )
        self.store.write_edge(from_cid="cast_ren", to_cid="fac_wall_keepers", type="belongs_to",
                              authored_by="cast_agent", run="r_0001", span=(412, 428))
        self.page = project_node(self.store.node("cast_ren"), self.store)  # type: ignore[arg-type]

    def test_the_page_matches_the_architecture_example(self) -> None:
        for line in (
            "---",
            "id: cast_ren",
            "type: cast",
            "authored_by: cast_agent",
            "species: [[spc_human]]",
            "station: harbourmaster's daughter",
            "role: protagonist",
            "voice: {pitch: low, timbre: gravelled}",
            "states: [[state_ren_dry]], [[state_ren_oilskin]]",
            "evidence: [r0412-r0428, r0466]",
        ):
            self.assertIn(line, self.page.splitlines(), line)

    def test_every_edge_is_a_wikilink(self) -> None:
        self.assertIn("belongs_to: [[fac_wall_keepers]] (r0412-r0428)", self.page.splitlines())

    def test_the_body_follows_the_frontmatter(self) -> None:
        head, _, body = self.page.partition("\n---\n")
        self.assertTrue(head.startswith("---\n"))
        self.assertEqual(body.strip(), "She comes in out of the rain and does not mention it.")

    def test_the_id_is_not_a_link_to_itself(self) -> None:
        self.assertNotIn("id: [[cast_ren]]", self.page)

    def test_a_locked_field_and_a_rename_are_visible_on_the_page(self) -> None:
        self.store.lock("cast_ren", "role", author=HUMAN, run="r_0002")
        self.store.rename("cast_ren", "Wren", author=HUMAN, run="r_0002")
        page = project_node(self.store.node("cast_wren"), self.store)  # type: ignore[arg-type]
        self.assertIn("locked: [role]", page)
        self.assertIn("cid_history: [cast_ren]", page)
        self.assertNotIn("[[cast_ren]]", page)

    def test_project_all_writes_one_page_per_node_under_its_type(self) -> None:
        self.write("loc_harbour", type="loc", wave="2", authored_by="location_agent")
        out = self.dir / "map"
        self.assertEqual(project_all(self.store, out), 2)
        self.assertTrue((out / "cast" / "cast_ren.md").is_file())
        self.assertTrue((out / "loc" / "loc_harbour.md").is_file())

    def test_a_malformed_cid_still_gets_a_writable_page(self) -> None:
        self.write("cast_ren/two", fields={"name": "Ren"})
        out = self.dir / "map"
        project_all(self.store, out)
        pages = sorted(p.name for p in (out / "cast").glob("*.md"))
        self.assertEqual(len(pages), 2)
        written = (out / "cast").glob("cast_ren_two-*.md")
        self.assertIn("id: cast_ren/two", next(iter(written)).read_text(encoding="utf-8"))


class Reads(StoreCase):
    def test_nodes_filter_on_what_was_asked_and_nothing_else(self) -> None:
        self.write("cast_ren")
        self.write("cast_sett", scope="comic")
        self.write("loc_harbour", type="loc", authored_by="location_agent")
        self.assertEqual([n.cid for n in self.store.nodes(type="cast")], ["cast_ren", "cast_sett"])
        self.assertEqual([n.cid for n in self.store.nodes(scope="comic")], ["cast_sett"])
        self.assertEqual([n.cid for n in self.store.nodes(prefix="loc_")], ["loc_harbour"])

    def test_a_prefix_filter_does_not_read_its_underscore_as_a_wildcard(self) -> None:
        self.write("cast_ren")
        self.write("casted_over", type="cast")
        self.assertEqual([n.cid for n in self.store.nodes(prefix="cast_")], ["cast_ren"])

    def test_tags_are_replaced_by_a_rewrite_and_held_when_none_are_supplied(self) -> None:
        self.write("cast_ren", tags={"wave": "2", "tier": "cast"})
        self.assertEqual(dict(self.store.tags_for("cast_ren")), {"wave": "2", "tier": "cast"})
        self.write("cast_ren", run="r_0002")
        self.assertEqual(dict(self.store.tags_for("cast_ren")), {"wave": "2", "tier": "cast"})
        self.write("cast_ren", run="r_0003", tags={"tier": "extra"})
        self.assertEqual(dict(self.store.tags_for("cast_ren")), {"tier": "extra"})

    def test_a_store_reopens_on_the_same_file(self) -> None:
        self.write("cast_ren", fields={"name": "Ren"})
        self.store.close()
        reopened = Store.open(self.dir, "proj")
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.node("cast_ren").fields["name"], "Ren")  # type: ignore[union-attr]

    def test_two_projects_in_one_file_do_not_see_each_other(self) -> None:
        other = Store(self.dir / "store.db", "other")
        self.addCleanup(other.close)
        self.write("cast_ren")
        other.write_node(cid="cast_ren", type="cast", wave="2", authored_by="cast_agent",
                         run="r", fields={"name": "somebody else"})
        self.assertEqual(self.store.node("cast_ren").fields, {})  # type: ignore[union-attr]
        self.assertEqual(other.node("cast_ren").fields, {"name": "somebody else"})  # type: ignore[union-attr]


if __name__ == "__main__":
    unittest.main()
