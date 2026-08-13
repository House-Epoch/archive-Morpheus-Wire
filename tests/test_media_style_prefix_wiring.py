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
from pipeline.graph.prompt_assembler import (
    assemble_composite_prompt,
    cast_uploaded_reference_path,
)
from pipeline.handlers.cast_image import _media_style_led_prompt
from pipeline.handlers.models import CastImageInput
from pipeline.media_style import (
    MEDIA_STYLE_PREFIX,
    lead_with_media_style_prefix,
    resolve_media_style_prefix,
)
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


# ── uploaded references ──────────────────────────────────────────────
#
# An operator drop is the one case where the prompt is an EDIT of a supplied
# image rather than a fresh render, and it is the case the prefix wiring kept
# getting wrong: the edit preamble was written ahead of the style, so the
# prefix did not lead at all and the runtime backstop prepended a second copy.
# The cases below cover BOTH failure directions — a missing envelope and a
# doubled one — for cast and prop alike.


def _uploaded_cast_runtime(**kwargs) -> EnsembleMediaRuntime:
    runtime = _stub_runtime(**kwargs)
    runtime._cast_has_user_base_reference = lambda cast: True  # type: ignore[method-assign]
    return runtime


def _storm_state() -> SimpleNamespace:
    return SimpleNamespace(
        wardrobe={"top": "rain coat"},
        label="storm",
        state_id="state_storm",
        age_id="age_adult",
        appearance_delta="soaked through, mud to the hem",
        description="fleeing the flooded quarter",
        trigger="after the levee breaks",
    )


def test_uploaded_cast_prompts_lead_with_prefix() -> None:
    runtime = _uploaded_cast_runtime()
    cast = _stub_cast()
    age = SimpleNamespace(
        label="adult", years="30s", source_age_id="age_adult", physiological={}
    )
    for prompt in (
        runtime._cast_prompt(cast, user_reference=True),
        runtime._cast_prompt(cast, kind="age", age=age, user_reference=True),
        runtime._cast_prompt(
            cast, _storm_state(), kind="state", age=age, user_reference=True
        ),
    ):
        assert prompt.startswith(ANIME)


def test_uploaded_cast_prompt_states_the_style_exactly_once() -> None:
    # The runtime backstop is idempotent, so a prompt that already leads is
    # left alone. Before the fix it did not lead, and this returned two.
    runtime = _uploaded_cast_runtime()
    prompt = runtime._cast_prompt(
        _stub_cast(), _storm_state(), kind="state", user_reference=True
    )
    led = lead_with_media_style_prefix(prompt, ANIME)
    assert led.lower().count(ANIME.lower()) == 1


def test_uploaded_cast_prompt_leads_with_the_onboarding_prefix() -> None:
    runtime = _uploaded_cast_runtime(prefix=CUSTOM)
    assert runtime._cast_prompt(_stub_cast(), user_reference=True).startswith(CUSTOM)


def test_uploaded_cast_prompt_keeps_authored_state_content() -> None:
    # An upload drops PHYSICAL descriptors, never the garments or surface wear.
    # Cause / scene-action used to sneak a location into the plate.
    prompt = _uploaded_cast_runtime()._cast_prompt(
        _stub_cast(), _storm_state(), kind="state", user_reference=True
    )
    assert "rain coat" in prompt
    assert "soaked through, mud to the hem" in prompt
    # Cause / scene-action used to sneak a location into a studio plate.
    assert "fleeing the flooded quarter" not in prompt
    assert "after the levee breaks" not in prompt


def test_uploaded_cast_prompt_still_omits_physical_descriptors() -> None:
    runtime = _uploaded_cast_runtime()
    runtime._species_anatomy_line = lambda cast: "Species anatomy: erect ears, golden mane."  # type: ignore[method-assign]
    cast = SimpleNamespace(
        cast_id="cast_ada",
        name="Ada",
        genotype={"eyes": "bright amber"},
        phenotype={"build": "lean and agile"},
        species="lyran",
        states=[],
    )
    prompt = runtime._cast_prompt(
        cast, _storm_state(), kind="state", user_reference=True
    )
    for leaked in ("bright amber", "lean and agile", "golden mane"):
        assert leaked not in prompt


def test_uploaded_cast_identity_lock_does_not_forbid_the_media_style() -> None:
    # "do not restyle" written flat contradicts the style envelope leading the
    # same prompt, and the lock wins — an anime project rendered photoreal.
    prompt = _uploaded_cast_runtime()._cast_prompt(_stub_cast(), user_reference=True)
    assert "do not restyle" not in prompt.lower()
    assert "media style this prompt opens with" in prompt


def _uploaded_prop_runtime() -> EnsembleMediaRuntime:
    runtime = _stub_runtime()
    runtime._prop_has_user_base_reference = lambda prop: True  # type: ignore[method-assign]
    return runtime


def test_uploaded_prop_grid_prompt_leads_with_prefix() -> None:
    runtime = _uploaded_prop_runtime()
    prop = SimpleNamespace(
        prop_id="prop_lantern", name="lantern", appearance="brass", function="light"
    )
    states = [SimpleNamespace(state_id="lit", label="lit", description="glowing", appearance_delta="")]
    prompt = runtime._prop_state_grid_prompt(prop, states, ANIME)
    assert prompt.startswith(ANIME)
    # The edit preamble follows the style rather than displacing it.
    assert prompt.splitlines()[1].startswith("Edit image:")
    assert lead_with_media_style_prefix(prompt, ANIME).lower().count(ANIME.lower()) == 1


# ── handler-level backstop ───────────────────────────────────────────
#
# The lead used to be enforced only in EnsembleMediaRuntime, which covers its
# own call sites and nothing else. The sidecar and agent lanes build their own
# CastImageInput and went to the provider with no envelope at all.


def _cast_input(**kwargs) -> CastImageInput:
    payload = dict(
        cast_id="cast_ada",
        prompt="Ada stands in the rain.",
        media_style="",
        output_dir=Path("."),
    )
    payload.update(kwargs)
    return CastImageInput(**payload)


def test_handler_leads_a_prompt_that_reached_it_without_the_style() -> None:
    assert _media_style_led_prompt(
        _cast_input(media_style="new_digital_anime")
    ).startswith(ANIME)


def test_handler_leaves_an_already_led_prompt_exactly_alone() -> None:
    led = f"{ANIME} Ada stands in the rain."
    assert _media_style_led_prompt(
        _cast_input(media_style="new_digital_anime", prompt=led)
    ) == led


def test_handler_prefers_the_resolved_prefix_over_the_slug_table() -> None:
    # The runtime stamps the prefix it led with. Resolving from the slug
    # instead would read the onboarding prefix as missing and stack a second,
    # different envelope on the same prompt.
    prompt = f"{CUSTOM} Ada stands in the rain."
    assert _media_style_led_prompt(
        _cast_input(
            media_style="new_digital_anime", media_style_prefix=CUSTOM, prompt=prompt
        )
    ) == prompt


def test_handler_leaves_a_style_less_payload_alone() -> None:
    # Leading with the live_clear fallback would stamp "live action, modern
    # digital photography" onto an anime project — worse than no envelope.
    assert _media_style_led_prompt(_cast_input()) == "Ada stands in the rain."


def test_runtime_stamps_its_resolved_prefix_for_the_handler() -> None:
    runtime = _stub_runtime(prefix=CUSTOM)
    stamped = runtime._with_media_style_lead(_cast_input(media_style="new_digital_anime"))
    assert stamped.media_style_prefix == CUSTOM
    assert stamped.prompt.startswith(CUSTOM)
    # ...and the handler then agrees, instead of adding the table entry too.
    assert _media_style_led_prompt(stamped) == stamped.prompt


# ── graph assembler: uploaded identity ───────────────────────────────
#
# assemble_cast_identity_prompt had no upload awareness at all, so agent-side
# regeneration rebuilt the cast from genotype/phenotype prose and posted
# `reference_images: []` — the operator's drop was silently discarded and the
# render came back as a different person.


def _assembler_cast_graph(**cast_fields):
    fields = dict(
        cast_id="cast_ada",
        name="Ada",
        display_name="Ada",
        identity=SimpleNamespace(
            **{
                field: ""
                for field in (
                    "age_descriptor", "gender", "ethnicity", "head", "eyes", "hair",
                    "face", "skin", "build", "stature", "upperbody", "lowerbody",
                    "physical_description", "species",
                )
            }
        ),
        species="human",
        age="",
        age_variants={},
        composite_path="",
        composite_status="",
    )
    fields.update(cast_fields)
    cast = SimpleNamespace(**fields)
    return SimpleNamespace(
        cast={"cast_ada": cast},
        project=SimpleNamespace(
            media_style="new_digital_anime",
            media_style_prefix="",
            creative_freedom="balanced",
        ),
        world=SimpleNamespace(era="", advancements="", species_records=[]),
        cast_prompt_nodes={},
    )


def test_assembler_reads_the_upload_off_either_graph_shape() -> None:
    assert cast_uploaded_reference_path(
        {"uploaded_base_identity": "cast/composites/cast_ada_ref.png"}
    ) == "cast/composites/cast_ada_ref.png"
    assert cast_uploaded_reference_path(
        {"composite_status": "user_uploaded", "composite_path": "cast/composites/cast_ada_ref.png"}
    ) == "cast/composites/cast_ada_ref.png"
    # A rendered composite is not a supplied identity.
    assert cast_uploaded_reference_path(
        {"composite_status": "complete", "composite_path": "cast/composites/cast_ada_ref.png"}
    ) == ""
    # Nor is an agent-locked one. The agent stamps `agent_locked` after EVERY
    # composite regeneration, so treating it as a supplied identity would make
    # a cast's own first regeneration look like an upload to its second: from
    # then on the assembler edits the previous render instead of the graph
    # identity, drops every authored descriptor, and — since nothing ever
    # clears the status — never renders that cast from its graph again.
    assert cast_uploaded_reference_path(
        {"composite_status": "agent_locked", "composite_path": "cast/composites/cast_ada_ref.png"}
    ) == ""
    # An operator upload still wins in that shape, because the explicit field
    # is checked before the status is consulted at all.
    assert cast_uploaded_reference_path(
        {
            "uploaded_base_identity": "cast/composites/cast_ada_upload.png",
            "composite_status": "agent_locked",
            "composite_path": "cast/composites/cast_ada_ref.png",
        }
    ) == "cast/composites/cast_ada_upload.png"


def test_assembler_ships_the_uploaded_identity_as_a_reference_image() -> None:
    graph = _assembler_cast_graph(
        composite_status="user_uploaded",
        composite_path="cast/composites/cast_ada_ref.png",
    )
    payload = assemble_composite_prompt(graph, "cast_ada")
    assert payload["reference_images"] == ["cast/composites/cast_ada_ref.png"]
    assert payload["prompt"].startswith(ANIME)
    assert "Identity lock" in payload["prompt"]


def test_assembler_upload_prompt_omits_graph_physical_descriptors() -> None:
    graph = _assembler_cast_graph(
        composite_status="user_uploaded",
        composite_path="cast/composites/cast_ada_ref.png",
    )
    graph.cast["cast_ada"].identity.hair = "loose and flowing"
    graph.cast["cast_ada"].identity.eyes = "bright amber"
    prompt = assemble_composite_prompt(graph, "cast_ada")["prompt"]
    assert "loose and flowing" not in prompt
    assert "bright amber" not in prompt


def test_assembler_without_an_upload_is_unchanged() -> None:
    payload = assemble_composite_prompt(_assembler_cast_graph(), "cast_ada")
    assert payload.get("reference_images") is None
    assert payload["prompt"].startswith(ANIME)
    assert "Identity lock" not in payload["prompt"]


def test_assembler_accepts_an_upload_the_caller_resolved() -> None:
    # The legacy CastNode has no `uploaded_base_identity` field, so the agent
    # lane reads it off the richer workspace node and passes it in.
    payload = assemble_composite_prompt(
        _assembler_cast_graph(), "cast_ada",
        uploaded_reference="cast/composites/cast_ada_ref.png",
    )
    assert payload["reference_images"] == ["cast/composites/cast_ada_ref.png"]
