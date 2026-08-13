"""Reference plates take entity descriptions, not aes_/world dumps."""

from __future__ import annotations

from types import SimpleNamespace

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
from pipeline.graph.prompt_assembler.core import (
    _location_world_grounding,
    _reference_world_prompt,
)
from pipeline.media.reference_workflow import _node_prompt, _row_is_uploaded, _tasks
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
    assert "Ren" in prompt
    assert "supplied reference image is the only source of truth" in prompt
    assert "oilskin" not in prompt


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


def test_generated_location_is_not_treated_as_upload() -> None:
    class _SA:
        media_style_prefix = ""
        production = {
            "artifacts": {
                "loc_high_forest": {
                    "image_artifact_id": "locations/primary/loc_high_forest.png",
                    "kind": "location",
                }
            }
        }
        graph = {"nodes": [], "edges": []}

        def style_led_prompt(self, body: str) -> str:
            return body

        def locations(self):
            return []

        def node(self, cid: str):
            return None

    row = {
        "cid": "loc_high_forest",
        "name": "High Forest",
        "description": "braided living branches with blue-green veins",
        "uploaded_base_identity": "locations/primary/loc_high_forest.png",
    }
    assert _row_is_uploaded(_SA(), row, "location") is False
    prompt = _node_prompt(_SA(), row, role="location")
    assert "braided living branches" in prompt
    assert "Do not rewrite the object or place from prose" not in prompt


def test_subloc_tour_keeps_sa_text_when_parent_was_uploaded() -> None:
    parent = {
        "cid": "loc_high_forest",
        "name": "High Forest",
        "description": "colossal braided branches of Lyr",
        "uploaded_base_identity": "cast/uploads/forest.png",
        "sub_locations": ["subloc_high_forest_dance_terrace"],
    }

    class _SA:
        media_style_prefix = ""
        production = {
            "artifacts": {
                "loc_high_forest": {"modified_by": "ui_upload"},
            }
        }
        graph = {"nodes": [], "edges": []}

        def style_led_prompt(self, body: str) -> str:
            return body

        def locations(self):
            return [parent]

        def node(self, cid: str):
            return parent if cid == "loc_high_forest" else None

    row = {
        "cid": "subloc_high_forest_dance_terrace",
        "name": "dance terrace",
        "description": "glowing bark floor with lantern globes",
        "radial": {"000": "the descending stair", "180": "the rail"},
        "edges": [{"to": "loc_high_forest", "type": "belongs_to"}],
    }
    prompt = _node_prompt(_SA(), row, role="location_tour")
    assert "glowing bark floor" in prompt
    assert "descending stair" in prompt
    assert "Do not rewrite the object or place from prose" not in prompt


def test_location_world_grounding_never_reads_wave1() -> None:
    graph = SimpleNamespace(
        world=SimpleNamespace(era="Ming dynasty", architecture_style="court lattice")
    )
    loc = SimpleNamespace(era="should not ship either", description="rammed earth hall")
    assert _location_world_grounding(graph, "loc_hall", loc=loc) == ""


def test_location_node_prompt_carries_description_not_era() -> None:
    class _SA:
        media_style_prefix = "anime modern, polished 2D."
        production = {}
        graph = {"nodes": [], "edges": []}

        def style_led_prompt(self, body: str) -> str:
            return f"{self.media_style_prefix} {body}"

        def locations(self):
            return []

        def node(self, cid: str):
            return None

    row = {
        "cid": "loc_high_forest",
        "name": "High Forest",
        "description": (
            "A vast living settlement grown from braided branches "
            "with blue-green veins of light underfoot."
        ),
        "era": "Ming dynasty",
        "radial": {"000": "the descending stair"},
    }
    prompt = _node_prompt(_SA(), row, role="location")
    assert "High Forest" in prompt
    assert "braided branches" in prompt
    assert "blue-green veins" in prompt
    assert "Ming" not in prompt
    assert "One empty wide establishing identity reference" in prompt
    # A 16:9 still must not become a six-cell tour.
    assert "21:9 2x3" not in prompt


def test_location_tour_prompt_includes_parent_and_wrap_slices() -> None:
    parent = {
        "cid": "loc_high_forest",
        "name": "High Forest",
        "description": "colossal braided branches of Lyr",
        "sub_locations": ["subloc_high_forest_dance_terrace"],
    }

    class _SA:
        media_style_prefix = "anime modern."
        production = {}
        graph = {"nodes": [], "edges": []}

        def style_led_prompt(self, body: str) -> str:
            return body

        def locations(self):
            return [parent]

        def node(self, cid: str):
            return parent if cid == "loc_high_forest" else None

    row = {
        "cid": "subloc_high_forest_dance_terrace",
        "name": "dance terrace",
        "description": "glowing bark floor with lantern globes",
        "radial": {
            "000": "the descending stair and braided railings",
            "060": "the open circle of dancers",
            "120": "the food terraces further along the spiral",
            "180": "the rail over lower platforms",
            "240": "lantern walks overhead",
            "300": "oldest braided balconies",
        },
        "edges": [{"to": "loc_high_forest", "type": "belongs_to"}],
    }
    prompt = _node_prompt(_SA(), row, role="location_tour")
    assert "Main location: High Forest" in prompt
    assert "colossal braided branches of Lyr" in prompt
    assert "glowing bark floor" in prompt
    assert "descending stair and braided railings" in prompt
    assert "21:9 2x3" in prompt
    assert "Ming" not in prompt


def test_generated_cast_prompt_resolves_species_and_color() -> None:
    species = {
        "cid": "spc_lyran",
        "name": "Lyran",
        "baseline_form": "bipedal feline humanoids with mobile ears and long tails",
        "variation": "males often have fuller manes",
    }

    class _SA:
        media_style_prefix = "anime modern."
        production = {}
        graph = {"nodes": [species], "edges": []}

        def style_led_prompt(self, body: str) -> str:
            return body

        def node(self, cid: str):
            return species if cid == "spc_lyran" else None

        def nodes(self, prefix: str):
            return [species] if prefix == "spc_" else []

    row = {
        "cid": "cast_lyra",
        "name": "Lyra",
        "genotype": "spc_lyran",
        "color": {"eyes": "bright amber", "skin": "warm tawny fur"},
        "era": "Ming dynasty",
    }
    prompt = _node_prompt(_SA(), row, role="cast")
    assert "Lyra" in prompt
    assert "bipedal feline humanoids" in prompt
    assert "warm tawny fur" in prompt
    assert "Ming" not in prompt


def test_state_prompt_includes_wardrobe_and_carried_not_culture_label() -> None:
    prop = {
        "cid": "prop_glowing_drink",
        "name": "glowing drink",
        "description": "cup of luminous blue nectar",
    }

    class _SA:
        media_style_prefix = ""
        production = {}
        graph = {"nodes": [prop], "edges": []}

        def style_led_prompt(self, body: str) -> str:
            return body

        def node(self, cid: str):
            return prop if cid == "prop_glowing_drink" else None

        def nodes(self, prefix: str):
            return []

    row = {
        "cid": "state_kirya_high_forest_party",
        "name": "high forest party",
        "wardrobe": {
            "headware": "bare head",
            "top": "sleeveless woven fiber tunic",
            "bottoms": "short trousers",
            "footware": "bare feet",
            "culture_id": "cul_lyr_forest_idiom",
            "register": "formal",
        },
        "condition": "carrying two glowing drinks",
        "carried": ["prop_glowing_drink"],
    }
    prompt = _node_prompt(_SA(), row, role="cast_state")
    assert "sleeveless woven fiber tunic" in prompt
    assert "glowing drink" in prompt
    assert "luminous blue nectar" in prompt
    assert "cul_lyr_forest_idiom" not in prompt
    assert "formal" not in prompt or "register" not in prompt


def test_prop_prompt_includes_modes() -> None:
    class _SA:
        media_style_prefix = ""
        production = {}

        def style_led_prompt(self, body: str) -> str:
            return body

        def prop_modes(self, prop_id: str):
            return [
                {"cid": "mode_shuttle_landed", "name": "landed", "appearance": "ramp down, steam under hull"},
                {"cid": "mode_shuttle_lifting", "name": "lifting", "appearance": "white-blue landing lights"},
            ]

    row = {
        "cid": "prop_shuttle",
        "name": "interstellar shuttle",
        "description": "dark-hulled civilian shuttle",
    }
    prompt = _node_prompt(_SA(), row, role="prop")
    assert "dark-hulled civilian shuttle" in prompt
    assert "ramp down, steam under hull" in prompt
    assert "white-blue landing lights" in prompt


def test_reference_tasks_include_sublocation_tour_grids() -> None:
    class _SA:
        project_dir = SimpleNamespace  # filled below
        graph = {"nodes": [], "edges": []}

        def cast(self):
            return []

        def nodes(self, prefix: str):
            return []

        def props(self):
            return []

        def locations(self):
            return [
                {
                    "cid": "loc_high_forest",
                    "name": "High Forest",
                    "description": "grown terraces",
                    "sub_locations": ["subloc_high_forest_dance_terrace"],
                }
            ]

        def sublocations(self):
            return [
                {
                    "cid": "subloc_high_forest_dance_terrace",
                    "name": "dance terrace",
                    "description": "glowing bark floor",
                    "radial": {"000": "the stair", "180": "the rail"},
                    "edges": [{"to": "loc_high_forest", "type": "belongs_to"}],
                }
            ]

        def node(self, cid: str):
            if cid == "loc_high_forest":
                return self.locations()[0]
            return None

    from pathlib import Path

    sa = _SA()
    sa.project_dir = Path("/tmp/unused-project")
    tasks = _tasks(sa)
    roles = {(task.cid, task.role) for task in tasks}
    assert ("loc_high_forest", "location") in roles
    assert ("subloc_high_forest_dance_terrace", "location_tour") in roles
    tour = next(task for task in tasks if task.role == "location_tour")
    assert tour.target.as_posix().endswith(
        "locations/subloc_high_forest_dance_terrace_interior_grid.png"
    )


def test_uploaded_cast_skips_the_only_age_plate() -> None:
    from pathlib import Path

    class _SA:
        project_dir = Path("/tmp/unused-project")
        production = {"artifacts": {"cast_lyra": {"modified_by": "ui_upload"}}}
        graph = {"nodes": [], "edges": []}

        def cast(self):
            return [{"cid": "cast_lyra", "name": "Lyra"}]

        def extras(self):
            return []

        def crowds(self):
            return []

        def nodes(self, prefix: str):
            if prefix == "age_":
                return [{"cid": "age_lyra_adult", "cast_id": "cast_lyra", "band": "adult"}]
            if prefix == "state_":
                return []
            return []

        def props(self):
            return []

        def locations(self):
            return []

        def sublocations(self):
            return []

    roles = {(task.cid, task.role) for task in _tasks(_SA())}
    assert ("cast_lyra", "cast") in roles
    assert ("age_lyra_adult", "cast_age") not in roles


def test_uploaded_cast_still_ages_when_a_second_age_exists() -> None:
    from pathlib import Path

    class _SA:
        project_dir = Path("/tmp/unused-project")
        production = {"artifacts": {"cast_lyra": {"modified_by": "ui_upload"}}}
        graph = {"nodes": [], "edges": []}

        def style_led_prompt(self, body: str) -> str:
            return body

        def cast(self):
            return [{"cid": "cast_lyra", "name": "Lyra"}]

        def extras(self):
            return []

        def crowds(self):
            return []

        def nodes(self, prefix: str):
            if prefix == "age_":
                return [
                    {"cid": "age_lyra_adult", "cast_id": "cast_lyra", "band": "adult"},
                    {"cid": "age_lyra_child", "cast_id": "cast_lyra", "band": "child", "label": "child"},
                ]
            return []

        def props(self):
            return []

        def locations(self):
            return []

        def sublocations(self):
            return []

    roles = {(task.cid, task.role) for task in _tasks(_SA())}
    assert ("age_lyra_adult", "cast_age") not in roles
    assert ("age_lyra_child", "cast_age") in roles
    prompt = _node_prompt(
        _SA(),
        {"cid": "age_lyra_child", "cast_id": "cast_lyra", "label": "child", "build": "short"},
        role="cast_age",
    )
    assert "child" in prompt.lower()
    assert "short" not in prompt
    assert "supplied reference image is the only source of truth" in prompt


def test_reference_tasks_include_extras_and_crowds() -> None:
    from pathlib import Path

    class _SA:
        project_dir = Path("/tmp/unused-project")
        graph = {"nodes": [], "edges": []}

        def cast(self):
            return []

        def extras(self):
            return [{"cid": "xtr_cook", "name": "cook", "appearance": "flour-dusted tunic"}]

        def crowds(self):
            return [{"cid": "crd_dancers", "name": "festival dancers", "how_many": "dozens"}]

        def nodes(self, prefix: str):
            return []

        def props(self):
            return []

        def locations(self):
            return []

        def sublocations(self):
            return []

    roles = {(task.cid, task.role) for task in _tasks(_SA())}
    assert ("xtr_cook", "cast") in roles
    assert ("crd_dancers", "crowd") in roles
