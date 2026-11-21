"""Cast/state reference plates must load the R-REF-CAST preset.

Git history: ``media_runtime._cast_prompt`` used to open
``shared/R_templates/ref_cast.md`` (acac6153 / c3a96df8). Later inlines
dropped the file and started dumping ``cause`` / ``trigger`` — which is how
Mei's bridal-red state asked for a flower shop, and how one plate became a
contact sheet of several Meis.
"""

from __future__ import annotations

from types import SimpleNamespace

from pipeline.ensemble.prompt_stack import read_prompt_module
from pipeline.media_style import MEDIA_STYLE_PREFIX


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
    assert "minimal neutral clothing" in text
    assert "change the outfit of the entity" in text


