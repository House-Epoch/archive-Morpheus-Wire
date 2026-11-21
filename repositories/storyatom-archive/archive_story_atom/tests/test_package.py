"""Wave 8 — what the package layer must never do to what it renders.

Every test here is a refusal. Rehydration is a join at render time, so the store
has to come out the other side byte-identical; an id nothing declares has to
survive the join exactly as the agent typed it, because that visible token is the
only report anyone gets that a node was dropped; and a handle a rename retired has
to keep resolving, because forty stored bodies still say it and none of them will
ever be rewritten.

The longest-match case is the one that is silent when it is wrong. `cast_ren` is a
prefix of `cast_ren_smith`, and a scanner that stops at the first plausible id
renders every mention of Ren Smith as "Ren smith" — in every document the system
ever produces, with nothing to say so. It is asserted here as well as in
`test_canon` because this is the layer that would ship the damage.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom import canon  # noqa: E402
from storyatom.package.rehydrate import (  # noqa: E402
    AUTHORED_MARK,
    DELIVERY,
    build_resolver,
    display_text,
    rehydrate_graph,
    rehydrate_value,
)
from storyatom.package.render import (  # noqa: E402
    GRAPH_JSON,
    MAP_DIR,
    REPORT_MD,
    USAGE_JSON,
    WIKI_MODEL_JSON,
    WIKI_PDF,
    write_graph,
    write_map,
    write_report,
    write_wiki,
)
from storyatom.policy import resolve_policy  # noqa: E402
from storyatom.store import Store  # noqa: E402
from storyatom.wiki.model import build_wiki_model  # noqa: E402

try:  # reportlab is in requirements.txt; the PDF test says so rather than erroring
    import reportlab  # noqa: F401

    HAS_REPORTLAB = True
except ImportError:  # pragma: no cover - environment without the optional wheel
    HAS_REPORTLAB = False

RUN = "r_0007"
HUMAN = "human:nik"

# `write_report` takes the policy as a required keyword, per contract §10: the
# gated-namespace count runs unconditionally and a signature that let a caller
# omit the policy would let it omit the check.
POLICY = resolve_policy("balanced", "full-feature", project="harbour", run=RUN)
STRICT = resolve_policy("strict", "full-feature", project="harbour", run=RUN)


def snapshot(store: Store) -> str:
    """Everything the store holds, as one comparable string."""
    return json.dumps(
        {
            "nodes": [
                [
                    node.guid, node.cid, node.type, node.wave, node.scope,
                    node.authored_by, node.run, node.version, node.fields, node.body,
                    node.locked, node.stale, node.stale_reason, node.cid_history,
                ]
                for node in store.nodes()
            ],
            "edges": [
                [e.id, e.from_cid, e.to_cid, e.type, e.evidence, e.span_from, e.span_to]
                for e in store.edges()
            ],
        },
        ensure_ascii=False,
        sort_keys=True,
    )


class PackageCase(unittest.TestCase):
    """One store and one sandbox per test, both removable afterwards.

    Windows holds a lock on an open SQLite file, so the close is registered
    before the rmtree — a leaked connection fails in teardown rather than in the
    assertion that matters.
    """

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="storyatom-package-"))
        self.store = Store.open(self.dir, "harbour")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(self.store.close)
        self.seed()

    def seed(self) -> None:
        store = self.store
        store.write_node(
            cid="cast_ren", type="cast", wave="2", authored_by="cast_agent", run=RUN,
            fields={"name": "Ren", "station": "harbourmaster's daughter"},
            body="She comes in out of the rain and does not mention it.",
            tags={"wave": "2", "tier": "cast"},
        )
        store.write_node(
            cid="cast_ren_smith", type="cast", wave="2", authored_by="cast_agent", run=RUN,
            fields={"name": "Ren Smith", "station": "ferryman"},
        )
        store.write_node(
            cid="prop_ledger", type="prop", wave="2", authored_by="prop_agent", run=RUN,
            fields={"name": "the ledger", "function": "the harbour's debts, in one hand"},
        )
        store.write_node(
            cid="dlg_0042", type="dlg", wave="2.5", authored_by="dialogue_agent", run=RUN,
            fields={"speaker": "cast_ren", "line": "I never said that.", "mode": "spoken"},
        )
        # dlgx_agent writes the words under `text`, not `line` — two agents, two
        # field names — and it is authored rather than extracted, so it may not
        # render in the same shape as a dlg_.
        store.write_node(
            cid="dlgx_0004", type="dlgx", wave="3.2", authored_by="dlgx_agent", run=RUN,
            fields={
                "speaker": "cast_ren",
                "text": "Then say it again.",
                "chr_id": "chr_0007",
                "mode": "spoken",
                "tier": "balanced",
            },
        )
        # The chrono bullet is the shape the whole pipeline writes in: ids bare in
        # running prose, one of them pointing at a person nobody declared.
        store.write_node(
            cid="chr_0007", type="chr", wave="3", authored_by="chrono_agent", run=RUN,
            fields={"extent": "(r0412-r0428)", "delivers": ["dlg_0042"]},
            body="cast_ren refuses cast_nobody over prop_ledger and delivers dlg_0042 (r0412-r0428)",
        )
        store.write_edge(
            from_cid="chr_0007", to_cid="cast_ren", type="cites",
            authored_by="chrono_agent", run=RUN, span=(412, 428),
        )

    # ---- rehydration ----------------------------------------------------

    def test_unresolved_id_survives_exactly_as_written(self) -> None:
        resolve = build_resolver(self.store)
        self.assertIsNone(resolve("cast_nobody"))

        text = "cast_ren refuses cast_nobody over prop_ledger"
        self.assertEqual(
            canon.rehydrate(text, resolve),
            "Ren refuses cast_nobody over the ledger",
        )

        # And through the whole document, where it is also reported.
        graph = rehydrate_graph(self.store)
        bullet = next(n for n in graph["nodes"] if n["cid"] == "chr_0007")
        self.assertIn("cast_nobody", bullet["rehydrated"]["body"])
        self.assertIn("cast_nobody", graph["unresolved"])

    def test_a_node_with_no_display_text_keeps_its_id(self) -> None:
        """Known but unnamed is not a licence to invent a name from the slug."""
        self.store.write_node(
            cid="thm_ledger_debt", type="thm", wave="3", authored_by="thematic_agent",
            run=RUN, fields={"evidence": "(r0412-r0428)"},
        )
        resolve = build_resolver(self.store)
        self.assertIsNone(resolve("thm_ledger_debt"))
        self.assertEqual(
            canon.rehydrate("thm_ledger_debt rides on prop_ledger", resolve),
            "thm_ledger_debt rides on the ledger",
        )

    def test_renamed_node_still_rehydrates_through_cid_history(self) -> None:
        """Prose written before the rename is never rewritten; the read resolves."""
        self.store.patch_field("cast_ren", "name", "Wren", author=HUMAN, run=RUN)
        new_cid = self.store.rename("cast_ren", "Wren", author=HUMAN, run=RUN)
        self.assertEqual(new_cid, "cast_wren")

        resolve = build_resolver(self.store)
        self.assertEqual(resolve("cast_wren"), "Wren")
        self.assertEqual(resolve("cast_ren"), "Wren")

        # The stored bullet still says `cast_ren`, and it still reads.
        bullet = self.store.node("chr_0007")
        assert bullet is not None
        self.assertIn("cast_ren ", bullet.body)
        self.assertTrue(canon.rehydrate(bullet.body, resolve).startswith("Wren refuses"))

    def test_longest_match_resolves_the_longer_id(self) -> None:
        resolve = build_resolver(self.store)
        self.assertEqual(
            canon.rehydrate("cast_ren met cast_ren_smith at the door", resolve),
            "Ren met Ren Smith at the door",
        )
        # The other order too: a longest-match bug that only shows up when the
        # short id is written second is still a longest-match bug.
        self.assertEqual(
            canon.rehydrate("cast_ren_smith met cast_ren at the door", resolve),
            "Ren Smith met Ren at the door",
        )

    def test_reference_and_delivery_are_different_questions(self) -> None:
        reference = build_resolver(self.store)
        delivery = build_resolver(self.store, mode=DELIVERY)
        summary = "cast_ren refuses him · dlg_0042"

        # A summary refers: the dialogue id stays a pointer.
        self.assertEqual(canon.rehydrate(summary, reference), "Ren refuses him · dlg_0042")
        # A delivery places the line, and entities still resolve to names.
        self.assertEqual(
            canon.rehydrate(summary, delivery),
            "Ren refuses him · I never said that.",
        )

    def test_an_authored_line_is_delivered_and_never_looks_extracted(self) -> None:
        """Two failures at once, and both are silent.

        `dlgx_agent` emits the words under `text` while `dialogue_agent` emits
        them under `line`. A resolver reading only `line` leaves every authored
        line as a bare `dlgx_0004` token in every rendered view — under CREATIVE
        that could be most of the dialogue in the piece.

        And the two may not render the same. Collapse them and a STRICT run can
        no longer be checked by reading whether a namespace that should be empty
        is empty, and a coverage read counts authored lines as source coverage.
        """
        delivery = build_resolver(self.store, mode=DELIVERY)
        rendered = canon.rehydrate("dlg_0042 · dlgx_0004", delivery)

        self.assertIn("Then say it again.", rendered)
        self.assertNotIn("dlgx_0004", rendered)
        # Legible as authored, and the words themselves untouched.
        self.assertIn(f"{AUTHORED_MARK}Then say it again.", rendered)
        self.assertNotIn(f"{AUTHORED_MARK}I never said that.", rendered)

    def test_rehydrate_value_leaves_keys_alone(self) -> None:
        """Two handles can share a display name; rehydrated keys would merge them."""
        resolve = build_resolver(self.store)
        out = rehydrate_value({"cast_ren": ["cast_ren_smith", 3, None]}, resolve)
        self.assertEqual(out, {"cast_ren": ["Ren Smith", 3, None]})

    def test_display_text_is_returned_verbatim(self) -> None:
        self.store.write_node(
            cid="loc_harbour", type="loc", wave="2", authored_by="location_agent",
            run=RUN, fields={"name": "the Harbour  "},
        )
        node = self.store.node("loc_harbour")
        assert node is not None
        self.assertEqual(display_text(node), "the Harbour  ")

    # ---- the graph document ---------------------------------------------

    def test_graph_json_round_trips(self) -> None:
        dest = write_graph(self.store, self.dir)
        self.assertEqual(dest, self.dir / "graph" / "project_graph.json")

        loaded = json.loads(dest.read_text(encoding="utf-8"))
        self.assertEqual(loaded, rehydrate_graph(self.store))
        # Deterministic: the same store renders the same bytes twice.
        self.assertEqual(dest.read_text(encoding="utf-8"), write_graph(self.store, self.dir).read_text(encoding="utf-8"))

        bullet = next(n for n in loaded["nodes"] if n["cid"] == "chr_0007")
        # Verbatim beside the join, not instead of it.
        self.assertEqual(bullet["fields"]["delivers"], ["dlg_0042"])
        self.assertIn("dlg_0042", bullet["body"])
        self.assertIn("I never said that.", bullet["rehydrated"]["body"])
        self.assertEqual(loaded["counts"]["nodes"], len(self.store.nodes()))
        self.assertEqual(loaded["edges"][0]["span_from"], 412)

    def test_a_malformed_id_reaches_the_graph_unrepaired(self) -> None:
        self.store.write_node(
            cid="cast_Ren_42", type="cast", wave="2", authored_by="cast_agent", run=RUN,
            fields={"name": "Ren, again"},
        )
        loaded = json.loads(write_graph(self.store, self.dir).read_text(encoding="utf-8"))
        self.assertIn("cast_Ren_42", [n["cid"] for n in loaded["nodes"]])

    # ---- the views ------------------------------------------------------

    def test_write_map_projects_one_page_per_node(self) -> None:
        written = write_map(self.store, self.dir)
        self.assertEqual(written, len(self.store.nodes()))
        page = (self.dir / MAP_DIR / "cast" / "cast_ren.md").read_text(encoding="utf-8")
        self.assertIn("id: cast_ren", page)
        # The projection is the store's, and it links rather than rehydrates.
        self.assertIn("[[cast_ren]]", (self.dir / MAP_DIR / "chr" / "chr_0007.md").read_text(encoding="utf-8"))

    def test_wiki_model_reads_the_store(self) -> None:
        model = build_wiki_model(self.store)
        headings = [s.get("heading") for s in model["sections"]]
        self.assertIn("Cast (2)", headings)

        cast = next(s for s in model["sections"] if s.get("id") == "cast")
        self.assertEqual([i["title"] for i in cast["items"]], ["Ren", "Ren Smith"])
        self.assertIn("harbourmaster's daughter", json.dumps(cast["items"][0]))

        # Dialogue is delivered — the line, blocked by a speaker resolved to a
        # name — on the speaker's own sheet rather than in a flat list of every
        # line in the project.
        speakers = next(s for s in model["sections"] if s.get("id") == "speakers")
        rows = [
            row
            for item in speakers["items"]
            for row in item.get("dialogue_block") or []
        ]
        [row] = [r for r in rows if r["cid"] == "dlg_0042"]
        self.assertEqual(row["speaker_name"], "Ren")
        self.assertEqual(row["line"], "I never said that.")

        # And a body written in ids reads as English.
        chrono = next(s for s in model["sections"] if s.get("id") == "chr")
        self.assertIn("Ren refuses cast_nobody", json.dumps(chrono["items"]))

    def test_wiki_prints_a_node_no_namespace_owns(self) -> None:
        """Walking the registries alone would leave it off the page entirely."""
        self.store.write_node(
            cid="zzz_something", type="zzz", wave="3", authored_by="lore_agent", run=RUN,
            fields={"name": "the thing nobody minted"},
        )
        model = build_wiki_model(self.store)
        stray = next(s for s in model["sections"] if s.get("id") == "unnamespaced")
        self.assertIn(
            "the thing nobody minted", [i["title"] for i in stray["items"]]
        )

    @unittest.skipUnless(HAS_REPORTLAB, "reportlab is not installed")
    def test_write_wiki_renders_a_pdf(self) -> None:
        dest = write_wiki(self.store, self.dir)
        self.assertEqual(dest, self.dir / "wiki" / "project_wiki.pdf")
        self.assertTrue(dest.read_bytes().startswith(b"%PDF"))
        model = json.loads((self.dir / "wiki" / "wiki_model.json").read_text(encoding="utf-8"))
        self.assertEqual(model["project_id"], "harbour")

    # ---- the report -----------------------------------------------------

    def test_report_prints_what_does_not_line_up(self) -> None:
        (self.dir / "source").mkdir(parents=True, exist_ok=True)
        (self.dir / "source" / "grid.json").write_text(
            json.dumps({"format": "storyatom.grid/v1.5", "row_count": 500, "rows": []}),
            encoding="utf-8",
        )
        (self.dir / USAGE_JSON).write_text(
            json.dumps(
                {
                    "format": "storyatom.usage/v4",
                    "totals": {
                        "calls": 2, "input_tokens": 1000, "output_tokens": 50,
                        "total_tokens": 1050, "cache_hit_tokens": 400,
                        "cache_miss_tokens": 600, "reasoning_tokens": 0,
                        "image_tokens": 0, "input_cost_usd": 0.008,
                        "output_cost_usd": 0.002, "tool_cost_usd": 0.0,
                        "total_cost_usd": 0.01, "currency": "USD",
                        "calls_with_cache_fields": 2, "calls_without_cache_fields": 0,
                    },
                    "by_model": {}, "by_provider": {},
                    "invoice": {"line_count": 3, "grand_total_usd": 0.01, "sku_totals": []},
                }
            ),
            encoding="utf-8",
        )
        dest = write_report(self.store, self.dir, gate=None, policy=POLICY)
        self.assertEqual(dest, self.dir / REPORT_MD)
        text = dest.read_text(encoding="utf-8")

        self.assertIn("# Story Atom Report — harbour", text)
        self.assertIn(GRAPH_JSON, text)
        # The dangling pointer is named, with the node that wrote it.
        self.assertIn("`cast_nobody`", text)
        self.assertIn("`chr_0007`", text)
        # Coverage is read out of the extents, not counted.
        self.assertIn("17 of 500 rows claimed", text)
        self.assertIn("r0001", text)
        self.assertIn("r0429", text)
        self.assertIn("Usage & cost", text)
        self.assertIn("no gate report was supplied", text)

    def test_report_says_when_coverage_could_not_be_measured(self) -> None:
        text = write_report(self.store, self.dir, gate=None, policy=POLICY).read_text(encoding="utf-8")
        # Silence would read exactly like complete coverage.
        self.assertIn("not measured", text)

    def test_report_renders_a_gate_report_as_supplied(self) -> None:
        @dataclass
        class Finding:
            kind: str
            says: str

        @dataclass
        class FakeGateReport:
            wave: str
            findings: list

        gate = FakeGateReport(
            wave="3.5",
            findings=[Finding(kind="mis_tiered_cast", says="xtr_ferryman speaks at dlg_0042")],
        )
        text = write_report(self.store, self.dir, gate=gate, policy=POLICY).read_text(encoding="utf-8")
        self.assertIn("## Gate report", text)
        self.assertIn("mis_tiered_cast", text)
        self.assertIn("xtr_ferryman speaks at dlg_0042", text)

    def test_report_marks_stale_nodes_and_locked_fields(self) -> None:
        self.store.lock("cast_ren", "name", author=HUMAN, run=RUN)
        self.store.flag_stale([("chr_0007", "cast_ren changed under it")], author=HUMAN, run=RUN)
        text = write_report(self.store, self.dir, gate=None, policy=POLICY).read_text(encoding="utf-8")
        self.assertIn("cast_ren changed under it", text)
        self.assertIn("`cast_ren`.name", text)

    # ---- the count that is not optional and not gate-shaped -------------

    def test_report_prints_the_gated_count_with_no_gate_report(self) -> None:
        """§10: the check runs every time, and it prints even when it is zero.

        The seed carries a `dlgx_` node. Under STRICT `dlgx_agent` is never
        dispatched, so that row is proof a wave which should never have run, ran —
        and it has to be readable without anybody opening a gate.
        """
        text = write_report(self.store, self.dir, gate=None, policy=STRICT).read_text(
            encoding="utf-8"
        )
        self.assertIn("## Gated namespaces", text)
        self.assertIn("`dlgx_`", text)
        self.assertIn("Nodes minted in a gated namespace: **1**", text)
        self.assertIn("dlgx_0004", text)

    def test_report_prints_the_gated_section_when_nothing_is_gated(self) -> None:
        """Zero included. A section that only appears when it is non-zero is
        indistinguishable from a check that never ran."""
        text = write_report(self.store, self.dir, gate=None, policy=POLICY).read_text(
            encoding="utf-8"
        )
        self.assertIn("## Gated namespaces", text)
        self.assertIn("Nothing is gated at balanced", text)

    def test_report_cannot_be_written_without_a_policy(self) -> None:
        """The signature is the enforcement: no policy, no report."""
        with self.assertRaises(TypeError):
            write_report(self.store, self.dir, gate=None)  # type: ignore[call-arg]

    def test_the_gated_read_never_touches_the_rows_it_reports(self) -> None:
        before = snapshot(self.store)
        write_report(self.store, self.dir, gate=None, policy=STRICT)
        self.assertEqual(snapshot(self.store), before)
        node = self.store.node("dlgx_0004")
        assert node is not None
        self.assertFalse(node.stale)
        self.assertEqual(node.fields["text"], "Then say it again.")

    # ---- the refusal that carries the module ----------------------------

    def test_rendering_does_not_mutate_the_store(self) -> None:
        before = snapshot(self.store)
        patches = len(self.store.patches_for("chr_0007"))

        build_resolver(self.store)
        build_resolver(self.store, mode=DELIVERY)
        rehydrate_graph(self.store)
        write_graph(self.store, self.dir)
        write_map(self.store, self.dir)
        build_wiki_model(self.store)
        if HAS_REPORTLAB:
            write_wiki(self.store, self.dir)
        write_report(self.store, self.dir, gate=None, policy=POLICY)

        self.assertEqual(snapshot(self.store), before)
        self.assertEqual(len(self.store.patches_for("chr_0007")), patches)
        # Named directly as well, because this is the whole rule: the store keeps
        # pointers and the views resolve them.
        bullet = self.store.node("chr_0007")
        assert bullet is not None
        self.assertIn("dlg_0042", bullet.body)
        self.assertNotIn("I never said that.", bullet.body)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
