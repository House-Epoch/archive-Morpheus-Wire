"""Reference plates take entity descriptions, not aes_/world dumps."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
from pipeline.graph.prompt_assembler.core import (
    _location_world_grounding,
    _reference_world_prompt,
)
from pipeline.media.reference_workflow import (
    _node_prompt,
    _pick_state_base,
    _row_is_uploaded,
    _skip_existing_upload,
    _tasks,
)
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


def test_generated_cast_compatibility_prompt_restores_stored_base_prefix() -> None:
    class _SA:
        media_style_prefix = "live action plate."
        production = {}
        graph = {"nodes": [], "edges": []}

        def style_led_prompt(self, body: str, *, lead_instruction: str = "") -> str:
            return "\n".join(
                part for part in (self.media_style_prefix, lead_instruction, body) if part
            )

    authored = "Ren has a narrow face and a permanent white forelock."
    prompt = _node_prompt(
        _SA(),
        {"cid": "cast_ren", "description": authored},
        role="cast",
        strict_agent_authority=True,
    )
    prefix = (
        "White gray gradient background fullbody image of this character "
        "in safe undergarments, neutral pose."
    )
    assert prompt.splitlines() == ["live action plate.", prefix, authored]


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

        def style_led_prompt(self, body: str, *, lead_instruction: str = "") -> str:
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

        def style_led_prompt(self, body: str, *, lead_instruction: str = "") -> str:
            return f"{lead_instruction}\n{body}".strip()

    row = {
        "cid": "state_ren_rain",
        "name": "comes in from rain",
        "uploaded_base_identity": "cast/uploads/ren.jpg",
        "physical_description": "salt-dulled black hair, lean harbour build",
        "wardrobe": "tarred oilskin, brass hook-and-eye darkened with verdigris",
        "condition": "hem soaked to the knee",
    }
    prompt = _node_prompt(_SA(), row, role="cast_state")
    assert prompt.startswith(
        "Edit image: change the outfit of the entity to match this description."
    )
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

        def style_led_prompt(self, body: str, *, lead_instruction: str = "") -> str:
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

        def style_led_prompt(self, body: str, *, lead_instruction: str = "") -> str:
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

        def style_led_prompt(self, body: str, *, lead_instruction: str = "") -> str:
            return "\n".join(
                part for part in (self.media_style_prefix, lead_instruction, body) if part
            )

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

        def style_led_prompt(self, body: str, *, lead_instruction: str = "") -> str:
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
        "general": "bipedal feline humanoids with mobile ears and long tails",
        "male": "males often have fuller manes",
        "female": "females keep a shorter ruff at the jaw",
    }

    class _SA:
        media_style_prefix = "anime modern."
        production = {}
        graph = {"nodes": [species], "edges": []}

        def style_led_prompt(self, body: str, *, lead_instruction: str = "") -> str:
            return body

        def node(self, cid: str):
            return species if cid == "spc_lyran" else None

        def nodes(self, prefix: str):
            return [species] if prefix == "spc_" else []

    row = {
        "cid": "cast_lyra",
        "name": "Lyra",
        "gender": "female",
        "genotype": "spc_lyran",
        "color": {"eyes": "bright amber", "skin": "warm tawny fur"},
        "era": "Ming dynasty",
    }
    prompt = _node_prompt(_SA(), row, role="cast")
    assert "Lyra" in prompt
    assert "Species: Lyran" in prompt
    assert "warm tawny fur" in prompt
    assert "Ming" not in prompt
    assert "bipedal feline humanoids with mobile ears" in prompt
    assert "shorter ruff at the jaw" in prompt
    assert "fuller manes" not in prompt


def test_age_prompt_is_preset_and_label_only() -> None:
    """Age plates are the age-change preset with the label inserted. Nothing else."""

    class _SA:
        media_style_prefix = "live action, high-contrast cinematic film aesthetic."
        production = {}
        graph = {"nodes": [], "edges": []}

        def style_led_prompt(self, body: str, *, lead_instruction: str = "") -> str:
            return "\n".join(
                part for part in (self.media_style_prefix, lead_instruction, body) if part
            )

    age = {
        "cid": "age_commander_zhao_adult",
        "cast_id": "cast_commander_zhao",
        "label": "Adult (garrison years)",
        "height": "Taller than Min Zhu, the height of a garrison commander",
        "build": "Broad-shouldered from years in armor",
        "face": "Square and unyielding",
        "hair": "Short and neat under the sash",
        "marks": "Calluses on the sword hand",
    }
    prompt = _node_prompt(_SA(), age, role="cast_age")
    assert "Adult (garrison years)" in prompt
    assert "Maintain identity of the reference image" in prompt
    assert "Taller than Min Zhu" not in prompt
    assert "Broad-shouldered" not in prompt
    assert "courtesans like Mei" not in prompt
    assert "Species:" not in prompt
    assert "Coloring:" not in prompt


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

        def style_led_prompt(self, body: str, *, lead_instruction: str = "") -> str:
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

        def style_led_prompt(self, body: str, *, lead_instruction: str = "") -> str:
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
    assert tour.base is not None
    assert tour.base.as_posix().endswith("locations/primary/loc_high_forest.png")


def test_childless_location_gets_primary_then_tour_from_that_still() -> None:
    from pathlib import Path

    class _SA:
        project_dir = Path("/tmp/unused-project")
        graph = {"nodes": [], "edges": []}

        def cast(self):
            return []

        def extras(self):
            return []

        def crowds(self):
            return []

        def nodes(self, prefix: str):
            return []

        def props(self):
            return []

        def locations(self):
            return [
                {
                    "cid": "loc_quay",
                    "name": "Grey Reach quay",
                    "description": "wooden kiosk and brass bell",
                    "radial": {"000": "the bell", "180": "the water"},
                }
            ]

        def sublocations(self):
            return []

    tasks = list(_tasks(_SA()))
    roles = [(task.cid, task.role) for task in tasks]
    assert ("loc_quay", "location") in roles
    assert ("loc_quay", "location_tour") in roles
    assert [task.role for task in tasks if task.cid == "loc_quay"] == [
        "location",
        "location_tour",
    ]
    tour = next(task for task in tasks if task.role == "location_tour")
    assert tour.base is not None
    assert tour.base.as_posix().endswith("locations/primary/loc_quay.png")


def test_generated_single_age_is_drawn_from_the_base() -> None:
    from pathlib import Path

    class _SA:
        project_dir = Path("/tmp/unused-project")
        production = {}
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
            return []

        def props(self):
            return []

        def locations(self):
            return []

        def sublocations(self):
            return []

    tasks = list(_tasks(_SA()))
    roles = {(task.cid, task.role) for task in tasks}
    assert ("cast_lyra", "cast") in roles
    # One age is the base. Do not age-change it.
    assert ("age_lyra_adult", "cast_age") not in roles


def test_single_age_state_points_at_the_base() -> None:
    from pathlib import Path

    class _SA:
        project_dir = Path("/tmp/unused-project")
        production = {}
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
                return [
                    {
                        "cid": "state_lyra_party",
                        "cast_id": "cast_lyra",
                        "age_id": "age_lyra_adult",
                        "wardrobe": {"top": "woven tunic"},
                    }
                ]
            return []

        def props(self):
            return []

        def locations(self):
            return []

        def sublocations(self):
            return []

    tasks = _tasks(_SA())
    state = next(task for task in tasks if task.role == "cast_state")
    assert state.base is not None
    assert state.base.as_posix().endswith("cast/composites/cast_lyra_ref.png")


def test_uploaded_state_is_not_regenerated_from_prose(tmp_path: Path) -> None:
    from pipeline.media.reference_workflow import _ReferenceTask

    target = tmp_path / "cast" / "variants" / "cast_lyron_state.png"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"uploaded")

    class _SA:
        production = {
            "artifacts": {
                "state_lyron_arrival": {
                    "image_artifact_id": target.as_posix(),
                    "source": "user_uploaded",
                }
            }
        }

        def _artifact_available(self, cid: str, key: str) -> bool:
            return cid == "state_lyron_arrival" and key == "image_artifact_id"

    task = _ReferenceTask(
        "state_lyron_arrival",
        "cast_state",
        {"cid": "state_lyron_arrival"},
        target,
        "cast_lyron",
        tmp_path / "cast" / "composites" / "cast_lyron_ref.png",
    )
    assert _skip_existing_upload(_SA(), task) is True


def test_main_adult_among_two_ages_aliases_the_base() -> None:
    from pathlib import Path

    from media.paths import select_main_age_id

    class _SA:
        project_dir = Path("/tmp/unused-project")
        production = {}
        graph = {"nodes": [], "edges": []}

        def cast(self):
            return [{"cid": "cast_zhao", "name": "Zhao"}]

        def extras(self):
            return []

        def crowds(self):
            return []

        def nodes(self, prefix: str):
            if prefix == "age_":
                return [
                    {"cid": "age_commander_zhao_adult", "cast_id": "cast_zhao", "band": "adult"},
                    {"cid": "age_commander_zhao_child", "cast_id": "cast_zhao", "band": "child"},
                ]
            if prefix == "state_":
                return [
                    {
                        "cid": "state_zhao_booth",
                        "cast_id": "cast_zhao",
                        "age_id": "age_commander_zhao_adult",
                        "name": "iron-grey booth",
                        "wardrobe": {"top": "iron-grey coat"},
                    }
                ]
            return []

        def props(self):
            return []

        def locations(self):
            return []

        def sublocations(self):
            return []

    ages = _SA().nodes("age_")
    assert select_main_age_id(ages) == "age_commander_zhao_adult"
    roles = {(task.cid, task.role) for task in _tasks(_SA())}
    assert ("age_commander_zhao_adult", "cast_age") not in roles
    assert ("age_commander_zhao_child", "cast_age") in roles
    state = next(task for task in _tasks(_SA()) if task.role == "cast_state")
    assert state.base is not None
    assert state.base.as_posix().endswith("cast/composites/cast_zhao_ref.png")
    prompt = _node_prompt(
        type("_SA", (), {"media_style_prefix": "live action.", "style_led_prompt": staticmethod(
            lambda body, lead_instruction="": f"{lead_instruction}\n{body}".strip()
        )})(),
        {
            "cid": "state_zhao_booth",
            "name": "iron-grey booth",
            "wardrobe": {"top": "iron-grey coat"},
            "condition": "upright, unsmiling",
        },
        role="cast_state",
    )
    assert prompt.startswith("Edit image: change the outfit of the entity")
    assert "iron-grey coat" in prompt
    assert "upright, unsmiling" in prompt
    assert "different age of life" not in prompt


def test_pick_state_base_uses_age_plate_when_several_ages_exist(tmp_path: Path) -> None:
    ages = [
        {"cid": "age_lyra_child", "cast_id": "cast_lyra"},
        {"cid": "age_lyra_adult", "cast_id": "cast_lyra"},
    ]
    chosen = _pick_state_base(tmp_path, "cast_lyra", "age_lyra_child", ages)
    assert chosen == tmp_path / "cast" / "composites" / "cast_lyra_age_lyra_child_ref.png"


def test_pick_state_base_single_age_uses_the_base(tmp_path: Path) -> None:
    ages = [{"cid": "age_ren_adult", "cast_id": "cast_ren"}]
    composite = tmp_path / "cast" / "composites" / "cast_ren_ref.png"
    composite.parent.mkdir(parents=True)
    composite.write_bytes(b"base")
    chosen = _pick_state_base(tmp_path, "cast_ren", "age_ren_adult", ages)
    assert chosen == composite


def test_pick_state_base_skipped_age_uses_composite(tmp_path: Path) -> None:
    ages = [{"cid": "age_ren_adult", "cast_id": "cast_ren"}]
    composite = tmp_path / "cast" / "composites" / "cast_ren_ref.png"
    composite.parent.mkdir(parents=True)
    composite.write_bytes(b"base")
    chosen = _pick_state_base(
        tmp_path, "cast_ren", "age_ren_adult", ages, age_skipped=True
    )
    assert chosen == composite


def test_pick_state_base_prefers_existing_age_plate_over_composite(
    tmp_path: Path,
) -> None:
    ages = [
        {"cid": "age_lyra_child", "cast_id": "cast_lyra"},
        {"cid": "age_lyra_adult", "cast_id": "cast_lyra"},
    ]
    composite = tmp_path / "cast" / "composites" / "cast_lyra_ref.png"
    age_plate = tmp_path / "cast" / "composites" / "cast_lyra_age_lyra_child_ref.png"
    composite.parent.mkdir(parents=True)
    composite.write_bytes(b"base")
    age_plate.write_bytes(b"child")
    chosen = _pick_state_base(tmp_path, "cast_lyra", "age_lyra_child", ages)
    assert chosen == age_plate


def test_generated_state_prompt_leads_with_the_outfit_edit() -> None:
    class _SA:
        media_style_prefix = "western comic plate."
        production = {}

        def style_led_prompt(self, body: str, *, lead_instruction: str = "") -> str:
            return f"{lead_instruction}\n{body}".strip()

    row = {
        "cid": "state_lyra_party",
        "name": "high forest party",
        "wardrobe": {"top": "woven tunic", "bottoms": "short trousers"},
        "condition": "carrying two drinks",
    }
    prompt = _node_prompt(_SA(), row, role="cast_state")
    assert prompt.startswith(
        "Edit image: change the outfit of the entity to match this description."
    )
    assert "woven tunic" in prompt


def test_tour_prompt_segments_and_labels_orbital_cells() -> None:
    class _SA:
        media_style_prefix = "anime modern."
        production = {}
        graph = {"nodes": [], "edges": []}

        def style_led_prompt(self, body: str, *, lead_instruction: str = "") -> str:
            return body

        def node(self, cid: str):
            return None

        def locations(self):
            return []

    row = {
        "cid": "loc_high_forest",
        "name": "High Forest",
        "description": "grown terraces",
        "orbital": {
            "000": "the outer spiral from the east",
            "060": "the canopy rim",
            "120": "the far platforms",
            "180": "the descending trunk road",
            "240": "the western braids",
            "300": "the approach stair",
        },
    }
    prompt = _node_prompt(_SA(), row, role="location_tour", tour_family="orbital")
    assert "orbital 000" in prompt
    assert "outer spiral from the east" in prompt
    assert "Segment and label" in prompt
    assert "northwest" not in prompt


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

        def style_led_prompt(self, body: str, *, lead_instruction: str = "") -> str:
            return "\n".join(part for part in (lead_instruction, body) if part)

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
