"""The scope vocabulary must agree across the director, Python and the studio.

A scope the director can choose that the studio has never heard of renders as
an unknown project; one the backend rejects fails at creation. Neither is
visible from inside one language, so these tests read the TypeScript source.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from pipeline.llm.director_chat import SCOPES
from pipeline.project_runtime_config import SUPPORTED_PROJECT_SCOPES

TYPES_TS = Path(__file__).resolve().parents[1] / "apps" / "morpheus-studio" / "src" / "types" / "index.ts"


def _ts_project_scope_union() -> set[str]:
    """The `ProjectScope` union from the studio's type declarations."""
    match = re.search(r"export type ProjectScope\s*=\s*([^;]+);", TYPES_TS.read_text(encoding="utf-8"))
    assert match, "ProjectScope union not found in types/index.ts"
    return set(re.findall(r"'([a-z_]+)'", match.group(1)))


@pytest.mark.skipif(not TYPES_TS.is_file(), reason="studio sources are not present in this checkout")
def test_the_studio_knows_every_project_scope() -> None:
    # `agnostic` is the studio's "not decided yet", never a project's scope.
    assert _ts_project_scope_union() - {"agnostic"} == set(SUPPORTED_PROJECT_SCOPES)


def test_the_director_can_choose_every_project_scope() -> None:
    assert set(SCOPES) == set(SUPPORTED_PROJECT_SCOPES)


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
