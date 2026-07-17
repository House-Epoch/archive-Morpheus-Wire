from __future__ import annotations

import pytest

from pipeline.ensemble.prompt_stack import (
    ROLE_CONTRACTS,
    assemble_prompt_stack,
    read_prompt_module,
)


@pytest.mark.parametrize("role", tuple(ROLE_CONTRACTS))
@pytest.mark.parametrize("scope", ("film", "comic", "trailer"))
def test_each_named_role_assembles_its_own_scope_and_directive(role: str, scope: str) -> None:
    stack = assemble_prompt_stack(
        role,
        scope=scope,
        creativity="strict",
        media_style="live_clear",
        media_style_prefix="cinematic live action",
    )
    role_path, contract_name = ROLE_CONTRACTS[role]

    assert role_path in stack.source_paths
    assert stack.contract_name == contract_name
    assert stack.directive == read_prompt_module(role_path)
    assert stack.context_preamble.startswith("MODULE F")
    assert "MODULE D" in stack.system_prompt
    assert scope in stack.system_prompt.lower()
