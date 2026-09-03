from __future__ import annotations

from pathlib import Path

import pytest

from pipeline.ensemble.spend import SpendAuthorizationError, build_spend_plan
from tests.support.storyatom_project import make_project


def test_story_atom_spend_plan_only_prices_the_requested_render_scope(
    tmp_path: Path,
) -> None:
    project = make_project(tmp_path, frames=2)

    plan = build_spend_plan(
        None,
        "frames",
        project_dir=project,
        only=["frame_0001"],
    )

    assert plan.expected_items == ("frame:frame_0001",)


def test_spend_plan_rejects_a_retired_graph_object(tmp_path: Path) -> None:
    project = make_project(tmp_path, frames=1)

    with pytest.raises(
        SpendAuthorizationError,
        match="cannot be priced from a narrative graph object",
    ):
        build_spend_plan(object(), "frames", project_dir=project)  # type: ignore[arg-type]
