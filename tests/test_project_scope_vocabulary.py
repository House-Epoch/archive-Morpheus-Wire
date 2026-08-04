"""The scope vocabulary must agree across Python and the studio.

A scope the backend supports and the frontend has never heard of is a project
type nobody can create; a scope the frontend offers and the backend rejects is
a project that fails at creation. Neither is visible from inside one language,
which is how `music_video` came to be a valid scope in every Python layer
(`ProjectNode.scope`, the runner validator, the story-atom CLI) and unknown to
`ProjectScope` in TypeScript.

These tests read the TypeScript sources rather than a copy of them, so the
check keeps meaning something when either side moves.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from pipeline.graph.v5.models import ProjectNode
from pipeline.project_runtime_config import (
    RESERVED_PROJECT_SCOPES,
    SELECTABLE_PROJECT_SCOPES,
    SUPPORTED_PROJECT_SCOPES,
)

STUDIO = Path(__file__).resolve().parents[1] / "apps" / "morpheus-studio" / "src"
TYPES_TS = STUDIO / "types" / "index.ts"
SCOPES_TS = STUDIO / "lib" / "projectScopes.ts"

_SKIP = pytest.mark.skipif(
    not TYPES_TS.is_file() or not SCOPES_TS.is_file(),
    reason="studio sources are not present in this checkout",
)


def _ts_project_scope_union() -> set[str]:
    """The `ProjectScope` union from the studio's type declarations."""
    match = re.search(r"export type ProjectScope\s*=\s*([^;]+);", TYPES_TS.read_text(encoding="utf-8"))
    assert match, "ProjectScope union not found in types/index.ts"
    return set(re.findall(r"'([a-z_]+)'", match.group(1)))


def _ts_selector_ids() -> set[str]:
    """The scope ids the onboarding selector actually offers."""
    text = SCOPES_TS.read_text(encoding="utf-8")
    block = text[text.index("PROJECT_SCOPE_OPTIONS"):]
    return set(re.findall(r"id:\s*'([a-z_]+)'", block))


@_SKIP
def test_typescript_union_matches_the_selectable_python_scopes() -> None:
    assert _ts_project_scope_union() == set(SELECTABLE_PROJECT_SCOPES)


@_SKIP
def test_the_selector_offers_every_selectable_scope() -> None:
    assert _ts_selector_ids() == set(SELECTABLE_PROJECT_SCOPES)


@_SKIP
def test_reserved_scopes_are_not_offered_anywhere_in_the_studio() -> None:
    # The point of "reserved": accepted on load, never presented as a choice.
    for scope in RESERVED_PROJECT_SCOPES:
        assert scope not in _ts_project_scope_union()
        assert scope not in _ts_selector_ids()


def test_reserved_scopes_still_load_on_a_stored_graph() -> None:
    # Why they are not simply deleted: `ProjectNode.scope` already admits them
    # and graphs on disk may carry one. Dropping the value from the Literal
    # would fail validation on load — worse than an unused name.
    for scope in RESERVED_PROJECT_SCOPES:
        node = ProjectNode(project_id="p1", scope=scope)
        assert node.scope == scope


def test_every_supported_scope_is_a_value_the_graph_model_admits() -> None:
    for scope in SUPPORTED_PROJECT_SCOPES:
        assert ProjectNode(project_id="p1", scope=scope).scope == scope


def test_the_graph_model_admits_nothing_beyond_the_supported_set() -> None:
    annotation = ProjectNode.model_fields["scope"].annotation
    from typing import get_args

    assert set(get_args(annotation)) == set(SUPPORTED_PROJECT_SCOPES)


def test_selectable_and_reserved_do_not_overlap() -> None:
    assert not (SELECTABLE_PROJECT_SCOPES & RESERVED_PROJECT_SCOPES)
    assert SUPPORTED_PROJECT_SCOPES == SELECTABLE_PROJECT_SCOPES | RESERVED_PROJECT_SCOPES


def test_an_unsupported_scope_is_rejected_rather_than_stored() -> None:
    with pytest.raises(Exception):
        ProjectNode(project_id="p1", scope="podcast")
