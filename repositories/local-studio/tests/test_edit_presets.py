"""Preset catalogue: strict placeholder resolution over hashable prompt modules."""
from __future__ import annotations

import pytest

from pipeline.ensemble.edit_presets import (
    EDIT_PRESETS,
    preset_catalogue,
    preset_hash,
    preset_template,
    render_preset,
)


def test_catalogue_ships_the_northstar_presets() -> None:
    by_id = {preset.preset_id: preset for preset in preset_catalogue()}

    assert set(by_id) == {
        "replace_entity",
        "edit_textual_difference",
        "reframe_outpaint",
        "age_change",
        "outfit_change",
    }
    assert by_id["outfit_change"].mode == "edit"
    assert by_id["outfit_change"].requires_reference is True
    assert by_id["outfit_change"].scope == "entity_state"
    assert by_id["outfit_change"].placeholders == ()
    assert by_id["replace_entity"].mode == "replace"
    assert by_id["replace_entity"].requires_reference is True
    assert by_id["replace_entity"].placeholders == ("prior_description", "entity_name")
    assert by_id["edit_textual_difference"].mode == "edit"
    assert by_id["edit_textual_difference"].requires_reference is False
    assert by_id["reframe_outpaint"].placeholders == ()


def test_replace_entity_resolves_exactly() -> None:
    prompt = render_preset(
        "replace_entity",
        prior_description="the woman in the red coat",
        entity_name="Nova",
    )

    assert prompt == (
        "edit image swap the entity defined with the new entity proffessionally seemlessly "
        "merged with the new lighting and coloring, maintain targets pose and position. "
        "Swap the targeted cast the woman in the red coat of image1 with the new entity "
        "Nova, exactly matching the attached reference. Change nothing else about the "
        "composition."
    )


def test_age_of_life_label_does_not_ship_a_raw_cid() -> None:
    from types import SimpleNamespace

    from pipeline.ensemble.edit_presets import age_of_life_label, humanize_age_of_life

    assert humanize_age_of_life("age_aqiao_child") == "child"
    assert age_of_life_label(
        SimpleNamespace(source_age_id="age_aqiao_child", label="", years="13")
    ) == "child (13)"
    assert age_of_life_label({"cid": "age_mei_adult", "label": "adult"}) == "adult"


def test_age_change_resolves_exactly() -> None:
    prompt = render_preset("age_change", age_of_life="College (19)")

    assert prompt == (
        "Maintain identity of the reference image. Get a new image of a different "
        "age of life defined here [College (19)]. Maintain identity and genotypes "
        "but make the age difference clear."
    )


def test_outfit_change_resolves_exactly() -> None:
    prompt = render_preset("outfit_change")

    assert prompt == (
        "Edit image: change the outfit of the entity to match this description."
    )


def test_textual_difference_resolves_exactly() -> None:
    prompt = render_preset(
        "edit_textual_difference", textual_difference="hair is now silver"
    )

    assert prompt == (
        "Apply only this difference: hair is now silver. "
        "Preserve identity, composition, framing, lighting."
    )


def test_missing_and_undeclared_placeholders_fail_loudly() -> None:
    with pytest.raises(ValueError, match="missing placeholder"):
        render_preset("replace_entity", prior_description="x")
    with pytest.raises(ValueError, match="missing placeholder"):
        render_preset("replace_entity", prior_description="", entity_name="Nova")
    with pytest.raises(ValueError, match="undeclared placeholders"):
        render_preset(
            "edit_textual_difference",
            textual_difference="x",
            entity_name="Nova",
        )
    with pytest.raises(KeyError):
        render_preset("not_a_preset")


def test_templates_are_prompt_modules_with_stable_hashes() -> None:
    for preset_id, preset in EDIT_PRESETS.items():
        template = preset_template(preset_id)
        assert template.strip(), preset_id
        digest = preset_hash(preset_id)
        assert len(digest) == 64 and digest == preset_hash(preset_id)
        # Declared placeholders and template placeholders must agree — the
        # render-time drift guard depends on it.
        for name in preset.placeholders:
            assert "{" + name + "}" in template
