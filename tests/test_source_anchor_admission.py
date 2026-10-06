import asyncio
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from storyatom.agents.runner import _write_nodes
from storyatom.contracts import ContractError, digest
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.intake.source_anchor import FORMAT, resolve_source_quote
from storyatom.waves.spec import AGENTS


class SourceAnchorAdmission(unittest.TestCase):
    def grid(self, text, filename="source.md"):
        return Grid(rows=reflow(text, filename), files=[filename]).to_dict()

    def resolve(self, quote, grid, **extra):
        return resolve_source_quote({"cid": "cho_0001", "source_quote": quote, **extra}, grid,
                                    expected_grid_digest=digest(grid))

    def test_wrap_unicode_crlf_and_exact_character_mapping(self):
        text = "  " + "Mara waited beside the door. " * 2 + "Zoë opened it.\r\nHe followed."
        grid = self.grid(text)
        node = self.resolve("door. Zoë opened it.\nHe followed.", grid)
        self.assertEqual(node["extent"], [1, 3])
        self.assertEqual(node["source_anchor_receipt"]["format"], FORMAT)
        self.assertEqual(node["source_anchor_receipt"]["source_grid_digest"], digest(grid))
        self.assertEqual(node["source_anchor_receipt"]["grid_span"], "(r0001c55-r0003c12)")

    def test_ambiguity_missing_overlapping_and_lexical_changes_fail_closed(self):
        for quote, text, code in [
            ("Wait.", "Wait.\nWait.", "SOURCE_ANCHOR_AMBIGUOUS"),
            ("aaa", "aaaa", "SOURCE_ANCHOR_AMBIGUOUS"),
            ("wait.", "Wait.", "SOURCE_ANCHOR_NOT_FOUND"),
            ("Wait!", "Wait.", "SOURCE_ANCHOR_NOT_FOUND"),
            (" \n ", "Wait.", "SOURCE_ANCHOR_INVALID"),
        ]:
            with self.subTest(quote=quote, code=code), self.assertRaisesRegex(ContractError, code):
                self.resolve(quote, self.grid(text))

    def test_quotes_never_cross_file_boundaries_or_choose_between_files(self):
        grid = Grid(rows=reflow("Mara left.", "a.md") + reflow("He followed.", "b.md", start_row=2),
                    files=["a.md", "b.md"]).to_dict()
        with self.assertRaisesRegex(ContractError, "SOURCE_ANCHOR_NOT_FOUND"):
            self.resolve("Mara left. He followed.", grid)
        grid["rows"][1]["text"] = grid["rows"][0]["text"]
        with self.assertRaisesRegex(ContractError, "SOURCE_ANCHOR_AMBIGUOUS"):
            self.resolve("Mara left.", grid)

    def test_adjacent_files_with_duplicate_names_require_instance_identity(self):
        grid = Grid(rows=reflow("Mara left.", "source.md")
                    + reflow("He followed.", "source.md", start_row=2),
                    files=["source.md", "source.md"]).to_dict()
        with self.assertRaisesRegex(ContractError, "SOURCE_ANCHOR_GRID_AMBIGUOUS"):
            self.resolve("Mara left. He followed.", grid)

    def test_stale_grid_and_model_supplied_coordinates_are_refused(self):
        grid = self.grid("Mara left.")
        original_digest = digest(grid)
        changed = deepcopy(grid)
        changed["rows"][0]["text"] = "Mara stayed.".ljust(72)
        with self.assertRaisesRegex(ContractError, "SOURCE_ANCHOR_GRID_CHANGED"):
            resolve_source_quote({"cid": "cho_0001", "source_quote": "Mara stayed."}, changed,
                                 expected_grid_digest=original_digest)
        for extra in ({"extent": [1, 1]}, {"extent": [9000, 9001]}, {"source_anchor_receipt": {}}):
            with self.subTest(extra=extra), self.assertRaisesRegex(ContractError, "SOURCE_ANCHOR_CONFLICT"):
                self.resolve("Mara left.", grid, **extra)

    def test_persisted_receipt_rejects_wrong_grid_or_tampered_coordinates(self):
        from types import SimpleNamespace
        from storyatom.contracts.production_authoring import _check_source
        grid = self.grid("Mara left.\nHe followed.")
        node = self.resolve("Mara left.", grid)
        _check_source([SimpleNamespace(cid="cho_0001", fields=node)], "Mara left.\nHe followed.", grid)
        tampered = deepcopy(node)
        tampered["extent"] = [2, 2]
        with self.assertRaisesRegex(ContractError, "SOURCE_ANCHOR_CONFLICT"):
            _check_source([SimpleNamespace(cid="cho_0001", fields=tampered)], "source", grid)
        wrong = deepcopy(grid)
        wrong["rows"][1]["text"] = "He stayed.".ljust(72)
        with self.assertRaisesRegex(ContractError, "SOURCE_ANCHOR_GRID_CHANGED"):
            _check_source([SimpleNamespace(cid="cho_0001", fields=node)], "source", wrong)
        for fields in ({"source_quote": "Mara left."}, {"source_anchor_receipt": node["source_anchor_receipt"]}):
            for missing_grid in (None, {}):
                with self.subTest(fields=fields, grid=missing_grid), self.assertRaisesRegex(ContractError, "SOURCE_GRID_REQUIRED"):
                    _check_source([SimpleNamespace(cid="cho_0001", fields=fields)], "source", missing_grid)

    def test_source_quote_admission_persists_audit_without_mutating_paid_envelope(self):
        from storyatom.store.db import Store
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "source").mkdir()
            grid = self.grid("Mara opens the door.")
            (root / "source/grid.json").write_text(json.dumps(grid), encoding="utf-8")
            node = {"cid": "cho_0001", "attested": "stated", "source_quote": "Mara opens the door."}
            raw = {"nodes": [node], "edges": []}
            before = deepcopy(raw)
            with Store(root / "store.db", "story") as store:
                problems = []
                written, _ = _write_nodes(AGENTS["choreography_agent"], raw, store=store, run="test", scope=None,
                    freedom=None, problems=problems, advisories=[], expected_source_grid_digest=digest(grid),
                    source_anchor_contract=FORMAT)
                self.assertEqual(problems, [])
                self.assertEqual(written, ["cho_0001"])
                self.assertEqual(raw, before)
                saved = store.node("cho_0001").fields
                self.assertEqual(saved["extent"], [1, 1])
                self.assertEqual(saved["source_anchor_receipt"]["grid_span"], "(r0001c01-r0001c20)")
                # A new request cannot omit its anchor and smuggle an arbitrary
                # extent through the compatible historical-reader path.
                problems = []
                _write_nodes(AGENTS["choreography_agent"], {"nodes": [{"cid": "cho_0002", "attested": "stated", "extent": [1, 1]}]},
                    store=store, run="test", scope=None, freedom=None, problems=problems, advisories=[],
                    expected_source_grid_digest=digest(grid), source_anchor_contract=FORMAT)
                self.assertIsNone(store.node("cho_0002"))
                self.assertTrue(any("SOURCE_ANCHOR_CONFLICT" in p for p in problems))
                for attested in (None, "bogus", {}, [], True):
                    with self.subTest(attested=attested):
                        problems = []
                        _write_nodes(AGENTS["choreography_agent"], {"nodes": [{"cid": "cho_0003", "attested": attested, "extent": [1, 1]}]},
                            store=store, run="test", scope=None, freedom=None, problems=problems, advisories=[],
                            expected_source_grid_digest=digest(grid), source_anchor_contract=FORMAT)
                        self.assertIsNone(store.node("cho_0003"))
                        self.assertTrue(any("SOURCE_ANCHOR_INVALID" in p for p in problems))

    def test_request_digest_and_contract_flow_through_provider_call(self):
        from storyatom.agents.runner import call_agent
        from storyatom.context.assembly import build
        from storyatom.policy import resolve_policy
        from storyatom.store.db import Store
        from tests.test_wave_runner import FakeClient
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "source").mkdir()
            grid_data = self.grid("Mara opens the door.")
            (root / "source/grid.json").write_text(json.dumps(grid_data), encoding="utf-8")
            paid = '{ "nodes": [{"cid":"cho_0001","attested":"stated","source_quote":"Mara opens the door."}], "edges": [] }'
            client = FakeClient(lambda n, user: paid)
            with Store(root / "store.db", "story") as store:
                payload = build(store=store, grid=Grid.from_dict(grid_data), agent=AGENTS["choreography_agent"],
                    policy=resolve_policy("balanced", "full-feature", project="story", run="run1"),
                    role_prompt="Choreography.", output_mandate="Quote source evidence.", role_anchor="", registries=[])
                self.assertEqual(payload.source_grid_digest, digest(grid_data))
                self.assertIn(payload.source_grid_digest, payload.user)
                self.assertEqual(payload.source_anchor_contract, FORMAT)
                result = asyncio.run(call_agent(spec=AGENTS["choreography_agent"], payload=payload,
                    client=client, store=store, run="run1"))
                self.assertEqual(result.problems, [])
                self.assertEqual(result.text, paid)
                self.assertEqual(result.raw, json.loads(paid))
                self.assertEqual(store.node("cho_0001").fields["source_anchor_receipt"]["source_grid_digest"],
                                 payload.source_grid_digest)


class DialogueReadingOrderAnchors(unittest.TestCase):
    """Repeated short lines ("Yes.") are anchored by source order, not refused.

    Live failure 2026-10-06: 7 of 224 dialogue records quoted lines that occur
    more than once in the novel; each was refused as ambiguous, the refusals
    were blocking, and the whole outline stopped at wave 2.5.
    """

    TEXT = ('"May I sit?" Mei asked.\n"You may."\nThey played a while.\n'
            '"Is it late?" she asked.\n"Yes."\n"May I go?"\n"You may."\n"Yes."')

    def grid(self):
        return Grid(rows=reflow(self.TEXT, "source.md"), files=["source.md"]).to_dict()

    def write(self, nodes, agent="dialogue_agent"):
        from storyatom.store.db import Store
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / "source").mkdir()
        grid = self.grid()
        (root / "source/grid.json").write_text(json.dumps(grid), encoding="utf-8")
        store = Store(root / "store.db", "story")
        self.addCleanup(store.close)
        problems = []
        written, _ = _write_nodes(AGENTS[agent], {"nodes": nodes, "edges": []}, store=store, run="t",
                                  scope=None, freedom=None, problems=problems, advisories=[],
                                  expected_source_grid_digest=digest(grid),
                                  source_anchor_contract=FORMAT)
        return store, grid, written, problems

    def line(self, cid, quote, line=None):
        return {"cid": cid, "line": line or quote.strip('"'), "source_quote": quote, "mode": "quoted"}

    def nodes(self):
        return [self.line("dlg_0001", '"May I sit?"'), self.line("dlg_0002", '"You may."'),
                self.line("dlg_0003", '"Is it late?"'), self.line("dlg_0004", '"Yes."'),
                self.line("dlg_0005", '"May I go?"'), self.line("dlg_0006", '"You may."'),
                self.line("dlg_0007", '"Yes."')]

    def test_repeated_lines_resolve_to_their_next_occurrence_in_reading_order(self):
        store, _, written, problems = self.write(self.nodes())
        self.assertEqual(problems, [])
        self.assertEqual(len(written), 7)
        rows = {cid: store.node(cid).fields["extent"][0] for cid in written}
        self.assertEqual([rows[f"dlg_{n:04d}"] for n in range(1, 8)], [1, 2, 4, 5, 6, 7, 8])
        self.assertEqual(store.node("dlg_0002").fields["source_anchor_receipt"]["occurrence"], 1)
        self.assertEqual(store.node("dlg_0006").fields["source_anchor_receipt"]["occurrence"], 2)
        self.assertNotIn("occurrence", store.node("dlg_0001").fields["source_anchor_receipt"])

    def test_disambiguated_anchor_survives_downstream_reverification(self):
        from types import SimpleNamespace
        from storyatom.contracts.production_authoring import _check_source
        store, grid, written, _ = self.write(self.nodes())
        text = "\n".join(row["text"] for row in grid["rows"])
        for cid in written:
            _check_source([SimpleNamespace(cid=cid, fields=store.node(cid).fields)], text, grid)
        tampered = deepcopy(store.node("dlg_0006").fields)
        tampered["source_anchor_receipt"]["occurrence"] = 1
        with self.assertRaisesRegex(ContractError, "SOURCE_ANCHOR_CONFLICT"):
            _check_source([SimpleNamespace(cid="dlg_0006", fields=tampered)], text, grid)

    def test_repeat_with_no_occurrence_after_the_cursor_is_still_refused(self):
        # dlg_0007 anchors on the last row; both "You may." rows lie before it.
        nodes = self.nodes() + [self.line("dlg_0008", '"You may."')]
        _, _, written, problems = self.write(nodes)
        self.assertNotIn("dlg_0008", written)
        self.assertTrue(any("dlg_0008" in p and "SOURCE_ANCHOR_AMBIGUOUS" in p for p in problems))

    def test_choreography_keeps_strict_uniqueness(self):
        node = {"cid": "cho_0001", "attested": "stated", "source_quote": '"Yes."'}
        _, _, written, problems = self.write([node], agent="choreography_agent")
        self.assertEqual(written, [])
        self.assertTrue(any("SOURCE_ANCHOR_AMBIGUOUS" in p for p in problems))

    def test_reported_line_may_change_case_but_not_words(self):
        source = '"Wait," he said. He says when the bell rings we go.'
        ok = self.line("dlg_0001", source, line="When the bell rings we go.")
        bad = self.line("dlg_0002", "He says when the bell rings we go.", line="When the bell rings we run.")
        from storyatom.store.db import Store
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "source").mkdir()
            grid = Grid(rows=reflow(source, "source.md"), files=["source.md"]).to_dict()
            (root / "source/grid.json").write_text(json.dumps(grid), encoding="utf-8")
            with Store(root / "store.db", "story") as store:
                problems = []
                written, _ = _write_nodes(AGENTS["dialogue_agent"], {"nodes": [ok, bad]}, store=store,
                                          run="t", scope=None, freedom=None, problems=problems,
                                          advisories=[], expected_source_grid_digest=digest(grid),
                                          source_anchor_contract=FORMAT)
        self.assertEqual(written, ["dlg_0001"])
        self.assertTrue(any("dlg_0002" in p and "SOURCE_DIALOGUE_MISMATCH" in p for p in problems))


if __name__ == "__main__":
    unittest.main()
