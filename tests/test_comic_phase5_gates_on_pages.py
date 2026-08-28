"""A comic's phase 5 is graded, counted and described in pages, not frames.

A comic's graph is not a film's with different labels. Story Atom's `pages`
phase replaces beats AND frames for the scope, so the issue is
scenes -> pages -> panels; the panels only live in ``graph.frames`` because
that is the file contract ``translate.py`` reads. Phase 5 for a comic lays the
issue out and renders nothing.

Every frame-shaped read of that lane therefore asked a question the scope
cannot answer:

* the gate fact wanted an ``image_artifact_id`` on every frame,
* the progress lane counted frame images ("0 of 100" for a finished lane),
* the status copy said "Rendering Story Atom frame images...",
* the checkpoint told a comic to "review the frame pass",
* the worker's failure text blamed missing image stamps.

Each now branches to the page-shaped equivalent. The gate's page predicate is
deliberately ``comic_page_render_set``'s -- a page resolving to no panel is
dropped from the render, so a lane that closed with one would silently ship a
shorter issue.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.ensemble.media_plan import comic_page_render_set, page_panel_frame_ids
from pipeline.graph.v5.models import NarrativeGraphV5
from web.workspace_progress_v5 import (
    _graph_facts,
    _lane_counts,
    _page_panel_ids,
    ensemble_stage_progress,
    status_message,
)


FIXTURE = (
    Path(__file__).resolve().parent / "fixtures" / "graph_v5" / "smoke_project_graph.v5.json"
)


def _project(tmp_path: Path, scope: str) -> Path:
    (tmp_path / "source_files").mkdir(parents=True, exist_ok=True)
    (tmp_path / "source_files" / "onboarding_config.json").write_text(
        json.dumps(
            {
                "storyEngine": "ensemble",
                "projectScope": scope,
                "projectScopes": [scope],
            }
        ),
        encoding="utf-8",
    )
    return tmp_path


def _comic(*, pages: int, panelled: int) -> dict:
    """A comic graph with `pages` authored pages, `panelled` of them wired.

    Mirrors the live shape: the `pages` phase authors PageNodes at stage 3 with
    empty frame_ids, and stage 4 wires the panels on. Frames carry no image
    stamp because a comic renders none.
    """
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    payload["project"]["scope"] = "comic"
    frame_ids = [frame["frame_id"] for frame in payload["frames"]]
    for frame in payload["frames"]:
        frame["image_artifact_id"] = ""
    # Beats carry no curated timeline selection, so a page's panels can only
    # come from its own frame_ids -- the live shape after translate_stage4.
    for beat in payload["beats"]:
        beat["timeline_slot"] = {
            "frames": [], "clip_id": "", "frame_ids": [],
            "transition": "hard_cut", "gap_after_seconds": 0.0,
        }
    beat_id = payload["beats"][0]["beat_id"]
    scene_id = payload["scenes"][0]["scene_id"]
    payload["pages"] = [
        {
            "page_id": f"page_{index:03d}",
            "scene_id": scene_id,
            "number": index,
            "beat_ids": [beat_id],
            "frame_ids": frame_ids[:2] if index <= panelled else [],
            "dialogue_map": [],
            "render_status": "pending",
            "media_artifact_id": "",
            "onomatopoeia_cues": [],
        }
        for index in range(1, pages + 1)
    ]
    return payload


# ── the gate fact ──────────────────────────────────────────────────────────


def test_a_comic_lane_closes_when_every_page_has_its_panels(tmp_path) -> None:
    facts = _graph_facts(_comic(pages=5, panelled=5), project_dir=_project(tmp_path, "comic"))
    assert facts["frames_rendered"] is True


def test_a_comic_lane_stays_open_while_a_page_has_no_panel(tmp_path) -> None:
    # The point of the page-shaped predicate. Frames exist, so the old
    # `bool(frames)` proxy would have closed the lane here -- and
    # comic_page_render_set would then have dropped page 5, drawing a short
    # issue for full price.
    graph = _comic(pages=5, panelled=4)
    facts = _graph_facts(graph, project_dir=_project(tmp_path, "comic"))
    assert graph["frames"], "precondition: panels are authored"
    assert facts["frames_rendered"] is False


def test_a_comic_lane_stays_open_before_stage_4_wires_the_panels(tmp_path) -> None:
    # The live wedge: 30 pages authored at stage 3, none carrying panels.
    facts = _graph_facts(_comic(pages=5, panelled=0), project_dir=_project(tmp_path, "comic"))
    assert facts["frames_rendered"] is False


def test_the_gate_predicate_matches_what_the_deliverable_prices(tmp_path) -> None:
    # The dict mirror and the model definition must agree, or the gate opens on
    # pages the render set drops. Asserted against both, not just restated.
    payload = _comic(pages=5, panelled=4)
    graph = NarrativeGraphV5.model_validate(payload)
    beats = payload["beats"]
    mirrored = {
        page["page_id"]: _page_panel_ids(page, beats) for page in payload["pages"]
    }
    canonical = {
        page.page_id: page_panel_frame_ids(graph, page) for page in graph.pages
    }
    assert mirrored == canonical
    priced = {page.page_id for page in comic_page_render_set(graph, scopes=("comic",))}
    assert {pid for pid, panels in mirrored.items() if panels} == priced


@pytest.mark.parametrize("scope", ["film", "short_story", "trailer"])
def test_a_frame_rendering_scope_is_still_graded_on_its_images(tmp_path, scope: str) -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    payload["project"]["scope"] = scope
    project_dir = _project(tmp_path, scope)
    assert _graph_facts(payload, project_dir=project_dir)["frames_rendered"] is False
    for frame in payload["frames"]:
        frame["image_artifact_id"] = f"frames/{frame['frame_id']}.png"
    assert _graph_facts(payload, project_dir=project_dir)["frames_rendered"] is True


# ── the progress lane ──────────────────────────────────────────────────────


def test_the_comic_frame_lane_counts_pages(tmp_path) -> None:
    detail = _lane_counts(
        _comic(pages=5, panelled=3),
        "generating_frames",
        renders_video=False,
        renders_comic=True,
    )
    assert detail == ("pages", 3, 5)


def test_a_film_frame_lane_still_counts_frame_images() -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    detail = _lane_counts(payload, "generating_frames", renders_video=True, renders_comic=False)
    assert detail == ("frames", 0, len(payload["frames"]))


def test_the_comic_bar_advances_with_its_pages(tmp_path) -> None:
    # Regression on the visible symptom: 0 of 100 frame images pinned the bar
    # at its floor for a lane that was in fact finishing.
    graph = _comic(pages=5, panelled=5)
    progress, sub = ensemble_stage_progress(
        graph, "generating_frames", renders_video=False, renders_comic=True
    )
    assert sub == {"kind": "pages", "done": 5, "expected": 5}
    assert progress > 70


# ── the vocabulary ─────────────────────────────────────────────────────────


def test_a_comic_is_not_told_its_frame_images_are_rendering() -> None:
    assert status_message("generating_frames", renders_comic=True, renders_video=False) == (
        "Composing pages and panels..."
    )
    assert status_message("timeline_review", renders_comic=True, renders_video=False) == (
        "Page layout ready for review."
    )


def test_a_film_keeps_the_shared_copy() -> None:
    assert "frame images" in status_message("generating_frames")


def test_a_comic_trailer_mix_keeps_the_shared_copy() -> None:
    # The trailer lane really does render frames and clips, so the comic
    # vocabulary would be the wrong half of the truth.
    assert "frame images" in status_message(
        "generating_frames", renders_comic=True, renders_video=True
    )


def test_the_worker_blames_pages_when_a_comic_fails_its_gate(tmp_path, monkeypatch) -> None:
    import workers.supabase_pipeline_worker as worker

    project_dir = _project(tmp_path, "comic")
    (project_dir / "graph").mkdir(parents=True, exist_ok=True)
    graph = _comic(pages=5, panelled=4)
    monkeypatch.setattr(worker, "_project_deliverable_lanes", lambda _d, _g: (False, True))
    monkeypatch.setattr(
        "web.workspace_graph_v5.load_graph_v5", lambda _dir: graph, raising=False
    )
    issues = worker._gate_fact_success_contract_issues(project_dir, 5, "frame_generation")
    assert len(issues) == 1
    assert "authored pages resolve to no panel" in issues[0]
    assert "image_artifact_id" not in issues[0]
