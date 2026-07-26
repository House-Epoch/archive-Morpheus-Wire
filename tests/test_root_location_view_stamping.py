"""A forced re-render of a root location must not claim renders it skipped.

Main locations stopped rendering a 2x3 tour grid -- their deliverable is the
single base plate, the tour belongs to their sublocations. That change returned
via an early `continue` placed BEFORE the view-stamping path, and the branch
reports unconditionally:

    base_rel = self._rel(base_path)
    report.rendered.append(base_rel)   # <- even when the plate already existed

On an unforced pass this is masked: `_heal_reference_stamps()` runs after the
render loop and fills in the asset_path values, so the skip guard closes on the
next pass and the branch is never reached twice. It stops being masked the
moment `force` is set -- which is exactly the scoped-rerender path
(`force = only is not None or degrade`) that a Studio retry or a single edited
location takes. There the guard is bypassed by design, the plate on disk is
correctly reused, and the report nonetheless counts it as freshly rendered.

That makes `report.rendered` unreliable for the one thing it is read for:
telling an operator what a retry actually cost.

These tests drive `_render_location_references` with force=True directly,
because that is the state the bug lives in and nothing in the unforced path
can reach it.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from pipeline.ensemble.media_runtime import MediaRenderReport
from tests.test_ensemble_media_runtime import _built_pipeline, _runtime


@pytest.fixture()
def _root_location_pipeline(tmp_path: Path):
    pipeline = _built_pipeline(tmp_path)
    runtime = _runtime(pipeline)
    # First pass makes the plate. The fixture graph is a single root location
    # with six unstamped camera_views and no sublocations.
    asyncio.run(runtime.render_references())
    return pipeline, runtime


def _root(pipeline):
    return pipeline._graph().locations[0]


def _forced_pass(runtime) -> MediaRenderReport:
    report = MediaRenderReport(operation="reference_build")
    asyncio.run(runtime._render_location_references(report, None, only=None, force=True))
    return report


def test_root_camera_views_carry_the_base_plate(_root_location_pipeline) -> None:
    pipeline, _runtime_ = _root_location_pipeline
    root = _root(pipeline)
    assert root.camera_views, "a root still needs views for the references gate"
    unstamped = [view.view_id for view in root.camera_views if not view.asset_path]
    assert unstamped == [], f"unstamped root views read as dirty forever: {unstamped}"


def test_forced_pass_reports_an_existing_plate_as_skipped(
    _root_location_pipeline,
) -> None:
    pipeline, runtime = _root_location_pipeline
    root_key = f"location:{_root(pipeline).location_id}"

    report = _forced_pass(runtime)

    # force bypasses the skip guard, so the branch IS re-entered -- but the
    # plate is reused off disk, and reuse is not a render.
    assert root_key in report.skipped
    assert root_key not in report.rendered


def test_forced_pass_does_not_list_the_reused_plate_among_renders(
    _root_location_pipeline,
) -> None:
    pipeline, runtime = _root_location_pipeline
    base_rel = _root(pipeline).camera_views[0].asset_path
    assert base_rel, "precondition: the first pass stamped a plate"

    report = _forced_pass(runtime)
    assert base_rel not in report.rendered


def test_forced_pass_keeps_the_views_stamped(_root_location_pipeline) -> None:
    pipeline, runtime = _root_location_pipeline
    _forced_pass(runtime)
    root = _root(pipeline)
    assert all(view.asset_path for view in root.camera_views)
