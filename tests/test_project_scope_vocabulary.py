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


def _ts_default_media_style_by_scope() -> dict[str, str]:
    """The studio's scope -> starting style table."""
    text = SCOPES_TS.read_text(encoding="utf-8")
    block = text[text.index("DEFAULT_MEDIA_STYLE_BY_SCOPE"):]
    block = block[: block.index("}")]
    return dict(re.findall(r"(\w+):\s*'([a-z_0-9]+)'", block))


@_SKIP
def test_the_studio_starts_each_scope_on_the_same_style_python_does() -> None:
    """Both sides pick the starting style, so both have to agree on it.

    The wizard chooses the visual language on step 1 and the scope on step 2,
    so the studio applies the scope's default itself rather than waiting for
    the backend to answer. That is a second copy of the table, and a second
    copy is only safe while something compares them.
    """
    from pipeline.media_style import DEFAULT_MEDIA_STYLE_BY_SCOPE

    assert _ts_default_media_style_by_scope() == DEFAULT_MEDIA_STYLE_BY_SCOPE


@_SKIP
def test_the_studio_and_python_agree_on_the_fallback_style() -> None:
    from pipeline.media_style import DEFAULT_MEDIA_STYLE

    text = SCOPES_TS.read_text(encoding="utf-8")
    match = re.search(r"DEFAULT_MEDIA_STYLE:\s*MediaStyle\s*=\s*'([a-z_0-9]+)'", text)
    assert match, "DEFAULT_MEDIA_STYLE not found in lib/projectScopes.ts"
    assert match.group(1) == DEFAULT_MEDIA_STYLE


def test_a_comic_does_not_start_on_a_live_action_style() -> None:
    """The bug this table exists for.

    Every project started on `live_clear` — "live action, modern digital
    photography aesthetic ... ultra-sharp clinical resolution" — whatever it
    was making. A comic is drawn, so its pages came out photographic instead of
    inked, and because `live_clear` is a live-action style it also went through
    live-action upscaling. Live on 2026-08-05 every comic on the instance
    carried it.
    """
    from pipeline.handlers.models import is_live_action
    from pipeline.media_style import MEDIA_STYLE_PREFIX, default_media_style_for_scope

    comic_style = default_media_style_for_scope("comic")
    assert comic_style == "western_comic"
    assert not is_live_action(comic_style)
    assert MEDIA_STYLE_PREFIX[comic_style].startswith("western comic,")


def test_every_scope_starts_on_a_real_style() -> None:
    from pipeline.media_style import MEDIA_STYLE_PREFIX, default_media_style_for_scope

    for scope in SUPPORTED_PROJECT_SCOPES:
        assert default_media_style_for_scope(scope) in MEDIA_STYLE_PREFIX
    # Unknown, empty and None all fall back rather than raising: the resolver
    # is called with whatever a stored config happens to hold.
    for value in ("", None, "podcast"):
        assert default_media_style_for_scope(value) in MEDIA_STYLE_PREFIX


def test_the_shot_scopes_keep_the_live_action_default() -> None:
    # Only a scope whose medium contradicts the default belongs in the table.
    from pipeline.media_style import DEFAULT_MEDIA_STYLE, default_media_style_for_scope

    for scope in ("film", "short_story", "trailer"):
        assert default_media_style_for_scope(scope) == DEFAULT_MEDIA_STYLE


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
