"""File delivery — the payload's source and registries in a pooled context store on disk.

What matters is that moving context out of the prompt loses nothing and moves
nothing: every namespace on disk is byte-for-byte what the inline payload carried,
each is stored once however many calls read it, the ids an agent reads are still
named in its prompt, the prefix hash stands still across a fan-out, the query tool
answers inside its budget, and every delivery and read is on the record.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from storyatom.context import SEG_SLICE, SEG_SOURCE, communities, delivery, pack, query, telemetry
from storyatom.llm import client as llm_client

from tests.test_context import ContextTestCase, Spec

VIEWER = Spec("viewer_agent", "3.5")
VIEWER_READS = ("chr_", "nar_", "spk_", "dlgx_", "lore_")
ARC = Spec("arc_agent", "3.4")


class DeliveryCase(ContextTestCase):

    def setUp(self) -> None:
        super().setUp()
        self.tmp = Path(tempfile.mkdtemp(prefix="sa-delivery-"))
        self.context = self.tmp / "context"
        self.delivery = delivery.FileDelivery(self.context, python="python")

    def deliver(self, spec: Spec = VIEWER, reads=(), writes=()):
        return lambda segs: self.delivery.apply(segs, agent=spec.name, wave=spec.wave, reads=reads, writes=writes)

    def built(self, spec: Spec = VIEWER, reads=(), writes=(), **kwargs):
        inline = self.payload(spec, **kwargs)
        files = self.payload(spec, deliver=self.deliver(spec, reads, writes), **kwargs)
        return inline, files

    def pack_root(self) -> Path:
        return self.context / "packs" / self.delivery.last["pack"]

    def run_query(self, *argv: str, env: dict | None = None) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(out, "reconfigure", create=True), \
                mock.patch.dict(os.environ, env or {}):
            query.main(["--pack", str(self.pack_root()), *argv])
        return out.getvalue()


class TestMode(unittest.TestCase):

    def test_auto_follows_the_local_cli_gateway(self) -> None:
        self.assertEqual(delivery.resolve_mode({}), "inline")
        self.assertEqual(delivery.resolve_mode({"STORYATOM_LOCAL_CLI_PROVIDER": "codex"}), "files")

    def test_an_explicit_mode_wins(self) -> None:
        env = {"STORYATOM_LOCAL_CLI_PROVIDER": "codex", delivery.MODE_ENV: "inline"}
        self.assertEqual(delivery.resolve_mode(env), "inline")
        self.assertEqual(delivery.resolve_mode({delivery.MODE_ENV: "files"}), "files")
        self.assertEqual(delivery.resolve_mode({delivery.MODE_ENV: "sideways"}), "inline")

    def test_no_sandbox_or_inline_mode_means_no_delivery(self) -> None:
        files = {delivery.MODE_ENV: "files"}
        self.assertIsNone(delivery.for_sandbox(None, files))
        self.assertIsNone(delivery.for_sandbox(Path("x"), {delivery.MODE_ENV: "inline"}))
        self.assertIsNotNone(delivery.for_sandbox(Path("x"), files))


class TestPooledStore(DeliveryCase):

    def test_every_namespace_on_disk_is_exactly_what_the_inline_payload_carried(self) -> None:
        inline, _ = self.built()
        stored = sorted((self.context / "store" / "ns").rglob("*.md"))
        self.assertTrue(stored)
        for path in stored:
            self.assertIn(path.read_text(encoding="utf-8").rstrip("\n"), inline.user, path.name)

    def test_a_namespace_unchanged_between_views_is_stored_once(self) -> None:
        self.built(VIEWER)
        first = self.delivery.last["pack"]
        self.built(ARC)
        self.assertNotEqual(first, self.delivery.last["pack"])  # two views…
        self.assertEqual(len(list((self.context / "store" / "ns" / "cast_").glob("*.md"))), 1)  # …one cast_ object
        self.assertEqual(len(list((self.context / "store" / "source").glob("*.txt"))), 1)

    def test_the_pack_is_a_manifest_into_the_pool(self) -> None:
        self.built()
        manifest = json.loads((self.pack_root() / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], pack.PACK_VERSION)
        self.assertTrue((self.context / manifest["source"]).is_file())
        self.assertTrue((self.context / manifest["query"]).is_file())
        for entry in manifest["namespaces"].values():
            self.assertTrue((self.context / entry["md"]).is_file())
            self.assertTrue((self.context / entry["json"]).is_file())
        latest = json.loads((self.context / "latest.json").read_text(encoding="utf-8"))
        self.assertEqual(self.context / latest["pack"], self.pack_root())


def spill_everything():
    """Every namespace counts as large, so the on-disk path is exercised on a tiny fixture."""
    return mock.patch.object(delivery, "NAMESPACE_INLINE_MAX_CHARS", 0)


class TestPrompt(DeliveryCase):

    def test_a_small_call_gets_the_inline_contract_unchanged(self) -> None:
        inline, files = self.built()
        self.assertEqual(files.user, inline.user)
        self.assertEqual(files.prefix_hash, inline.prefix_hash)
        self.assertEqual(self.delivery.last["mode"], "inline")
        self.assertTrue((self.pack_root() / "INDEX.md").is_file())  # the graph is still queryable

    def test_only_large_namespaces_go_to_disk(self) -> None:
        inline = self.payload(VIEWER)
        spaces = [ns for seg in inline.segments for ns in pack.parse_registry(seg.text)]
        largest = max(spaces, key=lambda ns: len(ns.text))
        with mock.patch.object(delivery, "NAMESPACE_INLINE_MAX_CHARS", len(largest.text) - 1):
            files = self.payload(VIEWER, deliver=self.deliver())
        self.assertEqual(self.delivery.last["spilled"], [largest.prefix])
        self.assertIn(f"{largest.heading} — ON DISK", files.user)
        for ns in spaces:
            if ns.prefix != largest.prefix:
                self.assertIn(ns.text, files.user, ns.prefix)  # small ones stay exactly as printed

    def test_the_source_moves_to_disk_in_files_mode_and_its_guidance_stays(self) -> None:
        self.delivery = delivery.FileDelivery(self.context, python="python", source_mode="files")
        _, files = self.built()
        self.assertNotIn('Get off my dock," she said', files.user)
        self.assertIn("Every row is addressable", files.user)
        self.assertIn(f"{delivery.CONTEXT_DIR_MARKER} {pack.display_path(self.context)}", files.user)
        self.assertIn(f"{delivery.AGENT_MARKER} viewer_agent@3.5", files.user)
        self.assertIn("subgraph", files.segment(SEG_SOURCE).text)

    def test_the_source_stays_inline_for_source_readers_when_the_graph_spills(self) -> None:
        with spill_everything():
            _, files = self.built()
        self.assertIn("Get off my dock", files.user)
        self.assertIn("do not read it again from disk", files.user)
        self.assertIn(delivery.CONTEXT_DIR_MARKER, files.user)

    def test_without_a_profile_every_declared_id_is_named(self) -> None:
        with spill_everything():
            inline, files = self.built()
        for cid in ("syn_main", "cast_ren", "cast_sett", "prop_ledger", "chr_0001"):
            self.assertIn(cid, inline.user)
            self.assertIn(cid, files.user, cid)
        self.assertIn("«Ren»", files.user)

    def test_a_profile_lists_the_ids_the_agent_reads_and_counts_the_rest(self) -> None:
        with spill_everything():
            _, files = self.built(reads=VIEWER_READS, writes=("vw_",))
        self.assertIn("chr_0001", files.user)
        self.assertNotIn("cast_sett", files.user)  # cast_ is not in viewer_agent's profile
        self.assertIn("not in your read profile", files.user)
        self.assertEqual(self.delivery.last["profile"], sorted({*VIEWER_READS, "vw_"}))

    def test_the_id_index_is_budgeted(self) -> None:
        with spill_everything(), mock.patch.object(delivery, "INDEX_CHARS_TOTAL", 20):
            _, files = self.built()
        self.assertIn("more ids:", files.user)
        self.assertGreater(self.delivery.last["index_truncated"], 0)

    def test_order_and_prefix_hold_and_the_pack_is_reused(self) -> None:
        _, first = self.built()
        second = self.payload(VIEWER, deliver=self.deliver())
        self.assertEqual(first.prefix_hash, second.prefix_hash)
        self.assertEqual([s.index for s in first.segments], [s.index for s in second.segments])
        self.assertTrue(self.delivery.last["pack_reused"])

    def test_a_long_slice_goes_to_the_store_with_its_opening_inline(self) -> None:
        long_slice = "\n".join(f"row {i}: cast_ren waits at the dock" for i in range(4000))
        _, files = self.built(slice_text=long_slice)
        text = files.segment(SEG_SLICE).text
        self.assertLess(len(text), delivery.SLICE_HEAD_CHARS + 800)
        self.assertIn("continues on disk", text)
        saved = list((self.context / "store" / "slices").glob("*.md"))
        self.assertEqual(len(saved), 1)
        self.assertIn("row 3999:", saved[0].read_text(encoding="utf-8"))
        self.assertTrue(self.delivery.last["slice_spilled"])

    def test_a_short_slice_stays_inline(self) -> None:
        _, files = self.built(slice_text="cast_ren at the dock")
        self.assertIn("cast_ren at the dock", files.segment(SEG_SLICE).text)


class TestIndexAndCommunities(DeliveryCase):

    def test_index_maps_files_hubs_communities_and_the_source(self) -> None:
        self.built()
        index = (self.pack_root() / "INDEX.md").read_text(encoding="utf-8")
        self.assertIn("`cast_` — 2 declared", index)
        self.assertIn("## Hub nodes", index)
        self.assertIn("## Source map", index)
        self.assertIn("harbour.txt: r0001-r0003", index)
        self.assertIn("subgraph", index)
        self.assertTrue((self.pack_root() / "communities.json").is_file())

    def test_label_propagation_separates_two_groups_and_names_them(self) -> None:
        labels = {f"cast_a{i}": f"A{i}" for i in range(5)} | {f"loc_b{i}": f"B{i}" for i in range(5)}
        edges = [(f"cast_a{i}", f"cast_a{j}", "knows") for i in range(5) for j in range(i + 1, 5)]
        edges += [(f"loc_b{i}", f"loc_b{j}", "near") for i in range(5) for j in range(i + 1, 5)]
        edges.append(("cast_a0", "loc_b0", "mentions"))
        comms, hubs = communities.detect(labels, edges)
        self.assertEqual(hubs, [])
        self.assertEqual(sorted(len(c.members) for c in comms), [5, 5])
        self.assertEqual({frozenset(c.members) for c in comms},
                         {frozenset(f"cast_a{i}" for i in range(5)), frozenset(f"loc_b{i}" for i in range(5))})
        self.assertTrue(all(c.cohesion == 1.0 for c in comms))
        self.assertTrue(all(c.bridges for c in comms))
        self.assertEqual(communities.detect(labels, edges)[0][0].members, comms[0].members)  # deterministic

    def test_a_hub_is_held_out_and_assigned_after(self) -> None:
        labels = {"lane_1": "the present"} | {f"chr_{i:04d}": f"event {i}" for i in range(40)}
        edges = [(f"chr_{i:04d}", "lane_1", "belongs_to") for i in range(40)]
        edges += [(f"chr_{i:04d}", f"chr_{i + 1:04d}", "next") for i in range(0, 39)]
        comms, hubs = communities.detect(labels, edges)
        self.assertEqual(hubs, ["lane_1"])
        self.assertTrue(any("lane_1" in c.hubs for c in comms))


class TestQuery(DeliveryCase):

    def setUp(self) -> None:
        super().setUp()
        self.built()

    def test_search_ranks_nodes_and_source_rows(self) -> None:
        text = self.run_query("search", "Ren tide book")
        self.assertIn("cast_ren", text.split("## source rows")[0])

    def test_node_prints_the_registry_text_with_provenance(self) -> None:
        text = self.run_query("node", "cast_ren")
        self.assertIn("name: Ren", text)
        self.assertIn("edge mentions <- chr_0001  [INFERRED]", text)

    def test_unknown_node_suggests_ids_by_prefix(self) -> None:
        self.assertIn("did you mean: cast_ren", self.run_query("node", "cast_r"))

    def test_neighbors_walk_mentions(self) -> None:
        self.assertIn("chr_0001", self.run_query("neighbors", "cast_ren"))

    def test_subgraph_is_seeded_traversed_and_budgeted(self) -> None:
        text = self.run_query("subgraph", "Ren watches the lantern", "--depth", "2")
        self.assertIn("NODE cast_ren", text)
        self.assertIn("EDGE chr_0001 -[mentions|INFERRED]-> cast_ren", text)
        cut = self.run_query("subgraph", "Ren watches the lantern", "--budget", "10")
        self.assertIn("cut at ~10 tokens", cut)
        self.assertIn("NODE", self.run_query("subgraph", "Ren", "--dfs"))

    def test_path_and_stats(self) -> None:
        self.assertIn("chr_0001", self.run_query("path", "cast_ren", "chr_0001"))
        self.assertIn("No path", self.run_query("path", "cast_ren", "prop_ledger"))
        stats = self.run_query("stats")
        self.assertIn("provenance", stats)
        self.assertIn("INFERRED", stats)

    def test_communities_and_hubs(self) -> None:
        self.assertIn("communities", self.run_query("communities"))
        self.assertIn("no such community", self.run_query("community", "c99"))
        self.assertIn("most connected", self.run_query("hubs"))

    def test_rows_return_the_grid_lines(self) -> None:
        text = self.run_query("rows", "r0002-r0003")
        self.assertIn("r0002|", text)
        self.assertIn("r0003|", text)
        self.assertNotIn("r0001|", text)

    def test_registry_pages(self) -> None:
        text = self.run_query("registry", "cast_", "--brief", "--limit", "1")
        self.assertIn("cast_ — 2 declared; showing 1-1", text)
        self.assertIn("--from 1", text)

    def test_a_v1_pack_folder_still_answers(self) -> None:
        legacy = self.tmp / "legacy"
        legacy.mkdir()
        (legacy / "graph.json").write_text(json.dumps({
            "nodes": [{"cid": "cast_ren", "prefix": "cast_", "label": "Ren", "text": "cast_ren\n  name: Ren"}],
            "edges": []}), encoding="utf-8")
        (legacy / "source.txt").write_text("# file: x\nr0001| hello\n", encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(out, "reconfigure", create=True):
            query.main(["--pack", str(legacy), "node", "cast_ren"])
        self.assertIn("name: Ren", out.getvalue())


class TestTelemetry(DeliveryCase):

    def test_each_delivery_is_recorded(self) -> None:
        self.built(reads=VIEWER_READS)
        records = [json.loads(x) for x in (self.context / delivery.TELEMETRY_FILE).read_text(encoding="utf-8").splitlines()]
        record = records[-1]
        self.assertEqual(record["event"], "context.delivered")
        self.assertEqual((record["agent"], record["wave"]), ("viewer_agent", "3.5"))
        self.assertEqual(record["pack"], self.pack_root().name)
        for key in ("index_chars", "communities", "profile", "inline_chars", "delivered_chars", "segments"):
            self.assertIn(key, record)
        self.assertEqual(self.delivery.last, record)

    def test_queries_are_logged_with_their_call(self) -> None:
        self.built()
        self.run_query("node", "cast_ren", env={"STORYATOM_CALL_ID": "call-7", "STORYATOM_CALL_AGENT": "viewer_agent"})
        logged = [json.loads(x) for x in (self.context / query.QUERY_LOG).read_text(encoding="utf-8").splitlines()]
        self.assertEqual((logged[-1]["cmd"], logged[-1]["call_id"], logged[-1]["agent"]), ("node", "call-7", "viewer_agent"))
        self.assertIn("cast_ren", logged[-1]["argv"])

    def test_the_rollup_reads_every_stream_and_benchmarks(self) -> None:
        self.built()
        self.run_query("rows", "r0001-r0002", env={"STORYATOM_CALL_ID": "c1", "STORYATOM_CALL_AGENT": "viewer_agent"})
        calls = self.tmp / "telemetry"
        calls.mkdir()
        (calls / "cli_calls.jsonl").write_text(json.dumps({
            "ts": 1, "status": "ok", "delivery": "files", "provider": "codex", "model": "gpt-6-luna",
            "effort": "low", "elapsed_ms": 900, "user_chars": 5000, "tool_calls": 3, "pack_queries": 1,
            "read_chars": 400, "agent": "viewer_agent", "wave": "3.5",
        }) + "\n", encoding="utf-8")
        summary = telemetry.summarize(telemetry.collect(self.tmp))
        self.assertEqual(summary["delivery"]["calls"], 1)
        self.assertEqual(summary["queries"]["by_command"], {"rows": 1})
        self.assertEqual(summary["cli"]["status"], {"ok": 1})
        bench = summary["benchmark"][0]
        self.assertEqual((bench["agent"], bench["read_tokens"], bench["queries"]), ("3.5 viewer_agent", 100, 1))
        self.assertIn("Token benchmark", telemetry.render(summary))


class TestLatestPointer(DeliveryCase):

    def test_readers_outside_a_call_find_the_newest_pack(self) -> None:
        self.assertEqual(delivery.describe_latest(self.context), "")
        self.built()
        text = delivery.describe_latest(self.context, python="python")
        self.assertIn(pack.display_path(self.pack_root() / "INDEX.md"), text)
        self.assertIn("subgraph", text)


class TestLocalCliTimeout(unittest.TestCase):

    def test_default_and_override(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(llm_client.LOCAL_CLI_REQUEST_TIMEOUT_ENV, None)
            self.assertEqual(llm_client.local_cli_request_timeout(), 600.0)
        with mock.patch.dict(os.environ, {llm_client.LOCAL_CLI_REQUEST_TIMEOUT_ENV: "900"}):
            self.assertEqual(llm_client.local_cli_request_timeout(), 900.0)
        with mock.patch.dict(os.environ, {llm_client.LOCAL_CLI_REQUEST_TIMEOUT_ENV: "nonsense"}):
            self.assertEqual(llm_client.local_cli_request_timeout(), 600.0)

    def test_only_gateway_clients_get_the_longer_window(self) -> None:
        kw = dict(api_key="k", base_url="http://127.0.0.1:1/v1", model="m", provider="openai")
        with mock.patch.dict(os.environ, {"STORYATOM_LOCAL_CLI_BASE_URL": ""}):
            self.assertEqual(llm_client.OpenAICompatClient(**kw).timeout, llm_client.DEFAULT_REQUEST_TIMEOUT_SECONDS)
        with mock.patch.dict(os.environ, {"STORYATOM_LOCAL_CLI_BASE_URL": "http://127.0.0.1:1/v1"}):
            self.assertEqual(llm_client.OpenAICompatClient(**kw).timeout, llm_client.local_cli_request_timeout())
            self.assertEqual(llm_client.OpenAICompatClient(**kw, timeout=540.0).timeout, 540.0)


if __name__ == "__main__":
    unittest.main()
