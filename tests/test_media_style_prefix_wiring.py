"""The media-style prefix must lead every image-generation prompt.

Regression tests for the bug where several image lanes dropped the prefix
entirely or injected the raw media_style slug (e.g. the literal text
``live_clear``) instead of the prefix prose.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
from pathlib import Path
from types import SimpleNamespace

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
from pipeline.handlers.location_grid import (
    build_grid_prompt,
    build_spatial_bypass_grid_prompt,
    build_spatial_tour_grid_prompt,
    build_spectrum_grid_prompt,
)
from pipeline.media_style import MEDIA_STYLE_PREFIX, resolve_media_style_prefix
from pipeline.storyatom.frame_prompt import assemble_storyatom_shot_prompt

ROOT = Path(__file__).resolve().parents[1]
ANIME = MEDIA_STYLE_PREFIX["new_digital_anime"].strip()
LIVE_CLEAR = MEDIA_STYLE_PREFIX["live_clear"].strip()
CUSTOM = "hand-painted watercolor storybook aesthetic."


# ── resolver ─────────────────────────────────────────────────────────


def test_onboarding_prefix_wins_over_slug() -> None:
    assert resolve_media_style_prefix(CUSTOM, "new_digital_anime") == CUSTOM


def test_slug_resolves_through_table() -> None:
    assert resolve_media_style_prefix("", "new_digital_anime") == ANIME
    assert resolve_media_style_prefix(None, None) == LIVE_CLEAR


def test_prefix_prose_passes_through_unchanged() -> None:
    # Callers holding resolved prefix text (not a slug) get it back verbatim.
    assert resolve_media_style_prefix(None, ANIME) == ANIME


# ── location grid builders ───────────────────────────────────────────


def test_spatial_bypass_grid_prompt_leads_with_prefix() -> None:
    prompt = build_spatial_bypass_grid_prompt(
        base_prompt="a dockside warehouse", media_style="new_digital_anime"
    )
    assert prompt.startswith(ANIME)
    assert "live_clear" not in prompt
    assert "the approved project style" not in prompt


def test_spatial_tour_grid_prompt_leads_with_prefix() -> None:
    prompt = build_spatial_tour_grid_prompt(
        base_prompt="a dockside warehouse", media_style=ANIME
    )
    assert prompt.startswith(ANIME)


def test_default_grid_mode_routes_to_2x3_tour_with_prefix() -> None:
    # interior/exterior template types force the product 2x3 six-view tour.
    prompt = build_grid_prompt(
        "a dockside warehouse",
        template_type="interior",
        media_style="new_digital_anime",
    )
    assert prompt.startswith(ANIME)
    assert "2x3" in prompt


def test_cardinal_grid_prompt_leads_with_prefix() -> None:
    prompt = build_grid_prompt(
        "a dockside warehouse",
        template_type="interior",
        media_style="new_digital_anime",
        grid_mode="cardinal_2x2",
    )
    assert prompt.startswith(ANIME)


def test_spectrum_grid_prompt_leads_with_prefix_in_all_densities() -> None:
    for density in ("full", "slim"):
        prompt = build_spectrum_grid_prompt(
            "a dockside warehouse",
            media_style="new_digital_anime",
            prompt_density=density,
        )
        assert prompt.startswith(ANIME), density


def test_grid_builders_fall_back_to_live_clear_when_style_missing() -> None:
    prompt = build_spatial_bypass_grid_prompt(base_prompt="a warehouse")
    assert prompt.startswith(LIVE_CLEAR)


def test_grid_builders_do_not_duplicate_style_led_base_prompt() -> None:
    # assemble_location_prompt leads its flat prompt with the same prefix the
    # grid wrapper leads with — the envelope must appear exactly once.
    styled_base = f"{ANIME} Cinematic wide establishing shot. Dock."
    for builder in (
        lambda: build_spatial_tour_grid_prompt(base_prompt=styled_base, media_style=ANIME),
        lambda: build_spatial_bypass_grid_prompt(base_prompt=styled_base, media_style=ANIME),
        lambda: build_grid_prompt(styled_base, template_type="interior", media_style=ANIME, grid_mode="cardinal_2x2"),
        lambda: build_spectrum_grid_prompt(styled_base, media_style=ANIME, prompt_density="full"),
    ):
        prompt = builder()
        assert prompt.startswith(ANIME)
        assert prompt.lower().count(ANIME.lower()) == 1, prompt[:300]


# ── graph prompt assembler ───────────────────────────────────────────


def _assembler_graph(media_style: str = "new_digital_anime", prefix: str = ""):
    from pipeline.graph.schema import LocationNode, NarrativeGraph, ProjectNode, PropNode

    graph = NarrativeGraph.model_construct()
    graph.project = ProjectNode.model_construct(
        media_style=media_style, media_style_prefix=prefix, aspect_ratio="16:9"
    )
    graph.locations = {"loc_a": LocationNode.model_construct(location_id="loc_a", name="Dock")}
    graph.props = {"prop_a": PropNode.model_construct(prop_id="prop_a", name="Lantern")}
    return graph


def test_assembler_location_and_prop_prompts_lead_with_separated_prefix() -> None:
    from pipeline.graph.prompt_assembler.core import (
        assemble_location_prompt,
        assemble_prop_prompt,
    )

    graph = _assembler_graph()
    location_prompt = assemble_location_prompt(graph, "loc_a")["prompt"]
    prop_prompt = assemble_prop_prompt(graph, "prop_a")["prompt"]
    # The resolver strips the stored prefix, so the assembler must join with
    # an explicit space — regression: "…material rendering.Cinematic…".
    assert location_prompt.startswith(ANIME + " Cinematic")
    assert prop_prompt.startswith(ANIME + " Detailed")


def test_assembler_onboarding_prefix_gets_separator() -> None:
    from pipeline.graph.prompt_assembler.core import assemble_location_prompt

    graph = _assembler_graph(media_style="live_clear", prefix=CUSTOM)
    prompt = assemble_location_prompt(graph, "loc_a")["prompt"]
    assert prompt.startswith(CUSTOM + " Cinematic")
    assert f"{CUSTOM}Cinematic" not in prompt


def test_assembler_resolves_prefix_through_canonical_resolver() -> None:
    from pipeline.graph.prompt_assembler.core import _resolve_style_prefix

    assert _resolve_style_prefix(_assembler_graph()) == ANIME
    assert _resolve_style_prefix(_assembler_graph(media_style="", prefix=CUSTOM)) == CUSTOM
    assert _resolve_style_prefix(_assembler_graph(media_style="")) == LIVE_CLEAR


# ── ensemble media runtime ───────────────────────────────────────────


def _stub_runtime(media_style: str = "new_digital_anime", prefix: str = "") -> EnsembleMediaRuntime:
    runtime = object.__new__(EnsembleMediaRuntime)
    graph = SimpleNamespace(
        project=SimpleNamespace(media_style=media_style, media_style_prefix=prefix),
        world=SimpleNamespace(era="near future", advancements="solar sails"),
    )
    runtime._graph = lambda: graph  # type: ignore[method-assign]
    runtime._species_anatomy_line = lambda cast: ""  # type: ignore[method-assign]
    return runtime


def _stub_cast() -> SimpleNamespace:
    return SimpleNamespace(
        cast_id="cast_ada", name="Ada", genotype={}, phenotype={}, species="", states=[]
    )


def test_style_resolves_slug_to_prefix_text() -> None:
    slug, style = _stub_runtime()._style()
    assert slug == "new_digital_anime"
    assert style == ANIME


def test_style_prefers_onboarding_prefix() -> None:
    _, style = _stub_runtime(prefix=CUSTOM)._style()
    assert style == CUSTOM


def test_cast_prompts_lead_with_prefix() -> None:
    runtime = _stub_runtime()
    cast = _stub_cast()
    age = SimpleNamespace(
        label="adult", years="30s", source_age_id="age_adult", physiological={}
    )
    state = SimpleNamespace(
        wardrobe={"top": "rain coat"},
        label="storm",
        state_id="state_storm",
        age_id="age_adult",
        appearance_delta="",
        description="",
        trigger="",
    )
    assert runtime._cast_prompt(cast).startswith(ANIME)
    assert runtime._cast_prompt(cast, kind="age", age=age).startswith(ANIME)
    assert runtime._cast_prompt(cast, state, kind="state", age=age).startswith(ANIME)


# ── story atom frame prompt ──────────────────────────────────────────


def test_storyatom_shot_prompt_carries_prefix_after_hidden_instruction() -> None:
    frame = SimpleNamespace(image_prompt="Ada boards the tram.")
    prompt = assemble_storyatom_shot_prompt(frame, media_style_prefix=ANIME)
    lines = prompt.splitlines()
    # Product shape: hidden instruction leads, media-style prefix is line 2.
    assert lines[0].startswith("[")
    assert lines[1] == ANIME


# ── shared R templates ───────────────────────────────────────────────


def test_prop_and_comic_templates_lead_with_style_token() -> None:
    template_root = ROOT / "agent_prompts" / "shared" / "R_templates"
    for name in ("ref_prop.md", "comic_page.md"):
        first_line = (template_root / name).read_text(encoding="utf-8").splitlines()[0]
        assert first_line.startswith("{style_token_qualities}"), name


# ── graph_generate_assets state-variant edit prompts ─────────────────


def _load_generate_assets_module():
    path = ROOT / "pipeline" / "agent" / "skills" / "graph_generate_assets"
    loader = importlib.machinery.SourceFileLoader("graph_generate_assets_prefix_test", str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def test_state_variant_edit_prompts_lead_with_prefix() -> None:
    module = _load_generate_assets_module()
    cast = SimpleNamespace(name="Ada", cast_id="cast_ada")
    variant = SimpleNamespace(state_tag="storm", clothing="rain coat")
    prompt = module._variant_edit_prompt(cast, variant, style_prefix=ANIME)
    assert prompt.startswith(ANIME)

    prop = SimpleNamespace(name="lantern", prop_id="prop_lantern", description="", appearance="", use="")
    prop_variant = SimpleNamespace(state_tag="lit", name="", description="glowing", appearance="", operation="", use="", states=[])
    prop_prompt = module._prop_variant_edit_prompt(prop, prop_variant, style_prefix=ANIME)
    assert prop_prompt.startswith(ANIME)


def test_graph_style_prefix_resolves_from_project_node() -> None:
    module = _load_generate_assets_module()
    graph = SimpleNamespace(
        project=SimpleNamespace(media_style="new_digital_anime", media_style_prefix="")
    )
    assert module._graph_style_prefix(graph) == ANIME
