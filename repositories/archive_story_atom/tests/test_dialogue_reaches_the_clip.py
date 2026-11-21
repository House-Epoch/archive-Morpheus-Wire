"""Speech is tagged on the chronology; the clip has to be able to find it.

A live five-scene run shipped with one spoken line in it against a graph holding
seven tagged `dlg_`. Two independent defects produced that, and either one alone
reproduces it:

* `effective_spoken_dialogue` read the wave-4 container and the pictures and
  nothing else, but `chrono_agent` writes `dlg_` ids into `chr_.dialogue` and a
  container only *cites* those events. Every scene answered "no speech here".
* Six of the seven `dlg_` were `indirect` — the narrator reporting that somebody
  spoke, never the words — so the projection correctly refused them as
  unperformable, and BALANCED had been told silence was an acceptable finished
  state. Nothing authored the lines that were missing.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from storyatom.agents.roles import default_prompts
from storyatom.package.video_contract import effective_spoken_dialogue
from storyatom.policy import resolve_policy
from storyatom.store.db import Store


class ChronoDialogueIsReachableTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "store.sqlite", "dialogue-reach")
        self.addCleanup(self.store.close)

    def _node(self, cid: str, type: str, wave: str, **fields: object) -> None:
        self.store.write_node(
            cid=cid, type=type, wave=wave, authored_by="test", run="r", fields=dict(fields)
        )

    def _scene(self, *, events: list[str] | None = None, **extra: object) -> list[object]:
        """A container that cites its chronology, plus two pictures holding none."""
        self._node("scene_0001", "scene", "4", events=events or ["chr_0001"], **extra)
        frames = []
        for index in (1, 2):
            cid = f"frame_scene_0001_{index:04d}"
            self._node(
                cid, "frame", "6",
                container_id="scene_0001", delivery_order=index, dialogue=[],
            )
            frames.append(self.store.node(cid))
        return frames

    def test_a_line_tagged_on_the_cited_event_is_found(self) -> None:
        # The container names `chr_0001` and never copies the id down. Reading
        # only the container and the pictures answers "this scene is silent".
        frames = self._scene()
        self._node("chr_0001", "chrono", "3", dialogue=["dlg_0001"])
        self._node("dlg_0001", "dialogue", "3", speaker="cast_nadia", mode="quoted",
                   text="Walk out and read the dial yourself.")

        found = effective_spoken_dialogue(self.store, "scene_0001", frames)
        self.assertEqual(found, {"dlg_0001": "cast_nadia"})

    def test_showcase_ids_and_cites_edges_are_citations_too(self) -> None:
        # A container names its events through more than one key, and a graph
        # written by a different wave may use any of them.
        frames = self._scene(
            events=[],
            showcase_chr_ids=["chr_0001"],
            edges=[{"to": "chr_0002", "type": "cites"}],
        )
        self._node("chr_0001", "chrono", "3", dialogue=["dlg_0001"])
        self._node("chr_0002", "chrono", "3", dialogue=["dlg_0002"])
        self._node("dlg_0001", "dialogue", "3", speaker="cast_nadia", mode="quoted", text="One.")
        self._node("dlg_0002", "dialogue", "3", speaker="cast_emil", mode="spoken", text="Two.")

        found = effective_spoken_dialogue(self.store, "scene_0001", frames)
        self.assertEqual(found, {"dlg_0001": "cast_nadia", "dlg_0002": "cast_emil"})

    def test_an_uncited_event_stays_out_of_this_scene(self) -> None:
        # The traversal is a citation walk, not a sweep of the graph: a
        # neighbouring scene's speech must not leak into this clip.
        frames = self._scene()
        self._node("chr_0001", "chrono", "3", dialogue=["dlg_0001"])
        self._node("chr_0009", "chrono", "3", dialogue=["dlg_0009"])
        self._node("dlg_0001", "dialogue", "3", speaker="cast_nadia", mode="quoted", text="Mine.")
        self._node("dlg_0009", "dialogue", "3", speaker="cast_emil", mode="quoted", text="Not mine.")

        found = effective_spoken_dialogue(self.store, "scene_0001", frames)
        self.assertEqual(found, {"dlg_0001": "cast_nadia"})

    def test_a_reported_line_alone_leaves_the_scene_unplayable(self) -> None:
        # Not a bug in the projection — "she asks him to go and look" is a fact
        # about a saying and cannot be performed. This is the state that has to
        # be authored out of, and the reason the tier must author.
        frames = self._scene()
        self._node("chr_0001", "chrono", "3", dialogue=["dlg_0001"])
        self._node("dlg_0001", "dialogue", "3", speaker="cast_nadia", mode="indirect",
                   text="She asks him to go outside and look at the dish.")

        self.assertEqual(effective_spoken_dialogue(self.store, "scene_0001", frames), {})

    def test_an_authored_line_supersedes_the_report_it_rewords(self) -> None:
        # The whole point of the fix: `dlgx_agent` writes the words, carries the
        # reported node in `rewords`, and the authored line is what gets spoken
        # while the immutable source stays beside it as provenance.
        frames = self._scene()
        self._node("chr_0001", "chrono", "3", dialogue=["dlg_0001", "dlgx_chr_0001_0001"])
        self._node("dlg_0001", "dialogue", "3", speaker="cast_nadia", mode="indirect",
                   text="She asks him to go outside and look at the dish.")
        self._node("dlgx_chr_0001_0001", "dialogue", "3", speaker="cast_nadia", mode="spoken",
                   text="Walk out to the mast and read the dial yourself.", rewords="dlg_0001")

        found = effective_spoken_dialogue(self.store, "scene_0001", frames)
        self.assertEqual(found, {"dlgx_chr_0001_0001": "cast_nadia"})


class BalancedAuthorsTheSpokenLayerTests(unittest.TestCase):
    def _balanced(self) -> str:
        return resolve_policy("balanced", "short-film").directive_block()

    def test_a_reported_line_is_routed_to_the_case_that_authors(self) -> None:
        # The case split used to key on whether `dlg_` ids existed at all, which
        # sent reported speech to the matrix answering "add new lines: **no**".
        block = self._balanced()
        self.assertIn("Where the source supplies no speakable line", block)
        self.assertIn("indirect", block)
        self.assertIn("record that someone spoke without recording what they said", block)

    def test_balanced_is_told_to_write_the_words(self) -> None:
        block = self._balanced()
        self.assertIn("required wherever the source says a person spoke", block)
        self.assertIn("silence there is a defect", block)

    def test_the_suppressing_wording_is_gone(self) -> None:
        # These two sentences are what a model actually acted on when it chose
        # `pass: none` on a synopsis holding seven reported lines.
        block = self._balanced()
        self.assertNotIn("silence is a legitimate finished state", block)
        self.assertNotIn("small fraction", block)

    def test_authoring_is_still_bounded(self) -> None:
        # Removing the ceiling entirely is the other failure: 568 authored lines
        # against a source of 413. Bound it per reported line and by identity.
        block = self._balanced()
        self.assertIn("about one authored line per reported line", block)
        self.assertIn("no new plot turn", block)
        self.assertIn("no undeclared story truth", block)
        self.assertIn("nobody speaks", block)


class QuotedSiblingDoesNotCoverAReportTests(unittest.TestCase):
    """The Blue Door balanced run: one quoted line sat beside an indirect
    report, the roster wrote `pass: none`, and wave 3.2 emitted nothing.

    Policy already required the words. The dlgx documents had taught
    'has dlg_ ids → sufficient'. These phrases are what close that hole.
    """

    def _role(self) -> str:
        return default_prompts().role_prompt(
            "dlgx_agent", resolve_policy("balanced", "short-film")
        )

    def _emit(self) -> str:
        return (default_prompts().prompts_dir / "agents" / "dlgx_agent" / "2_emit.md").read_text(
            encoding="utf-8"
        )

    def _thinking(self) -> str:
        return (
            default_prompts().prompts_dir / "agents" / "dlgx_agent" / "3_thinking.md"
        ).read_text(encoding="utf-8")

    def test_role_judges_mode_not_presence(self) -> None:
        text = self._role()
        self.assertIn("quoted sibling", text)
        self.assertIn("reported saying", text)
        self.assertIn("Judge each `dlg_` by **mode**", text)

    def test_thinking_table_splits_mixed_exchanges(self) -> None:
        text = self._thinking()
        self.assertIn("the quote does not cover the report", text)
        self.assertIn("speakerless `narration`", text)

    def test_implied_talk_inside_narration_is_a_fill(self) -> None:
        text = self._thinking()
        self.assertIn("reports a verbal act", text)
        self.assertIn("The narration id is not a mute", text)
        role = self._role()
        self.assertIn("implied moments need words", role)
        extract = (
            default_prompts().prompts_dir / "agents" / "dialogue_agent" / "1_role.md"
        ).read_text(encoding="utf-8")
        self.assertIn("Do not swallow a saying into the narrator", extract)

    def test_emit_fails_none_on_a_reported_speaker(self) -> None:
        text = self._emit()
        self.assertIn("quoted sibling does not cover", text)
        self.assertIn("`pass: none` on an exchange that still holds a reported", text)

    def test_worked_example_fills_the_mixed_stretch(self) -> None:
        """The roster stage was removed: wave 3.2 is one whole-story call, so
        there is no `source_state` / `pass` verdict left to assert. The guard
        now lives on the single-call worked example, which has to show the
        live miss itself: a `dlgx_` that writes the words for a reported
        `dlg_` sitting beside a quoted one, and says why the quote did not
        cover it.
        """
        text = self._emit()
        raw = default_prompts().example_document("dlgx_agent")
        self.assertIsNotNone(raw)
        doc = json.loads(raw or "")
        fills = [
            node
            for node in doc["nodes"]
            if str(node.get("rewords", "")).startswith("dlg_")
            and any(word in str(node.get("warrant", "")) for word in ("indirect", "reported"))
        ]
        self.assertTrue(fills, "no dlgx_ in the worked example fills a reported dlg_")
        self.assertIn("does not make the report playable", text)

    def test_balanced_overlay_does_not_read_any_dlg_as_supplied_lines(self) -> None:
        text = self._role()
        self.assertIn("A reported `dlg_`", text)
        self.assertIn("is not a supplied line", text)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
