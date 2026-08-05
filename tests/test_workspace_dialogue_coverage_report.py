"""The dialogue line count has to reach somebody.

Story Atom counts the spoken lines at each hop precisely because a dropped one
leaves no trace in the artifact — a silent panel and a panel that lost its
balloon are the same picture. The runner wrote that count to `reports/` and
logged it on a worker, and nothing ever read it back: live on 2026-08-05 a
comic shipped having lost both of its authored lines to the project brief,
green the whole way, with `losses` sitting on disk the entire time.
"""
from __future__ import annotations

import json
from pathlib import Path

from web.workspace_snapshot import _build_dialogue_coverage


_COVERAGE = {
    "schemaVersion": 1,
    "stage": "stage4",
    "phase": "pages",
    "losses": [
        "error: 2 line(s) lost at scene_to_panel (2 placed of 2)",
        "error: 2 line(s) placed more than once at scene_to_panel",
    ],
    "hops": [{"name": "scene_to_panel", "severity": "error"}],
}


def _write(project_dir: Path, payload: dict) -> None:
    path = project_dir / "reports" / "storyatom_dialogue_coverage.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_losses_reach_the_read_model_verbatim(tmp_path: Path) -> None:
    _write(tmp_path, _COVERAGE)

    report = _build_dialogue_coverage(tmp_path)

    assert report is not None
    # Kept as the vendor's prose: severity is story-atom's call, not the
    # shell's, and re-deriving it here would be a second opinion.
    assert report["losses"] == _COVERAGE["losses"]
    assert report["lost"] == 2
    assert report["stage"] == "stage4"
    assert report["phase"] == "pages"
    assert report["url"]


def test_a_clean_count_still_reports_itself(tmp_path: Path) -> None:
    # Present and empty is a real answer — "every line landed" — and distinct
    # from the file not being there at all.
    _write(tmp_path, {**_COVERAGE, "losses": []})

    report = _build_dialogue_coverage(tmp_path)

    assert report is not None
    assert report["losses"] == []
    assert report["lost"] == 0


def test_no_report_is_not_a_clean_bill_of_health(tmp_path: Path) -> None:
    # A project that predates the check, or whose phase wrote no coverage.
    # Answering "0 losses" there would invent an assurance nobody measured.
    assert _build_dialogue_coverage(tmp_path) is None


def test_an_unreadable_report_does_not_break_the_snapshot(tmp_path: Path) -> None:
    path = tmp_path / "reports" / "storyatom_dialogue_coverage.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json", encoding="utf-8")

    assert _build_dialogue_coverage(tmp_path) is None


def test_the_report_can_invalidate_the_snapshot_cache(tmp_path: Path) -> None:
    """It has to be a watched path, or the snapshot never picks it up.

    `build_workspace_snapshot` refreshes the cache timestamp whenever the
    signature matches, so a project whose watched paths have stopped changing
    keeps its cached copy indefinitely. A finished comic served
    `dialogueCoverage: null` forever while the report sat on disk beside it.
    """
    from web.workspace_state import _workspace_snapshot_signature

    before = _workspace_snapshot_signature(tmp_path)
    _write(tmp_path, _COVERAGE)

    assert _workspace_snapshot_signature(tmp_path) != before


def test_the_snapshot_carries_the_coverage_under_reports(tmp_path: Path) -> None:
    from web.workspace_snapshot import _build_workspace_snapshot_uncached

    _write(tmp_path, _COVERAGE)

    snapshot = _build_workspace_snapshot_uncached("proj_1", tmp_path)

    coverage = (snapshot.get("reports") or {}).get("dialogueCoverage")
    assert coverage is not None
    assert coverage["lost"] == 2
