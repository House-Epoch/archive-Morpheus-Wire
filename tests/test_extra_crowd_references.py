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

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
from pipeline.handlers.models import MODEL_ROUTES
from pipeline.media.items import expected_items
from pipeline.media_style import MEDIA_STYLE_PREFIX
from pipeline.storyatom.entity_hydrate import hydrate_entities_from_storyatom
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


def test_hydrate_adds_extras_even_when_featured_cast_already_exist(tmp_path: Path) -> None:
    """Live orchid: v5 already had featured cast, so backfill used to no-op."""
    from pipeline.graph.v5.models import CastNode

    project = _sa_project(tmp_path, _people_nodes())
    graph = SimpleNamespace(
        cast=[
            CastNode(
                cast_id="cast_mei",
                name="Mei",
                role="protagonist",
                description="the florist",
            )
        ],
        ages=[],
        locations=[],
        props=[],
    )

    added = hydrate_entities_from_storyatom(graph, project)

    ids = [node.cast_id for node in graph.cast]
    assert "cast_mei" in ids
    assert "xtr_shop_boy" in ids
    assert "crd_market_crowd" in ids
    assert added["extras"] == 1
    assert added["crowds"] == 1
    assert added["cast"] == 0


def test_hydrate_puts_extras_and_crowds_on_graph_cast(tmp_path: Path) -> None:
    project = _sa_project(tmp_path, _people_nodes())
    graph = SimpleNamespace(cast=[], ages=[], locations=[], props=[])

    added = hydrate_entities_from_storyatom(graph, project)

    ids = [node.cast_id for node in graph.cast]
    assert ids == ["cast_mei", "xtr_shop_boy", "crd_market_crowd"]
    extra = next(node for node in graph.cast if node.cast_id == "xtr_shop_boy")
    crowd = next(node for node in graph.cast if node.cast_id == "crd_market_crowd")
    assert extra.tier == "extra"
    assert extra.description.startswith("a thin boy")
    assert crowd.tier == "crowd"
    assert crowd.genotype.get("how_many") == "a few dozen"
    assert added["cast"] == 1
    assert added["extras"] == 1
    assert added["crowds"] == 1
    assert added["ages"] == 1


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


def _extra_runtime(tmp_path: Path) -> EnsembleMediaRuntime:
    runtime = object.__new__(EnsembleMediaRuntime)
    graph = SimpleNamespace(
        project=SimpleNamespace(media_style="live_clear", media_style_prefix=""),
        world=SimpleNamespace(era="", advancements=""),
    )
    runtime._graph = lambda: graph  # type: ignore[method-assign]
    runtime._species_anatomy_line = lambda cast: ""  # type: ignore[method-assign]
    runtime.project_dir = tmp_path  # type: ignore[attr-defined]
    return runtime


def test_extra_prompt_uses_cast_path_and_keeps_appearance(tmp_path: Path) -> None:
    extra = SimpleNamespace(
        cast_id="xtr_shop_boy",
        name="shop boy",
        role="counter extra",
        description="a thin boy in a faded indigo apron, sleeves rolled",
        species="",
        tier="extra",
        genotype={},
        phenotype={},
    )
    prompt = _extra_runtime(tmp_path)._cast_prompt(extra, kind="base")
    assert prompt.startswith(MEDIA_STYLE_PREFIX["live_clear"].strip())
    assert "faded indigo apron" in prompt
    assert "safe undergarments" not in prompt
    assert "Identity pass only" not in prompt


def test_crowd_base_uses_nano_banana_2_lite() -> None:
    assert MODEL_ROUTES["cast_crowd"].primary == "google/nano-banana-2-lite"
    assert MODEL_ROUTES["cast_crowd"].fallback == ["google/nano-banana-pro"]
