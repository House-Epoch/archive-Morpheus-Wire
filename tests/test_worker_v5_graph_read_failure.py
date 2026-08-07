"""A v5 graph that will not load is a failure, not a legacy project.

Two guards on the worker completion path shared one escape hatch:
``is_direct_graph(load_graph_v5(project_dir))`` being false. That is true for a
genuine legacy (REP-artifact) project, which is what both were written for --
and it is *also* true for a graph-v5 project whose graph did not load: the file
missing from this pod, malformed JSON, a ``schema_version`` that is not 5, or an
engine marker that did not resolve because ``onboarding_config.json`` was
unreadable too.

In that second case:

* ``_gate_fact_success_contract_issues`` stopped asserting anything, so the
  media phase was graded on its subprocess exit code alone -- the exact contract
  the function exists to replace.
* ``_status_from_phase_files`` fell through to the legacy
  ``resolve_clean_phase_status`` heuristic, and since
  ``_sync_completed_project_listing`` is the only writer of ``user_projects``
  after a job completes, that guess became what the Studio directory
  advertised.

Live on ``Interknotted Issue 1`` (scope=comic) 2026-08-07: ``frame_generation``
ran ten seconds and reported ``complete`` on a graph with 30 authored pages,
zero panels and zero frames -- a state ``frames_rendered`` rejects on either
branch of ``_graph_facts``, so the contract cannot have evaluated it. The same
completion stamped the listing ``timeline_review`` / 75% while the gate ladder
said ``generating_frames`` / 70%. The directory then offered a "Page Layout
Approval" gate whose Accept the backend refuses, because the pages spend plan
prices nothing when no page resolves to a panel.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from workers import supabase_pipeline_worker as worker


GRAPH_REL = Path("graph") / "narrative_graph.v5.json"


def _comic_project(tmp_path: Path, *, pages: int = 30, panelled: int = 0) -> Path:
    """The live Interknotted shape: pages authored, panels never wired.

    ``panelled`` pages carry ``frame_ids``; the rest resolve to no panel, which
    is what ``comic_page_render_set`` drops and what ``frames_rendered`` gates
    on.
    """
    (tmp_path / "source_files").mkdir(parents=True, exist_ok=True)
    (tmp_path / "source_files" / "onboarding_config.json").write_text(
        json.dumps(
            {
                "projectScope": "comic",
                "projectScopes": ["comic"],
                "conceptSubmittedAt": "2026-08-07T07:04:39Z",
                "pipelineEngine": "ensemble_v0_2_1",
            }
        ),
        encoding="utf-8",
    )
    frame_ids = [f"frame_{idx:03d}" for idx in range(1, 3)]
    graph = {
        "schema_version": 5,
        "project": {
            "pipeline_engine": "ensemble_v0_2_1",
            "pipeline_spec_version": "0.2.1",
            "scope": "comic",
            "gates": [
                {"name": "outline", "status": "approved"},
                {"name": "entity", "status": "approved"},
                {"name": "references", "status": "approved"},
                {"name": "script", "status": "approved"},
                {"name": "timeline", "status": "pending"},
                {"name": "video", "status": "pending"},
            ],
        },
        "scenes": [{"scene_id": f"scene_{idx:03d}", "ordinal": idx} for idx in range(1, pages + 1)],
        "beats": [
            {
                "beat_id": f"beat_scene_{idx:03d}_01",
                "scene_id": f"scene_{idx:03d}",
                # The script lane closed: this project reached phase 5.
                "act": {"status": "compiled"},
            }
            for idx in range(1, pages + 1)
        ],
        "frames": [],
        "pages": [
            {
                "page_id": f"page_{idx:03d}",
                "scene_id": f"scene_{idx:03d}",
                "number": idx,
                "beat_ids": [f"beat_scene_{idx:03d}_01"],
                "frame_ids": list(frame_ids) if idx <= panelled else [],
                "media_artifact_id": "",
                "render_status": "pending",
            }
            for idx in range(1, pages + 1)
        ],
    }
    (tmp_path / GRAPH_REL).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / GRAPH_REL).write_text(json.dumps(graph), encoding="utf-8")
    return tmp_path


# ── the gate contract ──────────────────────────────────────────────────────


def test_a_comic_with_no_panels_fails_the_phase_5_contract(tmp_path: Path) -> None:
    """The baseline the live job should have hit and did not."""
    project_dir = _comic_project(tmp_path)

    issues = worker._gate_fact_success_contract_issues(
        project_dir, 5, "frame_generation"
    )

    assert len(issues) == 1
    assert "authored pages resolve to no panel" in issues[0]


def test_an_unreadable_v5_graph_fails_the_contract_instead_of_skipping_it(
    tmp_path: Path,
) -> None:
    """Malformed JSON is not a legacy project.

    ``load_graph_v5`` swallows the parse error and returns ``{}``, which reads
    as "not a direct graph" -- and the contract used to return no issues at all,
    handing the phase back to the exit-code contract without a word.
    """
    project_dir = _comic_project(tmp_path)
    (project_dir / GRAPH_REL).write_text("{ this is not json", encoding="utf-8")

    issues = worker._gate_fact_success_contract_issues(
        project_dir, 5, "frame_generation"
    )

    assert len(issues) == 1
    assert "did not load as a direct graph" in issues[0]


def test_a_v5_graph_at_the_wrong_schema_version_also_fails_the_contract(
    tmp_path: Path,
) -> None:
    """The other silent `{}` return from `_load_graph_v5_payload`."""
    project_dir = _comic_project(tmp_path)
    payload = json.loads((project_dir / GRAPH_REL).read_text(encoding="utf-8"))
    payload["schema_version"] = 4
    (project_dir / GRAPH_REL).write_text(json.dumps(payload), encoding="utf-8")

    issues = worker._gate_fact_success_contract_issues(
        project_dir, 5, "frame_generation"
    )

    assert len(issues) == 1
    assert "did not load as a direct graph" in issues[0]


def test_a_genuine_legacy_project_still_keeps_the_exit_code_contract(
    tmp_path: Path,
) -> None:
    """No graph-v5 artifact on disk is the one honest reason to skip.

    This is the discriminator: the file's presence survives a failed parse,
    which is why it -- and not the parsed payload -- decides.
    """
    (tmp_path / "project_manifest.json").write_text('{"phases": {}}', encoding="utf-8")
    assert not (tmp_path / GRAPH_REL).exists()

    assert worker._gate_fact_success_contract_issues(tmp_path, 5, "frame_generation") == []


def test_a_wired_comic_still_passes_the_contract(tmp_path: Path) -> None:
    """The fix must not fail a lane that genuinely closed."""
    project_dir = _comic_project(tmp_path, pages=3, panelled=3)

    assert worker._gate_fact_success_contract_issues(
        project_dir, 5, "frame_generation"
    ) == []


# ── the completed-project listing ──────────────────────────────────────────


def test_the_listing_follows_the_gate_ladder_for_a_v5_project(tmp_path: Path) -> None:
    """`generating_frames`, because no page resolves to a panel.

    The legacy tail of `_status_from_phase_files` reads approvals and artifact
    counts instead, and on this project answered `timeline_review` / 75%.
    """
    project_dir = _comic_project(tmp_path)

    fields = worker._completed_project_listing_fields(project_dir)

    assert fields is not None
    assert fields["status"] == "generating_frames"


def test_the_listing_refuses_to_guess_when_the_v5_graph_will_not_load(
    tmp_path: Path,
) -> None:
    """`None` is the caller's "derivation failed" signal, and it is loud.

    Returning a legacy-derived status here is what advertised a gate the
    backend refuses. On this exact fixture the legacy tail answers
    ``('entity_review', 2)`` -- a project five phases in, thrown back to the
    reference-upload window by a heuristic that never saw the graph. Nothing is
    better than wrong: the row keeps its previous checkpoint and
    ``worker_project_listing_status_derivation_failed`` explains why.
    """
    project_dir = _comic_project(tmp_path)
    (project_dir / "project_manifest.json").write_text(
        json.dumps({"phases": {f"phase_{idx}": {"status": "complete"} for idx in range(1, 6)}}),
        encoding="utf-8",
    )
    (project_dir / GRAPH_REL).write_text("{ this is not json", encoding="utf-8")

    assert worker._completed_project_listing_fields(project_dir) is None


def test_a_legacy_project_still_uses_the_manifest_ladder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Projects with no v5 artifact are untouched by this change."""
    (tmp_path / "project_manifest.json").write_text('{"phases": {}}', encoding="utf-8")
    monkeypatch.setattr(
        worker,
        "_status_from_phase_files",
        lambda _project_dir, _manifest: ("entity_review", 42),
    )

    assert worker._completed_project_listing_fields(tmp_path) == {
        "status": "entity_review",
        "progress": 42,
    }
