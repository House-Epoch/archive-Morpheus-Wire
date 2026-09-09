from __future__ import annotations

from pipeline.ensemble.worker_bridge import (
    DIRECT_PHASE_BY_OPERATION,
    build_command_plan,
    parse_args,
)
from pipeline.storyatom.operation_contracts import operation_contract


def test_script_generation_stops_story_atom_after_stage_three(tmp_path) -> None:
    args = parse_args(
        [
            "--project-dir",
            str(tmp_path),
            "--project-id",
            "project",
            "--target-phase",
            "5",
            "--operation",
            "script_generation",
        ]
    )
    plan = build_command_plan(args)
    assert [label for label, _command in plan] == ["Story_Atom_authoring_stage_3"]
    assert all(
        "--stage" not in command or command[command.index("--stage") + 1] != "4"
        for _label, command in plan
    )


def test_frame_operation_is_morpheus_owned_after_script() -> None:
    contract = operation_contract("frame_generation")
    assert contract.story_atom_requires == ("script_authored",)
    assert "pictures_packaged" not in contract.story_atom_requires
    assert "pictures_packaged" not in contract.story_atom_produces
    assert DIRECT_PHASE_BY_OPERATION["frame_generation"] is None
