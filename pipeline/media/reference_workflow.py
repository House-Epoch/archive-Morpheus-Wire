"""Story-Atom-native entity reference generation."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
from contextlib import AsyncExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from pipeline.media.billing import (
    MediaItemBillingError,
    MediaItemLease,
    media_item_rate,
    reserve_media_item,
)
from media.paths import (
    age_plate_is_base_alias,
    cast_age_identity_path,
    cast_composite_path,
    location_photo_grid_path,
    location_primary_path,
    location_variant_path,
    prop_variant_path,
)
from pipeline.ensemble.edit_presets import (
    age_change_prompt,
    age_of_life_label,
    outfit_change_prompt,
)
from pipeline.media.operator_lock import refuse_overwrite
from pipeline.handlers.models import (
    CastImageInput,
    LocationGridInput,
    PROP_REFERENCE_ASPECT_RATIO,
)
from pipeline.handlers.replicate_recovery import ProviderOutcomeUncertain
from pipeline.media.workflow import (
    AuthoringRevisionMismatchError,
    MediaWorkflowError,
    SpendGrant,
    WorkflowReport,
    _authorized_plan,
    _content_hash,
    _require_expected_authoring_revision,
)
from pipeline.storyatom.graph_handle import StoryAtomGraph, open_story_atom_graph
from pipeline.storyatom.location_degree_views import (
    degree_cell_prompt_clause,
    degree_cells,
    location_has_multiview,
    primary_degree_family,
    view_cells_for_row,
)
from pipeline.storyatom.production_state import (
    get_artifact,
    load_production_state,
    remove_production_artifacts,
    stamp_artifact,
)

LOGGER = logging.getLogger(__name__)


def _text(value: Any) -> str:
    return str(value or "").strip()


def _provider_staging_path(target: Path) -> Path:
    """A sibling path providers may write before revision revalidation.

    Provider output must not become a canonical project head until the
    authoring revision is checked *after* the paid await.  A deterministic
    sibling is safe because project execution is already serialized by the
    durable project fence, and it also makes interrupted attempts recoverable.
    """
    return target.with_name(f".{target.name}.morpheus-revision-staged")


def _unique_provider_staging_path(target: Path) -> Path:
    """Reserve a per-call revision staging path beside ``target``.

    Different Story Atom packages may resolve to the same canonical output in
    one healer batch.  They must not share the deterministic revision staging
    path while their provider calls overlap.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(
        dir=str(target.parent),
        # Keep the internal name compact. Authored asset names can already be
        # near Windows MAX_PATH before a downloader adds its own atomic suffix.
        prefix=".mwrs.",
        suffix=target.suffix or ".tmp",
    )
    os.close(descriptor)
    staged = Path(name)
    staged.unlink(missing_ok=True)
    return staged


def _parents(row: dict[str, Any]) -> list[str]:
    return [
        _text(edge.get("to"))
        for edge in row.get("edges") or []
        if isinstance(edge, dict)
        and _text(edge.get("type")) == "belongs_to"
        and _text(edge.get("to"))
    ]


# Fields that may enter a *generated* identity plate. Wave-1 / world *labels*
# (era, architecture, aes register) stay out. The authored description is the
# place or object — without it the renderer invents a generic city from the name.
_GENERATED_DETAIL_KEYS = (
    "name",
    "label",
    "description",
    "appearance",
    "physical_description",
    "wardrobe",
    "condition",
    "color",
    "build",
    "face",
    "hair",
    "marks",
)
_PLACE_DETAIL_KEYS = ("name", "label", "description")
# After an operator upload, only age and garments may still be written.
_UPLOADED_AGE_KEYS = ("name", "label", "stage", "years")
_UPLOADED_WARDROBE_KEYS = ("wardrobe", "condition")
_OPERATOR_UPLOAD_MARKERS = frozenset(
    {"user_uploaded", "user-upload", "uploaded", "ui_upload", "user_upload"}
)
_UPLOAD_IDENTITY_LOCK = (
    "Identity lock: the supplied reference image is the only source of truth "
    "for who or what this is. Do not rewrite face, build, genotype, physiology, "
    "or species from prose."
)
# Progressive short-film handoffs declare clip plans only at video. Script
# approval may still route through this consume-only reference lane first.
REFERENCE_CONSUME_ALLOWED_GAP_KINDS = (
    "location_reference_description_missing",
    "clip_plan_missing",
    # Parent list omitted an age_/mode_ the child already pointed at. Story
    # Atom packaging now indexes those nodes; keep consume unblocked when an
    # older handoff still reports the list-sync gap.
    "state_age_variant_missing",
    "prop_mode_not_declared_by_parent",
)
_PACKAGE_REFERENCE_KINDS = frozenset({
    "cast_base", "cast_variant", "prop_base", "prop_variant",
    "location_base", "location_variant",
})


def _artifact_record(sa: StoryAtomGraph, cid: str) -> dict[str, Any]:
    prod = getattr(sa, "production", None) or {}
    row = get_artifact(prod, cid)
    if row:
        return row
    alt = prod.get(cid) if isinstance(prod, dict) else None
    return dict(alt) if isinstance(alt, dict) else {}


def _record_is_operator_upload(record: dict[str, Any]) -> bool:
    if not record:
        return False
    for key in ("modified_by", "source"):
        if _text(record.get(key)).lower() in _OPERATOR_UPLOAD_MARKERS:
            return True
    if record.get("user_uploaded") is True:
        return True
    return False


def _owner_cid(row: dict[str, Any], role: str) -> str:
    """The identity the upload lock belongs to (cast for ages/states, loc for tours)."""
    cid = _text(row.get("cid"))
    if role in {"cast_age", "cast_state"}:
        return _text(row.get("cast_id")) or next(
            (item for item in _parents(row) if item.startswith(("cast_", "xtr_"))),
            cid,
        )
    if role == "location_tour":
        return _text(row.get("parent") or row.get("parent_id") or row.get("loc_id")) or cid
    return cid


def _row_is_uploaded(sa: StoryAtomGraph, row: dict[str, Any], role: str) -> bool:
    """True only for an operator drop — not for a plate we generated last pass.

    A generated still used to get stamped as `uploaded_base_identity`, which
    sent the next run down the upload branch and stripped every SA descriptor.
    """
    cid = _text(row.get("cid"))
    owner = _owner_cid(row, role)
    if _record_is_operator_upload(_artifact_record(sa, cid)):
        return True
    if owner and owner != cid and _record_is_operator_upload(_artifact_record(sa, owner)):
        return True
    status = _text(row.get("composite_status")).lower()
    if status in _OPERATOR_UPLOAD_MARKERS:
        return True
    declared = _text(row.get("uploaded_base_identity"))
    if not declared:
        return False
    # A generated loc/prop still can reuse this field as "we have a plate".
    # Only treat it as an operator drop when the path says upload or the
    # owning artifact is marked as one.
    lowered = declared.replace("\\", "/").lower()
    if "/uploads/" in lowered or lowered.startswith("cast/uploads") or "upload" in Path(declared).name.lower():
        return True
    return _record_is_operator_upload(_artifact_record(sa, owner or cid))


_WARDROBE_GARMENT_KEYS = (
    "headware",
    "headwear",
    "top",
    "bottoms",
    "footware",
    "footwear",
    "accessory",
    "accessories",
)
_WARDROBE_LABEL_KEYS = frozenset({"culture_id", "register", "faction_id", "dress_source"})
_AGE_DETAIL_KEYS = ("name", "label", "stage", "height", "build", "face", "hair", "marks")


def _wardrobe_line(value: Any) -> str:
    if isinstance(value, dict):
        worn = ", ".join(
            f"{key}: {value[key]}"
            for key in _WARDROBE_GARMENT_KEYS
            if str(value.get(key) or "").strip()
            and key not in _WARDROBE_LABEL_KEYS
        )
        extras = ", ".join(
            f"{key}: {value[key]}"
            for key, item in value.items()
            if str(key).strip().lower() not in _WARDROBE_GARMENT_KEYS
            and str(key).strip().lower() not in _WARDROBE_LABEL_KEYS
            and not isinstance(item, (dict, list))
            and str(item or "").strip()
        )
        return ", ".join(part for part in (worn, extras) if part)
    return str(value or "").strip()


def _flatten_bag(value: Any) -> str:
    if isinstance(value, dict):
        parts = [
            f"{key}: {item}"
            for key, item in value.items()
            if not isinstance(item, (dict, list)) and str(item or "").strip()
        ]
        return ", ".join(parts)
    if isinstance(value, list):
        return ", ".join(_text(item) for item in value if _text(item))
    return _text(value)


def _normalize_gender(value: Any) -> str:
    token = _text(value).lower().replace("-", " ").replace("_", " ")
    if token in {"male", "man", "m", "masculine"}:
        return "male"
    if token in {"female", "woman", "f", "feminine"}:
        return "female"
    return token


def _species_node(sa: StoryAtomGraph, row: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """Resolve genotype → the `spc_` node and leftover qualifier text."""
    raw = row.get("genotype") if row.get("genotype") not in (None, "", {}, []) else row.get("species")
    extra = ""
    cid = ""
    if isinstance(raw, dict):
        cid = _text(
            raw.get("species")
            or raw.get("species_id")
            or raw.get("spc")
            or raw.get("id")
        )
        extra = _flatten_bag(
            {
                key: item
                for key, item in raw.items()
                if key not in {"species", "species_id", "spc", "id", "cid"}
            }
        )
    else:
        cid = _text(raw)
        if "," in cid:
            cid, remainder = cid.split(",", 1)
            extra = remainder.strip(" ,")
            cid = cid.strip()
    node_fn = getattr(sa, "node", None)
    nodes_fn = getattr(sa, "nodes", None)
    spc = node_fn(cid) if callable(node_fn) and cid.startswith("spc_") else None
    if spc is None and cid and callable(nodes_fn):
        try:
            for candidate in nodes_fn("spc_") or []:
                if _text(candidate.get("cid")) == cid or _text(candidate.get("name")).lower() == cid.lower():
                    spc = candidate
                    break
        except Exception:
            spc = None
    return (spc if isinstance(spc, dict) else None), extra


def _species_line(sa: StoryAtomGraph, row: dict[str, Any], *, gender: str = "") -> str:
    """Resolve genotype → shared + sexed species prose for this one person.

    `spc_.general` is the common body. `spc_.male` / `spc_.female` are the
    dimorphism fields. A plate takes general plus the field matching this
    cast's gender — never both sexes, never the old census dump.
    """
    sex = _normalize_gender(gender or row.get("gender"))
    spc, extra = _species_node(sa, row)
    if spc is None and not extra:
        return ""
    name = _text((spc or {}).get("name") or "")
    if not name:
        raw = row.get("genotype") if row.get("genotype") not in (None, "", {}, []) else row.get("species")
        name = _text(raw if not isinstance(raw, dict) else raw.get("species") or raw.get("id"))
    parts = [f"Species: {name}"] if name else []
    shared = _text((spc or {}).get("general") or (spc or {}).get("baseline_form"))
    if shared:
        parts.append(shared)
    sexed = ""
    if sex == "male":
        sexed = _text((spc or {}).get("male"))
    elif sex == "female":
        sexed = _text((spc or {}).get("female"))
    if sexed:
        parts.append(sexed)
    if extra:
        parts.append(extra)
    return ". ".join(parts)


def _color_line(row: dict[str, Any]) -> str:
    bag = row.get("color") if row.get("color") not in (None, "", {}, []) else row.get("phenotype")
    flat = _flatten_bag(bag)
    return f"Coloring: {flat}" if flat else ""


def _carried_line(sa: StoryAtomGraph, row: dict[str, Any]) -> str:
    raw = row.get("carried") or []
    items = [raw] if isinstance(raw, str) else list(raw or [])
    parts: list[str] = []
    for item in items:
        cid = _text(item.get("cid") or item.get("id") if isinstance(item, dict) else item)
        if not cid:
            continue
        node_fn = getattr(sa, "node", None)
        prop = node_fn(cid) if callable(node_fn) and cid.startswith("prop_") else None
        label = _text((prop or {}).get("name") or cid)
        look = _text((prop or {}).get("description") or (prop or {}).get("appearance") or "")
        parts.append(f"{label}: {look}".strip(": "))
    return "; ".join(parts)


def _prop_modes_line(sa: StoryAtomGraph, row: dict[str, Any]) -> str:
    getter = getattr(sa, "prop_modes", None)
    if not callable(getter):
        return ""
    parts: list[str] = []
    try:
        modes = getter(_text(row.get("cid")))
    except Exception:
        return ""
    for mode in modes or []:
        name = _text(mode.get("name") or mode.get("cid"))
        look = _text(mode.get("appearance") or mode.get("description") or "")
        if name or look:
            parts.append(f"{name}: {look}".strip(": "))
    return "; ".join(parts)


def _explicit_prop_modes(
    sa: StoryAtomGraph,
    row: dict[str, Any],
) -> list[dict[str, Any]]:
    """Resolve only the prop's exact authored ``modes[]`` pointers."""
    raw = row.get("modes")
    if raw is None:
        return []
    if not isinstance(raw, list) or any(
        not isinstance(item, str) or not item.strip() for item in raw
    ):
        raise MediaWorkflowError(
            f"{_text(row.get('cid')) or 'prop'} modes must be authored mode_ id strings"
        )
    mode_ids = [item.strip() for item in raw]
    if len(mode_ids) != len(set(mode_ids)):
        raise MediaWorkflowError(
            f"{_text(row.get('cid')) or 'prop'} modes contains duplicate pointers"
        )
    resolved: list[dict[str, Any]] = []
    for mode_id in mode_ids:
        mode = sa.node(mode_id)
        if not mode_id.startswith("mode_") or not isinstance(mode, dict):
            raise MediaWorkflowError(
                f"{_text(row.get('cid')) or 'prop'} names unresolved mode pointer {mode_id!r}"
            )
        resolved.append(mode)
    return resolved


def _detail_lines(row: dict[str, Any], keys: tuple[str, ...]) -> list[str]:
    lines: list[str] = []
    for key in keys:
        value = row.get(key)
        if key == "wardrobe":
            worn = _wardrobe_line(value)
            if worn:
                lines.append(f"wardrobe: {worn}")
            continue
        if isinstance(value, (dict, list)):
            continue
        if value not in (None, "", [], {}):
            lines.append(f"{key.replace('_', ' ')}: {value}")
    return lines


def _location_has_children(sa: StoryAtomGraph, loc_id: str) -> bool:
    """True when a loc_ has at least one subloc_ that belongs to it."""
    owner = _text(loc_id)
    if not owner:
        return False
    for row in sa.sublocations() if hasattr(sa, "sublocations") else []:
        if _parent_loc_id(sa, row) == owner:
            return True
    return False


def _parent_loc_id(sa: StoryAtomGraph, row: dict[str, Any]) -> str:
    for parent in _parents(row):
        if parent.startswith("loc_"):
            return parent
    for key in ("parent", "parent_id", "loc_id", "location_id"):
        value = _text(row.get(key))
        if value.startswith("loc_"):
            return value
    cid = _text(row.get("cid"))
    for loc in sa.locations():
        loc_id = _text(loc.get("cid"))
        subs = loc.get("sub_locations") or []
        names: list[str] = []
        for item in subs:
            if isinstance(item, str):
                names.append(_text(item))
            elif isinstance(item, dict):
                names.append(_text(item.get("cid") or item.get("id")))
        if cid and cid in names:
            return loc_id
    for edge in sa.graph.get("edges") or []:
        if not isinstance(edge, dict):
            continue
        source = _text(edge.get("from_cid") or edge.get("from"))
        if source != cid:
            continue
        if _text(edge.get("type")) != "belongs_to":
            continue
        dest = _text(edge.get("to_cid") or edge.get("to"))
        if dest.startswith("loc_"):
            return dest
    for node in sa.graph.get("nodes") or []:
        if not isinstance(node, dict):
            continue
        if _text(node.get("cid") or node.get("id")) != cid:
            continue
        for edge in node.get("edges") or []:
            if not isinstance(edge, dict):
                continue
            if _text(edge.get("type")) != "belongs_to":
                continue
            dest = _text(edge.get("to") or edge.get("to_cid"))
            if dest.startswith("loc_"):
                return dest
    return ""


def _explicit_parent_loc_id(row: dict[str, Any]) -> str:
    """One exact authored ``belongs_to`` pointer, without alias recovery."""
    parents = [item for item in _parents(row) if item.startswith("loc_")]
    return parents[0] if len(parents) == 1 else ""


def _reference_parent_loc_id(sa: StoryAtomGraph, row: dict[str, Any]) -> str:
    """Exact parent for a reference edit, with an unambiguous CID fallback.

    Some Story Atom location rows arrive as ``subloc_<parent>_<room>`` without
    a serialized ``belongs_to`` edge.  The authored CID still contains an
    exact parent location identity.  Accept it only when precisely one current
    ``loc_`` CID is a prefix; ambiguous or absent matches remain fail-closed.
    """
    explicit = _explicit_parent_loc_id(row)
    if explicit:
        return explicit
    cid = _text(row.get("cid"))
    if not cid.startswith("subloc_"):
        return ""
    suffix = cid[len("subloc_") :]
    matches = [
        loc_id
        for loc in sa.locations()
        if (loc_id := _text(loc.get("cid"))).startswith("loc_")
        and suffix.startswith(f"{loc_id[len('loc_'):]}_")
    ]
    return matches[0] if len(matches) == 1 else ""


def _absorb_operator_uploads(live: dict[str, Any], project_dir: Path) -> None:
    """Fold disk upload stamps into the in-memory production dict.

    Reloading production wholesale before each plate dropped every stamp
    written this run — only the last cid survived ``save_production``.
    Uploads that land mid-batch still win; generated stamps stay.
    """
    try:
        disk = load_production_state(project_dir)
    except Exception:  # noqa: BLE001 — missing or unreadable disk is not a wipe
        return
    if not isinstance(disk, dict):
        return
    live_arts = live.setdefault("artifacts", {})
    if not isinstance(live_arts, dict):
        live_arts = {}
        live["artifacts"] = live_arts
    for cid, rec in (disk.get("artifacts") or {}).items():
        if isinstance(rec, dict) and _record_is_operator_upload(rec):
            live_arts[str(cid)] = rec


def _age_writes_own_plate(cast_id: str, age_id: str, *, age_count: int = 2) -> bool:
    """True when this age is a distinct file, not an alias of the base."""
    return not age_plate_is_base_alias(cast_id, age_id, age_count=age_count)


def _skip_uploaded_base_age(
    sa: StoryAtomGraph,
    age_row: dict[str, Any],
    cast_id: str,
    ages: Sequence[dict[str, Any]],
) -> bool:
    """Skip an age plate that is the base, or that an upload already occupies.

    A lone age is the base — the card treats it that way. The age-change
    preset must not run on it; states edit the base with wardrobe only.
    With several ages, a drop on the uploaded adult / first lane is that
    age — do not draw a second plate.
    """
    cid = _text(age_row.get("cid"))
    if age_plate_is_base_alias(cast_id, cid, ages=ages):
        return True
    if not _row_is_uploaded(sa, age_row, "cast_age"):
        return False
    band = _text(age_row.get("band")).lower()
    if band == "adult":
        return True
    first = ages[0] if ages else {}
    return _text(first.get("cid")) == cid


def _cast_identity_bases(root: Path, cast_id: str, age_id: str = "") -> list[Path]:
    """Closest parent first: age plate (when named), then the base composite.

    The variants/{cast}_{age}_ref.png slot is a leftover lookup only. Age jobs
    write ``cast_age_identity_path``. Nominating that missing variants file as
    the parent was last night's miss — the state then generated from prose.
    """
    bases: list[Path] = []
    if age_id:
        bases.append(root / cast_age_identity_path(cast_id, age_id))
        bases.append(root / "cast" / "variants" / f"{cast_id}_{age_id}_ref.png")
        bases.append(root / "cast" / "composites" / f"{age_id}_ref.png")
    bases.append(root / "cast" / "composites" / f"{cast_id}_ref.png")
    return bases


def _pick_state_base(
    root: Path,
    cast_id: str,
    age_id: str,
    ages: Sequence[dict[str, Any]],
    *,
    age_skipped: bool = False,
) -> Path:
    """The still a state plate must edit.

    A state belonging to a distinct age edits that age plate. A state with
    no age, a lone age (the card's base), or a skipped upload-age edits
    the base composite. Existing files win when the named parent is on disk.
    """
    if (
        age_id
        and not age_skipped
        and _age_writes_own_plate(cast_id, age_id, age_count=len(ages))
        and not age_plate_is_base_alias(cast_id, age_id, ages=ages)
    ):
        for path in _cast_identity_bases(root, cast_id, age_id)[:-1]:
            if path.is_file():
                return path
        return root / cast_age_identity_path(cast_id, age_id)
    for path in _cast_identity_bases(root, cast_id, age_id):
        if path.is_file():
            return path
    return root / cast_composite_path(cast_id)


def _resolve_required_base(task: _ReferenceTask) -> Path | None:
    """On-disk still a state/age job must condition on, or None.

    ``task.base`` is the named parent (base for an age job, age plate or
    base for a state). Rechecked at render time so a sequential batch can
    write the parent first. No silent fallthrough to a different still.
    """
    if task.base is not None and task.base.is_file():
        return task.base
    return None


def _skip_existing_upload(sa: StoryAtomGraph, task: _ReferenceTask) -> bool:
    """Do not regenerate an operator drop from prose."""
    if task.role in {"cast_age", "cast_state", "location_tour"}:
        # Owner-inherited upload lock is for the *prompt*, not for skip.
        # A parent-uploaded cast still needs later ages drawn as edits.
        # A parent-uploaded location still needs its tour drawn.
        if not _record_is_operator_upload(_artifact_record(sa, task.cid)):
            return False
        if task.target.is_file():
            return True
        # A loc_ tour shares the loc cid with the primary still. The
        # primary being uploaded is not the tour.
        if task.role == "location_tour" and _text(task.cid).startswith("loc_"):
            return False
        return bool(sa._artifact_available(task.cid, "image_artifact_id"))
    if task.role not in {"cast", "prop", "location"}:
        return False
    if not _row_is_uploaded(sa, task.row, task.role):
        return False
    if task.target.is_file():
        return True
    return bool(sa._artifact_available(task.cid, "image_artifact_id"))


def _location_has_multiview(row: dict[str, Any]) -> bool:
    """True when Story Atom authored a multi-view wrap for this place."""
    return location_has_multiview(row)


def _tour_jobs(
    row: dict[str, Any],
    *,
    strict_agent_authority: bool = False,
) -> list[tuple[str, str]]:
    """One (grid_role, template_type) per authored wrap."""
    if strict_agent_authority:
        jobs: list[tuple[str, str]] = []
        if degree_cells(row, family="radial"):
            jobs.append(("interior", "interior"))
        if degree_cells(row, family="orbital"):
            jobs.append(("exterior", "exterior"))
        return jobs
    family = primary_degree_family(row)
    jobs: list[tuple[str, str]] = []
    if family == "radial" or view_cells_for_row(row, family="radial"):
        jobs.append(("interior", "interior"))
    if family == "orbital" or view_cells_for_row(row, family="orbital"):
        jobs.append(("exterior", "exterior"))
    # Dedup while keeping interior-first if both wraps exist.
    seen: set[str] = set()
    ordered: list[tuple[str, str]] = []
    for job in jobs:
        if job[0] in seen:
            continue
        seen.add(job[0])
        ordered.append(job)
    return ordered


def _tour_family_for_job(row: dict[str, Any], grid_role: str) -> str:
    role = _text(grid_role).lower()
    if role == "exterior" or (role == "" and primary_degree_family(row) == "orbital"):
        return "orbital" if view_cells_for_row(row, family="orbital") else primary_degree_family(row)
    if role == "interior":
        return "radial" if view_cells_for_row(row, family="radial") else primary_degree_family(row)
    return primary_degree_family(row)


def _degree_seed_cells(row: dict[str, Any], *, family: str = "") -> list[dict[str, str]]:
    cells = view_cells_for_row(row, family=family)
    return [{"key": key, "prose": prose} for key, prose in cells]


def _tour_prompt_body(
    sa: StoryAtomGraph,
    row: dict[str, Any],
    *,
    family: str = "",
    strict_agent_authority: bool = False,
) -> str:
    cid = _text(row.get("cid"))
    chosen = family or primary_degree_family(row)
    cells = (
        degree_cells(row, family=chosen) if chosen else []
    ) if strict_agent_authority else (
        view_cells_for_row(row, family=chosen) if chosen else view_cells_for_row(row)
    )
    if strict_agent_authority and (
        not chosen
        or len(cells) != 6
        or any(not _text(prose) for _key, prose in cells)
    ):
        raise MediaWorkflowError(
            f"{cid or 'location'} has no complete agent-authored degree-view cells"
        )
    if not chosen:
        chosen = "orbital" if "orbital" in _text(row.get("wrap")).lower() else "radial"
    wrap = "orbital (from outside looking in)" if chosen == "orbital" else "radial (from the centre looking out)"
    tour = (
        f"Tour this place as the authored Story Atom {wrap} degree views "
        "on a 21:9 2x3 grid. Segment and label each cell. "
        + degree_cell_prompt_clause(cells)
        + ". Preserve layout identity across the cells. No people."
    )
    if strict_agent_authority:
        # The selected six view strings are the entire creative payload. Slot
        # labels and grid constraints are a neutral transport envelope only.
        return tour

    parts = _detail_lines(row, _PLACE_DETAIL_KEYS)
    parent_id = _parent_loc_id(sa, row)
    parent = sa.node(parent_id) if parent_id else None
    if parent:
        parent_name = _text(parent.get("name") or parent.get("cid") or parent_id)
        parent_desc = _text(parent.get("description"))
        lead = f"Main location: {parent_name}"
        if parent_desc:
            lead = f"{lead} — {parent_desc}"
        parts.insert(0, lead)
    parts.append(tour)
    return ". ".join(parts)


def _age_of_life_label(row: dict[str, Any]) -> str:
    return age_of_life_label(row)


def _node_prompt(
    sa: StoryAtomGraph,
    row: dict[str, Any],
    *,
    role: str,
    tour_family: str = "",
    strict_agent_authority: bool = False,
) -> str:
    cid = _text(row.get("cid"))
    # Tours always take SA view text. An uploaded parent loc is the *input
    # image*, not a reason to drop the room description.
    if role == "location_tour":
        return sa.style_led_prompt(
            _tour_prompt_body(
                sa,
                row,
                family=tour_family,
                strict_agent_authority=strict_agent_authority,
            )
        )
    uploaded = _row_is_uploaded(sa, row, role)
    if strict_agent_authority and not uploaded and role in {
        "cast",
        "crowd",
        "prop",
        "prop_mode",
        "location",
    }:
        field = "appearance" if role == "prop_mode" else "description"
        exact = row.get(field)
        if (
            role == "location"
            and (not isinstance(exact, str) or not exact.strip())
            and cid.startswith("subloc_")
        ):
            parent_id = _reference_parent_loc_id(sa, row)
            parent = sa.node(parent_id) if parent_id else None
            parent_name = _text(
                (parent or {}).get("name") or (parent or {}).get("cid") or parent_id
            )
            parent_description = _text((parent or {}).get("description"))
            sublocation_name = _text(row.get("name") or cid)
            if parent_name:
                exact = (
                    f"{sublocation_name}, an interior space within {parent_name}. "
                    f"Preserve the parent location's established visual identity."
                )
                if parent_description:
                    exact += f" Parent location context: {parent_description}"
        if not isinstance(exact, str) or not exact.strip():
            raise MediaWorkflowError(
                f"{cid or role} has no exact agent-authored {field}"
            )
        constraint = {
            "cast": (
                "White gray gradient background fullbody image of this character "
                "in safe undergarments, neutral pose."
            ),
            "crowd": "One group identity reference, many bodies as a single visual mass, no named faces, no location.",
            "prop": "One clear object identity reference, square composition, no people, plain background.",
            "prop_mode": "One clear object-state identity reference, square composition, no people, plain background.",
            "location": "One empty wide establishing identity reference, landscape 16:9, no people.",
        }[role]
        return sa.style_led_prompt(exact, lead_instruction=constraint)
    if uploaded and role == "cast":
        body = (
            f"{_text(row.get('name') or cid)} as pictured in the uploaded image. "
            f"{_UPLOAD_IDENTITY_LOCK}"
        )
    elif role == "cast_age":
        # Age plates are the preset only, with the age label inserted.
        # Style + preset. No height/build/face census — the base image is
        # the person; the preset asks for a different age of life.
        lock = age_change_prompt(_age_of_life_label(row))
        if uploaded:
            return sa.style_led_prompt(_UPLOAD_IDENTITY_LOCK, lead_instruction=lock)
        return sa.style_led_prompt("", lead_instruction=lock)
    elif uploaded and role == "cast_state":
        details = _detail_lines(row, _UPLOADED_WARDROBE_KEYS)
        carried = _carried_line(sa, row)
        if carried:
            details.append(f"carried: {carried}")
        lock = (
            "Wardrobe and surface condition only. Ignore any wording that "
            "describes face, hair, build, or identity — keep those as pictured. "
            "Do not infer personal details from the clothes. "
            + _UPLOAD_IDENTITY_LOCK
        )
        body = ". ".join([*details, lock]) or cid
        return sa.style_led_prompt(body, lead_instruction=outfit_change_prompt())
    elif uploaded and role in {"prop", "location"}:
        body = (
            f"{_text(row.get('name') or cid)} as pictured in the uploaded image. "
            "Do not rewrite the object or place from prose. "
            + _UPLOAD_IDENTITY_LOCK
        )
    elif role == "location":
        details = _detail_lines(row, _PLACE_DETAIL_KEYS)
        body = ". ".join(details) or cid
    elif role == "cast_state":
        details = _detail_lines(row, ("name", "label", "wardrobe", "condition", "kind"))
        carried = _carried_line(sa, row)
        if carried:
            details.append(f"carried: {carried}")
        body = ". ".join(details) or cid
        return sa.style_led_prompt(body, lead_instruction=outfit_change_prompt())
    elif role == "prop":
        details = _detail_lines(row, ("name", "label", "description", "function", "appearance"))
        modes = _prop_modes_line(sa, row)
        if modes:
            details.append(f"modes: {modes}")
        body = ". ".join(details) or cid
    elif role == "crowd":
        details = _detail_lines(row, ("name", "label", "description", "appearance", "how_many"))
        body = ". ".join(details) or cid
    else:
        details = _detail_lines(row, _GENERATED_DETAIL_KEYS)
        species = _species_line(sa, row)
        color = _color_line(row)
        body = ". ".join(part for part in (*details, species, color) if part) or cid
    constraints = {
        "cast": (
            "White gray gradient background fullbody image of this character "
            "in safe undergarments, neutral pose."
        ),
        "cast_age": "One full-body age identity reference, head to toe, same person, plain background. Age difference must be clear.",
        "cast_state": "One full-body wardrobe/state identity reference, same person and age, plain background.",
        "prop": "One clear object identity reference, square composition, no people, plain background.",
        "crowd": "One group identity reference, many bodies as a single visual mass, no named faces, no location.",
        "location": "One empty wide establishing identity reference, landscape 16:9, no people.",
    }[role]
    return sa.style_led_prompt(body, lead_instruction=constraints)


def _input_hash(
    sa: StoryAtomGraph,
    row: dict[str, Any],
    role: str,
    *,
    tour_family: str = "",
    strict_agent_authority: bool = False,
) -> str:
    payload = {
        "role": role,
        **(
            {"cid": _text(row.get("cid"))}
            if strict_agent_authority
            else {"node": row}
        ),
        "mediaStylePrefix": sa.media_style_prefix,
        "prompt": _node_prompt(
            sa,
            row,
            role=role,
            tour_family=tour_family,
            strict_agent_authority=strict_agent_authority,
        ),
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True)
class _ReferenceTask:
    cid: str
    role: str
    row: dict[str, Any]
    target: Path
    cast_id: str
    base: Path | None = None
    grid_jobs: tuple[tuple[str, str], ...] = ()


def _tasks(
    sa: StoryAtomGraph,
    *,
    include_prop_modes: bool = False,
    include_featured_cast: bool = True,
    strict_agent_authority: bool = False,
) -> list[_ReferenceTask]:
    root = sa.project_dir
    tasks: list[_ReferenceTask] = []
    # Extra identities share the cast reference lineage even under revisioned
    # package authority. Keep the full age index so xtr_ children can run in
    # the graph-native lane while featured cast remains package-owned.
    ages_by_id = {_text(row.get("cid")): row for row in sa.nodes("age_")}
    cast_by_age: dict[str, str] = {}
    for age_id, row in ages_by_id.items():
        cast_by_age[age_id] = _text(row.get("cast_id")) or next(
            (parent for parent in _parents(row) if parent.startswith(("cast_", "xtr_"))), ""
        )

    extras = sa.extras() if hasattr(sa, "extras") else []
    crowds = sa.crowds() if hasattr(sa, "crowds") else []
    identity_rows = [*(sa.cast() if include_featured_cast else []), *extras]
    for row in identity_rows:
        cid = _text(row.get("cid"))
        if cid:
            tasks.append(_ReferenceTask(cid, "cast", row, root / "cast" / "composites" / f"{cid}_ref.png", cid))
    for row in crowds:
        cid = _text(row.get("cid"))
        if cid:
            tasks.append(
                _ReferenceTask(
                    cid,
                    "crowd",
                    row,
                    root / "cast" / "composites" / f"{cid}_ref.png",
                    cid,
                )
            )
    ages_for_cast: dict[str, list[dict[str, Any]]] = {}
    for age_id, row in ages_by_id.items():
        owner = cast_by_age.get(age_id, "")
        if owner:
            ages_for_cast.setdefault(owner, []).append(row)
    skipped_ages: set[str] = set()
    extra_ids = {_text(row.get("cid")) for row in extras}
    for row in sa.nodes("age_"):
        cid = _text(row.get("cid"))
        cast_id = cast_by_age.get(cid, "")
        if not cid or not cast_id or (not include_featured_cast and cast_id not in extra_ids):
            continue
        if _skip_uploaded_base_age(sa, row, cast_id, ages_for_cast.get(cast_id) or []):
            skipped_ages.add(cid)
            continue
        tasks.append(
            _ReferenceTask(
                cid, "cast_age", row,
                root / cast_age_identity_path(cast_id, cid),
                cast_id,
                root / "cast" / "composites" / f"{cast_id}_ref.png",
            )
        )
    for row in sa.nodes("state_"):
        cid = _text(row.get("cid"))
        parents = _parents(row)
        age_id = _text(row.get("age_id")) or next(
            (parent for parent in parents if parent.startswith("age_")), ""
        )
        cast_id = _text(row.get("cast_id")) or cast_by_age.get(age_id, "") or next(
            (parent for parent in parents if parent.startswith(("cast_", "xtr_"))), ""
        )
        if cid and cast_id and (include_featured_cast or cast_id in extra_ids):
            base = _pick_state_base(
                root,
                cast_id,
                age_id,
                ages_for_cast.get(cast_id) or [],
                age_skipped=age_id in skipped_ages,
            )
            tasks.append(
                _ReferenceTask(
                    cid, "cast_state", row,
                    root / "cast" / "variants" / f"{cast_id}_{age_id}_{cid}.png",
                    cast_id, base,
                )
            )
    for row in sa.props():
        cid = _text(row.get("cid"))
        if cid:
            tasks.append(_ReferenceTask(cid, "prop", row, root / "props" / "grids" / f"{cid}.png", cid))
            if include_prop_modes:
                for mode in _explicit_prop_modes(sa, row):
                    mode_id = _text(mode.get("cid"))
                    if not mode_id:
                        continue
                    tasks.append(
                        _ReferenceTask(
                            mode_id,
                            "prop_mode",
                            mode,
                            root / prop_variant_path(cid, mode_id),
                            cid,
                            base=root / "props" / "grids" / f"{cid}.png",
                        )
                    )
    for row in sa.locations():
        cid = _text(row.get("cid"))
        if not cid:
            continue
        # Last week (1e9edd7e): always draw the 16:9 establishing still
        # first. A loc with degree cells and no children used to skip the
        # still and tour from prose — the same missing-parent hole as states.
        tasks.append(
            _ReferenceTask(
                cid,
                "location",
                row,
                root / location_primary_path(cid),
                cid,
            )
        )
    if strict_agent_authority:
        for row in sa.sublocations():
            cid = _text(row.get("cid"))
            if not cid:
                continue
            parent_id = _reference_parent_loc_id(sa, row)
            if not parent_id:
                raise MediaWorkflowError(
                    f"{cid} has no single explicit agent-authored belongs_to location pointer"
                )
            tasks.append(
                _ReferenceTask(
                    cid,
                    "location",
                    row,
                    root / location_primary_path(cid),
                    cid,
                    base=root / location_primary_path(parent_id),
                )
            )
    for row in sa.locations():
        cid = _text(row.get("cid"))
        if (
            not cid
            or (not strict_agent_authority and _location_has_children(sa, cid))
            or not _location_has_multiview(row)
        ):
            continue
        jobs = tuple(
            _tour_jobs(row, strict_agent_authority=strict_agent_authority)
        )
        if strict_agent_authority and not jobs:
            raise MediaWorkflowError(
                f"{cid} requests a location tour without explicit radial/orbital view strings"
            )
        for job in jobs:
            role, _template = job
            tasks.append(
                _ReferenceTask(
                    cid,
                    "location_tour",
                    row,
                    root / location_photo_grid_path(cid, view_class=role),
                    cid,
                    base=root / location_primary_path(cid),
                    grid_jobs=(job,),
                )
            )
    for row in sa.sublocations():
        cid = _text(row.get("cid"))
        if not cid or not _location_has_multiview(row):
            continue
        jobs = tuple(
            _tour_jobs(row, strict_agent_authority=strict_agent_authority)
        )
        if strict_agent_authority and not jobs:
            raise MediaWorkflowError(
                f"{cid} requests a location tour without explicit radial/orbital view strings"
            )
        parent_id = (
            _reference_parent_loc_id(sa, row)
            if strict_agent_authority
            else _parent_loc_id(sa, row)
        )
        if strict_agent_authority and not parent_id:
            raise MediaWorkflowError(
                f"{cid} has no single explicit agent-authored belongs_to location pointer"
            )
        base = (
            root / location_primary_path(cid)
            if strict_agent_authority
            else root / location_primary_path(parent_id) if parent_id else None
        )
        for job in jobs:
            role, _template = job
            tasks.append(
                _ReferenceTask(
                    cid,
                    "location_tour",
                    row,
                    root / location_photo_grid_path(cid, view_class=role),
                    cid,
                    base=base,
                    grid_jobs=(job,),
                )
            )
    return tasks


def _graph_native_reference_ids(sa: StoryAtomGraph) -> set[str]:
    ids: set[str] = set()
    # Only extra/crowd identities lack a package family. Props and locations
    # have authoritative base packages; exempting every graph row here lets a
    # partial handoff purchase reconstructed identities. Named-room placeholder
    # recovery has its own exact parent-bound exception in the selector.
    for getter_name in ("extras", "crowds"):
        getter = getattr(sa, getter_name, None)
        if not callable(getter):
            continue
        for row in getter() or []:
            if isinstance(row, dict) and _text(row.get("cid")):
                ids.add(_text(row.get("cid")))
    extras_getter = getattr(sa, "extras", None)
    nodes_getter = getattr(sa, "nodes", None)
    extra_ids = {
        _text(row.get("cid"))
        for row in (extras_getter() if callable(extras_getter) else [])
        if isinstance(row, dict)
    }
    age_rows = nodes_getter("age_") if callable(nodes_getter) else []
    state_rows = nodes_getter("state_") if callable(nodes_getter) else []
    extra_age_ids: set[str] = set()
    for row in age_rows:
        owner = _text(row.get("cast_id")) or next(
            (parent for parent in _parents(row) if parent.startswith("xtr_")), ""
        )
        if owner in extra_ids and _text(row.get("cid")):
            extra_age_ids.add(_text(row.get("cid")))
    ids |= extra_age_ids
    for row in state_rows:
        parents = _parents(row)
        owner = _text(row.get("cast_id")) or next(
            (parent for parent in parents if parent.startswith("xtr_")), ""
        )
        age_id = _text(row.get("age_id")) or next(
            (parent for parent in parents if parent.startswith("age_")), ""
        )
        if (owner in extra_ids or age_id in extra_age_ids) and _text(row.get("cid")):
            ids.add(_text(row.get("cid")))
    return ids


def _package_cast_plan(
    sa: StoryAtomGraph,
    *,
    only: Sequence[str] | None,
    force: bool,
) -> tuple[Any | None, list[Any], list[Any]]:
    """Return package authority, all cast plans, and provider-call plans.

    ``authority is None`` is the explicit pre-package compatibility lane. Once
    any package registry is authoritative, featured cast execution is owned by
    its ``cast_base``/``cast_variant`` payloads even when every package is
    blocked. Raw graph cast prompts must never become a fallback permission.
    """
    from pipeline.storyatom.consumption import consume_package_authority
    from pipeline.storyatom.packages import LANE_LEGACY_GRAPH
    from pipeline.storyatom.packages.planner import (
        COMPLETE,
        READY_FOR_GENERATION,
        STALE,
        WAITING_FOR_PARENT,
        plan_packages,
    )

    # A named sublocation is rendered as an edit of its authored parent still.
    # Its missing standalone prose is therefore recoverable in this lane: the
    # parent image supplies place identity and the sublocation name supplies
    # the requested room. Clip plans are authored at video, so a progressive
    # short-film handoff after script will declare clip_plan_missing. Live
    # 2026-08-22 on readiness_live_0822_1753: script approve remapped stills
    # through phase 4 and this consume died on those future clip gaps.
    # Keep every other authored-package gap fail-closed.
    authority = consume_package_authority(
        sa.project_dir,
        allowed_gap_kinds=REFERENCE_CONSUME_ALLOWED_GAP_KINDS,
    )
    if authority.lane == LANE_LEGACY_GRAPH:
        return None, [], []
    if authority.registry is None:
        raise MediaWorkflowError(
            "current Story Atom package authority has no generation registry"
        )
    planned = plan_packages(
        sa.project_dir,
        authority.registry,
        kinds=_PACKAGE_REFERENCE_KINDS,
        only=only,
    )
    executable = [
        item
        for item in planned
        if item.readiness in {READY_FOR_GENERATION, STALE} or (
            force and item.readiness == COMPLETE
        )
    ]
    ready_ids = {item.identity for item in executable}
    added = True
    while added:
        added = False
        for item in planned:
            if item.identity in ready_ids:
                continue
            parent = str(item.package.get("parent_package_id") or "")
            if item.readiness == WAITING_FOR_PARENT and parent in ready_ids:
                executable.append(item)
                ready_ids.add(item.identity)
                added = True
    return authority, planned, executable


def _deferrable_variant_placeholder(item: Any) -> bool:
    """True for a declared variant Story Atom left without a renderer instruction.

    Shared with gate accounting via pipeline.storyatom.packages.planner so
    "skipped here" and "deferred at the gate" can never disagree.
    """
    from pipeline.storyatom.packages.planner import deferrable_variant_placeholder

    return deferrable_variant_placeholder(item)


def _recoverable_sublocation_placeholder(item: Any) -> bool:
    """True only for Story Atom's non-executable named-room placeholder.

    These rows deliberately carry no provider payload.  The graph reference
    lane can render the same authored sublocation as a parent-image edit, but
    only after its exact parent has been resolved.  All other blocked package
    states remain terminal.  The predicate is shared with recovery/gate
    accounting via pipeline.storyatom.packages.planner.
    """
    from pipeline.storyatom.packages.planner import (
        recoverable_sublocation_placeholder,
    )

    return recoverable_sublocation_placeholder(item)


def _select_reference_tasks(
    sa: StoryAtomGraph,
    *,
    only: Sequence[str] | None = None,
    force: bool = False,
) -> tuple[list[_ReferenceTask], list[str]]:
    """Return the exact task set the native reference executor will attempt.

    Spend planning calls this same selector.  Keeping the upload/currentness
    filters here prevents the gate from authorizing a different set than the
    runtime merely because one side rebuilt the task list independently.
    """
    wanted = {_text(item) for item in (only or []) if _text(item)}
    package_authority, package_planned, _package_executable = _package_cast_plan(
        sa,
        only=only,
        force=force,
    )
    strict_agent_authority = bool(
        package_authority is not None
        and _text(getattr(package_authority, "file_authoring_revision", ""))
    )
    # A recoverable named-room placeholder is authored truth with no provider
    # payload; its render is the graph-lane parent-image edit task below.
    # Anything here is deliberately NOT "owned" by the package lane and must
    # schedule instead of failing the strict-authority ownership guard.
    from pipeline.storyatom.packages.planner import sublocation_placeholder_entity_id

    recoverable_subloc_ids = {
        entity_id
        for item in package_planned
        if _recoverable_sublocation_placeholder(item)
        and (entity_id := sublocation_placeholder_entity_id(item))
    }
    # A scoped retry names the package id (``pkg_subloc_*``); the graph task
    # it renders is keyed by the authored ``subloc_*`` CID. Translate exactly
    # the explicitly requested placeholders -- never widen an unrelated scope.
    if wanted:
        for item in package_planned:
            if not _recoverable_sublocation_placeholder(item):
                continue
            entity_id = sublocation_placeholder_entity_id(item)
            if entity_id and (
                _text(getattr(item, "identity", "")) in wanted or entity_id in wanted
            ):
                wanted.add(entity_id)

    def package_owns(task: _ReferenceTask) -> bool:
        for item in package_planned:
            if _recoverable_sublocation_placeholder(item):
                continue
            package = item.package
            if task.role in {"cast", "crowd"} and item.kind == "cast_base":
                if _text(package.get("cast_id") or package.get("entity_id")) == task.cid:
                    return True
            elif task.role == "cast_age" and item.kind == "cast_variant":
                if _text(package.get("target_age_id")) == task.cid:
                    return True
            elif task.role == "cast_state" and item.kind == "cast_variant":
                if _text(package.get("target_state_id")) == task.cid:
                    return True
            elif task.role == "prop" and item.kind == "prop_base":
                if _text(package.get("prop_id") or package.get("entity_id")) == task.cid:
                    return True
            elif task.role == "prop_mode" and item.kind == "prop_variant":
                if _text(package.get("variant_id")) == task.cid:
                    return True
            elif task.role == "location" and item.kind == "location_base":
                if _text(package.get("location_id") or package.get("entity_id")) == task.cid:
                    return True
            elif task.role == "location_tour" and item.kind == "location_variant":
                if _text(package.get("location_id") or package.get("entity_id")) == task.cid:
                    return True
        return False
    scheduled = _tasks(
        sa,
        include_prop_modes=strict_agent_authority,
        include_featured_cast=not strict_agent_authority,
        strict_agent_authority=strict_agent_authority,
    )
    graph_native_ids = _graph_native_reference_ids(sa)
    expanded_parent_ids: set[str] = set()
    if wanted:
        parents = {
            (
                _reference_parent_loc_id(sa, task.row)
                if strict_agent_authority
                else _parent_loc_id(sa, task.row)
            )
            for task in scheduled
            if task.cid in wanted and task.role in {"location", "location_tour"}
        }
        expanded_parent_ids = {item for item in parents if item} - wanted
        wanted |= expanded_parent_ids

    pending: list[_ReferenceTask] = []
    skipped: list[str] = []
    for task in scheduled:
        if wanted and task.cid not in wanted:
            continue
        if task.role == "location_tour" and not task.grid_jobs:
            raise MediaWorkflowError(
                f"{task.cid} has no agent-authored location tour family"
            )
        package_owns_task = package_owns(task)
        if package_authority is not None:
            # Revisioned package authority owns all named entity reference
            # semantics. Never let a malformed/incomplete package fall through
            # to graph reconstruction or silently drop an unowned graph row.
            if package_owns_task:
                skipped.append(task.cid)
                continue
            if task.cid in expanded_parent_ids:
                # This parent entered the scope only as a sublocation's edit
                # base, and the scoped package plan deliberately excludes it.
                # Its render is owned by its own package on a full plan; here
                # it only needs to exist on disk, which the edit task verifies
                # fail-closed at render time.
                skipped.append(task.cid)
                continue
            if not (
                (task.role == "location" and task.cid in recoverable_subloc_ids)
                or task.cid in graph_native_ids
            ):
                raise MediaWorkflowError(
                    f"{task.cid} has no exact Story Atom {task.role} reference package"
                )
            # Recoverable sublocation placeholder: fall through to the graph
            # lane below, which renders it as an edit of the exact authored
            # parent still (see _tasks / _node_prompt) and prices it through
            # the same pending list the spend gate reads.
        record = get_artifact(sa.production, task.cid)
        if _skip_existing_upload(sa, task):
            skipped.append(_text(record.get("image_artifact_id")) or task.cid)
            continue
        current_family = (
            _tour_family_for_job(
                task.row,
                task.grid_jobs[0][0],
            )
            if task.role == "location_tour"
            else ""
        )
        current_hash = _input_hash(
            sa,
            task.row,
            task.role,
            tour_family=current_family,
            strict_agent_authority=strict_agent_authority,
        )
        if task.role == "location_tour":
            family = _tour_family_for_job(
                task.row, task.grid_jobs[0][0]
            )
            tour_hashes = record.get("tour_input_hashes")
            current_tour_hash = (
                _text(tour_hashes.get(family or "default"))
                if isinstance(tour_hashes, dict)
                else ""
            )
            available = task.target.is_file() and current_tour_hash == current_hash
        else:
            available = sa._artifact_available(task.cid, "image_artifact_id")
        if available and not force and (
            task.role == "location_tour"
            or not _text(record.get("input_hash"))
            or record.get("input_hash") == current_hash
        ):
            skipped.append(_text(record.get("image_artifact_id")) or task.cid)
            continue
        pending.append(task)
    return pending, skipped


def reference_provider_call_items(
    sa: StoryAtomGraph,
    *,
    only: Sequence[str] | None = None,
    force: bool = False,
    tasks: Sequence[_ReferenceTask] | None = None,
) -> tuple[str, ...]:
    """Canonical spend item for every possible ``handler.generate`` call.

    A location with an authored radial and orbital wrap makes three provider
    calls: one primary still plus two tour grids.  A CID-only item list merged
    those into one authorization.  These role-qualified ids preserve the
    one-item/one-call invariant and are shared by gate pricing and execution.
    """
    package_authority, _package_planned, package_executable = _package_cast_plan(
        sa,
        only=only,
        force=force,
    )
    selected = (
        list(tasks)
        if tasks is not None
        else _select_reference_tasks(sa, only=only, force=force)[0]
    )
    items: list[str] = []
    if package_authority is not None:
        for item in package_executable:
            # A supplied base materializes an authored asset and performs no
            # provider call.
            if item.kind.endswith("_base") and (
                _text(item.package.get("source_mode")) == "supplied"
                or any(
                    row.get("role") == "supplied_root" and row.get("exists")
                    for row in item.bindings.items
                )
            ):
                continue
            if item.kind == "prop_variant":
                items.append(f"prop_grid:{_text(item.package.get('prop_id'))}")
                continue
            if item.kind == "location_variant":
                location_id = _text(item.package.get("location_id"))
                family = _text(item.package.get("view_family"))
                role = "interior" if family == "radial" else "exterior"
                items.append(f"location_grid:{location_id}:{role}")
                continue
            items.append(f"{item.kind}:{item.identity}")
    for task in selected:
        if task.role != "location_tour":
            items.append(f"reference:{task.role}:{task.cid}")
            continue
        if not task.grid_jobs:
            raise MediaWorkflowError(
                f"{task.cid} has no agent-authored location tour family"
            )
        for grid_role, template_type in task.grid_jobs:
            call_role = _text(grid_role) or _text(template_type) or "default"
            items.append(f"reference:location_tour:{task.cid}:{call_role}")
    return tuple(dict.fromkeys(items))


async def run_reference_generation(
    project_dir: Path | str,
    *,
    handler: Any,
    only: Sequence[str] | None = None,
    force: bool = False,
    require_spend: bool = True,
    grant: SpendGrant | None = None,
    expected_authoring_revision: str | None = None,
) -> WorkflowReport:
    """Render entity references and stamp them on their authored CIDs."""
    authoring_revision = _require_expected_authoring_revision(
        project_dir, expected_authoring_revision
    )
    sa = open_story_atom_graph(project_dir)
    if not sa.ready:
        raise MediaWorkflowError(f"no Story Atom graph to render from at {project_dir}")
    report = WorkflowReport(kind="reference_generation", stage="references")
    # An explicit scope is a retry authorization, not merely a filter. It must
    # remain capable of redrawing a current artifact; otherwise the gate prices
    # the scoped call while runtime silently skips it.
    effective_force = bool(force or only)
    pending, skipped = _select_reference_tasks(
        sa, only=only, force=effective_force
    )
    package_authority, package_planned, package_executable = _package_cast_plan(
        sa,
        only=only,
        force=effective_force,
    )
    strict_agent_authority = bool(
        package_authority is not None
        and _text(getattr(package_authority, "file_authoring_revision", ""))
    )
    report.skipped.extend(skipped)
    report.planned = [
        *[item.identity for item in package_executable],
        *[task.cid for task in pending],
    ]
    if package_authority is not None:
        executable_ids = {item.identity for item in package_executable}
        for item in package_planned:
            if item.identity in executable_ids:
                continue
            if _recoverable_sublocation_placeholder(item):
                report.notes.append(
                    f"{item.identity}: rendering as an exact parent-image sublocation edit"
                )
                continue
            if _deferrable_variant_placeholder(item):
                # Story Atom declared this variant without a renderable
                # instruction. Its parent identity renders; frames fall back
                # to that still. Deferred, never failed
                # (docs/01-architecture/Reliability Contract.md rule 6).
                report.skipped.append(item.identity)
                report.notes.append(f"{item.identity}: deferred ({item.reason})")
                continue
            if item.readiness == "complete":
                report.skipped.append(item.identity)
            elif item.readiness == "waiting_for_parent":
                report.notes.append(item.why())
            else:
                report.fail(item.identity, item.why())
    if not pending and not package_executable:
        report.notes.append("nothing to render; every requested reference already has its artifact")
        _launch_cover_after_references(sa.project_dir)
        return report

    execution_revision = (
        str(expected_authoring_revision or "").strip()
        or str(getattr(package_authority, "authoring_revision", "") or "").strip()
    )

    # Inventory construction reads authored rows and production state.  Seal
    # the spend plan only while that read set still belongs to the revision
    # the caller fenced; otherwise a revision change during planning could
    # mint an authorization for a mixed-revision unit list.
    _require_expected_authoring_revision(sa.project_dir, execution_revision or None)
    call_items = reference_provider_call_items(
        sa,
        only=only,
        force=effective_force,
        tasks=pending,
    )
    if call_items:
        plan = _authorized_plan(
            sa.project_dir,
            project_id=sa.project_dir.name,
            stage="references",
            authoring_hash=sa.authoring_hash("references"),
            authoring_revision=(execution_revision or authoring_revision),
            items=call_items,
            clip_seconds=None,
            require_spend=require_spend,
            grant=grant,
        )
        report.plan_hash = plan.plan_hash
        report.estimated_max_usd = plan.estimated_max_usd

    async with AsyncExitStack() as stack:
        active_handler = await stack.enter_async_context(handler)
        grid_handler = active_handler
        if any(task.role == "location_tour" for task in pending) or any(
            item.kind == "location_variant" for item in package_executable
        ):
            candidate = _grid_handler_for(active_handler)
            if candidate is not active_handler:
                grid_handler = await stack.enter_async_context(candidate)
        if package_executable:
            from pipeline.storyatom.packages.execute import execute_packages

            package_staging: list[Path] = []

            async def _package_generate(_name: str, payload: Any) -> Any:
                _require_expected_authoring_revision(
                    sa.project_dir, execution_revision or None
                )
                canonical = getattr(payload, "output_path", None)
                staged: Path | None = None
                provider_payload = payload
                if canonical:
                    staged = _unique_provider_staging_path(Path(canonical))
                    package_staging.append(staged)
                    provider_payload = payload.model_copy(
                        update={"output_path": staged}
                    )
                try:
                    selected_handler = grid_handler if _name == "location_grid" else active_handler
                    output = await selected_handler.generate(provider_payload)
                    _require_expected_authoring_revision(
                        sa.project_dir, execution_revision or None
                    )
                    return output
                except Exception:
                    if staged is not None:
                        staged.unlink(missing_ok=True)
                    raise

            try:
                family = await execute_packages(
                    sa.project_dir,
                    generate=_package_generate,
                    kinds=sorted(_PACKAGE_REFERENCE_KINDS),
                    only=[item.identity for item in package_executable],
                    force=effective_force,
                    expected_authoring_revision=execution_revision or None,
                    include_graph_references=False,
                )
            except AuthoringRevisionMismatchError:
                durable = load_production_state(sa.project_dir)
                artifacts = durable.setdefault("artifacts", {})
                package_ids = {item.identity for item in package_executable}
                package_ids.update(
                    str(item.package.get("package_id") or "").strip()
                    for item in package_executable
                    if str(item.package.get("package_id") or "").strip()
                )
                remove_ids: set[str] = set()
                for artifact_id, record in list(artifacts.items()):
                    is_interrupted_running = (
                        isinstance(record, dict)
                        and str(record.get("status") or "") == "running"
                        and str(record.get("input_authoring_revision") or "")
                        == str(execution_revision or "")
                    )
                    if artifact_id in package_ids or is_interrupted_running or (
                        isinstance(record, dict)
                        and {
                            str(record.get("package_id") or ""),
                            str(record.get("source_package_id") or ""),
                        }
                        & package_ids
                    ):
                        remove_ids.add(str(artifact_id))
                remove_production_artifacts(sa.project_dir, remove_ids)
                raise
            finally:
                for staged in package_staging:
                    staged.unlink(missing_ok=True)
            report.rendered.extend(family.rendered)
            report.skipped.extend(family.skipped)
            for failed_id in family.failed:
                report.fail(
                    failed_id,
                    family.item_errors.get(
                        failed_id, "package reference render failed"
                    ),
                )
            reasons = {item.identity: item.why() for item in family.planned}
            for blocked_id in family.blocked_ids:
                report.fail(
                    blocked_id,
                    reasons.get(blocked_id, "package is not ready"),
                )
            report.notes.extend(family.notes)
            report.notes.extend(family.blocked)

        if not pending:
            _launch_cover_after_references(sa.project_dir)
            return report
        for task in pending:
            _require_expected_authoring_revision(
                sa.project_dir, execution_revision or None
            )
            # A drop can land after this task was queued. Absorb only the
            # operator-upload rows from disk so we do not spend on a plate
            # the operator just claimed — and do not wipe stamps from
            # earlier plates in this same batch.
            _absorb_operator_uploads(sa.production, sa.project_dir)
            if _skip_existing_upload(sa, task) or refuse_overwrite(sa.project_dir, task.target):
                report.skipped.append(task.cid)
                continue
            task.target.parent.mkdir(parents=True, exist_ok=True)
            lease = MediaItemLease(
                enabled=False,
                item_id=task.cid,
                stage="references",
            )
            tour_leases: list[tuple[MediaItemLease, Path]] = []
            provider_completed = False
            try:
                if task.role == "location_tour":
                    produced, segments, tour_leases = await _render_location_tour(
                        grid_handler,
                        sa,
                        task,
                        expected_authoring_revision=execution_revision or None,
                        strict_agent_authority=strict_agent_authority,
                    )
                else:
                    base_image = None
                    if task.role in {"cast_age", "cast_state", "prop_mode"}:
                        base_image = _resolve_required_base(task)
                        if base_image is None:
                            raise MediaWorkflowError(
                                "missing base image; refused to generate a "
                                f"{task.role} from prose alone"
                            )
                    elif task.role == "location" and task.base is not None:
                        base_image = _resolve_required_base(task)
                        if base_image is None:
                            raise MediaWorkflowError(
                                "missing explicit location parent still; refused "
                                "to generate a sublocation from prose alone"
                            )
                    elif task.base is not None and task.base.is_file():
                        base_image = task.base
                    _require_expected_authoring_revision(
                        sa.project_dir, execution_revision or None
                    )
                    provider_prompt = _node_prompt(
                        sa,
                        task.row,
                        role=task.role,
                        strict_agent_authority=strict_agent_authority,
                    )
                    staged = _provider_staging_path(task.target)
                    if staged.is_file() and staged.stat().st_size > 0:
                        # A prior process may have died after the provider
                        # returned but before canonical promotion. The active
                        # revision fence above proves this staged file belongs
                        # to the same authorized inputs.
                        staged.replace(task.target)
                    else:
                        staged.unlink(missing_ok=True)
                    rate = media_item_rate("references")
                    lease = await reserve_media_item(
                        project_dir=sa.project_dir,
                        stage="references",
                        item_id=f"reference:{task.role}:{task.cid}",
                        input_hash=_input_hash(
                            sa,
                            task.row,
                            task.role,
                            strict_agent_authority=strict_agent_authority,
                        ),
                        provider=rate.provider,
                        model=rate.model,
                        max_cost_usd=rate.max_cost_usd,
                        durable_artifact_path=task.target,
                        metadata={
                            "reference_id": task.cid,
                            "reference_role": task.role,
                        },
                    )
                    if lease.should_execute:
                        try:
                            with lease.usage_context():
                                output = await active_handler.generate(
                                    CastImageInput(
                                        cast_id=task.cast_id,
                                        prompt=provider_prompt,
                                        media_style=sa.media_style,
                                        media_style_prefix=sa.media_style_prefix,
                                        output_dir=sa.project_dir,
                                        output_path=staged,
                                        base_image=base_image,
                                        aspect_ratio=(
                                            "16:9"
                                            if task.role == "location"
                                            else (
                                                PROP_REFERENCE_ASPECT_RATIO
                                                if task.role
                                                in {"prop", "prop_mode"}
                                                else ""
                                            )
                                        ),
                                    )
                                )
                            _require_expected_authoring_revision(
                                sa.project_dir, execution_revision or None
                            )
                        except Exception:
                            staged.unlink(missing_ok=True)
                            raise
                        produced = (
                            Path(output.image_path)
                            if getattr(output, "image_path", None)
                            else None
                        )
                        if produced is None or not produced.is_file():
                            raise MediaWorkflowError(
                                getattr(
                                    output,
                                    "error",
                                    "reference provider returned no image",
                                )
                            )
                        if produced != task.target:
                            produced.replace(task.target)
                        produced = task.target
                        provider_completed = True
                    elif not task.target.is_file():
                        raise MediaWorkflowError(
                            f"{task.cid} settled reference is unavailable after hydration"
                        )
                    else:
                        produced = task.target
                        provider_completed = True
                _require_expected_authoring_revision(
                    sa.project_dir, execution_revision or None
                )
                rel = produced.relative_to(sa.project_dir).as_posix()
                prompt_family = (
                    _tour_family_for_job(
                        task.row,
                        task.grid_jobs[0][0],
                    )
                    if task.role == "location_tour"
                    else ""
                )
                prompt = _node_prompt(
                    sa,
                    task.row,
                    role=task.role,
                    tour_family=prompt_family,
                    strict_agent_authority=strict_agent_authority,
                )
                if task.role == "location_tour":
                    _stamp_location_tour(
                        sa,
                        task,
                        grid_rel=rel,
                        prompt=prompt,
                        segments=segments,
                        strict_agent_authority=strict_agent_authority,
                    )
                else:
                    sa.stamp_image(
                        task.cid,
                        image_artifact_id=rel,
                        prompt=prompt,
                        input_hash=_input_hash(
                            sa,
                            task.row,
                            task.role,
                            strict_agent_authority=strict_agent_authority,
                        ),
                        kind=task.role,
                    )
                if task.role == "prop" and not strict_agent_authority:
                    for mode in sa.prop_modes(task.cid):
                        mode_id = _text(mode.get("cid"))
                        if mode_id:
                            sa.stamp_image(
                                mode_id,
                                image_artifact_id=rel,
                                prompt=prompt,
                                input_hash=_input_hash(sa, task.row, task.role),
                                kind="prop_mode",
                            )
                report.rendered.append(rel)
                sa.save_production()
                if tour_leases:
                    for tour_lease, tour_artifact in tour_leases:
                        await tour_lease.settle(
                            artifact_content_hash=(
                                tour_lease.reconciled_artifact_hash
                                or _content_hash(tour_artifact)
                            ),
                        )
                else:
                    await lease.settle(
                        artifact_content_hash=(
                            lease.reconciled_artifact_hash
                            or _content_hash(produced)
                        ),
                    )
            except MediaItemBillingError:
                if provider_completed:
                    LOGGER.warning(
                        "media_item_settlement_deferred cid=%s",
                        task.cid,
                        exc_info=True,
                    )
                    continue
                raise
            except AuthoringRevisionMismatchError:
                if lease.enabled and not provider_completed:
                    await lease.release("authoring_revision_mismatch")
                raise
            except ProviderOutcomeUncertain:
                # The provider may have accepted and billed the POST. Keep the
                # lease until a fresh worker can reconcile that exact attempt.
                raise
            except Exception as exc:  # noqa: BLE001 - report each payable unit
                if lease.enabled and not provider_completed:
                    try:
                        await lease.release(f"{type(exc).__name__}: {exc}")
                    except Exception:
                        pass
                report.fail(task.cid, f"{type(exc).__name__}: {exc}")
    _require_expected_authoring_revision(sa.project_dir, execution_revision or None)
    _absorb_operator_uploads(sa.production, sa.project_dir)
    sa.save_production()
    _launch_cover_after_references(sa.project_dir)
    return report


def _launch_cover_after_references(project_dir: Path) -> None:
    """Directory poster after references — Story Atom native CLI must not skip it."""
    try:
        from pipeline.project_cover import launch_project_cover_after_references

        launch_project_cover_after_references(project_dir)
    except Exception:  # noqa: BLE001 - cover is cosmetic
        return


def _project_rel(sa: StoryAtomGraph, value: Path | str) -> str:
    path = Path(value)
    try:
        return path.relative_to(sa.project_dir).as_posix()
    except ValueError:
        return path.as_posix().replace("\\", "/").lstrip("./")


def _split_tour_grid(
    sa: StoryAtomGraph,
    task: _ReferenceTask,
    grid_path: Path,
    *,
    family: str,
    grid_role: str,
) -> dict[str, str]:
    """Cut the generated sheet using the created guide and name each cell."""
    keys = [key for key, _prose in view_cells_for_row(task.row, family=family)]
    try:
        from pipeline.handlers.location_grid import (
            ensure_location_grid_guide,
            extract_equal_2x3_location_variants,
        )

        guide_path = None
        try:
            guide_path = ensure_location_grid_guide(sa.project_dir)
        except Exception:
            guide_path = None
        extracted = extract_equal_2x3_location_variants(
            grid_path,
            task.cid,
            grid_role=grid_role,
            cell_keys=keys or None,
            guide_path=guide_path,
        )
    except Exception:
        return {}
    segments: dict[str, str] = {}
    for key, info in extracted.items():
        if not isinstance(info, dict) or not info.get("path"):
            continue
        path = Path(str(info["path"]))
        if path.is_file():
            segments[_text(key)] = _project_rel(sa, path)
    return segments


def _stamp_location_tour(
    sa: StoryAtomGraph,
    task: _ReferenceTask,
    *,
    grid_rel: str,
    prompt: str,
    segments: dict[str, str] | None = None,
    strict_agent_authority: bool = False,
) -> None:
    """Keep the 16:9 still as the loc primary; assign each crop to its view."""
    record = get_artifact(sa.production, task.cid)
    primary = _text(record.get("image_artifact_id"))
    if not primary or _text(Path(primary).name).endswith("_grid.png"):
        primary = location_primary_path(task.cid)
    grids = [
        _text(item)
        for item in (record.get("grid_artifact_ids") or [])
        if _text(item)
    ]
    if grid_rel and grid_rel not in grids:
        grids.append(grid_rel)
    if not task.grid_jobs:
        raise MediaWorkflowError(
            f"{task.cid} has no agent-authored location tour family"
        )
    family = _tour_family_for_job(task.row, task.grid_jobs[0][0])
    variants: dict[str, dict[str, str]] = {}
    existing = record.get("direction_variants")
    if isinstance(existing, dict):
        variants.update(
            {
                _text(key): dict(value)
                for key, value in existing.items()
                if _text(key) and isinstance(value, dict)
            }
        )
    variants_dir = sa.project_dir / "locations" / "variants"
    prefix = f"{task.cid}_"
    if variants_dir.is_dir():
        for path in variants_dir.iterdir():
            if not path.is_file() or path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
                continue
            if not path.stem.startswith(prefix):
                continue
            key = path.stem[len(prefix) :]
            if not key.startswith(("rad_", "orb_")):
                continue
            variants[key] = {"media_path": path.relative_to(sa.project_dir).as_posix()}
    for view_id, rel in (segments or {}).items():
        cleaned = _text(rel)
        if view_id and cleaned:
            variants[_text(view_id)] = {"media_path": cleaned}
    camera_views: list[dict[str, str]] = []
    for view_id, prose in view_cells_for_row(task.row, family=family):
        cell = variants_dir / Path(location_variant_path(task.cid, view_id)).name
        if cell.is_file():
            variants[view_id] = {"media_path": cell.relative_to(sa.project_dir).as_posix()}
        assigned = _text((variants.get(view_id) or {}).get("media_path"))
        camera_views.append(
            {
                "view_id": view_id,
                "location_id": task.cid,
                "asset_path": assigned,
                "untagged_asset_path": grid_rel,
                "label": prose,
                "role": family or ("radial" if view_id.startswith("rad_") else "orbital"),
            }
        )
    tour_input_hashes = (
        dict(record.get("tour_input_hashes"))
        if isinstance(record.get("tour_input_hashes"), dict)
        else {}
    )
    tour_input_hashes[family or "default"] = _input_hash(
        sa,
        task.row,
        "location_tour",
        tour_family=family,
        strict_agent_authority=strict_agent_authority,
    )
    stamp_artifact(
        sa.production,
        task.cid,
        image_artifact_id=primary,
        status="complete",
        kind="location",
        prompt=prompt or None,
        # Keep the primary still's `input_hash` intact. Tour tasks share the
        # location CID, so overwriting it with a grid hash makes the already
        # successful primary look stale on every partial-grid retry.
        tour_input_hashes=tour_input_hashes,
        grid_artifact_ids=grids,
        direction_variants=variants,
        camera_views=camera_views,
    )


def _grid_handler_for(handler: Any) -> Any:
    """Build the location-grid capability or fail before any provider call."""
    if (
        str(getattr(handler, "handler_name", "") or "") == "location_grid"
        or bool(getattr(handler, "supports_location_grid", False))
    ):
        return handler
    import os

    from pipeline.handlers import get_handler

    try:
        shared_client = getattr(handler, "_client", None)
        if shared_client is None and hasattr(handler, "client"):
            shared_client = handler.client
        return get_handler(
            "location_grid",
            replicate_token=str(os.getenv("REPLICATE_API_TOKEN") or ""),
            xai_key=str(os.getenv("XAI_API_KEY") or ""),
            http_client=shared_client,
        )
    except Exception as exc:
        raise MediaWorkflowError(
            f"location_grid_handler_unavailable: {type(exc).__name__}: {exc}"
        ) from exc


async def _render_location_tour(
    handler: Any,
    sa: StoryAtomGraph,
    task: _ReferenceTask,
    *,
    expected_authoring_revision: str | None = None,
    strict_agent_authority: bool = False,
) -> tuple[Path, dict[str, str], list[tuple[MediaItemLease, Path]]]:
    jobs = task.grid_jobs
    if not jobs:
        raise MediaWorkflowError(
            f"{task.cid} has no agent-authored location tour family"
        )
    parent = _resolve_required_base(task)
    if parent is None:
        raise MediaWorkflowError(
            "missing location parent still; refused to generate a "
            "tour from prose alone"
        )
    first: Path | None = None
    segments: dict[str, str] = {}
    leases: list[tuple[MediaItemLease, Path]] = []
    for grid_role, template_type in jobs:
        _require_expected_authoring_revision(
            sa.project_dir, expected_authoring_revision
        )
        family = _tour_family_for_job(task.row, grid_role)
        prompt = _node_prompt(
            sa,
            task.row,
            role="location_tour",
            tour_family=family,
            strict_agent_authority=strict_agent_authority,
        )
        location_seed = {
            "degree_cells": [
                {"key": key, "prose": prose}
                for key, prose in (
                    degree_cells(task.row, family=family)
                    if strict_agent_authority
                    else view_cells_for_row(task.row, family=family)
                )
            ]
        }
        if not strict_agent_authority:
            location_seed.update(
                {
                    "name": _text(task.row.get("name")),
                    "description": _text(task.row.get("description")),
                }
            )
        payload = LocationGridInput(
            location_id=task.cid,
            prompt=prompt,
            template_type=template_type,
            grid_role=grid_role,
            media_style=sa.media_style_prefix,
            output_dir=sa.project_dir,
            location_seed=location_seed,
            base_image=parent,
        )
        expected = sa.project_dir / location_photo_grid_path(task.cid, view_class=grid_role)
        expected.parent.mkdir(parents=True, exist_ok=True)
        backup = expected.with_name(f".{expected.name}.morpheus-revision-previous")
        # Recover a prior interrupted transaction before starting another.
        restored_interrupted_backup = False
        if backup.is_file():
            if expected.is_file():
                backup.unlink()
            else:
                backup.replace(expected)
                restored_interrupted_backup = True
        rate = media_item_rate("references")
        lease = await reserve_media_item(
            project_dir=sa.project_dir,
            stage="references",
            item_id=(
                "reference:location_tour:"
                f"{task.cid}:{_text(grid_role) or _text(template_type) or 'default'}"
            ),
            input_hash=_input_hash(
                sa,
                task.row,
                "location_tour",
                tour_family=family,
                strict_agent_authority=strict_agent_authority,
            ),
            provider=rate.provider,
            model=rate.model,
            max_cost_usd=rate.max_cost_usd,
            durable_artifact_path=expected,
            recover_interrupted_reservation=restored_interrupted_backup,
            metadata={
                "reference_id": task.cid,
                "reference_role": "location_tour",
                "tour_family": family,
                "grid_role": grid_role,
            },
        )
        output = None
        if not lease.should_execute:
            if not expected.is_file():
                raise MediaWorkflowError(
                    f"{task.cid} settled location tour is unavailable after hydration"
                )
            produced = expected
            leases.append((lease, expected))
            produced_segments = {}
            if not any(key.startswith(("rad_", "orb_")) for key in segments):
                segments.update(
                    _split_tour_grid(
                        sa, task, produced, family=family, grid_role=grid_role
                    )
                )
            if first is None:
                first = produced
            continue
        had_previous = expected.is_file()
        if had_previous:
            expected.replace(backup)
        _require_expected_authoring_revision(
            sa.project_dir, expected_authoring_revision
        )
        try:
            with lease.usage_context():
                output = await handler.generate(payload)
            _require_expected_authoring_revision(
                sa.project_dir, expected_authoring_revision
            )
            produced = Path(output.image_path) if getattr(output, "image_path", None) else None
            if produced is None or not produced.is_file():
                # Dummy handlers write CastImage-style output_path; invent the grid file.
                if not expected.is_file():
                    raise MediaWorkflowError(
                        getattr(output, "error", "location tour provider returned no image")
                    )
                produced = expected
            if produced != expected:
                produced.replace(expected)
                produced = expected
        except Exception:
            # Never let a paid call that crossed revisions become the file-only
            # freshness signal used by a later partial-grid retry.
            expected.unlink(missing_ok=True)
            if had_previous and backup.is_file():
                backup.replace(expected)
            try:
                await lease.release("location_tour_provider_failed")
            except Exception:
                pass
            raise
        else:
            backup.unlink(missing_ok=True)
            leases.append((lease, expected))
        produced_segments = getattr(output, "variant_paths", None) or {}
        if isinstance(produced_segments, dict):
            for key, value in produced_segments.items():
                cleaned_key = _text(key)
                if cleaned_key and value:
                    segments[cleaned_key] = _project_rel(sa, value)
        if not any(key.startswith(("rad_", "orb_")) for key in segments):
            segments.update(
                _split_tour_grid(
                    sa, task, produced, family=family, grid_role=grid_role
                )
            )
        if first is None:
            first = produced
    if first is None:
        raise MediaWorkflowError("location tour produced no grid")
    return first, segments, leases


__all__ = [
    "run_reference_generation",
    "reference_provider_call_items",
    "_node_prompt",
    "_pick_state_base",
    "_tasks",
    "_row_is_uploaded",
]
