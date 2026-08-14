"""Which rendered reference belongs to which Story Atom node.

Story Atom says a shot shows `cast_keeper at age_keeper_adult ·
state_keeper_lighthouse_working`. It does not say what that looks like — it
mints no media, per the contract. Morpheus rendered a picture for that exact
state, and this is the index that connects the two: **Story Atom cid → the
reference image that IS it.**

An overlay, not a second graph. Nothing here re-authors anything; it maps ids
Story Atom already declared onto artifacts Morpheus already produced, and lives
entirely on the Morpheus side.

Why it exists: props and locations were already mapped this way in
`production_state.json` (`prop_ledger` → its grid, `mode_ledger_closed` → the
same, `subloc_lighthouse_quarters` → its plate), and cast was not — the overlay
parser returns `None` for `cast/variants/<cast>_<age>_<state>.png` and mashes
`cast/composites/<cast>_<age>_ref.png` into one concatenated key. So on a
34-frame film every shot packed a location reference, a prop reference, and
**no cast reference at all**: the characters were drawn from prose alone on
every frame, with no likeness to hold them together between shots.

The v5 route could not have fixed it either — every binding there came through
carrying `state_id: "state"`, the literal type name rather than the state.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from pipeline.storyatom.production_state import artifact_rel, load_production_state

LOGGER = logging.getLogger(__name__)

#: Where each family of rendered reference lives, relative to the project.
CAST_COMPOSITES = Path("cast") / "composites"
CAST_VARIANTS = Path("cast") / "variants"

_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")


class MissingCastReferenceError(RuntimeError):
    """A declared cast state has no local image available for conditioning."""


def _split_owning_cid(stem: str) -> tuple[str, str]:
    """The most specific Story Atom node a cast reference filename names.

    Returns ``(cid, kind)``. The filename carries the whole identity in order —
    ``cast_keeper_age_keeper_adult_state_keeper_lighthouse_working`` — and the
    node that owns the picture is the last one named, because that is the one
    the picture is *of*. Split on the id prefixes rather than on underscores:
    every one of these ids contains underscores itself.
    """
    name = stem[: -len("_ref")] if stem.endswith("_ref") else stem
    if "_state_" in name:
        _, _, tail = name.partition("_state_")
        return f"state_{tail}", "cast_state"
    if "_age_" in name:
        _, _, tail = name.partition("_age_")
        return f"age_{tail}", "cast_age"
    return name, "cast"


def cast_reference_index(project_dir: Path | str) -> dict[str, dict[str, str]]:
    """Every rendered cast reference, keyed by the node it depicts.

    A state variant keys on its ``state_`` cid, an age plate on its ``age_``
    cid, a base plate on the ``cast_`` cid — the same shape props already use,
    where a grid answers both `prop_ledger` and `mode_ledger_closed`.
    """
    root = Path(project_dir)
    index: dict[str, dict[str, str]] = {}
    for folder in (CAST_VARIANTS, CAST_COMPOSITES):
        directory = root / folder
        if not directory.is_dir():
            continue
        for path in sorted(directory.iterdir()):
            if not path.is_file() or path.suffix.lower() not in _IMAGE_SUFFIXES:
                continue
            cid, kind = _split_owning_cid(path.stem)
            if not cid:
                continue
            # Variants are scanned first and win: a state plate is a better
            # answer for that state than the age plate it was derived from.
            index.setdefault(
                cid,
                {"cid": cid, "kind": kind, "path": path.relative_to(root).as_posix()},
            )
    return index


def frame_reference_paths(
    project_dir: Path | str,
    reference_ids: dict[str, Any],
    *,
    index: dict[str, dict[str, str]] | None = None,
    strict_cast: bool = False,
) -> list[Path]:
    """Reference images for one shot, in the order the product sends them.

    ``reference_ids`` is what `StoryAtomGraph.frame_reference_ids` returned:
    the cast triples, the prop ids and the location this shot views.

    **A frame takes the state plate and nothing else.** No falling back to the
    age plate or the base plate: those are the same person in *different
    clothes*, and the shot's own prompt names the state
    ("cast_keeper at age_keeper_adult · state_keeper_lighthouse_working"). Handing
    the model a reference that contradicts the words it was given is worse than
    handing it none — it produces a picture that is confidently wrong about the
    wardrobe, and nothing downstream can tell that happened.

    A state with no rendered plate is skipped and named in the log. That is a
    real gap worth seeing: it means the reference pass owed a wardrobe it never
    drew.
    """
    root = Path(project_dir)
    cast_index = cast_reference_index(root) if index is None else index
    production = load_production_state(root)
    paths: list[Path] = []
    seen: set[str] = set()
    missing_cast: list[str] = []

    def _add(rel: str) -> bool:
        if not rel or rel in seen:
            return bool(rel in seen)
        candidate = root / rel
        if candidate.is_file():
            seen.add(rel)
            paths.append(candidate)
            return True
        return False

    for entry in reference_ids.get("cast") or []:
        state_id = str(entry.get("state_id") or "").strip()
        cast_id = str(entry.get("cast_id") or "").strip()
        production_rel = artifact_rel(production, state_id, "image_artifact_id")
        record = cast_index.get(state_id) if state_id else None
        if production_rel and _add(production_rel):
            continue
        if (
            record is not None
            and record.get("kind") == "cast_state"
            and _add(record["path"])
        ):
            continue
        if cast_id.startswith(("xtr_", "crd_")):
            extra_rel = artifact_rel(production, cast_id, "image_artifact_id")
            extra_record = cast_index.get(cast_id)
            if extra_rel and _add(extra_rel):
                continue
            if extra_record is not None and _add(extra_record["path"]):
                continue
        missing_cast.append(state_id or cast_id or "(unnamed cast)")
        LOGGER.info(
            "frame_reference_state_unrendered cast=%s age=%s state=%s",
            entry.get("cast_id"),
            entry.get("age_id"),
            state_id or "(none named)",
        )

    if strict_cast and missing_cast:
        raise MissingCastReferenceError(
            "declared cast references are unavailable locally: "
            + ", ".join(dict.fromkeys(missing_cast))
        )

    for cid in [
        *(reference_ids.get("prop_modes") or []),
        *(reference_ids.get("props") or []),
        reference_ids.get("location"),
    ]:
        rel = artifact_rel(production, str(cid or "").strip(), "image_artifact_id")
        if rel:
            _add(rel)
    return paths


__all__ = [
    "CAST_COMPOSITES",
    "CAST_VARIANTS",
    "MissingCastReferenceError",
    "cast_reference_index",
    "frame_reference_paths",
]
