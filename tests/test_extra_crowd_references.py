"""Extras and crowds must enter the reference worklist.

Story Atom authors walk-ons as ``xtr_`` and masses as ``crd_``. Hydrate used
to copy only ``cast_`` onto ``graph.cast``, and spend used to price only
``sa.cast()``, so an orchid-comic extra sat in the graph with no plate and
no payable item. Extras share the featured-cast image route; crowds stay on
a single p-image group plate.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from pipeline.handlers.models import MODEL_ROUTES
from pipeline.media.items import expected_items
from pipeline.media_style import MEDIA_STYLE_PREFIX
from pipeline.storyatom.graph_handle import StoryAtomGraph


def _sa_project(tmp_path: Path, nodes: list[dict]) -> Path:
    project = tmp_path / "orchid"
    graph_dir = project / "story_atom" / "sw" / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "project_graph.json").write_text(
        json.dumps({"schema": "storyatom.graph/v1.5", "nodes": nodes}),
        encoding="utf-8",
    )
    return project


def _people_nodes() -> list[dict]:
    return [
        {"cid": "cast_mei", "fields": {"name": "Mei", "station": "the florist"}},
        {
            "cid": "age_mei_adult",
            "fields": {
                "band": "adult",
                "edges": [{"to": "cast_mei", "type": "belongs_to"}],
            },
        },
        {
            "cid": "state_mei_apron",
            "fields": {"name": "apron", "cast_id": "cast_mei", "age_id": "age_mei_adult"},
        },
        {
            "cid": "xtr_shop_boy",
            "fields": {
                "label": "shop boy",
                "appearance": "a thin boy in a faded indigo apron, sleeves rolled",
                "role": "counter extra",
            },
        },
        {
            "cid": "crd_market_crowd",
            "fields": {
                "label": "market crowd",
                "appearance": "wet-market regulars under striped awnings",
                "how_many": "a few dozen",
            },
        },
    ]


def test_spend_prices_extra_like_cast_and_crowd_as_one_plate(tmp_path: Path) -> None:
    project = _sa_project(tmp_path, _people_nodes())
    sa = StoryAtomGraph.open(project)

    items = expected_items(sa, "references")

    assert "reference:cast:cast_mei" in items
    assert "reference:cast_age:age_mei_adult" not in items
    assert "reference:cast_state:state_mei_apron" in items
    assert "reference:cast:xtr_shop_boy" in items
    assert "reference:crowd:crd_market_crowd" in items
    # Crowds never grow an age/state tree even if a stray node pointed at them.
    assert not any(
        item.startswith("reference:cast_") and item.endswith(":crd_market_crowd")
        for item in items
    )


def test_crowd_stray_ages_are_not_priced(tmp_path: Path) -> None:
    nodes = _people_nodes() + [
        {
            "cid": "age_crowd_adult",
            "fields": {
                "band": "adult",
                "edges": [{"to": "crd_market_crowd", "type": "belongs_to"}],
            },
        }
    ]
    sa = StoryAtomGraph.open(_sa_project(tmp_path, nodes))
    items = expected_items(sa, "references")
    assert "reference:crowd:crd_market_crowd" in items
    assert "reference:cast_age:age_crowd_adult" not in items


def test_crowd_base_uses_nano_banana_2_lite() -> None:
    assert MODEL_ROUTES["cast_crowd"].primary == "google/nano-banana-2-lite"
    assert MODEL_ROUTES["cast_crowd"].fallback == ["google/nano-banana-pro"]


def test_extra_runs_base_then_its_authored_age_and_state(tmp_path: Path) -> None:
    """xtr_ uses cast lineage; crd_ remains a single group plate."""
    from pipeline.media.reference_workflow import _tasks

    nodes = _people_nodes() + [
        {"cid": "age_shop_boy_young", "fields": {
            "cast_id": "xtr_shop_boy", "band": "young",
        }},
        {"cid": "state_shop_boy_apron", "fields": {
            "cast_id": "xtr_shop_boy", "age_id": "age_shop_boy_young", "name": "apron",
        }},
    ]
    sa = StoryAtomGraph.open(_sa_project(tmp_path, nodes))

    tasks = _tasks(sa, include_featured_cast=False)
    by_id = {(task.cid, task.role): task for task in tasks}
    assert ("xtr_shop_boy", "cast") in by_id
    assert ("state_shop_boy_apron", "cast_state") in by_id
    assert by_id[("state_shop_boy_apron", "cast_state")].base is not None
    assert by_id[("state_shop_boy_apron", "cast_state")].base.as_posix().endswith(
        "cast/composites/xtr_shop_boy_ref.png"
    )
