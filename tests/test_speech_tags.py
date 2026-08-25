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


if __name__ == "__main__":
    unittest.main()
