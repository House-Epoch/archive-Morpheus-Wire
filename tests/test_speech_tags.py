"""Mechanical speech tags — chunk performable dialogue for chrono and video."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storyatom.package.speech_tags import (
    MAX_SPEECH_TAG_WORDS,
    assemble_speech_tags,
    chunk_spoken_text,
    speech_tags_for_dialogue,
)
from storyatom.package.video_contract import effective_speech_tags, effective_spoken_dialogue
from storyatom.store.db import Store


class SpeechTagChunkingTests(unittest.TestCase):
    def test_chunk_spoken_text_splits_at_fifteen_words(self) -> None:
        words = [f"w{i}" for i in range(1, 32)]
        text = " ".join(words)
        chunks = chunk_spoken_text(text, max_words=MAX_SPEECH_TAG_WORDS)
        self.assertEqual(len(chunks), 3)
        self.assertEqual(len(chunks[0].split()), 15)
        self.assertEqual(len(chunks[1].split()), 15)
        self.assertEqual(len(chunks[2].split()), 1)

    def test_short_line_produces_one_tag(self) -> None:
        self.assertEqual(chunk_spoken_text("We need to move."), ["We need to move."])


class SpeechTagAssemblyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "store.sqlite", "speech-tags")
        self.addCleanup(self.store.close)

    def _frame(self, cid: str, *, dialogue: list[str]) -> object:
        self.store.write_node(
            cid=cid,
            type="frame",
            wave="6",
            authored_by="frame_agent",
            run="r",
            fields={
                "container_id": "scene_0001",
                "delivery_order": 1,
                "dialogue": dialogue,
            },
        )
        return self.store.node(cid)

    def test_assemble_mints_spk_children_with_inherited_metadata(self) -> None:
        long_text = " ".join(f"word{i}" for i in range(1, 20))
        self.store.write_node(
            cid="dlg_0001",
            type="dialogue",
            wave="2.5",
            authored_by="dialogue_agent",
            run="r",
            fields={
                "speaker": "cast_ren",
                "line": long_text,
                "mode": "spoken",
                "tone": "urgent",
                "delivery": "clipped",
            },
        )
        result = assemble_speech_tags(self.store)
        self.assertEqual(result["parents_processed"], 1)
        self.assertEqual(result["nodes_written"], 2)

        tag_ids = speech_tags_for_dialogue(self.store, "dlg_0001")
        self.assertEqual(len(tag_ids), 2)
        first = self.store.node(tag_ids[0])
        second = self.store.node(tag_ids[1])
        assert first is not None and second is not None
        self.assertEqual(first.fields.get("parent"), "dlg_0001")
        self.assertEqual(first.fields.get("speaker"), "cast_ren")
        self.assertEqual(first.fields.get("tone"), "urgent")
        self.assertEqual(first.fields.get("delivery"), "clipped")
        self.assertEqual(first.fields.get("chunk_index"), 1)
        self.assertEqual(first.fields.get("chunk_count"), 2)
        self.assertEqual(len(str(first.fields.get("text") or "").split()), 15)
        self.assertEqual(len(str(second.fields.get("text") or "").split()), 4)

    def test_effective_speech_tags_expands_parents_in_container_order(self) -> None:
        self.store.write_node(
            cid="scene_0001", type="scene", wave="4", authored_by="scene_agent", run="r",
            fields={"dialogue": ["dlg_0001", "dlg_0002"]},
        )
        self.store.write_node(
            cid="dlg_0001", type="dialogue", wave="2.5", authored_by="dialogue_agent", run="r",
            fields={"speaker": "cast_a", "line": "One two three.", "mode": "spoken"},
        )
        self.store.write_node(
            cid="dlg_0002", type="dialogue", wave="2.5", authored_by="dialogue_agent", run="r",
            fields={
                "speaker": "cast_b",
                "line": " ".join(f"w{i}" for i in range(1, 18)),
                "mode": "spoken",
            },
        )
        assemble_speech_tags(self.store)
        frame = self._frame("frame_scene_0001_0001", dialogue=["dlg_0001", "dlg_0002"])

        parents = effective_spoken_dialogue(self.store, "scene_0001", [frame])
        effective = effective_speech_tags(self.store, "scene_0001", [frame])
        self.assertEqual(list(parents), ["dlg_0001", "dlg_0002"])
        self.assertEqual(len(effective), 3)
        self.assertTrue(all(tag_id.startswith("spk_") for tag_id in effective))
        self.assertEqual(effective[speech_tags_for_dialogue(self.store, "dlg_0001")[0]], "cast_a")

    def test_effective_speech_tags_reads_spk_directly_from_chr_dialogue(self) -> None:
        self.store.write_node(
            cid="scene_0001", type="scene", wave="4", authored_by="scene_agent", run="r",
            fields={"events": ["chr_0001"]},
        )
        self.store.write_node(
            cid="dlg_0001", type="dialogue", wave="2.5", authored_by="dialogue_agent", run="r",
            fields={"speaker": "cast_a", "line": "Hello there.", "mode": "spoken"},
        )
        assemble_speech_tags(self.store, parent_prefixes=("dlg_",))
        spk_id = "spk_dlg_0001_0001"
        self.store.write_node(
            cid="chr_0001", type="chrono", wave="3", authored_by="chrono_agent", run="r",
            fields={"dialogue": [spk_id]},
        )
        frame = self._frame("frame_scene_0001_0001", dialogue=[])

        effective = effective_speech_tags(self.store, "scene_0001", [frame])
        self.assertEqual(effective, {spk_id: "cast_a"})

    def test_indirect_dialogue_gets_no_speech_tags(self) -> None:
        self.store.write_node(
            cid="dlg_0001",
            type="dialogue",
            wave="2.5",
            authored_by="dialogue_agent",
            run="r",
            fields={
                "speaker": "cast_a",
                "line": "She told him to leave.",
                "mode": "indirect",
            },
        )
        result = assemble_speech_tags(self.store)
        self.assertEqual(result["nodes_written"], 0)
        self.assertEqual(speech_tags_for_dialogue(self.store, "dlg_0001"), [])


class SpeechTagPipelineProofTests(unittest.TestCase):
    """End-to-end proof that spk_ extraction is lossless, ordered, and reachable."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "store.sqlite", "spk-pipeline-proof")
        self.addCleanup(self.store.close)

    def _write_dlg(
        self,
        cid: str,
        *,
        speaker: str,
        line: str,
        mode: str = "quoted",
        extent: list[int] | None = None,
    ) -> None:
        self.store.write_node(
            cid=cid,
            type="dialogue",
            wave="2.5",
            authored_by="dialogue_agent",
            run="r",
            fields={
                "speaker": speaker,
                "line": line,
                "mode": mode,
                "extent": extent or [1, 1],
            },
        )

    def test_post_dlg_assembly_reconstructs_parent_text_without_word_loss(self) -> None:
        """Simulates wave 2.5: three performable dlg_ rows, two chunked, one short."""
        lines = {
            "dlg_0001": (
                "Open the hatch and tell them we are coming through whether they like it or not "
                "because the tide will not wait for permission."
            ),
            "dlg_0002": "Copy.",
            "dlg_0003": (
                " ".join(f"beat{i}" for i in range(1, 31))
            ),
        }
        for cid, line in lines.items():
            self._write_dlg(cid, speaker="cast_ren", line=line)

        pack = assemble_speech_tags(self.store, parent_prefixes=("dlg_",))
        self.assertEqual(pack["parents_processed"], 3)
        self.assertEqual(pack["nodes_written"], 5)  # 2 + 1 + 2 chunks

        for parent_id, original in lines.items():
            tag_ids = speech_tags_for_dialogue(self.store, parent_id)
            self.assertTrue(tag_ids, msg=parent_id)
            chunks: list[str] = []
            for tag_id in tag_ids:
                node = self.store.node(tag_id)
                assert node is not None
                fields = dict(node.fields or {})
                self.assertEqual(fields.get("parent"), parent_id)
                self.assertEqual(fields.get("speaker"), "cast_ren")
                self.assertLessEqual(len(str(fields.get("text") or "").split()), 15)
                chunks.append(str(fields.get("text") or ""))
            reconstructed = " ".join(chunks)
            self.assertEqual(reconstructed.split(), original.split())

    def test_chrono_spk_claims_flow_through_to_video_effective_dialogue(self) -> None:
        """Simulates waves 2.5 → 3 → 3.2 → scene citation → video ledger."""
        self._write_dlg(
            "dlg_0001",
            speaker="cast_nadia",
            line="Walk out to the mast and read the dial yourself.",
            extent=[4, 4],
        )
        assemble_speech_tags(self.store, parent_prefixes=("dlg_",))
        spk_source = speech_tags_for_dialogue(self.store, "dlg_0001")
        self.assertEqual(len(spk_source), 1)

        self.store.write_node(
            cid="chr_0001",
            type="chrono",
            wave="3",
            authored_by="chrono_agent",
            run="r",
            fields={"dialogue": spk_source, "extent": [4, 4]},
        )
        self.store.write_node(
            cid="dlgx_chr_0002_0001",
            type="dialogue",
            wave="3.2",
            authored_by="dlgx_agent",
            run="r",
            fields={
                "speaker": "cast_emil",
                "text": "The gauge is frozen.",
                "mode": "spoken",
                "chr_id": "chr_0002",
                "seq": 1,
            },
        )
        self.store.write_node(
            cid="chr_0002",
            type="chrono",
            wave="3",
            authored_by="chrono_agent",
            run="r",
            fields={"dialogue": [], "extent": [5, 5]},
        )
        assemble_speech_tags(self.store, parent_prefixes=("dlgx_",))
        spk_authored = speech_tags_for_dialogue(self.store, "dlgx_chr_0002_0001")
        self.assertEqual(len(spk_authored), 1)

        self.store.write_node(
            cid="scene_0001",
            type="scene",
            wave="4",
            authored_by="scene_agent",
            run="r",
            fields={"events": ["chr_0001", "chr_0002"]},
        )
        self.store.write_node(
            cid="frame_scene_0001_0001",
            type="frame",
            wave="6",
            authored_by="frame_agent",
            run="r",
            fields={"container_id": "scene_0001", "delivery_order": 1, "dialogue": []},
        )
        frame_node = self.store.node("frame_scene_0001_0001")
        assert frame_node is not None

        effective = effective_speech_tags(self.store, "scene_0001", [frame_node])
        self.assertEqual(list(effective.keys()), spk_source + spk_authored)
        self.assertEqual(effective[spk_source[0]], "cast_nadia")
        self.assertEqual(effective[spk_authored[0]], "cast_emil")

        tag = self.store.node(spk_source[0])
        assert tag is not None
        self.assertEqual(
            str(tag.fields.get("text") or ""),
            "Walk out to the mast and read the dial yourself.",
        )

    def test_dlgx_reword_supersedes_source_spk_in_effective_set(self) -> None:
        """Authored dlgx + rewords keeps only replacement spk_ in the clip set."""
        self._write_dlg(
            "dlg_0001",
            speaker="cast_nadia",
            line="She asks him to check the dish.",
            mode="indirect",
        )
        self._write_dlg(
            "dlg_0002",
            speaker="cast_nadia",
            line="Stay inside.",
            mode="quoted",
        )
        assemble_speech_tags(self.store, parent_prefixes=("dlg_",))
        self.assertEqual(speech_tags_for_dialogue(self.store, "dlg_0001"), [])

        self.store.write_node(
            cid="dlgx_chr_0001_0001",
            type="dialogue",
            wave="3.2",
            authored_by="dlgx_agent",
            run="r",
            fields={
                "speaker": "cast_nadia",
                "text": "Walk out and read the dial.",
                "mode": "spoken",
                "rewords": "dlg_0001",
                "chr_id": "chr_0001",
                "seq": 1,
            },
        )
        assemble_speech_tags(self.store, parent_prefixes=("dlgx_",))

        self.store.write_node(
            cid="chr_0001",
            type="chrono",
            wave="3",
            authored_by="chrono_agent",
            run="r",
            fields={
                "dialogue": [
                    *speech_tags_for_dialogue(self.store, "dlgx_chr_0001_0001"),
                    *speech_tags_for_dialogue(self.store, "dlg_0002"),
                ],
            },
        )
        self.store.write_node(
            cid="scene_0001",
            type="scene",
            wave="4",
            authored_by="scene_agent",
            run="r",
            fields={"events": ["chr_0001"]},
        )
        self.store.write_node(
            cid="frame_scene_0001_0001",
            type="frame",
            wave="6",
            authored_by="frame_agent",
            run="r",
            fields={"container_id": "scene_0001", "delivery_order": 1},
        )
        frame_node = self.store.node("frame_scene_0001_0001")
        assert frame_node is not None

        effective = effective_speech_tags(self.store, "scene_0001", [frame_node])
        self.assertEqual(len(effective), 2)
        self.assertTrue(all(cid.startswith("spk_") for cid in effective))
        parent_ids = {
            str((self.store.node(cid) or {}).fields.get("parent") or "")
            for cid in effective
        }
        self.assertIn("dlgx_chr_0001_0001", parent_ids)
        self.assertIn("dlg_0002", parent_ids)
        self.assertNotIn("dlg_0001", parent_ids)


if __name__ == "__main__":
    unittest.main()
