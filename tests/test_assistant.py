"""The assistant — contract §9. The four tools, the proposal, and the gate report.

Six properties, and each of them is the thing its module exists for rather than a
smoke test of its plumbing.

**Structured resolution beats text.** `search` returns the one node a typed query
has a definite answer for; `grep` for the same word returns several plausible
ones. An assistant that greps first is guessing where it could have known, and a
guess that returns three plausible hits looks exactly like an answer — so the
test asserts both halves, not just that `search` works.

**`edit` refuses a bundle.** The one-field rule is enforced in the signature, so
a list of names and a comma-joined string are both refused. Four fields is four
reversible rows, and bundling buys one call with somebody's ability to undo half
of it.

**A proposal shows and does not apply.** The deliberately ambiguous request is
the design's own — *"the harbour is too warm"* — which resolves honestly to a
`loc_` description, a `vis_` palette and an `aes_` register. The test asserts the
alternatives survive **and** that the store is byte-identical afterwards, because
a proposal that quietly wrote the reading it liked would pass the first assertion
alone.

**A lock survives a re-run.** Patch a node, re-run its wave, and a naive pipeline
overwrites the edit. That single failure would make conversational editing
worthless, so `apply` locking what it wrote is asserted against an actual re-run
that tries to write the old value back.

**The gate report finds planted faults** — a dangling reference, an unclaimed
stretch of source that carries text, and an `xtr_` that `dialogue_agent` found a
line for.

**And it carries no number.** The named failure of this report is pedantry, and
the fix everyone reaches for is a severity int and a sort. The last test reads
the dataclass annotations directly, so adding one fails here rather than in a
review.
"""

from __future__ import annotations

import dataclasses
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.assistant import (  # noqa: E402
    UNRESOLVED,
    AssistantSDK,
    Finding,
    GateReport,
    gate_report,
)
from storyatom.assistant.gate_report import (  # noqa: E402
    COORDINATE_COLLISION,
    DANGLING_REFERENCE,
    MIS_TIERED_CAST,
    REGISTER_CONFLICT,
    UNCLAIMED_SOURCE,
)
from storyatom.intake.grid import ROW_WIDTH, Grid, Row  # noqa: E402
from storyatom.policy import resolve_policy  # noqa: E402
from storyatom.store import Store, dangling  # noqa: E402

HUMAN = "human:nik"
RUN = "r_0001"

# Rows 1-20 and 31-40 carry text; 21-30 are blank. chr_0001 claims r0001-r0020,
# so the unclaimed stretch is r0021-r0040 and only half of it is worth reporting:
# a run of blank rows claims nothing because there is nothing in it to draw.
TEXT_ROWS = set(range(1, 21)) | set(range(31, 41))


def build_grid() -> Grid:
    rows = [
        Row(
            r=r,
            indent=0,
            text=(f"row {r} of the harbour manuscript" if r in TEXT_ROWS else "").ljust(ROW_WIDTH),
            file="manuscript.txt",
        )
        for r in range(1, 41)
    ]
    return Grid(rows=rows, assets=[], files=["manuscript.txt"])


class AssistantCase(unittest.TestCase):
    """One store per test, in a temp dir that has to be removable afterwards.

    Windows keeps a lock on an open SQLite file, so the close is registered
    before the rmtree.
    """

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="storyatom-assistant-"))
        self.store = Store.open(self.dir, "proj")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(self.store.close)
        self.grid = build_grid()
        self.policy = resolve_policy("balanced", "short-film", project="proj", run=RUN)
        self.sdk = AssistantSDK(self.store, grid=self.grid, run=RUN)
        self.plant()

    def write(self, cid: str, wave: str, authored_by: str, **kw: object) -> None:
        self.store.write_node(
            cid=cid,
            type=cid.split("_")[0],
            wave=wave,
            authored_by=authored_by,
            run=RUN,
            fields=kw.pop("fields", {}),  # type: ignore[arg-type]
            body=kw.pop("body", ""),      # type: ignore[arg-type]
        )

    def plant(self) -> None:
        """A miniature graph with one of everything the gate hunts read."""
        self.write(
            "aes_main", "1", "aesthetic_agent",
            fields={
                "register": "a coastal noir over the harbour, all fog and municipal green",
                "restraint": "refuses saturation",
            },
        )
        self.write(
            "vis_main", "1", "visuals_agent",
            fields={
                "palette": {"ground": "a cold green-grey, like harbour water under cloud"},
                "contrast": "heavily saturated signal reds against the dark",
            },
        )
        self.write(
            "cast_ren", "2", "cast_agent",
            fields={"age": "late twenties", "station": "harbourmaster's daughter"},
            body="She comes in out of the rain.",
        )
        self.write(
            "loc_harbour", "2", "location_agent",
            fields={"name": "the Harbour", "description": "warm lamps along the quay"},
            body="The harbour smells of tar and diesel.",
        )
        # An extra with a line in passing. This is the expected shape, not a
        # finding — the tier exists for a body that speaks without the story
        # turning on it being them.
        self.write("xtr_ferryman", "2", "cast_agent", fields={"appearance": "oilskin, unnamed"})
        self.write(
            "dlg_0007", "2.5", "dialogue_agent",
            fields={
                "speaker": "xtr_ferryman",
                "line": "Not tonight.",
                "mode": "quoted",
                "extent": "(r0005)",
            },
        )
        # A crowd handed words, which is the mis-tiering the gate report is the
        # only place to see. A mass has no mouth to put a quotation in.
        self.write("crd_quay", "2", "cast_agent", fields={"label": "the quay at morning"})
        self.write(
            "dlg_0008", "2.5", "dialogue_agent",
            fields={
                "speaker": "crd_quay",
                "line": "Hold her off!",
                "mode": "quoted",
                "extent": "(r0006)",
            },
        )
        # The same crowd as the speaker of an implied line, which is legal: the
        # source says the quay answered and never says what it said.
        self.write(
            "dlg_0009", "2.5", "dialogue_agent",
            fields={
                "speaker": "crd_quay",
                "line": "The whole quay answered her at once.",
                "mode": "implied",
                "extent": "(r0007)",
            },
        )
        self.write("lane_1", "3", "chrono_agent", fields={"name": "the harbour week"})
        self.write(
            "chr_0001", "3", "chrono_agent",
            fields={
                "lane": "lane_1",
                "line": "cast_ren brings the skiff in ahead of the squall",
                "extent": "(r0001-r0020)",
            },
        )
        # thm_ rides on a prop nobody declared — the permanent wave-2 omission.
        self.write(
            "thm_ledger_debt", "3", "thematic_agent",
            fields={"rides_on": "prop_missing_ledger", "reading": "debt is a thing kept in a book"},
        )
        self.write(
            "state_ren_oilskin", "3.5", "states_agent",
            fields={"cause": "chr_0001", "garment": "oilskin"},
        )
        self.store.write_edge(
            from_cid="state_ren_oilskin", to_cid="cast_ren", type="belongs_to",
            authored_by="states_agent", run=RUN,
        )

    # -- helpers ---------------------------------------------------------

    def audit(self) -> list[tuple[str, str, str]]:
        """Every patches row in the project, as a comparable snapshot."""
        rows = []
        for node in self.store.nodes():
            rows.extend(
                (patch.node_cid, patch.field, patch.kind)
                for patch in self.store.patches_for(node.cid)
            )
        return sorted(rows)


class Search(AssistantCase):
    def test_search_resolves_where_grep_would_only_guess(self) -> None:
        """The typed query has one answer; the text query has four plausible ones."""
        self.assertEqual([n.cid for n in self.sdk.search(type="loc")], ["loc_harbour"])

        guesses = {hit.cid for hit in self.sdk.grep("harbour", source=False)}
        self.assertIn("loc_harbour", guesses)
        self.assertGreater(
            len(guesses), 1,
            "grep is supposed to be fuzzy — if it resolved as cleanly as search "
            "there would be no reason to try search first",
        )

    def test_membership_is_structural_not_textual(self) -> None:
        members = {node.cid for node in self.sdk.search(member_of="cast_ren")}
        # The owned child by construction, and the event whose field carries the id.
        self.assertIn("state_ren_oilskin", members)
        self.assertIn("chr_0001", members)
        self.assertNotIn("cast_ren", members)

    def test_a_retired_handle_still_resolves(self) -> None:
        self.store.rename("cast_ren", "Wren", author=HUMAN, run=RUN)
        found = self.sdk.search(cid="cast_ren")
        self.assertEqual([node.cid for node in found], ["cast_wren"])

    def test_grep_over_the_source_returns_a_coordinate(self) -> None:
        hits = [hit for hit in self.sdk.grep("manuscript", bodies=False, fields=False)]
        self.assertTrue(hits)
        first = hits[0]
        self.assertIsNotNone(first.span)
        assert first.span is not None
        self.assertEqual(first.span.r_from, 1)
        self.assertEqual(self.grid.text_at(first.span), "manuscript")


class Edit(AssistantCase):
    def test_edit_writes_one_field_and_returns_its_row(self) -> None:
        patch = self.sdk.edit("cast_ren", "station", "harbour clerk")
        self.assertEqual(patch.field, "station")
        self.assertEqual(patch.after, "harbour clerk")
        node = self.store.node("cast_ren")
        assert node is not None
        self.assertEqual(node.fields["station"], "harbour clerk")

    def test_edit_refuses_a_list_of_fields(self) -> None:
        with self.assertRaises(TypeError):
            self.sdk.edit("cast_ren", ["age", "station"], "x")  # type: ignore[arg-type]

    def test_edit_refuses_a_comma_joined_bundle(self) -> None:
        with self.assertRaises(ValueError):
            self.sdk.edit("cast_ren", "age,station", "x")

    def test_edit_mints_nothing(self) -> None:
        with self.assertRaises(KeyError):
            self.sdk.edit("cast_nobody", "age", "late thirties")
        self.assertIsNone(self.store.node("cast_nobody"))


class Propose(AssistantCase):
    AMBIGUOUS = "the harbour is too warm"

    def test_an_ambiguous_request_keeps_every_other_reading(self) -> None:
        proposal = self.sdk.propose(self.AMBIGUOUS)

        recommended = {patch.cid for patch in proposal.patches}
        self.assertEqual(recommended, {"loc_harbour"})

        others = {patch.cid for patch in proposal.alternatives}
        self.assertIn("vis_main", others)
        self.assertIn("aes_main", others)
        self.assertIn("recommended", proposal.recommendation.lower())

    def test_a_proposal_states_no_value_it_was_not_given(self) -> None:
        proposal = self.sdk.propose(self.AMBIGUOUS)
        self.assertTrue(proposal.patches)
        self.assertTrue(all(patch.after is UNRESOLVED for patch in proposal.patches))

    def test_a_proposal_writes_nothing(self) -> None:
        before = self.audit()
        versions = {node.cid: node.version for node in self.store.nodes()}
        self.sdk.propose(self.AMBIGUOUS)
        self.sdk.propose("cast_ren", field="age", after="late thirties")
        self.assertEqual(self.audit(), before)
        self.assertEqual({node.cid: node.version for node in self.store.nodes()}, versions)

    def test_an_unresolved_value_cannot_be_applied(self) -> None:
        proposal = self.sdk.propose(self.AMBIGUOUS)
        with self.assertRaises(ValueError):
            self.sdk.apply(proposal, approved_by="nik")
        self.assertEqual(self.store.node("loc_harbour").version, 1)  # type: ignore[union-attr]

    def test_an_id_the_store_does_not_have_asks_for_a_re_run(self) -> None:
        proposal = self.sdk.propose("cast_ferryman should be older")
        self.assertIn("cast_ferryman", proposal.recommendation)
        self.assertIn("cast_agent", proposal.recommendation)
        self.assertIsNone(self.store.node("cast_ferryman"))

    def test_the_blast_radius_is_computed_before_anything_is_touched(self) -> None:
        proposal = self.sdk.propose("cast_ren", field="age", after="late thirties")
        reached = {impact.cid for impact in proposal.blast_radius}
        self.assertIn("state_ren_oilskin", reached)


class Apply(AssistantCase):
    def approve(self) -> None:
        proposal = self.sdk.propose("cast_ren", field="age", after="late thirties")
        self.assertEqual([p.cid for p in proposal.patches], ["cast_ren"])
        self.written = self.sdk.apply(proposal, approved_by="nik")

    def rerun(self) -> None:
        """cast_agent runs again and writes exactly what it wrote the first time."""
        self.store.write_node(
            cid="cast_ren", type="cast", wave="2", authored_by="cast_agent", run="r_0002",
            fields={"age": "late twenties", "station": "harbour clerk"},
            body="She comes in out of the rain.",
        )

    def test_apply_writes_the_recommended_reading_and_locks_it(self) -> None:
        self.approve()
        node = self.store.node("cast_ren")
        assert node is not None
        self.assertEqual(node.fields["age"], "late thirties")
        self.assertIn("age", node.locked)
        self.assertEqual({row.kind for row in self.written}, {"edit", "lock"})

    def test_a_rerun_cannot_overwrite_what_apply_locked(self) -> None:
        self.approve()
        self.rerun()
        node = self.store.node("cast_ren")
        assert node is not None
        self.assertEqual(node.fields["age"], "late thirties")
        self.assertEqual(node.fields["station"], "harbour clerk")
        self.assertEqual(node.version, 2)

    def test_apply_marks_dependents_stale_rather_than_re_running_them(self) -> None:
        self.approve()
        dependent = self.store.node("state_ren_oilskin")
        assert dependent is not None
        self.assertTrue(dependent.stale)
        self.assertEqual(dependent.version, 1, "marked, never cascaded")

    def test_apply_never_writes_an_alternative(self) -> None:
        proposal = self.sdk.propose("cast_ren", field="age", after="late thirties")
        self.assertTrue(proposal.alternatives)
        self.sdk.apply(proposal, approved_by="nik")
        for other in proposal.alternatives:
            node = self.store.node(other.cid)
            assert node is not None
            self.assertNotIn(other.field, node.locked)


class Gate(AssistantCase):
    def setUp(self) -> None:
        super().setUp()
        self.report = gate_report(self.store, self.grid, policy=self.policy)

    def of_kind(self, kind: str) -> list[Finding]:
        return [finding for finding in self.report.findings if finding.kind == kind]

    def test_it_finds_the_planted_dangling_reference(self) -> None:
        found = self.of_kind(DANGLING_REFERENCE)
        self.assertEqual([f.cids[0] for f in found], ["prop_missing_ledger"])
        self.assertIn("prop_agent", found[0].detail)

    def test_it_finds_the_planted_unclaimed_rows_and_ignores_the_blank_ones(self) -> None:
        found = self.of_kind(UNCLAIMED_SOURCE)
        self.assertEqual(len(found), 1)
        span = found[0].spans[0]
        self.assertEqual((span.r_from, span.r_to), (31, 40))

    def test_it_finds_the_crowd_that_dialogue_agent_gave_words_to(self) -> None:
        found = self.of_kind(MIS_TIERED_CAST)
        self.assertEqual([f.cids[0] for f in found], ["crd_quay"])
        self.assertIn("dlg_0008.speaker", found[0].detail)
        self.assertIn("cast_agent", found[0].detail)

    def test_an_extra_with_a_line_is_not_a_finding(self) -> None:
        """The tier is what it costs, not whether they have a mouth.

        `xtr_` is the expected home for a body that speaks in passing. Reading
        every one as mis-tiered buried the finding that matters — a source full
        of speaking bodies and an empty `xtr_` tier — under the ones that do not.
        """
        reported = {cid for f in self.of_kind(MIS_TIERED_CAST) for cid in f.cids}
        self.assertNotIn("xtr_ferryman", reported)

    def test_a_crowd_speaking_an_implied_line_is_not_a_finding(self) -> None:
        """A mass may answer. It may not be handed a quotation."""
        found = self.of_kind(MIS_TIERED_CAST)
        self.assertEqual(len(found), 1)
        self.assertNotIn("dlg_0009", found[0].detail)

    def test_it_finds_the_register_conflict_and_quotes_both_sides(self) -> None:
        found = self.of_kind(REGISTER_CONFLICT)
        self.assertTrue(found)
        self.assertIn("refuses saturation", found[0].detail)
        self.assertIn("saturated", found[0].detail)

    def test_a_hunt_whose_other_half_never_ran_says_so(self) -> None:
        """An empty registry is not an agreement, and the report must not read as one."""
        self.assertTrue(any("narrative_agent" in reason for reason in self.report.not_run))

    def test_a_claim_overlapping_the_index_is_not_a_collision(self) -> None:
        """dlg_0007 sits inside chr_0001's extent, so nothing disagrees about it.

        The boundary-off-by-a-row case is the named noise this hunt has to refuse,
        so an overlap of any size is silence rather than a finding.
        """
        self.assertEqual(self.of_kind(COORDINATE_COLLISION), [])

    def test_the_report_renders(self) -> None:
        rendered = self.report.render()
        self.assertIn("prop_missing_ledger", rendered)
        self.assertIn("crd_quay", rendered)

    def test_an_id_that_names_a_place_nobody_declared_reaches_this_hunt(self) -> None:
        """The pointer written INSIDE an identity, which no scan can reach.

        `subloc_sunroot_shelf` says *the shelf belonging to `loc_sunroot`*, and
        `loc_sunroot` is in no edge, no field and no body — so `dangling` finds
        nothing and the gate would have carried no row at all.
        """
        self.write("subloc_sunroot_shelf", "2", "location_agent",
                   fields={"name": "the sunroot shelf"})

        self.assertNotIn("loc_sunroot", {hit.cid for hit in dangling(self.store)})

        report = gate_report(self.store, self.grid, policy=self.policy)
        found = [f for f in report.findings
                 if f.kind == DANGLING_REFERENCE and f.cids[0] == "loc_sunroot"]
        self.assertEqual(len(found), 1)
        self.assertIn("subloc_sunroot_shelf (owner segment of its own id)",
                      found[0].detail)
        self.assertIn("location_agent", found[0].detail)

    def test_a_sub_location_that_names_its_place_carries_no_row(self) -> None:
        self.write("subloc_harbour_office", "2", "location_agent",
                   fields={"name": "the harbour office"})

        report = gate_report(self.store, self.grid, policy=self.policy)
        self.assertEqual(
            [f for f in report.findings
             if f.kind == DANGLING_REFERENCE and f.cids[0].startswith("loc_")],
            [],
        )


class NoScore(unittest.TestCase):
    """The report is not scored, ranked or thresholded, and this is where that holds.

    The next person to touch `gate_report` will want to add `severity: int` and
    sort by it — four hundred trivial mismatches is a real problem and a number
    looks like the fix. It is not: a count is not a quality signal, and a rank
    invites a reader to stop partway down a list whose tail was never ordered by
    anything real. The filter is the directive, which is why `Finding` carries one
    as prose.
    """

    BANNED = frozenset({
        "score", "severity", "priority", "rank", "ranking", "weight",
        "confidence", "count", "level", "importance",
    })

    def annotations(self, cls: type) -> list[tuple[str, str]]:
        return [(f.name, str(f.type)) for f in dataclasses.fields(cls)]

    def test_no_finding_or_report_field_is_numeric(self) -> None:
        for cls in (Finding, GateReport):
            for name, annotation in self.annotations(cls):
                tokens = set(re.findall(r"[A-Za-z_]+", annotation))
                self.assertNotIn("int", tokens, f"{cls.__name__}.{name} is numeric")
                self.assertNotIn("float", tokens, f"{cls.__name__}.{name} is numeric")

    def test_no_field_is_named_after_a_ranking(self) -> None:
        for cls in (Finding, GateReport):
            for name, _ in self.annotations(cls):
                self.assertNotIn(name.lower(), self.BANNED, f"{cls.__name__}.{name}")

    def test_the_directive_is_the_filter(self) -> None:
        """Every finding carries the sentence a severity column would have replaced."""
        self.assertIn("directive", [f.name for f in dataclasses.fields(Finding)])


if __name__ == "__main__":
    unittest.main()
