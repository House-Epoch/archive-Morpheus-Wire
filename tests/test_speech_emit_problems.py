"""The three speech emits are read back against their own contracts.

Until 2026-09-01 the fifteen-word cap, the slice-bounded `extent`, the
no-`null` rule, `ambient` on extra speakers, `rewords` resolution and the
one-`spk_`-per-`chr_` placement were all stated in the emit files and read by
nothing. The live cost was a short film whose one quoted line was never
spoken: Chrono put the parent `dlg_` on a happening, and `problems.json` said
`[]`. These tests hold that every one of those rules now produces a sentence.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storyatom.diagnose.checks import (
    SPEECH_BARE_DLG,
    SPEECH_TAG_DUPLICATED,
    SPEECH_TAG_UNPLACED,
    SPEECH_TAGS_SHARE_HAPPENING,
    AgentRun,
    Call,
    Run,
    check_speech_placement,
)
from storyatom.package.speech_emit import (
    chrono_speech_problems,
    dialogue_emit_problems,
    dlgx_emit_problems,
    speech_emit_problems,
)
from storyatom.store.db import Store



def _dlg(cid: str, line: str, extent, mode: str = "quoted", **extra) -> dict:
    node = {
        "cid": cid,
        "tags": {"wave": "2.5", "kind": "extract", "authored_by": "dialogue_agent"},
        "speaker": "cast_sinatra",
        "addressee": [],
        "line": line,
        "extent": extent,
        "mode": mode,
        "attribution": "tagged",
        "tone": "flat",
        "delivery": "level",
    }
    node.update(extra)
    return node


def _envelope(nodes: list[dict], coverage: dict | None = ...) -> dict:
    raw = {"nodes": nodes, "edges": [], "has_more": False}
    if coverage is ...:
        raw["coverage"] = {"last_row_examined": "r0016", "source_last_row": "r0016", "silent": []}
    elif coverage is not None:
        raw["coverage"] = coverage
    return raw


class DialogueEmitTests(unittest.TestCase):
    def test_a_clean_answer_reports_nothing(self) -> None:
        raw = _envelope([_dlg("dlg_0001", "I like the song and we are going to do it.", [4, 5])])
        self.assertEqual(dialogue_emit_problems(raw, source_last_row=16), [])

    def test_whole_source_coordinates_and_nulls_fail_but_long_lines_are_legal(self) -> None:
        # 18 words on `quoted`, extent r0451-r0530 on a sixteen-row source, and
        # `overlaps: null` — exactly what strangers-night-wrap shipped with
        # `problems: []`.
        raw = _envelope([
            _dlg(
                "dlg_0002",
                "I don't give a damn if God recorded it. I like the song and we're gonna do it.",
                [451, 530],
                overlaps=None,
            )
        ])
        problems = dialogue_emit_problems(raw, source_last_row=16)
        joined = "\n".join(problems)
        self.assertNotIn("18 words", joined)
        self.assertIn("outside the source r0001-r0016", joined)
        self.assertIn("JSON null for overlaps", joined)
        self.assertEqual(len(problems), 2, problems)

    def test_reported_modes_are_not_word_capped(self) -> None:
        long = " ".join(["word"] * 30)
        raw = _envelope([_dlg("dlg_0003", long, [2, 3], mode="indirect")])
        self.assertEqual(dialogue_emit_problems(raw, source_last_row=16), [])

    def test_coverage_must_attest_to_the_whole_source(self) -> None:
        raw = _envelope([], coverage={"last_row_examined": "r1503", "source_last_row": "r1503", "silent": []})
        problems = dialogue_emit_problems(raw, source_last_row=16)
        self.assertTrue(any("source ends at r0016" in p for p in problems), problems)

    def test_missing_coverage_is_named(self) -> None:
        raw = _envelope([], coverage=None)
        problems = dialogue_emit_problems(raw, source_last_row=16)
        self.assertTrue(any("no `coverage` object" in p for p in problems), problems)

    def test_without_a_slice_label_the_row_checks_stay_silent(self) -> None:
        raw = _envelope([_dlg("dlg_0002", "Fine.", [451, 530])])
        self.assertEqual(dialogue_emit_problems(raw, call=""), [])


class StoreCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "store.db", "proj")
        self.store.write_node(
            cid="dlg_0001", type="dlg", wave="2.5", authored_by="dialogue_agent",
            run="r", fields={"line": "Wait for me."},
        )
        for i in (1, 2):
            self.store.write_node(
                cid=f"spk_dlg_0001_000{i}", type="spk", wave="2.5", authored_by="assemble",
                run="r", fields={"parent": "dlg_0001", "chunk_index": i, "chunk_count": 2},
            )
        self.store.write_node(
            cid="chr_0001", type="chr", wave="3", authored_by="chrono_agent",
            run="r", fields={"line": "cast_lyra waits"},
        )

    def tearDown(self) -> None:
        self.store.close()
        self.tmp.cleanup()


class DlgxEmitTests(StoreCase):
    def _node(self, **extra) -> dict:
        node = {
            "cid": "dlgx_chr_0001_0001",
            "speaker": "cast_lyra",
            "addressee": [],
            "text": "Take it. I will wait.",
            "chr_id": "chr_0001",
            "seq": 1,
            "mode": "spoken",
            "delivery": "quiet",
            "freedom": "balanced",
            "evidence": [],
            "warrant": "chr_0001",
            "edges": [{"to": "chr_0001", "type": "belongs_to"}],
        }
        node.update(extra)
        return node

    def test_clean_answer(self) -> None:
        raw = {"nodes": [self._node()], "edges": [], "has_more": False}
        self.assertEqual(dlgx_emit_problems(raw, self.store), [])

    def test_extra_speaker_without_ambient_is_named(self) -> None:
        raw = {"nodes": [self._node(speaker="xtr_dean_martin")], "edges": [], "has_more": False}
        problems = dlgx_emit_problems(raw, self.store)
        self.assertTrue(any("`ambient` is not true" in p for p in problems), problems)

    def test_rewords_must_name_a_tag_the_store_holds(self) -> None:
        raw = {"nodes": [self._node(rewords="spk_dlg_0009_0001")], "edges": [], "has_more": False}
        problems = dlgx_emit_problems(raw, self.store)
        self.assertTrue(any("store does not hold" in p for p in problems), problems)

    def test_cid_must_carry_its_owner(self) -> None:
        raw = {"nodes": [self._node(cid="dlgx_0004")], "edges": [], "has_more": False}
        problems = dlgx_emit_problems(raw, self.store)
        self.assertTrue(any("does not carry its owner" in p for p in problems), problems)

    def test_word_cap(self) -> None:
        raw = {"nodes": [self._node(text=" ".join(["w"] * 16))], "edges": [], "has_more": False}
        problems = dlgx_emit_problems(raw, self.store)
        self.assertTrue(any("16 words" in p for p in problems), problems)


class ChronoSpeechTests(StoreCase):
    def _chr(self, cid: str, dialogue: list[str]) -> dict:
        return {"cid": cid, "lane": "lane_1", "line": "x", "dialogue": dialogue, "lane_seq": 1}

    def test_every_tag_on_its_own_happening_is_clean(self) -> None:
        raw = {"nodes": [
            self._chr("chr_0001", ["spk_dlg_0001_0001"]),
            self._chr("chr_0002", ["spk_dlg_0001_0002"]),
        ]}
        self.assertEqual(chrono_speech_problems(raw, self.store), [])

    def test_the_live_wrap_fault_a_bare_dlg_is_named(self) -> None:
        raw = {"nodes": [self._chr("chr_0004", ["dlg_0001"])]}
        problems = chrono_speech_problems(raw, self.store)
        joined = "\n".join(problems)
        self.assertIn("holds bare dlg_0001", joined)
        self.assertIn("spk_dlg_0001_0001 is placed on no happening", joined)
        self.assertIn("spk_dlg_0001_0002 is placed on no happening", joined)

    def test_two_tags_on_one_happening_and_a_duplicate(self) -> None:
        raw = {"nodes": [
            self._chr("chr_0001", ["spk_dlg_0001_0001", "spk_dlg_0001_0002"]),
            self._chr("chr_0002", ["spk_dlg_0001_0001"]),
        ]}
        problems = chrono_speech_problems(raw, self.store)
        joined = "\n".join(problems)
        self.assertIn("holds 2 speech tags", joined)
        self.assertIn("spk_dlg_0001_0001 is placed on 2 happenings", joined)

    def test_dispatch_routes_by_agent(self) -> None:
        raw = {"nodes": [self._chr("chr_0004", ["dlg_0001"])]}
        self.assertTrue(speech_emit_problems("chrono_agent", raw, store=self.store))
        self.assertEqual(speech_emit_problems("scene_agent", raw, store=self.store), [])


class SpeechPlacementCheckTests(unittest.TestCase):
    def _run(self, nodes: list[dict], known: set[str]) -> Run:
        call = Call(path="agents/wave_3/chrono_agent/main.output.json", raw={"nodes": nodes})
        return Run(agents=(AgentRun("chrono_agent", (call,)),), known=frozenset(known))

    def test_silent_without_a_speech_registry(self) -> None:
        run = self._run([{"cid": "chr_0001", "dialogue": ["dlg_0001"]}], set())
        self.assertEqual(check_speech_placement(run), [])

    def test_names_every_placement_fault(self) -> None:
        known = {"spk_dlg_0001_0001", "spk_dlg_0001_0002", "spk_dlg_0002_0001"}
        run = self._run([
            {"cid": "chr_0001", "dialogue": ["dlg_0001"]},
            {"cid": "chr_0002", "dialogue": ["spk_dlg_0001_0001", "spk_dlg_0001_0002"]},
            {"cid": "chr_0003", "dialogue": ["spk_dlg_0001_0001"]},
        ], known)
        checks = {f.check for f in check_speech_placement(run)}
        self.assertEqual(
            checks,
            {SPEECH_BARE_DLG, SPEECH_TAGS_SHARE_HAPPENING, SPEECH_TAG_DUPLICATED, SPEECH_TAG_UNPLACED},
        )


if __name__ == "__main__":
    unittest.main()
