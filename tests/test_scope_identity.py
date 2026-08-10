"""Identity is (project, cid, scope), and the corruption that proved it.

One project deliberately holds every medium: waves 1-2.5 are shared and wave 4
branches, so a comic, a trailer and a feature each mint `scene_0001` off their
own local counter. While identity was (project, cid) the store read the third of
those as **version 3 of one node** and retired the other two. A live run of one
episode over three media came out of it with 333 feature-length nodes and 143
short-film nodes superseded by another medium's write, every count still adding
up and every artifact still rendering.

So the first four cases here are the fix stated four ways — two nodes, two chains,
one re-run touching one of them, and the shared spine unchanged — and the fifth is
the refusal that makes the original failure impossible to have quietly: a lookup
that was not told which medium it meant does not pick one.

The reporter is tested against a **planted** version of the real shape rather than
against two live nodes, because the thing that has to be found is the one that
already happened: a row with `is_current = 0` that no re-run of its own branch
ever superseded.
"""

from __future__ import annotations

import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_scope_collisions  # noqa: E402
from storyatom.package.scoped import scoped  # noqa: E402
from storyatom.store import (  # noqa: E402
    AmbiguousScopeError,
    Store,
    mark_stale,
    project_all,
    registry,
)

COMIC = "comic"
FEATURE = "feature-length"


class ScopeCase(unittest.TestCase):
    """One store per test, in a temp dir that has to be removable afterwards.

    Windows keeps a lock on an open SQLite file, so the close is registered
    before the rmtree.
    """

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="storyatom-scope-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.store = Store(self.root / "store.db", "proj")
        self.addCleanup(self.store.close)

    def write(self, cid: str, scope: str | None, **fields: object) -> str:
        return self.store.write_node(
            cid=cid,
            type=cid.split("_")[0],
            wave="4",
            authored_by="scene_agent",
            run="run1",
            fields=dict(fields),
            scope=scope,
        )


class TestTwoMediaOneCid(ScopeCase):
    """The fault, four ways."""

    def test_two_scopes_writing_one_cid_are_two_nodes(self) -> None:
        self.write("scene_0001", FEATURE, name="the harbour, at dawn")
        self.write("scene_0001", COMIC, name="page one")

        feature = self.store.node("scene_0001", scope=FEATURE)
        comic = self.store.node("scene_0001", scope=COMIC)
        assert feature is not None and comic is not None

        self.assertNotEqual(feature.guid, comic.guid)
        self.assertEqual(feature.fields["name"], "the harbour, at dawn")
        self.assertEqual(comic.fields["name"], "page one")
        # THE ASSERTION. Neither is a version of the other, so neither retired
        # the other: both are current and both are still version 1.
        self.assertEqual((feature.version, comic.version), (1, 1))
        self.assertEqual(len(self.store.nodes(prefix="scene_")), 2)

    def test_each_scope_keeps_its_own_version_chain(self) -> None:
        self.write("scene_0001", FEATURE, name="v1 feature")
        self.write("scene_0001", COMIC, name="v1 comic")
        self.write("scene_0001", FEATURE, name="v2 feature")
        self.write("scene_0001", FEATURE, name="v3 feature")
        self.write("scene_0001", COMIC, name="v2 comic")

        feature = self.store.node("scene_0001", scope=FEATURE)
        comic = self.store.node("scene_0001", scope=COMIC)
        assert feature is not None and comic is not None
        self.assertEqual((feature.version, feature.fields["name"]), (3, "v3 feature"))
        self.assertEqual((comic.version, comic.fields["name"]), (2, "v2 comic"))

    def test_a_rerun_of_one_scope_supersedes_only_its_own(self) -> None:
        """The live failure, at the size it actually happened.

        The feature ran first and the comic ran last, so under the old identity
        every one of the feature's scenes came out `is_current = 0` with the
        comic's node standing in its place.
        """
        for ordinal in range(1, 5):
            self.write(f"scene_{ordinal:04d}", FEATURE, name=f"feature {ordinal}")
        for ordinal in range(1, 3):
            self.write(f"scene_{ordinal:04d}", COMIC, name=f"comic {ordinal}")

        feature = registry(self.store, "scene_", scope=FEATURE)
        comic = registry(self.store, "scene_", scope=COMIC)
        self.assertEqual([n.cid for n in feature],
                         ["scene_0001", "scene_0002", "scene_0003", "scene_0004"])
        self.assertEqual([n.fields["name"] for n in feature],
                         ["feature 1", "feature 2", "feature 3", "feature 4"])
        self.assertEqual([n.fields["name"] for n in comic], ["comic 1", "comic 2"])
        self.assertTrue(all(n.version == 1 for n in feature + comic))

    def test_a_scope_independent_node_behaves_exactly_as_before(self) -> None:
        """The shared spine is the majority of the graph and nothing about it moved."""
        self.write("cast_ren", None, name="Ren", age="30s")
        self.write("cast_ren", None, name="Ren", age="late thirties")

        # Found without being asked which medium, because there is only one
        # answer; superseded in place; and read by a scoped caller as its own.
        node = self.store.node("cast_ren")
        assert node is not None
        self.assertEqual(node.version, 2)
        self.assertEqual(node.fields["age"], "late thirties")
        self.assertEqual(self.store.node("cast_ren", scope=None), node)
        self.assertEqual(self.store.node("cast_ren", scope=COMIC), node)

        # And a lock on it still survives a re-run, which is the behaviour the
        # whole module exists for and the one most easily broken from here.
        self.store.lock("cast_ren", "age", author="human:nik", run="run1")
        self.store.patch_field("cast_ren", "age", "38", author="human:nik", run="run1")
        self.write("cast_ren", None, name="Ren", age="30s")
        after = self.store.node("cast_ren")
        assert after is not None
        self.assertEqual(after.fields["age"], "38")

    def test_a_scoped_write_does_not_supersede_the_shared_node(self) -> None:
        """A scoped write of a shared handle forks rather than eating the spine.

        Reported by both existing afterwards; `query.dangling` and the harness are
        where a duplicate handle gets called out. Superseding the shared node
        would delete a wave-2 entity every other medium reads.
        """
        self.write("cast_ren", None, name="Ren")
        self.write("cast_ren", COMIC, name="Ren, inked")

        self.assertEqual(self.store.node("cast_ren", scope=None).fields["name"], "Ren")
        self.assertEqual(
            self.store.node("cast_ren", scope=COMIC).fields["name"], "Ren, inked"
        )
        self.assertEqual(len(self.store.nodes(prefix="cast_")), 2)


class TestTheRefusal(ScopeCase):
    """"A comic call read a feature's scene and nothing said so" — made impossible."""

    def setUp(self) -> None:
        super().setUp()
        self.write("scene_0001", FEATURE, name="feature one")
        self.write("scene_0001", COMIC, name="comic one")

    def test_a_lookup_with_no_scope_refuses(self) -> None:
        with self.assertRaises(AmbiguousScopeError) as caught:
            self.store.node("scene_0001")
        said = str(caught.exception)
        # It names every reading, because the person reading it has to choose.
        self.assertIn(FEATURE, said)
        self.assertIn(COMIC, said)
        self.assertIn("nodes_at", said)

    def test_the_refusal_is_not_a_keyerror(self) -> None:
        """Half the callers wrap a lookup in `except KeyError` to mean "no node"."""
        with self.assertRaises(AmbiguousScopeError):
            try:
                self.store.node("scene_0001")
            except KeyError:            # pragma: no cover - the thing being ruled out
                self.fail("the ambiguity was swallowed as a missing node")

    def test_a_write_path_refuses_the_same_way(self) -> None:
        for call in (
            lambda: self.store.patch_field(
                "scene_0001", "name", "x", author="human:nik", run="r"
            ),
            lambda: self.store.lock("scene_0001", "name", author="human:nik", run="r"),
            lambda: self.store.rename("scene_0001", "x", author="human:nik", run="r"),
        ):
            with self.assertRaises(AmbiguousScopeError):
                call()

    def test_naming_the_scope_answers(self) -> None:
        self.store.patch_field(
            "scene_0001", "name", "edited", author="human:nik", run="r", scope=COMIC
        )
        self.assertEqual(
            self.store.node("scene_0001", scope=COMIC).fields["name"], "edited"
        )
        self.assertEqual(
            self.store.node("scene_0001", scope=FEATURE).fields["name"], "feature one"
        )

    def test_nodes_at_returns_every_reading(self) -> None:
        found = self.store.nodes_at("scene_0001")
        self.assertEqual([n.scope for n in found], [COMIC, FEATURE])
        self.assertEqual(self.store.scopes_holding("scene_0001"), [COMIC, FEATURE])
        self.assertEqual(self.store.nodes_at("scene_9999"), [])

    def test_a_handle_only_one_scope_holds_does_not_refuse(self) -> None:
        """The refusal fires only where a guess would have been wrong."""
        self.write("scene_0002", FEATURE, name="feature two")
        node = self.store.node("scene_0002")
        assert node is not None
        self.assertEqual(node.scope, FEATURE)


class TestRenameAndStaleAcrossScopes(ScopeCase):
    def test_a_rename_moves_one_medium_and_leaves_the_other(self) -> None:
        self.store.write_node(
            cid="cast_ren", type="cast", wave="2", authored_by="cast_agent",
            run="r", fields={"name": "Ren"}, scope=FEATURE,
        )
        self.store.write_node(
            cid="cast_ren", type="cast", wave="2", authored_by="cast_agent",
            run="r", fields={"name": "Ren"}, scope=COMIC,
        )
        new_cid = self.store.rename(
            "cast_ren", "Wren", author="human:nik", run="r", scope=COMIC
        )
        self.assertEqual(new_cid, "cast_wren")

        # The comic's node answers to both handles; the feature's is untouched
        # and still answers to the old one.
        self.assertEqual(self.store.node("cast_wren", scope=COMIC).cid, "cast_wren")
        self.assertEqual(self.store.node("cast_ren", scope=COMIC).cid, "cast_wren")
        self.assertEqual(self.store.node("cast_ren", scope=FEATURE).cid, "cast_ren")

    def test_a_shared_edit_still_flags_the_scoped_nodes_that_cite_it(self) -> None:
        """The origin's scope is not its dependents' scope.

        `cast_ren` is shared — wave 2, `scope=None` — and the frames citing her
        are scoped. Narrowing the flags to the origin's own scope flagged
        nothing at all, which is a silent no-op on the one call whose whole job
        is to say something.
        """
        self.store.write_node(
            cid="cast_ren", type="cast", wave="2", authored_by="cast_agent",
            run="r", fields={"name": "Ren"}, scope=None,
        )
        self.write("scene_0001", FEATURE, name="feature one")
        self.write("scene_0001", COMIC, name="comic one")
        self.store.write_edge(
            from_cid="scene_0001", to_cid="cast_ren", type="cites",
            authored_by="scene_agent", run="r",
        )

        flagged = mark_stale(self.store, "cast_ren", reason="she reads younger", run="r")
        self.assertEqual(flagged, ["scene_0001"])
        # Both media's scene wore that cid and the edge carries no scope to tell
        # them apart, so both are flagged. Marking is a report, never a delete.
        self.assertTrue(all(n.stale for n in self.store.nodes(prefix="scene_")))


class TestTheLayersAbove(ScopeCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("scene_0001", FEATURE, name="feature one")
        self.write("scene_0001", COMIC, name="comic one")
        self.store.write_node(
            cid="cast_ren", type="cast", wave="2", authored_by="cast_agent",
            run="r", fields={"name": "Ren"}, scope=None,
        )

    def test_registry_still_hands_one_medium_its_own_plus_the_shared(self) -> None:
        self.assertEqual(
            [(n.cid, n.fields["name"]) for n in registry(self.store, "scene_", scope=COMIC)],
            [("scene_0001", "comic one")],
        )
        self.assertEqual(
            [n.cid for n in registry(self.store, "cast_", scope=COMIC)], ["cast_ren"]
        )

    def test_a_scoped_store_never_answers_with_another_medium(self) -> None:
        view = scoped(self.store, COMIC)
        self.assertEqual(view.node("scene_0001").fields["name"], "comic one")
        # And it does not refuse: it knows which medium it is.
        self.assertEqual([n.scope for n in view.nodes_at("scene_0001")], [COMIC])
        self.assertEqual(view.node("cast_ren").cid, "cast_ren")

    def test_the_projection_gives_two_media_two_pages(self) -> None:
        """One filename between two nodes is the same loss one layer out."""
        out = self.root / "map"
        self.assertEqual(project_all(self.store, out), 3)
        written = sorted(p.name for p in (out / "scene").iterdir())
        self.assertEqual(written, [f"scene_0001.{COMIC}.md", f"scene_0001.{FEATURE}.md"])
        # The uncontested handle keeps its plain filename: a scoped package's
        # paths are the §11 service contract and nothing moved them.
        self.assertEqual([p.name for p in (out / "cast").iterdir()], ["cast_ren.md"])

    def test_a_scoped_projection_writes_the_plain_filenames(self) -> None:
        out = self.root / "map-comic"
        self.assertEqual(project_all(scoped(self.store, COMIC), out), 2)
        self.assertEqual([p.name for p in (out / "scene").iterdir()], ["scene_0001.md"])


class TestOlderStores(ScopeCase):
    """A store written while identity was (project, cid) still has to open."""

    def test_the_uniqueness_index_is_widened_on_open(self) -> None:
        self.store.close()
        path = self.root / "old.db"
        conn = sqlite3.connect(str(path))
        conn.executescript(
            (ROOT / "storyatom" / "store" / "schema.sql").read_text(encoding="utf-8")
        )
        conn.execute("DROP INDEX nodes_current")
        conn.execute("DROP INDEX IF EXISTS nodes_identity")
        conn.execute("CREATE UNIQUE INDEX nodes_current ON nodes(project, cid, version)")
        conn.commit()
        conn.close()

        store = Store(path, "proj")
        self.addCleanup(store.close)
        # The write that the old index would have refused outright.
        for scope in (FEATURE, COMIC):
            store.write_node(
                cid="scene_0001", type="scene", wave="4", authored_by="scene_agent",
                run="r", fields={"name": scope}, scope=scope,
            )
        self.assertEqual(store.node("scene_0001", scope=COMIC).fields["name"], COMIC)
        self.assertEqual(store.node("scene_0001", scope=FEATURE).fields["name"], FEATURE)

    def test_a_half_migrated_store_is_finished_on_open(self) -> None:
        """`_answering` names `nodes_renamed` in an INDEXED BY.

        A store carrying the widened unique index but not that one — which is
        what an interim version of this code left behind — would raise `no such
        index` on every read in the system. So the additive indexes are ensured
        on every open rather than only when the unique index is rebuilt.
        """
        self.store.close()
        path = self.root / "half.db"
        conn = sqlite3.connect(str(path))
        conn.executescript(
            (ROOT / "storyatom" / "store" / "schema.sql").read_text(encoding="utf-8")
        )
        conn.execute("DROP INDEX nodes_renamed")
        conn.commit()
        conn.close()

        store = Store(path, "proj")
        self.addCleanup(store.close)
        store.write_node(
            cid="cast_ren", type="cast", wave="2", authored_by="cast_agent",
            run="r", fields={"name": "Ren"}, scope=None,
        )
        self.assertIsNotNone(store.node("cast_ren"))

    def test_a_renamed_handle_still_resolves_through_the_partial_index(self) -> None:
        """The index is a partial one, so the row it has to find must be in it."""
        self.write("cast_ren", None, name="Ren")
        self.store.rename("cast_ren", "Wren", author="human:nik", run="r")
        found = self.store.node("cast_ren")
        assert found is not None
        self.assertEqual(found.cid, "cast_wren")

    def test_two_scope_independent_nodes_still_cannot_share_a_cid(self) -> None:
        """`ifnull(scope, '')`, because SQLite reads two NULLs in a UNIQUE index
        as distinct — indexing the raw column would leave most of the graph with
        no uniqueness at all."""
        self.write("cast_ren", None, name="Ren")
        with self.assertRaises(sqlite3.IntegrityError):
            self.store._conn.execute(
                "INSERT INTO nodes (guid, cid, project, run, type, wave, scope,"
                " authored_by, version, is_current, fields, body, locked, stale,"
                " stale_reason, cid_history, created_at)"
                " VALUES ('g2','cast_ren','proj','r','cast','2',NULL,'a',1,1,'{}','',"
                "'[]',0,'','[]','now')"
            )


class TestTheCollisionReporter(ScopeCase):
    """It has to find the shape that already happened, not the one that cannot now."""

    def plant(self) -> Path:
        """The corrupted store, reproduced exactly.

        Two media wrote `scene_0001`; under the old identity the second read as
        version 2 and the first was left `is_current = 0`. Written by hand
        because the fixed store will not produce it any more, which is the point.
        """
        self.write("scene_0001", FEATURE, name="feature one")
        self.write("scene_0001", COMIC, name="comic one")
        self.write("scene_0002", FEATURE, name="feature two")
        self.store.write_node(
            cid="cast_ren", type="cast", wave="2", authored_by="cast_agent",
            run="r", fields={"name": "Ren"}, scope=None,
        )
        with self.store._conn:
            self.store._conn.execute(
                "UPDATE nodes SET is_current = 0 WHERE cid = 'scene_0001' AND scope = ?",
                (FEATURE,),
            )
            self.store._conn.execute(
                "UPDATE nodes SET version = 2 WHERE cid = 'scene_0001' AND scope = ?",
                (COMIC,),
            )
        self.store.close()
        return self.root / "store.db"

    def test_it_finds_the_planted_case_and_names_the_winner(self) -> None:
        found = check_scope_collisions.collisions_in(self.plant())
        self.assertEqual([c.cid for c in found], ["scene_0001"])

        hit = found[0]
        self.assertEqual(hit.project, "proj")
        self.assertEqual([h.where for h in hit.held], [COMIC, FEATURE])
        # Which scope currently wins, and which one it took the handle from.
        self.assertEqual(hit.winner.where, COMIC)
        self.assertEqual([h.where for h in hit.losers], [FEATURE])

        printed = check_scope_collisions.render(found, Path("store.db"))
        self.assertIn("a read returns the comic node", printed)
        self.assertIn("superseded", printed)
        self.assertTrue(printed.isascii(), "the report has to survive a cp1252 console")

    def test_a_clean_store_reports_nothing_and_exits_zero(self) -> None:
        self.write("scene_0001", FEATURE, name="feature one")
        self.write("scene_0002", COMIC, name="comic one")
        self.store.close()
        path = self.root / "store.db"
        self.assertEqual(check_scope_collisions.collisions_in(path), [])
        self.assertEqual(check_scope_collisions.main([str(path)]), 0)

    def test_it_exits_nonzero_on_a_corrupted_store(self) -> None:
        path = self.plant()
        self.assertEqual(check_scope_collisions.main([str(path), "--summary"]), 1)

    def test_it_never_writes_to_the_store_it_reads(self) -> None:
        """Opened `mode=ro`, so a write raises rather than merely not happening."""
        path = self.plant()
        before = path.read_bytes()
        check_scope_collisions.collisions_in(path)
        self.assertEqual(path.read_bytes(), before)


SHORT = "short-film"


class TestWaveSevenPatchesTheRightMedium(ScopeCase):
    """The store learned to refuse and the caller never learned to answer.

    A live three-scope run died here. Comic came through because its frames are
    `frame_page_*`; short-film was the first to mint `frame_scene_*`; and
    feature-length raised `AmbiguousScopeError` on its first wave-7 patch, having
    already written 21 scenes, 689 beats and 497 frames. `_write_nodes` was
    threaded a scope and `_write_patches` was not, so nothing in the suite ever
    patched a frame in a project where two media held its cid.
    """

    def frames(self) -> None:
        """One frame id, minted by two media off their own counters."""
        for scope in (SHORT, FEATURE):
            self.store.write_node(
                cid="frame_scene_0001_0001",
                type="frame",
                wave="6",
                authored_by="frame_agent",
                run="run1",
                fields={"shot": "wide", "scope_written": scope},
                scope=scope,
            )

    def test_a_patch_naming_its_medium_lands_on_that_medium(self) -> None:
        self.frames()
        self.store.patch_field(
            "frame_scene_0001_0001", "position", "at the rail",
            author="blocking_agent", run="run1", kind="write", scope=FEATURE,
        )
        feature = self.store.node("frame_scene_0001_0001", scope=FEATURE)
        short = self.store.node("frame_scene_0001_0001", scope=SHORT)
        self.assertEqual(feature.fields["position"], "at the rail")
        self.assertNotIn(
            "position", short.fields,
            "the short film's frame took a feature's blocking — the exact silent "
            "wrong write the refusal exists to prevent",
        )

    def test_a_patch_that_does_not_say_still_refuses(self) -> None:
        """The store's guard stays. The fix is the caller answering, not the
        store guessing."""
        self.frames()
        with self.assertRaises(AmbiguousScopeError):
            self.store.patch_field(
                "frame_scene_0001_0001", "position", "at the rail",
                author="blocking_agent", run="run1", kind="write",
            )

    def test_the_runner_threads_its_scope_into_the_patch(self) -> None:
        """The regression proper: drive `_write_patches` the way `call_agent`
        does and assert the medium reaches the store."""
        from storyatom.agents.runner import _write_patches
        from storyatom.waves.spec import AGENTS

        self.frames()
        problems: list[str] = []
        written = _write_patches(
            AGENTS["blocking_agent"],
            {"patches": [{
                "cid": "frame_scene_0001_0001",
                "field": "position",
                "value": "upstage of the door",
            }]},
            store=self.store,
            run="run1",
            scope=FEATURE,
            problems=problems,
        )
        self.assertEqual(problems, [], "a well-formed patch reported a problem")
        self.assertEqual(written, ["frame_scene_0001_0001.position"])
        self.assertEqual(
            self.store.node("frame_scene_0001_0001", scope=FEATURE)
                .fields["position"],
            "upstage of the door",
        )
        self.assertNotIn(
            "position",
            self.store.node("frame_scene_0001_0001", scope=SHORT).fields,
        )


if __name__ == "__main__":
    unittest.main()
