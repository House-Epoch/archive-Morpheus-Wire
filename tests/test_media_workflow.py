"""The Morpheus media workflow: nothing renders without an authorized plan.

These lock the property the previous arrangement lost. A render branch was once
added ahead of the spend check and returned before reaching it, so it drew
pictures with no plan, no authorization and no hold — and no test noticed,
because the tests asserted on *outputs* rather than on whether the provider was
allowed to be called at all. So the assertions here are about the handler: was
it reached, and under what.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from pipeline.ensemble.spend import SpendAuthorizationError
from pipeline.ensemble.clip_dialogue import ClipDialogueOutcome
from pipeline.media.workflow import run_clip_generation, run_image_generation, run_page_generation
from pipeline.storyatom.graph_handle import open_story_atom_graph
from pipeline.storyatom.production_state import empty_state, save_production_state


class RecordingHandler:
    """Stands in for a provider and remembers whether it was ever reached."""

    def __init__(self, *, image_name: str = "out.png", video_name: str = "out.mp4") -> None:
        self.calls: list[Any] = []
        self.image_name = image_name
        self.video_name = video_name

    async def __aenter__(self) -> "RecordingHandler":
        return self

    async def __aexit__(self, *exc: object) -> bool:
        return False

    async def generate(self, payload: Any) -> Any:
        self.calls.append(payload)
        out_dir = Path(payload.output_dir)
        is_video = hasattr(payload, "motion_prompt")
        name = self.video_name if is_video else self.image_name
        produced = out_dir / f"{payload.frame_id}_{name}"
        produced.parent.mkdir(parents=True, exist_ok=True)
        produced.write_bytes(b"media")

        class _Out:
            success = True
            image_path = "" if is_video else str(produced)
            video_path = str(produced) if is_video else ""
            refs_used: list[str] = []

        return _Out()


def _project(tmp_path: Path, nodes: list[dict]) -> Path:
    project = tmp_path / "proj"
    graph_dir = project / "story_atom" / "sw_test" / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    payload = {"schema": "storyatom.graph/v1.5", "nodes": nodes}
    (graph_dir / "project_graph.json").write_text(json.dumps(payload), encoding="utf-8")
    return project


def _frame_nodes() -> list[dict]:
    return [
        {"cid": "cast_lira", "fields": {"name": "Lira"}},
        {
            "cid": "frame_0001",
            "fields": {"composition": "Lira on the shore at dawn", "subjects": ["cast_lira"]},
        },
        {
            "cid": "image_frame_0001",
            "fields": {"prompt": "Lira on the shore at dawn", "of": "frame_0001"},
        },
    ]


def test_no_image_renders_without_an_authorization(tmp_path: Path) -> None:
    """The provider must not be reached when the spend is not authorized."""
    project = _project(tmp_path, _frame_nodes())
    handler = RecordingHandler()

    with pytest.raises(SpendAuthorizationError):
        asyncio.run(run_image_generation(project, handler=handler, require_spend=True))

    assert handler.calls == [], "provider was called without an authorized spend plan"


def test_no_clip_renders_without_an_authorization(tmp_path: Path) -> None:
    nodes = _frame_nodes() + [
        {"cid": "video_frame_0001", "fields": {"prompt": "slow push in", "of": "frame_0001"}},
    ]
    project = _project(tmp_path, nodes)
    handler = RecordingHandler()

    with pytest.raises(SpendAuthorizationError):
        asyncio.run(run_clip_generation(project, handler=handler, require_spend=True))

    assert handler.calls == [], "video provider was called without an authorized spend plan"


def test_image_renders_and_records_production_state(tmp_path: Path) -> None:
    """With spend not required, the run draws and records what it drew."""
    project = _project(tmp_path, _frame_nodes())
    handler = RecordingHandler()

    report = asyncio.run(run_image_generation(project, handler=handler, require_spend=False))

    assert report.planned == ["frame_0001"]
    assert len(handler.calls) == 1
    assert report.rendered, "a drawn still must be reported"
    assert not report.failed
    # Production state is Morpheus's record; the graph stays Story Atom's.
    state_path = project / "graph" / "production_state.json"
    assert state_path.is_file(), "production_state.json must be written after a render"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert "frame_0001" in state["artifacts"]
    assert state["artifacts"]["frame_0001"]["image_artifact_id"].endswith(".png")
    plan = json.loads((project / "reports/media_plans/frames.json").read_text(encoding="utf-8"))
    assert plan["expectedItems"] == ["frame:frame_0001"]


def test_comic_page_renders_from_story_atom_panels_and_records_page(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        [
            {"cid": "page_0001", "fields": {"number": 1}},
            {
                "cid": "panel_page_0001_0001",
                "fields": {
                    "page_id": "page_0001",
                    "delivery_order": 1,
                    "description": "Wren reaches the brass door.",
                    "size": "full page",
                    "dialogue": [],
                },
            },
            {
                "cid": "image_panel_page_0001_0001",
                "fields": {
                    "of": "panel_page_0001_0001",
                    "prompt": "Wren reaches the brass door in the rain.",
                },
            },
        ],
    )
    handler = RecordingHandler()

    report = asyncio.run(run_page_generation(project, handler=handler, require_spend=False))

    assert report.planned == ["page_0001"]
    assert report.rendered == ["comic/pages/page_0001.png"]
    assert handler.calls[0].reference_mode == "page_panels"
    assert "Panel 1" in handler.calls[0].prompt
    state = json.loads((project / "graph/production_state.json").read_text(encoding="utf-8"))
    assert state["artifacts"]["page_0001"]["kind"] == "comic_page"
    assert state["artifacts"]["page_0001"]["input_hash"]
    plan = json.loads((project / "reports/media_plans/pages.json").read_text(encoding="utf-8"))
    assert plan["expectedItems"] == ["page:page_0001"]

    second = RecordingHandler()
    repeated = asyncio.run(run_page_generation(project, handler=second, require_spend=False))
    assert repeated.planned == []
    assert second.calls == []


def test_comic_page_does_not_call_provider_when_mapped_cast_plate_is_missing(
    tmp_path: Path,
) -> None:
    project = _project(
        tmp_path,
        [
            {"cid": "cast_wren", "fields": {"name": "Wren"}},
            {"cid": "page_0001", "fields": {"number": 1}},
            {
                "cid": "panel_page_0001_0001",
                "fields": {
                    "page_id": "page_0001",
                    "delivery_order": 1,
                    "description": "Wren reaches the brass door.",
                    "cast_age_state": [
                        "cast_wren at age_wren_adult in state_wren_raincoat"
                    ],
                },
            },
            {
                "cid": "image_panel_page_0001_0001",
                "fields": {
                    "of": "panel_page_0001_0001",
                    "prompt": "Wren reaches the brass door in the rain.",
                },
            },
        ],
    )
    handler = RecordingHandler()

    report = asyncio.run(
        run_page_generation(project, handler=handler, require_spend=False)
    )

    assert handler.calls == []
    assert report.rendered == []
    assert report.failed == [
        {
            "id": "page_0001",
            "error": (
                "MissingCastReferenceError: declared cast references are "
                "unavailable locally: state_wren_raincoat"
            ),
        }
    ]


def test_page_prompt_letters_the_resolved_panel_lines(tmp_path: Path) -> None:
    """Panel refs are ids. The page prompt must carry the spoken words.

    Story Atom writes ``dialogue: [{id, lettering}]`` on the panel. Morpheus
    replaces each id from the ``dlg_`` / ``dlgx_`` node so the renderer
    letters the line in that panel, not a bare cid.
    """
    from pipeline.media.workflow import _page_prompt

    project = _project(
        tmp_path,
        [
            {"cid": "cast_kirya", "fields": {"name": "Kirya"}},
            {"cid": "cast_lyra", "fields": {"name": "Lyra"}},
            {
                "cid": "dlg_0001",
                "fields": {
                    "line": "I told you the High Forest throws the best parties!",
                    "speaker": "cast_kirya",
                },
            },
            {
                "cid": "dlg_0002",
                "fields": {"line": "Yeah!", "speaker": "cast_lyra"},
            },
            {
                "cid": "dlgx_chr_0008_0001",
                "fields": {"text": "Dad!", "speaker": "cast_lyra"},
            },
            {"cid": "page_0001", "fields": {"number": 1}},
            {
                "cid": "panel_page_0001_0001",
                "fields": {
                    "page_id": "page_0001",
                    "delivery_order": 1,
                    "description": "Kirya leans in over the drums.",
                    "dialogue": [
                        {"id": "dlg_0001", "lettering": "balloon"},
                        {"id": "dlg_0002", "lettering": "balloon"},
                    ],
                },
            },
            {
                "cid": "panel_page_0001_0002",
                "fields": {
                    "page_id": "page_0001",
                    "delivery_order": 2,
                    "description": "Lyra sees her father in the doorway.",
                    "dialogue": [
                        {"id": "dlgx_chr_0008_0001", "lettering": "burst"},
                    ],
                },
            },
            {
                "cid": "image_panel_page_0001_0001",
                "fields": {"of": "panel_page_0001_0001", "prompt": "Kirya at the drums."},
            },
            {
                "cid": "image_panel_page_0001_0002",
                "fields": {"of": "panel_page_0001_0002", "prompt": "The doorway."},
            },
        ],
    )
    sa = open_story_atom_graph(project)
    page = next(row for row in sa.nodes("page_") if row.get("cid") == "page_0001")
    panels = sa.panels_for_page("page_0001")
    prompt = _page_prompt(sa, page, panels)

    assert "I told you the High Forest throws the best parties!" in prompt
    assert "Yeah!" in prompt
    assert "Dad!" in prompt
    assert "dlg_0001" not in prompt
    assert "dlgx_chr_0008_0001" not in prompt
    assert "Panel 1 — Kirya, balloon: I told you the High Forest throws the best parties!" in prompt
    assert "Panel 2 — Lyra, burst: Dad!" in prompt
    assert sa.panels_for_page("page_0001")[0].dialogue_ids == ("dlg_0001", "dlg_0002")
    assert sa.panels_for_page("page_0001")[1].dialogue_ids == ("dlgx_chr_0008_0001",)


def test_each_paid_comic_page_is_checkpointed_before_the_next_provider_call(
    tmp_path: Path,
) -> None:
    class SimulatedProcessExit(BaseException):
        pass

    class ExitOnSecondPage(RecordingHandler):
        async def generate(self, payload: Any) -> Any:
            if self.calls:
                raise SimulatedProcessExit()
            return await super().generate(payload)

    project = _project(
        tmp_path,
        [
            {"cid": "page_0001", "fields": {"number": 1}},
            {
                "cid": "panel_page_0001_0001",
                "fields": {
                    "page_id": "page_0001",
                    "delivery_order": 1,
                    "description": "One",
                },
            },
            {
                "cid": "image_panel_page_0001_0001",
                "fields": {"of": "panel_page_0001_0001", "prompt": "One"},
            },
            {"cid": "page_0002", "fields": {"number": 2}},
            {
                "cid": "panel_page_0002_0001",
                "fields": {
                    "page_id": "page_0002",
                    "delivery_order": 1,
                    "description": "Two",
                },
            },
            {
                "cid": "image_panel_page_0002_0001",
                "fields": {"of": "panel_page_0002_0001", "prompt": "Two"},
            },
        ],
    )

    with pytest.raises(SimulatedProcessExit):
        asyncio.run(
            run_page_generation(
                project,
                handler=ExitOnSecondPage(),
                require_spend=False,
            )
        )

    state = json.loads(
        (project / "graph/production_state.json").read_text(encoding="utf-8")
    )
    assert state["artifacts"]["page_0001"]["image_artifact_id"] == (
        "comic/pages/page_0001.png"
    )
    assert "page_0002" not in state["artifacts"]


def test_comic_page_and_production_state_are_durable_before_next_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class DurableAssets:
        def __init__(self) -> None:
            self.synced: list[str] = []

        async def ensure_asset_synced(
            self,
            _project_dir: Path,
            rel: str,
            *,
            local_path: Path,
        ) -> dict[str, Any]:
            assert local_path.is_file()
            self.synced.append(rel)
            return {"logical_path": rel}

    import persistence

    durable = DurableAssets()
    monkeypatch.setattr(persistence, "get_assets_persistence", lambda: durable)

    class CheckpointAwareHandler(RecordingHandler):
        async def generate(self, payload: Any) -> Any:
            if self.calls:
                assert durable.synced == [
                    "comic/pages/page_0001.png",
                    "graph/production_state.json",
                ]
            return await super().generate(payload)

    project = _project(
        tmp_path,
        [
            {"cid": "page_0001", "fields": {"number": 1}},
            {
                "cid": "panel_page_0001_0001",
                "fields": {
                    "page_id": "page_0001",
                    "delivery_order": 1,
                    "description": "One",
                },
            },
            {
                "cid": "image_panel_page_0001_0001",
                "fields": {"of": "panel_page_0001_0001", "prompt": "One"},
            },
            {"cid": "page_0002", "fields": {"number": 2}},
            {
                "cid": "panel_page_0002_0001",
                "fields": {
                    "page_id": "page_0002",
                    "delivery_order": 1,
                    "description": "Two",
                },
            },
            {
                "cid": "image_panel_page_0002_0001",
                "fields": {"of": "panel_page_0002_0001", "prompt": "Two"},
            },
        ],
    )

    report = asyncio.run(
        run_page_generation(project, handler=CheckpointAwareHandler(), require_spend=False)
    )

    assert not report.failed
    assert durable.synced == [
        "comic/pages/page_0001.png",
        "graph/production_state.json",
        "comic/pages/page_0002.png",
        "graph/production_state.json",
    ]


def test_page_checkpoint_failure_stops_before_another_paid_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FailedAssets:
        async def ensure_asset_synced(self, *_args: Any, **_kwargs: Any) -> None:
            raise OSError("storage unavailable")

    import persistence

    monkeypatch.setattr(persistence, "get_assets_persistence", lambda: FailedAssets())
    project = _project(
        tmp_path,
        [
            {"cid": "page_0001", "fields": {"number": 1}},
            {
                "cid": "panel_page_0001_a",
                "fields": {"page_id": "page_0001", "description": "One"},
            },
            {
                "cid": "image_panel_page_0001_a",
                "fields": {"of": "panel_page_0001_a", "prompt": "One"},
            },
            {"cid": "page_0002", "fields": {"number": 2}},
            {
                "cid": "panel_page_0002_a",
                "fields": {"page_id": "page_0002", "description": "Two"},
            },
            {
                "cid": "image_panel_page_0002_a",
                "fields": {"of": "panel_page_0002_a", "prompt": "Two"},
            },
        ],
    )
    handler = RecordingHandler()

    report = asyncio.run(
        run_page_generation(project, handler=handler, require_spend=False)
    )

    assert len(handler.calls) == 1
    assert report.failed[0]["id"] == "page_0001"
    assert "durable page checkpoint failed" in report.failed[0]["error"]


@pytest.mark.parametrize("save_error", [OSError("disk unavailable"), TypeError("bad state")])
def test_page_checkpoint_save_failure_stops_before_storage_and_another_paid_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    save_error: Exception,
) -> None:
    class DurableAssets:
        def __init__(self) -> None:
            self.synced: list[str] = []

        async def ensure_asset_synced(
            self, _project_dir: Path, rel: str, *, local_path: Path
        ) -> None:
            self.synced.append(rel)

    from pipeline.storyatom.graph_handle import StoryAtomGraph
    import persistence

    durable = DurableAssets()
    monkeypatch.setattr(persistence, "get_assets_persistence", lambda: durable)

    def fail_save(_self: StoryAtomGraph) -> Path:
        raise save_error

    monkeypatch.setattr(StoryAtomGraph, "save_production", fail_save)
    project = _project(
        tmp_path,
        [
            {"cid": "page_0001", "fields": {"number": 1}},
            {
                "cid": "panel_page_0001_a",
                "fields": {"page_id": "page_0001", "description": "One"},
            },
            {
                "cid": "image_panel_page_0001_a",
                "fields": {"of": "panel_page_0001_a", "prompt": "One"},
            },
            {"cid": "page_0002", "fields": {"number": 2}},
            {
                "cid": "panel_page_0002_a",
                "fields": {"page_id": "page_0002", "description": "Two"},
            },
            {
                "cid": "image_panel_page_0002_a",
                "fields": {"of": "panel_page_0002_a", "prompt": "Two"},
            },
        ],
    )
    handler = RecordingHandler()

    report = asyncio.run(
        run_page_generation(project, handler=handler, require_spend=False)
    )

    assert len(handler.calls) == 1
    assert durable.synced == []
    assert report.failed[0]["id"] == "page_0001"
    assert "durable page checkpoint failed" in report.failed[0]["error"]


def test_already_rendered_units_are_not_repriced(tmp_path: Path) -> None:
    """A second run with nothing dirty must plan nothing and call nothing."""
    project = _project(tmp_path, _frame_nodes())
    handler = RecordingHandler()
    asyncio.run(run_image_generation(project, handler=handler, require_spend=False))
    assert len(handler.calls) == 1

    second = RecordingHandler()
    report = asyncio.run(run_image_generation(project, handler=second, require_spend=False))

    assert report.planned == []
    assert second.calls == [], "an already-drawn still must not be paid for twice"
    assert report.skipped


def test_a_clip_without_its_still_fails_by_name(tmp_path: Path) -> None:
    """Never a silent drop: say which clip could not be animated, and why."""
    nodes = _frame_nodes() + [
        {"cid": "video_frame_0001", "fields": {"prompt": "slow push in", "of": "frame_0001"}},
    ]
    project = _project(tmp_path, nodes)
    handler = RecordingHandler()

    report = asyncio.run(run_clip_generation(project, handler=handler, require_spend=False))

    assert handler.calls == [], "a clip cannot be animated before its still exists"
    assert report.failed, "the missing still must be reported, not skipped quietly"
    assert report.failed[0]["id"] == "frame_0001"
    assert "still" in report.failed[0]["error"].lower()


def test_clip_uses_a_separate_production_record_and_is_not_re_billed(tmp_path: Path) -> None:
    nodes = _frame_nodes() + [
        {"cid": "video_frame_0001", "fields": {"prompt": "slow push in", "of": "frame_0001"}},
    ]
    project = _project(tmp_path, nodes)
    asyncio.run(run_image_generation(project, handler=RecordingHandler(), require_spend=False))

    first = RecordingHandler()
    report = asyncio.run(run_clip_generation(project, handler=first, require_spend=False))

    assert report.planned == ["frame_0001"]
    assert len(first.calls) == 1
    state_path = project / "graph/production_state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert state["artifacts"]["frame_0001"]["kind"] == "image"
    assert state["artifacts"]["video_frame_0001"]["kind"] == "video"
    assert state["artifacts"]["video_frame_0001"]["frame_ids"] == ["frame_0001"]
    plan = json.loads((project / "reports/media_plans/clips.json").read_text(encoding="utf-8"))
    assert plan["expectedItems"] == ["clip:frame_0001"]

    # Pre-fingerprint/adopted clips stay current just like pre-fingerprint
    # images; ambiguity cannot justify another paid provider call.
    state["artifacts"]["video_frame_0001"].pop("input_hash", None)
    state_path.write_text(json.dumps(state), encoding="utf-8")
    second = RecordingHandler()
    repeated = asyncio.run(run_clip_generation(project, handler=second, require_spend=False))
    assert repeated.planned == []
    assert second.calls == []


def _dialogue_frame_nodes() -> list[dict]:
    return [
        {"cid": "cast_survivor", "fields": {"name": "the survivor"}},
        {
            "cid": "dlg_radio",
            "fields": {
                "speaker": "cast_survivor",
                "speaker_display": "the survivor",
                "line": "You have a radio.",
            },
        },
        {
            "cid": "frame_0001",
            "fields": {
                "composition": "The survivor looks at the radio.",
                "dialogue": ["dlg_radio"],
            },
        },
        {
            "cid": "image_frame_0001",
            "fields": {"prompt": "The survivor by the radio.", "of": "frame_0001"},
        },
        {
            "cid": "video_frame_0001",
            "fields": {
                "of": "frame_0001",
                "prompt": "The survivor lifts his chin.",
                "video_prompt": (
                    "video_prompt container=scene_0001 frames=1 duration_s=2.00 "
                    "clip_s=2.00 max_group_s=10.00 groups=1\n"
                    "  t=0.00-2.00s clip_s=2.00 frame=frame_0001 "
                    "delivery=1 dlg=dlg_radio\n"
                ),
                "video_extension_prompts": [
                    "video_prompt format=storyatom.video_prompt.v2 container=scene_0001 "
                    "frame=frame_0001 clip=2/2 duration_s=2.00 source=previous_clip_tail\n"
                    "action_timeline\n  action_t=0.00-2.00s detail=finish the authored chin lift\n"
                    "dialogue_timeline\n  dialogue_t=0.00-1.50s text=the survivor: radio.\n"
                ],
                "video_prompt_plan": {
                    "format": "storyatom.video_prompt_plan.v2",
                    "frame_id": "frame_0001",
                    "total_duration_s": 6.0,
                    "clip_count": 2,
                    "clips": [
                        {"index": 1, "duration_s": 4.0, "source": "initial_frame"},
                        {"index": 2, "duration_s": 2.0, "source": "previous_clip_tail"},
                    ],
                },
            },
        },
    ]


def test_native_clip_stays_incomplete_when_whisper_extension_makes_no_progress(
    monkeypatch, tmp_path: Path
) -> None:
    import pipeline.ensemble.clip_dialogue as clip_dialogue

    project = _project(tmp_path, _dialogue_frame_nodes())
    asyncio.run(run_image_generation(project, handler=RecordingHandler(), require_spend=False))

    def _incomplete(frame_id, clip_path, dialogue_text, **kwargs):
        assert frame_id == "frame_0001"
        assert dialogue_text == "the survivor: You have a radio."
        assert kwargs["clip_seconds"] == 4.0
        assert len(kwargs["extension_prompts"]) == 1
        assert kwargs["extension_durations"] == (2.0,)
        assert "clip=2/2" in kwargs["extension_prompts"][0]
        assert "source=previous_clip_tail" in kwargs["extension_prompts"][0]
        return ClipDialogueOutcome(
            "incomplete",
            Path(clip_path),
            segments=1,
            detail="no_transcript_progress: needs_extension",
        )

    monkeypatch.setattr(clip_dialogue, "complete_clip_dialogue", _incomplete)
    handler = RecordingHandler()

    report = asyncio.run(run_clip_generation(project, handler=handler, require_spend=False))

    # Existing Story Atom packages carry the old 2s cut; the runtime prices
    # and requests the 4s dialogue floor even before wave 9 is regenerated.
    assert handler.calls[0].suggested_duration == 4.0
    assert report.failed == [
        {
            "id": "frame_0001",
            "error": (
                "dialogue_incomplete: "
                "no_transcript_progress: needs_extension"
            ),
        }
    ]
    state = json.loads((project / "graph/production_state.json").read_text(encoding="utf-8"))
    record = state["artifacts"]["video_frame_0001"]
    assert record["status"] == "dialogue_incomplete"
    assert record["dialogue_status"] == "dialogue_incomplete"
    assert open_story_atom_graph(project).gate_facts()["rendered_clip_count"] == 0


def test_native_clip_promotes_only_a_whisper_verified_extension(
    monkeypatch, tmp_path: Path
) -> None:
    import pipeline.ensemble.clip_dialogue as clip_dialogue

    project = _project(tmp_path, _dialogue_frame_nodes())
    asyncio.run(run_image_generation(project, handler=RecordingHandler(), require_spend=False))

    def _extended(frame_id, clip_path, dialogue_text, **kwargs):
        merged = Path(clip_path).with_name(f"{Path(clip_path).stem}_extended.mp4")
        merged.write_bytes(b"verified-merged-video")
        return ClipDialogueOutcome("extended", merged, segments=1)

    monkeypatch.setattr(clip_dialogue, "complete_clip_dialogue", _extended)

    report = asyncio.run(
        run_clip_generation(project, handler=RecordingHandler(), require_spend=False)
    )

    assert not report.failed
    canonical = project / "video/clips/frame_0001.mp4"
    assert canonical.read_bytes() == b"verified-merged-video"
    preserved = list(canonical.parent.glob("frame_0001_replaced_*.mp4"))
    assert len(preserved) == 1
    assert preserved[0].read_bytes() == b"media"
    state = json.loads((project / "graph/production_state.json").read_text(encoding="utf-8"))
    assert state["artifacts"]["video_frame_0001"]["status"] == "complete"


def test_authoring_hash_moves_when_the_story_content_moves(tmp_path: Path) -> None:
    """The hash must read the node's real content, not an empty container.

    This exists because it once did not. `nodes()` returns a *flattened* row —
    Story Atom's ``fields`` hoisted to the top level, the ``fields`` key left
    empty — so hashing ``node["fields"]`` hashed nothing, and a spend
    authorization survived any change to the story. The earlier tests all
    passed: they checked determinism, per-stage distinctness and style
    sensitivity, and none of them changed a word of the story.
    """
    project = _project(tmp_path, _frame_nodes())
    before = open_story_atom_graph(project).authoring_hash("frames")

    graph_path = project / "story_atom" / "sw_test" / "graph" / "project_graph.json"
    payload = json.loads(graph_path.read_text(encoding="utf-8"))
    for node in payload["nodes"]:
        if node["cid"] == "image_frame_0001":
            node["fields"]["prompt"] = "an entirely different shot"
    graph_path.write_text(json.dumps(payload), encoding="utf-8")

    assert open_story_atom_graph(project).authoring_hash("frames") != before


def test_style_change_invalidates_the_authoring_hash(tmp_path: Path) -> None:
    """Restyling is real new work and must not ride an old authorization."""
    project = _project(tmp_path, _frame_nodes())
    sa = open_story_atom_graph(project)
    before = sa.authoring_hash("frames")

    sa.media_style_prefix = (sa.media_style_prefix or "") + " chiaroscuro"
    assert sa.authoring_hash("frames") != before


# ── invalidation without a ledger ───────────────────────────────────────
#
# graph-v5 answered "is this stale?" with a DirtyRecord store plus a dependency
# closure that had to be planned, merged, cascaded and persisted — and a lost
# update to it silently discarded edits made while a render ran. These lock the
# replacement: a comparison of input fingerprints, with no ledger at all.


def _rewrite_prompt(project: Path, new_prompt: str) -> None:
    graph_path = project / "story_atom" / "sw_test" / "graph" / "project_graph.json"
    payload = json.loads(graph_path.read_text(encoding="utf-8"))
    for node in payload["nodes"]:
        if node["cid"] == "image_frame_0001":
            node["fields"]["prompt"] = new_prompt
    graph_path.write_text(json.dumps(payload), encoding="utf-8")


def test_changed_story_input_re_renders_that_picture(tmp_path: Path) -> None:
    """Edit the prompt and the picture is stale — no dirty ledger involved."""
    project = _project(tmp_path, _frame_nodes())
    asyncio.run(run_image_generation(project, handler=RecordingHandler(), require_spend=False))

    _rewrite_prompt(project, "Lira on the shore at night, lantern raised")

    second = RecordingHandler()
    report = asyncio.run(run_image_generation(project, handler=second, require_spend=False))

    assert report.planned == ["frame_0001"], "a changed input must re-plan its picture"
    assert len(second.calls) == 1
    assert any("inputs changed" in note for note in report.notes)


def test_unchanged_story_input_does_not_re_render(tmp_path: Path) -> None:
    """The comparison must not be so eager that it re-bills identical work."""
    project = _project(tmp_path, _frame_nodes())
    asyncio.run(run_image_generation(project, handler=RecordingHandler(), require_spend=False))

    second = RecordingHandler()
    report = asyncio.run(run_image_generation(project, handler=second, require_spend=False))

    assert report.planned == []
    assert second.calls == []


def test_a_changed_reference_restages_the_shots_that_use_it(tmp_path: Path) -> None:
    """One hop of propagation, with no dependency graph.

    A picture is drawn *from* its subjects' reference images. Re-render a cast
    reference and the shots showing that character must be stale — this is the
    reachability graph-v5 got from a DirtyRecord store and a transitive closure.
    """
    project = _project(tmp_path, _frame_nodes())
    asyncio.run(run_image_generation(project, handler=RecordingHandler(), require_spend=False))

    sa = open_story_atom_graph(project)
    frame = next(p for p in sa.pictures() if p.cid == "frame_0001")
    before = sa.unit_input_hash(frame)

    # The cast reference is re-rendered: its production record gets a new
    # fingerprint, exactly as a wardrobe edit would produce.
    sa.stamp_image("cast_lira", image_artifact_id="cast/lira.png", input_hash="wardrobe-v2")
    sa.save_production()

    after_sa = open_story_atom_graph(project)
    after_frame = next(p for p in after_sa.pictures() if p.cid == "frame_0001")
    assert after_sa.unit_input_hash(after_frame) != before, (
        "a shot must go stale when the reference it was drawn from changes"
    )


def test_an_artifact_without_a_fingerprint_is_not_re_billed(tmp_path: Path) -> None:
    """"I cannot tell" must not spend the operator's money."""
    project = _project(tmp_path, _frame_nodes())
    asyncio.run(run_image_generation(project, handler=RecordingHandler(), require_spend=False))

    # Simulate an artifact drawn before fingerprints existed.
    state_path = project / "graph" / "production_state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["artifacts"]["frame_0001"].pop("input_hash", None)
    state_path.write_text(json.dumps(state), encoding="utf-8")

    second = RecordingHandler()
    report = asyncio.run(run_image_generation(project, handler=second, require_spend=False))

    assert second.calls == [], "an un-fingerprinted artifact must not be re-rendered on spec"
    assert report.planned == []


def test_a_storage_indexed_artifact_is_not_re_billed_on_a_thin_web_cache(tmp_path: Path) -> None:
    project = _project(tmp_path, _frame_nodes())
    state = empty_state()
    state["artifacts"]["frame_0001"] = {
        "kind": "image",
        "status": "complete",
        "image_artifact_id": "frames/composed/frame_0001_gen.png",
        "storage_bucket": "project-assets",
        "storage_object_path": "project/frames/composed/frame_0001_gen.png",
    }
    save_production_state(project, state)

    handler = RecordingHandler()
    report = asyncio.run(run_image_generation(project, handler=handler, require_spend=False))

    assert report.planned == []
    assert handler.calls == []
    assert report.skipped == ["frames/composed/frame_0001_gen.png"]


def test_a_storage_indexed_page_is_not_re_billed_on_a_thin_web_cache(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        [
            {"cid": "page_0001", "fields": {"number": 1}},
            {
                "cid": "panel_page_0001_0001",
                "fields": {"page_id": "page_0001", "delivery_order": 1},
            },
            {
                "cid": "image_panel_page_0001_0001",
                "fields": {"of": "panel_page_0001_0001", "prompt": "A complete panel."},
            },
        ],
    )
    state = empty_state()
    state["artifacts"]["page_0001"] = {
        "kind": "comic_page",
        "status": "complete",
        "image_artifact_id": "comic/pages/page_0001.png",
        "storage_bucket": "project-assets",
        "storage_object_path": "project/comic/pages/page_0001.png",
    }
    save_production_state(project, state)

    handler = RecordingHandler()
    report = asyncio.run(run_page_generation(project, handler=handler, require_spend=False))

    assert report.planned == []
    assert handler.calls == []
    assert report.skipped == ["comic/pages/page_0001.png"]
