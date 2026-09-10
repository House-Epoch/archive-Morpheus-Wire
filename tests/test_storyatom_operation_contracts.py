from pipeline.storyatom.operation_contracts import operation_contract


def test_frame_render_requires_story_atom_story_plan_only() -> None:
    contract = operation_contract("frame_generation")
    assert contract.story_atom_requires == ("script_authored",)
    assert "pictures_packaged" not in contract.story_atom_requires


def test_script_operation_stops_after_story_plan_authorship() -> None:
    contract = operation_contract("script_generation")
    assert contract.story_atom_produces == ("script_authored",)
    assert contract.production_requires == ("references_complete",)
    assert "pictures_packaged" not in contract.story_atom_produces


def test_phase_five_is_not_an_operation_identity() -> None:
    script = operation_contract("script_generation")
    frames = operation_contract("frame_generation")
    assert script.target_phase == frames.target_phase == 5
    assert script.operation != frames.operation
    assert script.story_atom_produces != frames.story_atom_produces
