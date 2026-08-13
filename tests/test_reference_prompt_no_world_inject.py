"""Reference plates take entity descriptions, not aes_/world dumps."""

from __future__ import annotations

from types import SimpleNamespace

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
from pipeline.graph.prompt_assembler.core import (
    _location_world_grounding,
    _reference_world_prompt,
)
from pipeline.media.reference_workflow import _node_prompt
from pipeline.media_style import resolve_media_style_prefix


def test_generated_cast_prompt_does_not_inject_world_era() -> None:
    runtime = EnsembleMediaRuntime.__new__(EnsembleMediaRuntime)
    style = resolve_media_style_prefix(None, "live_clear")
    runtime._style = lambda: ("live_clear", style)  # type: ignore[method-assign]
    runtime._graph = lambda: SimpleNamespace(  # type: ignore[method-assign]
        world=SimpleNamespace(
            era="Ming dynasty",
            advancements="forbidden modern dye",
            species_records=[],
        )
    )
    cast = SimpleNamespace(
        cast_id="cast_ren",
        name="Ren",
        genotype={"line": "harbour"},
        phenotype={"hair": "salt-dulled black"},
        species="human",
    )
    prompt = runtime._cast_prompt(cast, kind="base")
    assert "Era:" not in prompt
    assert "Advancements:" not in prompt
    assert "Ming" not in prompt
    assert "salt-dulled black" in prompt


def test_reference_world_prompt_is_empty_for_every_identity_lane() -> None:
    graph = SimpleNamespace(
        project=SimpleNamespace(media_style="live_clear", media_style_prefix=""),
        visual=SimpleNamespace(media_style=""),
        world=SimpleNamespace(era="Ming", visuals="wet stone", technology_level="hand tools"),
    )
    for category in ("cast", "location", "prop", "frame"):
        assert _reference_world_prompt(graph, category) == ""


def test_uploaded_cast_node_prompt_omits_body_prose() -> None:
    class _SA:
        media_style_prefix = "live action plate."
        production = {"cast_ren": {"source": "user_uploaded"}}

        def style_led_prompt(self, body: str) -> str:
            return body

    row = {
        "cid": "cast_ren",
        "name": "Ren",
        "uploaded_base_identity": "cast/uploads/ren.jpg",
        "physical_description": "long earth-brown hair",
        "wardrobe": "oilskin",
    }
    prompt = _node_prompt(_SA(), row, role="cast")
    assert "long earth-brown hair" not in prompt
    assert "uploaded image is the only source of truth" in prompt
    assert "Ren" in prompt


def test_uploaded_state_prompt_is_wardrobe_only() -> None:
    class _SA:
        media_style_prefix = "live action plate."
        production = {"state_ren_rain": {"source": "user_uploaded"}}

        def style_led_prompt(self, body: str) -> str:
            return body

    row = {
        "cid": "state_ren_rain",
        "name": "comes in from rain",
        "uploaded_base_identity": "cast/uploads/ren.jpg",
        "physical_description": "salt-dulled black hair, lean harbour build",
        "wardrobe": "tarred oilskin, brass hook-and-eye darkened with verdigris",
        "condition": "hem soaked to the knee",
    }
    prompt = _node_prompt(_SA(), row, role="cast_state")
    assert "salt-dulled black hair" not in prompt
    assert "lean harbour build" not in prompt
    assert "tarred oilskin" in prompt
    assert "hem soaked to the knee" in prompt
    assert "Wardrobe and surface condition only" in prompt


def test_location_world_grounding_never_reads_wave1() -> None:
    graph = SimpleNamespace(
        world=SimpleNamespace(era="Ming dynasty", architecture_style="court lattice")
    )
    loc = SimpleNamespace(era="should not ship either", description="rammed earth hall")
    assert _location_world_grounding(graph, "loc_hall", loc=loc) == ""
