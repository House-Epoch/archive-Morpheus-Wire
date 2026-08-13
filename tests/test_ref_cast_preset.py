"""Cast/state reference plates must load the R-REF-CAST preset.

Git history: ``media_runtime._cast_prompt`` used to open
``shared/R_templates/ref_cast.md`` (acac6153 / c3a96df8). Later inlines
dropped the file and started dumping ``cause`` / ``trigger`` — which is how
Mei's bridal-red state asked for a flower shop, and how one plate became a
contact sheet of several Meis.
"""

from __future__ import annotations

from types import SimpleNamespace

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
from pipeline.ensemble.prompt_stack import read_prompt_module
from pipeline.media_style import MEDIA_STYLE_PREFIX


def _runtime() -> EnsembleMediaRuntime:
    runtime = object.__new__(EnsembleMediaRuntime)
    style = MEDIA_STYLE_PREFIX["live_clear"].strip()
    runtime._style = lambda: ("live_clear", style)  # type: ignore[method-assign]
    runtime._graph = lambda: SimpleNamespace(  # type: ignore[method-assign]
        world=SimpleNamespace(
            era="Late Ming Nanjing canal quarter",
            advancements="Hand-poured tallow lamps",
            species_records=[],
        )
    )
    runtime._species_anatomy_line = lambda cast: ""  # type: ignore[method-assign]
    return runtime


def _mei() -> SimpleNamespace:
    return SimpleNamespace(
        cast_id="cast_mei",
        name="Mei",
        tier="key",
        genotype={"species": "human", "gender": "female"},
        phenotype={"hair": "black, wound into the high married knot"},
        species="human",
        description="courtesan of Lu Xian Pavilion",
    )


def _bridal() -> SimpleNamespace:
    return SimpleNamespace(
        state_id="state_mei_red_after_release",
        label="still in bridal red after release",
        age_id="age_mei_adolescent",
        wardrobe={
            "headware": "high knot now sealed with jade pin",
            "top": "deep red bridal robes with long water-sleeves",
            "bottoms": "flowing skirts",
            "footware": "embroidered slippers",
            "register": "formal",
        },
        appearance_delta="jade pin still in place",
        description="red sleeves lifting as she runs, out of breath",
        trigger="released by Min Zhu at lane corner and runs to flower shop",
    )


def test_ref_cast_template_still_holds_the_studio_preset() -> None:
    text = read_prompt_module("shared/R_templates/ref_cast.md")
    assert "White gray gradient background fullbody" in text
    assert "safe undergarments" in text
    assert "plain background" in text


def test_state_prompt_loads_the_preset_and_drops_location_and_wave1() -> None:
    prompt = _runtime()._cast_prompt(_mei(), _bridal(), kind="state")
    assert "White gray" in prompt or "plain background" in prompt or "base composite" in prompt
    assert "deep red bridal robes" in prompt
    assert "jade pin" in prompt
    assert "flower shop" not in prompt
    assert "lane corner" not in prompt
    assert "Min Zhu" not in prompt
    assert "Late Ming" not in prompt
    assert "tallow" not in prompt
    assert "register formal" not in prompt.lower()
    assert "one image" in prompt.lower() or "one still" in prompt.lower()
    assert "not a grid" in prompt.lower()
    assert "Lu Xian Pavilion" not in prompt


def test_age_prompt_uses_identity_and_genotype_preset() -> None:
    age = SimpleNamespace(
        label="Child",
        years="12",
        source_age_id="age_lana_child",
        physiological={"stature": "shorter"},
    )
    prompt = _runtime()._cast_prompt(_mei(), kind="age", age=age)
    assert "Maintain identity of the reference image" in prompt
    assert "defined here [Child (12)]" in prompt
    assert "genotypes" in prompt
    assert "make the age difference clear" in prompt
    assert "shorter" in prompt
    assert "Late Ming" not in prompt


def test_base_prompt_reads_ref_cast_preset() -> None:
    prompt = _runtime()._cast_prompt(_mei(), kind="base")
    assert "safe undergarments" in prompt
    assert "White gray gradient" in prompt
    assert "Late Ming" not in prompt
    assert "one image" in prompt.lower()
