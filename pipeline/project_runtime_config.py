from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from core.morpheuswire_contracts import (
    derive_output_size_from_frame_budget,
    normalize_frame_budget,
    # Re-exported: these live in core because `persistence` restores the
    # selection during hydration and may only import persistence or core
    # (tests/test_module_boundaries). Pipeline callers keep importing them
    # from here, next to the other onboarding-config readers.
    onboarding_selection_recorded,  # noqa: F401
    reconcile_project_selection,  # noqa: F401
)

# Stage-1/stage-3 story authoring engines the ensemble runner can delegate to.
STORY_ENGINE_ENSEMBLE = "ensemble"
STORY_ENGINE_STORYATOM = "storyatom"
STORY_ENGINES: tuple[str, ...] = (STORY_ENGINE_ENSEMBLE, STORY_ENGINE_STORYATOM)


def read_onboarding_config(base: Path) -> dict[str, Any]:
    config_path = base / "source_files" / "onboarding_config.json"
    if not config_path.exists():
        return {}
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def _scope_list(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    scopes = [str(item or "").strip().lower() for item in value]
    return list(dict.fromkeys(item for item in scopes if item))


# The scopes a user can choose. Must stay in step with `ProjectScope` in
# apps/morpheus-studio/src/types/index.ts and the cards in lib/projectScopes.ts
# — tests/test_project_scope_vocabulary.py asserts they agree, because a scope
# the backend supports and the frontend has never heard of is a project type
# nobody can create.
SELECTABLE_PROJECT_SCOPES: frozenset[str] = frozenset(
    {"film", "short_story", "comic", "trailer"}
)

# Accepted, never offered.
#
# `music_video` has no pipeline of its own: it maps to Story Atom's
# `short-film` (adapter.WIRE_SCOPE_TO_STORYATOM) and prompt_stack treats it as
# `film`, so it is an alias rather than a form. It stays accepted because
# `ProjectNode.scope` already admits it and graphs on disk may carry it —
# removing it from that Literal would fail validation on load, which is a
# worse outcome than an unused name. It is deliberately absent from the
# selector until it means something the other scopes do not.
#
# Note there is a second, unrelated `music_video` in the `pipeline` enum
# (`story_upload | pitch_idea | music_video`, graph/schema.py). Same word, two
# axes; they are not interchangeable.
RESERVED_PROJECT_SCOPES: frozenset[str] = frozenset({"music_video"})

# Everything a stored project or a CLI invocation may legally carry.
SUPPORTED_PROJECT_SCOPES: frozenset[str] = (
    SELECTABLE_PROJECT_SCOPES | RESERVED_PROJECT_SCOPES
)


def project_scopes_from_config(config: dict[str, Any]) -> list[str]:
    """Ordered active scope list; primary first.

    Reads the multi-scope ``projectScopes`` list, falling back to the legacy
    single ``projectScope`` string so pre-multi-scope configs keep working.

    A project selects one scope (see lib/projectScopes.ts). The list shape
    stays because projects created while the selector was multi-choice carry
    several, and every reader downstream is written against a list.

    Membership validation stays with the callers; the legal set is
    :data:`SUPPORTED_PROJECT_SCOPES`.
    """
    scopes = _scope_list(config.get("projectScopes"))
    if scopes:
        return scopes
    primary = str(config.get("projectScope") or "film").strip().lower() or "film"
    return [primary]


def read_project_scopes(base: Path) -> list[str]:
    return project_scopes_from_config(read_onboarding_config(base))


def active_project_scopes(config: dict[str, Any], primary: str) -> tuple[str, ...]:
    """Scope passes for execution: the project's own selection, primary first.

    The strict graph keeps a single ``ProjectNode.scope``; the selection lives
    in onboarding_config (adding a defaulted field to the content-hashed model
    would break stored content hashes on restamp). The graph scalar is a *copy*
    of that selection, stamped at phase 0 from ``projectScopes[0]``, so when the
    list exists it can only ever be equal to it or stale — never better.

    This used to lead with the graph scalar and append the config list, which
    resolved every disagreement toward the graph. The graph scalar reads
    ``film`` whenever the checkpoint is missing or unreadable — a web pod whose
    replica has not hydrated the graph, or a project that has not run phase 0
    yet — so a comic the user selected in onboarding came back as
    ``("film", "comic")`` and ran BOTH pipelines: the phase-6 job scheduled the
    clip render and the video export for a project whose only deliverable is a
    printed page, and the frame lane rendered per-panel images nothing
    consumes. Same outcome, permanently, for any project whose scope was
    changed after its graph was stamped.

    Legacy configs with no ``projectScopes`` list keep the graph scalar: their
    selection was never recorded, so the graph is the only evidence of it
    (trailer derivatives cloned from film projects rely on this).
    """
    scopes = _scope_list(config.get("projectScopes"))
    if scopes:
        return tuple(scopes)
    lead = str(primary or "film").strip().lower() or "film"
    return (lead,)


def story_engine_from_config(config: dict[str, Any]) -> str:
    """Selected stage-1/stage-3 story authoring engine for one project.

    The ``MORPHEUSWIRE_STORY_ENGINE`` environment key overrides the
    onboarding ``storyEngine`` value.  When neither is set, the default is
    Story Atom (``storyatom``) — Morpheuswire.io stages 1 and 3 call the
    vendor story-atom phases via subprocess and harvest packages. They do
    not persist a second NarrativeGraphV5. Set ``storyEngine`` / the env
    key to ``ensemble`` only for the retained in-process authoring lane
    (unit FakeClient tests and explicit opt-out).

    This deliberately does NOT read ``pipelineEngine`` — the Studio read models
    branch on that key (``pipeline.ensemble.spec.PIPELINE_ENGINE_ALIASES``)
    and story-atom-translated graphs still stamp the ensemble engine id so
    the workspace keeps working.  Unrecognized non-empty values raise instead
    of silently running the wrong engine.
    """
    raw = str(os.getenv("MORPHEUSWIRE_STORY_ENGINE") or "").strip().lower()
    source = "environment key MORPHEUSWIRE_STORY_ENGINE"
    if not raw:
        raw = (
            str(config.get("storyEngine") or config.get("story_engine") or "")
            .strip()
            .lower()
        )
        source = "onboarding storyEngine"
    if not raw:
        return STORY_ENGINE_STORYATOM
    if raw not in STORY_ENGINES:
        raise ValueError(
            f"unsupported story engine {raw!r} from {source}; "
            f"expected one of: {', '.join(STORY_ENGINES)}"
        )
    return raw


def read_story_engine(base: Path) -> str:
    return story_engine_from_config(read_onboarding_config(base))


def compact_identifier_token(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


def posture_from_pose_name(pose_name: str) -> str | None:
    if not pose_name:
        return None
    prefix = pose_name.split("_", 1)[0].lower()
    mapping = {
        "standing": "standing",
        "sitting": "sitting",
        "crouching": "crouching",
        "kneeling": "kneeling",
        "lying": "lying",
        "walking": "walking",
        "running": "running",
        "leaning": "leaning",
        "hunched": "hunched",
    }
    return mapping.get(prefix)


def project_output_size(base: Path, manifest: dict[str, Any] | None = None) -> str:
    config = read_onboarding_config(base)
    frame_budget = (
        config.get("frameBudget")
        or config.get("frame_budget")
        or (manifest or {}).get("frameBudget")
        or (manifest or {}).get("frame_budget")
    )
    if frame_budget not in (None, "", []):
        return derive_output_size_from_frame_budget(frame_budget)
    return "auto"


def project_frame_budget(base: Path, manifest: dict[str, Any] | None = None) -> int | None:
    config = read_onboarding_config(base)
    raw = (
        config.get("frameBudget")
        or config.get("frame_budget")
        or (manifest or {}).get("frameBudget")
        or (manifest or {}).get("frame_budget")
    )
    if raw in (None, "", []):
        return None
    try:
        return normalize_frame_budget(raw)
    except ValueError:
        return None


def count_protagonists(manifest: dict[str, Any], base: Path) -> int:
    cast_entries = manifest.get("cast") or []
    manifest_count = sum(
        1
        for entry in cast_entries
        if isinstance(entry, dict) and str(entry.get("role", "")).strip().lower() == "protagonist"
    )
    if manifest_count:
        return manifest_count

    cast_dir = base / "cast"
    protagonist_count = 0
    for cast_file in cast_dir.glob("*.json"):
        try:
            cast_data = json.loads(cast_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if str(cast_data.get("role", "")).strip().lower() == "protagonist":
            protagonist_count += 1
    return protagonist_count


def resolve_regen_image_size(
    prompt_data: dict[str, Any],
    *,
    prompt_file: Path,
    warn: Callable[[str], None] | None = None,
) -> str:
    size = str(prompt_data.get("size", "")).strip()
    legacy_size = str(prompt_data.get("image_size", "")).strip()

    if size and legacy_size and size != legacy_size:
        raise ValueError(
            f"{prompt_file.name} defines conflicting size keys: size={size!r}, image_size={legacy_size!r}"
        )
    if size:
        return size
    if legacy_size:
        if warn is not None:
            warn(f"  {prompt_file.name}: using legacy prompt key 'image_size' ({legacy_size})")
        return legacy_size
    raise ValueError(f"{prompt_file.name} is missing both 'size' and legacy 'image_size'")


def refine_status_kind(refined_by: str) -> str:
    value = (refined_by or "").strip().lower()
    if value in {"grok-vision", "rep-video"}:
        return "refined"
    if value.startswith("skipped:"):
        return "skipped"
    if value.startswith("failed:"):
        return "failed"
    return "unknown"
