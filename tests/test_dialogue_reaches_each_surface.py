"""Each surface gets the dialogue it can actually use — and all of it.

The same spoken line means something different to each thing that consumes it,
so "wire the dialogue through" is four decisions, not one:

* **A comic page** is drawn whole and has no frame pass after it, so the page
  prompt is the last place a line can land. It gets every line, attributed to
  the panel that speaks it.
* **A frame still** for a film or short film gets **no dialogue at all**. It is
  one picture; lettering it puts speech bubbles in live-action footage, and the
  performance belongs to the clip that animates it.
* **A video clip** is where dialogue is performed, so it gets the full script —
  the words, who says them, in shot order — because the provider synthesises the
  audio and the whisper-check pass reads the speakers back out of it.
* **The timeline** captions each frame with the line that frame speaks, so an
  exchange reads as an exchange rather than as the whole beat repeated under
  every shot.
"""
from __future__ import annotations

from typing import Any

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
from pipeline.graph.v5.models import CastNode, DialogueLine, FrameNode, PageNode
from pipeline.storyatom.frame_prompt import (
    assemble_storyatom_frame_slice,
    assemble_storyatom_shot_prompt,
)
from web.workspace_graph_v5 import project_graph_v5_for_workspace


LINES = [
    DialogueLine(dialogue_id="dlg_1", speaker_id="cast_1", text="The pier lights failed at 6:12."),
    DialogueLine(dialogue_id="dlg_2", speaker_id="cast_2", text="Same minute your compass spun."),
    DialogueLine(dialogue_id="dlg_3", speaker_id="cast_1", text="Then we map what is behind it."),
]


class _Graph:
    """Only the graph surface these assemblers read."""

    def __init__(self, *, frames: list[FrameNode], beats: list[Any], pages: list[PageNode]) -> None:
        self.cast = [
            CastNode(cast_id="cast_1", name="Marco"),
            CastNode(cast_id="cast_2", name="Lila"),
        ]
        self.dialogue = LINES
        self.frames = frames
        self.beats = beats
        self.pages = pages


class _Beat:
    def __init__(self, beat_id: str, dialogue_ids: list[str]) -> None:
        self.beat_id = beat_id
        self.dialogue_ids = dialogue_ids


def _frame(frame_id: str, dialogue_ids: list[str]) -> FrameNode:
    return FrameNode(
        frame_id=frame_id,
        beat_id="beat_1",
        scene_id="scene_1",
        dialogue_ids=dialogue_ids,
        image_prompt=f"{frame_id} shows the pier.",
    )


def _graph(*, page_map: list[dict[str, Any]] | None = None) -> _Graph:
    frames = [_frame("frame_1", ["dlg_1"]), _frame("frame_2", ["dlg_2"])]
    return _Graph(
        frames=frames,
        # The beat holds a third line no panel claimed — a placement fault
        # upstream, and the case where "all the dialogue" and "placed dialogue"
        # disagree.
        beats=[_Beat("beat_1", ["dlg_1", "dlg_2", "dlg_3"])],
        pages=[
            PageNode(
                page_id="page_001",
                scene_id="scene_1",
                number=1,
                beat_ids=["beat_1"],
                frame_ids=["frame_1", "frame_2"],
                dialogue_map=page_map or [],
            )
        ],
    )


def _runtime() -> EnsembleMediaRuntime:
    return EnsembleMediaRuntime.__new__(EnsembleMediaRuntime)


# --- a comic page gets everything, placed --------------------------------


def test_a_page_letters_every_line_it_holds() -> None:
    graph = _graph(
        page_map=[
            {"panel": 1, "speaker": "cast_1", "line": LINES[0].text, "style": "balloon"},
            {"panel": 2, "speaker": "cast_2", "line": LINES[1].text, "style": "caption"},
        ]
    )

    lines = _runtime()._page_dialogue_lines(graph, graph.pages[0])

    assert lines == [
        "Panel 1 — Marco: The pier lights failed at 6:12.",
        "Panel 2 — Lila (caption box): Same minute your compass spun.",
        # The beat's orphan. A comic has no frame pass after the page, so a line
        # dropped here is never spoken — it goes in unplaced rather than not at
        # all.
        "Unplaced — Marco: Then we map what is behind it.",
    ]


def test_a_page_with_no_map_still_letters_by_panel_from_the_frames() -> None:
    graph = _graph()

    lines = _runtime()._page_dialogue_lines(graph, graph.pages[0])

    assert lines[:2] == [
        "Panel 1 — Marco: The pier lights failed at 6:12.",
        "Panel 2 — Lila: Same minute your compass spun.",
    ]


def test_a_line_reaching_the_page_from_two_sources_is_lettered_once() -> None:
    """The map places it and the beat rollup repeats it — that is one balloon."""
    graph = _graph(
        page_map=[{"panel": 1, "speaker": "cast_1", "line": LINES[0].text, "style": "balloon"}]
    )

    lines = _runtime()._page_dialogue_lines(graph, graph.pages[0])

    assert sum(1 for line in lines if LINES[0].text in line) == 1


def test_the_page_prompt_says_the_speaker_label_is_not_lettered() -> None:
    """The attribution is addressed to the artist, not to the balloon.

    Lines reach the prompt as ``Panel N — SPEAKER: words`` because the renderer
    has to know which panel and whose mouth. Models letter that literally, so
    balloons came back reading "MARCO: The pier lights failed" — the character
    saying their own name.
    """
    graph = _graph(
        page_map=[{"panel": 1, "speaker": "cast_1", "line": LINES[0].text, "style": "balloon"}]
    )
    runtime = _runtime()
    runtime._style = lambda: ("comic", "comic book art. ")

    prompt = runtime._page_prompt(graph, graph.pages[0], 2)

    assert "Letter only the words after the colon." in prompt
    assert "Never write a character's name inside a balloon or caption" in prompt
    # The instruction has to sit with the dialogue it governs, not trail the
    # page's layout directions where it reads as a note about annotations.
    assert prompt.index("Letter only the words") > prompt.index(LINES[0].text)


def test_the_page_prompt_carries_no_such_rule_when_nothing_is_spoken() -> None:
    """A silent page has no labels to mistake for speech."""
    graph = _graph()
    graph.pages[0].beat_ids = []
    graph.frames = []
    runtime = _runtime()
    runtime._style = lambda: ("comic", "comic book art. ")

    prompt = runtime._page_prompt(graph, graph.pages[0], 2)

    assert "Letter only the words after the colon." not in prompt


# --- a film/short-film frame still gets none ------------------------------


def test_a_frame_still_carries_no_dialogue() -> None:
    """One picture, no lettering: the performance belongs to the clip.

    The frame node knows which lines it speaks — the timeline and the clip both
    need that — so the guard is that the *prompt* never renders them.
    """
    frame = _frame("frame_1", ["dlg_1", "dlg_2"])

    slice_text = assemble_storyatom_frame_slice(frame, location_name="The pier")
    prompt = assemble_storyatom_shot_prompt(frame, media_style_prefix="cinematic live action")

    for text in (slice_text, prompt):
        assert LINES[0].text not in text
        assert LINES[1].text not in text
        assert "dialogue" not in text.lower()


# --- a video clip gets the full script ------------------------------------


def test_a_clip_gets_every_line_attributed_and_in_shot_order() -> None:
    graph = _graph()

    script = _runtime()._clip_dialogue_script(
        graph, graph.beats[0], {line.dialogue_id: line for line in LINES}
    )

    assert script == (
        "Marco: The pier lights failed at 6:12.\n"
        "Lila: Same minute your compass spun.\n"
        "Marco: Then we map what is behind it."
    )


def test_the_clip_script_is_shaped_so_the_whisper_check_can_read_it_back() -> None:
    """``Speaker: line`` rows, one per line — the shape the video path parses.

    ``" ".join(...)`` over the texts gave the provider one run-on quoted blob
    with no attribution, so the extension pass had no speaker to name.
    """
    from pipeline import whisper_check

    graph = _graph()
    script = _runtime()._clip_dialogue_script(
        graph, graph.beats[0], {line.dialogue_id: line for line in LINES}
    )

    assert whisper_check.dialogue_speaker_from_text(script) == "Marco, Lila"
    quoted = whisper_check.quote_dialogue_for_video_request(script)
    assert quoted.splitlines()[0] == 'Marco: "The pier lights failed at 6:12."'


def test_a_clip_never_says_the_same_line_twice() -> None:
    """The frames place it and the beat rollup repeats it — one delivery."""
    graph = _graph()

    script = _runtime()._clip_dialogue_script(
        graph, graph.beats[0], {line.dialogue_id: line for line in LINES}
    )

    assert script.count(LINES[0].text) == 1


# --- the timeline captions the shot, not the beat -------------------------


def _v5_graph_payload() -> dict[str, Any]:
    return {
        "scenes": [{"scene_id": "scene_1", "ordinal": 1, "title": "The pier"}],
        "beats": [
            {
                "beat_id": "beat_1",
                "scene_id": "scene_1",
                "ordinal": 1,
                "dialogue_ids": ["dlg_1", "dlg_2", "dlg_3"],
            }
        ],
        "frames": [
            {
                "frame_id": "frame_1",
                "beat_id": "beat_1",
                "scene_id": "scene_1",
                "dialogue_ids": ["dlg_1"],
                "source_ordinal": 1,
            },
            {
                "frame_id": "frame_2",
                "beat_id": "beat_1",
                "scene_id": "scene_1",
                "dialogue_ids": ["dlg_2"],
                "source_ordinal": 2,
            },
        ],
        "dialogue": [line.model_dump(mode="json") for line in LINES],
        "cast": [
            {"cast_id": "cast_1", "name": "Marco"},
            {"cast_id": "cast_2", "name": "Lila"},
        ],
    }


def test_the_timeline_captions_each_shot_with_the_line_that_shot_speaks() -> None:
    projected = project_graph_v5_for_workspace(_v5_graph_payload())

    frames = projected["frames"]
    assert frames["frame_1"]["dialogue_ids"] == ["dlg_1"]
    assert frames["frame_2"]["dialogue_ids"] == ["dlg_2"], (
        "handing every frame the beat's whole list captioned a three-shot "
        "exchange with all three lines under all three shots"
    )


def test_a_frame_with_no_binding_of_its_own_still_falls_back_to_its_beat() -> None:
    payload = _v5_graph_payload()
    for frame in payload["frames"]:
        frame["dialogue_ids"] = []

    projected = project_graph_v5_for_workspace(payload)

    assert projected["frames"]["frame_1"]["dialogue_ids"] == ["dlg_1", "dlg_2", "dlg_3"]
