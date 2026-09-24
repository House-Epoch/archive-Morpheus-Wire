"""Deterministic generation-package primitives.

These helpers serialize facts already authored in the graph. They never choose
story, state, presence, staging, timing, page layout, or provider behavior.
Missing or ambiguous dependencies become :class:`Gap` records.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from storyatom import canon

__all__ = [
    "TILINGS", "Gap", "PackageResult", "cast_base_package",
    "cast_identity_fields",
    "cast_variant_package", "entity_base_package", "entity_variant_package",
    "clip_package", "comic_page_package",
    "comic_pictures", "compile_packages", "frame_package", "frame_prompt",
    "picture_reference_bindings",
]


def _reference_contract(
    *, entity_id: str, entity_kind: str, description: str,
    reference_assets: list[Any], primary_age_id: str = "",
    derivative_plan: dict[str, Any] | None = None,
    generation_fields: dict[str, Any] | None = None,
    generation_role: str = "",
) -> dict[str, Any]:
    """Package both authored ways an identity may enter production.

    The branches are data, not a runtime decision.  Morpheus selects the
    supplied branch only when its exact asset binding resolves; otherwise it
    executes the authored generation branch.  It must never reconstruct
    ``description`` from graph fields.
    """
    assets = [str(value) for value in reference_assets if str(value or "").strip()]
    common = {
        "entity_id": entity_id,
        "entity_kind": entity_kind,
        "primary_age_id": primary_age_id or None,
        "derivative_plan": dict(derivative_plan or {}),
    }
    return {
        "schema": "storyatom.reference_contract.v1",
        "supplied_reference": {
            **common,
            "asset_binding": {"asset_id": assets[0]} if assets else None,
            "identity_authority": "supplied_image",
        },
        "gen_reference": {
            **common,
            "visual_identity": description,
            "generation": {
                "role": generation_role or f"{entity_kind}_identity",
                "description": description,
                **(
                    {"fields": dict(generation_fields)}
                    if generation_fields is not None
                    else {}
                ),
            },
        },
        "fallback_policy": "none" if assets else "generated_when_no_supplied_binding",
    }


def entity_base_package(
    entity: dict[str, Any], *, entity_kind: str, description_field: str = "description",
    primary_age_id: str = "", derivative_plan: dict[str, Any] | None = None,
    generation_fields: dict[str, Any] | None = None,
    reference_role: str = "",
) -> PackageResult:
    """Serialize one complete Story Atom-authored visual identity."""
    out = PackageResult(); cid = str(entity.get("cid") or "")
    if not cid:
        out.gaps.append(Gap(f"{entity_kind}_without_id", "", "entity has no cid")); return out
    description = entity.get(description_field)
    authored = description.strip() if isinstance(description, str) else ""
    assets = list(_as_list(entity.get("reference_assets")))
    contract = _reference_contract(
        entity_id=cid, entity_kind=entity_kind, description=authored,
        reference_assets=assets, primary_age_id=primary_age_id,
        derivative_plan=derivative_plan, generation_fields=generation_fields,
        generation_role=(f"{reference_role}_identity" if reference_role else ""),
    )
    ready = bool(assets or authored)
    if not ready:
        out.gaps.append(Gap(
            f"{entity_kind}_reference_description_missing", cid,
            f"no supplied asset and no exact agent-authored {description_field}",
        ))
    out.packages.append({
        "package_kind": f"{entity_kind}_base",
        "package_id": f"pkg_{cid}",
        f"{entity_kind}_id": cid,
        "entity_id": cid,
        "entity_kind": entity_kind,
        "reference_contract": contract,
        "selected_branch": "supplied_reference" if assets else "gen_reference",
        "reference_contract_type": "supplied_reference" if assets else "gen_reference",
        "source_mode": "supplied" if assets else "generated",
        "reference_assets": assets,
        "description": authored,
        "primary_age_id": primary_age_id or None,
        **({"generation_fields": dict(generation_fields)} if generation_fields is not None else {}),
        **({"reference_role": reference_role} if reference_role else {}),
        "provider_ready": ready,
    })
    return out


def cast_identity_fields(
    entity: dict[str, Any], *, primary_age: dict[str, Any] | None = None,
    species: dict[str, Any] | None = None, include_how_many: bool = False,
) -> dict[str, Any]:
    """Copy the exact cast-like base fields into their provider-facing order."""
    age = primary_age if isinstance(primary_age, dict) else {}
    spc = species if isinstance(species, dict) else {}
    ordered_values: list[tuple[str, Any]] = [
        ("name", entity.get("name")),
        ("label", entity.get("label")),
        ("description", entity.get("description")),
        ("appearance", entity.get("appearance")),
        ("physical_description", entity.get("physical_description")),
    ]
    ordered_values.append(
        ("color", entity.get("color"))
        if entity.get("color") not in (None, "", [], {})
        else ("phenotype", entity.get("phenotype"))
    )
    ordered_values.extend([
        ("build", age.get("build") or entity.get("build")),
        ("face", age.get("face") or entity.get("face")),
        ("hair", age.get("hair") or entity.get("hair")),
        ("marks", age.get("marks") or entity.get("marks")),
    ])
    ordered_values.append(
        ("genotype", entity.get("genotype"))
        if entity.get("genotype") not in (None, "", [], {})
        else ("species", entity.get("species"))
    )
    ordered_values.append(("gender", entity.get("gender")))
    if include_how_many:
        ordered_values.extend([
            ("sex_mix", entity.get("sex_mix")),
            ("age_mix", entity.get("age_mix")),
            ("how_many", entity.get("how_many")),
        ])
    ordered_values.extend([
        ("spc_name", spc.get("name")),
        ("spc_general", spc.get("general")),
    ])
    return {
        key: value
        for key, value in ordered_values
        if value not in (None, "", [], {})
    }


def entity_variant_package(
    entity_id: str, *, entity_kind: str, variant_kind: str,
    parent_package_id: str, variant_id: str, description: str,
    age_id: str = "", view_family: str = "",
) -> PackageResult:
    out = PackageResult(); authored = description.strip() if isinstance(description, str) else ""
    ready = bool(entity_id and parent_package_id and variant_id and authored)
    if not authored:
        out.gaps.append(Gap(
            f"{entity_kind}_{variant_kind}_description_missing", variant_id or entity_id,
            "variant has no exact agent-authored renderer description",
        ))
    out.packages.append({
        "package_kind": f"{entity_kind}_variant",
        "package_id": f"pkg_{entity_id}_{variant_id}",
        f"{entity_kind}_id": entity_id,
        "entity_id": entity_id,
        "entity_kind": entity_kind,
        "variant_kind": variant_kind,
        "variant_id": variant_id,
        "parent_package_id": parent_package_id,
        "target_age_id": age_id or None,
        "view_family": view_family or None,
        "description": authored,
        "provider_ready": ready,
    })
    return out

TILINGS: dict[str, int] = {
    "spread": 1, "splash": 1, "two_stack": 2, "three_tier": 3,
    "feature_pair": 3, "four_grid": 4, "feature_row": 4,
    "five_beat": 5, "six_grid": 6, "seven_beat": 7,
}
VOICE_FIELDS = ("pitch", "timbre", "tone", "delivery")
ATMOSPHERE_FIELDS = ("hour", "light", "shadow", "temperature", "air", "mood", "palette_shift")


@dataclass(frozen=True)
class Gap:
    kind: str
    where: str
    detail: str


@dataclass
class PackageResult:
    packages: list[dict[str, Any]] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)


def _as_list(value: Any) -> list[Any]:
    if value is None: return []
    if isinstance(value, list): return list(value)
    if isinstance(value, tuple): return list(value)
    return [value]


def _ids(value: Any, *prefixes: str) -> list[str]:
    found: list[str] = []
    def walk(item: Any) -> None:
        if isinstance(item, str):
            for _, _, cid in canon.find_cids(item):
                if (not prefixes or cid.startswith(prefixes)) and cid not in found:
                    found.append(cid)
        elif isinstance(item, dict):
            for child in item.values(): walk(child)
        elif isinstance(item, (list, tuple)):
            for child in item: walk(child)
    walk(value)
    return found


def _append_unique(rows: list[Any], row: Any) -> None:
    if row not in rows: rows.append(row)


def _supporting_body_id(cid: str) -> bool:
    """Extras and crowds are roster identities, not featured-cast age/state rows."""
    return str(cid or "").startswith(("xtr_", "crd_"))


def _surface_patch(picture: dict[str, Any]) -> dict[str, Any]:
    value = picture.get("resolved_surface")
    return dict(value) if isinstance(value, dict) else {}


def _legacy_state_patch(picture: dict[str, Any]) -> dict[str, Any]:
    value = picture.get("state")
    return dict(value) if isinstance(value, dict) else {}


def _age_from_subject(picture: dict[str, Any], cast_id: str) -> str:
    ages = picture.get("cast_ages") if isinstance(picture.get("cast_ages"), dict) else {}
    if ages.get(cast_id): return str(ages[cast_id])
    for value in _as_list(picture.get("subjects")) + _as_list(picture.get("cast_age_state")):
        ids = _ids(value, "cast_", "age_", "state_")
        if cast_id in ids:
            found = next((cid for cid in ids if cid.startswith("age_")), "")
            if found: return found
    return ""


# A shot continues an earlier picture when at least half of what this camera
# sees is that picture. Live 2026-09-02 (three runs, 61 frames) Blocking
# emitted zero continuations under the old 75% "substantially identical"
# gate, so every frame rendered from plates alone and adjacent shots of one
# room drifted in light, set and wardrobe.
REUSE_MIN_SAME = 50


def _reuse_binding(picture: dict[str, Any]) -> dict[str, Any]:
    """Blocking's ``position.reuse``, once it clears its own gate.

    Blocking emits this when >=50% of the *visible* picture matches the nearest
    earlier frame in the chunk and it can name what changed. Below the gate, or
    with nothing named, there is no continuation and nothing to bind.
    """
    position = picture.get("position")
    raw = position.get("reuse") if isinstance(position, dict) else None
    if not isinstance(raw, dict):
        return {}
    of = str(raw.get("of") or raw.get("frame") or "").strip()
    difference = str(raw.get("difference") or "").strip()
    try:
        same = int(raw.get("same") or 0)
    except (TypeError, ValueError):
        return {}
    if not of or not difference or same < REUSE_MIN_SAME:
        return {}
    return {"of": of, "same": same, "difference": difference}


def picture_reference_bindings(picture: dict[str, Any]) -> dict[str, Any]:
    """Final manifested reference combinations for one picture.

    Current state truth arrives through ``resolved_surface``; the old nested
    ``state`` patch remains compatibility-only. Raw Presence applicability is
    never consulted here.
    """
    surface = _surface_patch(picture); legacy = _legacy_state_patch(picture)
    by_cast: dict[str, dict[str, Any]] = {}

    # Canonical package-native path: Story Atom authored every component. Keep
    # the rows as bindings instead of reconstructing them from prose or graph
    # proximity. The parsing paths below remain for genuinely legacy pictures.
    for row in _as_list(picture.get("cast_age_state")):
        if not isinstance(row, dict) or not row.get("cast_id"):
            continue
        cast_id = str(row.get("cast_id") or "")
        if _supporting_body_id(cast_id):
            continue
        by_cast[cast_id] = {
            "cast_id": cast_id,
            "age_id": str(row.get("age_id") or ""),
            "state_id": str(row.get("state_id") or ""),
            "condition_state_ids": [
                str(value) for value in _as_list(row.get("condition_state_ids"))
                if str(value or "")
            ],
        }

    for row in _as_list(surface.get("wardrobe")):
        if not isinstance(row, dict) or not row.get("cast_id"): continue
        cast_id = str(row["cast_id"])
        if _supporting_body_id(cast_id):
            continue
        binding = by_cast.setdefault(cast_id, {
            "cast_id": cast_id,
            "age_id": str(row.get("age_id") or _age_from_subject(picture, cast_id)),
            "state_id": "",
            "condition_state_ids": [],
        })
        state_id = str(row.get("cid") or "")
        if state_id and not binding["state_id"]: binding["state_id"] = state_id

    for row in _as_list(surface.get("conditions")):
        if not isinstance(row, dict) or not row.get("cast_id"): continue
        cast_id = str(row["cast_id"])
        if _supporting_body_id(cast_id):
            continue
        binding = by_cast.setdefault(cast_id, {
            "cast_id": cast_id,
            "age_id": str(row.get("age_id") or _age_from_subject(picture, cast_id)),
            "state_id": "",
            "condition_state_ids": [],
        })
        cid = str(row.get("cid") or "")
        if cid and cid not in binding["condition_state_ids"]:
            binding["condition_state_ids"].append(cid)

    subject_states = legacy.get("subject_states")
    if isinstance(subject_states, list):
        for row in subject_states:
            if not isinstance(row, dict) or not row.get("cast_id"): continue
            cast_id = str(row["cast_id"])
            if _supporting_body_id(cast_id):
                continue
            by_cast.setdefault(cast_id, {
                "cast_id": cast_id,
                "age_id": str(row.get("age_id") or _age_from_subject(picture, cast_id)),
                "state_id": str(row.get("state_id") or ""),
                "condition_state_ids": [],
            })

    for cast_id in _ids([picture.get("subjects"), picture.get("cast_age_state")], "cast_"):
        by_cast.setdefault(cast_id, {
            "cast_id": cast_id,
            "age_id": _age_from_subject(picture, cast_id),
            "state_id": "",
            "condition_state_ids": [],
        })

    props: list[dict[str, str]] = []
    prop_states = legacy.get("prop_states")
    if isinstance(prop_states, list):
        for row in prop_states:
            if isinstance(row, dict) and row.get("prop_id"):
                _append_unique(props, {
                    "prop_id": str(row.get("prop_id") or ""),
                    "mode_id": str(row.get("mode_id") or ""),
                })
    if not props:
        modes = picture.get("prop_modes") if isinstance(picture.get("prop_modes"), dict) else {}
        for prop_id in _ids([picture.get("props"), picture.get("prop_state")], "prop_"):
            mode_id = str(modes.get(prop_id) or "")
            if not mode_id:
                for value in _as_list(picture.get("prop_state")):
                    ids = _ids(value, "prop_", "mode_")
                    if prop_id in ids:
                        mode_id = next((cid for cid in ids if cid.startswith("mode_")), "")
                        if mode_id: break
            _append_unique(props, {"prop_id": prop_id, "mode_id": mode_id})

    presence = _ids(
        [
            picture.get("presence"), picture.get("subjects"),
            picture.get("cast_age_state"), picture.get("extras"),
            picture.get("crowds"),
        ],
        "xtr_", "crd_",
    )
    places = _ids([picture.get("location"), picture.get("sublocation")], "loc_", "subloc_")
    carried: list[Any] = []
    if "carried" in legacy:
        carried.extend(_as_list(legacy.get("carried")))
    for row in _as_list(surface.get("wardrobe")) + _as_list(surface.get("conditions")):
        if isinstance(row, dict):
            for value in _as_list(row.get("carried")): _append_unique(carried, value)
    if not carried: carried.extend(_as_list(picture.get("carried")))

    view_id = str(picture.get("view") or "")
    reuse = _reuse_binding(picture)
    return {
        "cast": list(by_cast.values()),
        "presence": presence,
        "props": props,
        "places": places,
        "place_views": [
            {"location_id": place_id, "view_id": view_id}
            for place_id in places if view_id
        ],
        "carried": carried,
        # Present only when authored. An unconditional key would change the
        # binding shape of every picture that has no continuation, and with it
        # the reference hash that decides whether existing art is still current.
        **({"reuse": reuse} if reuse else {}),
    }


def _visual_patch(frame: dict[str, Any]) -> tuple[dict[str, Any], str, str]:
    light_raw = frame.get("light"); weather_raw = frame.get("weather")
    light = dict(light_raw) if isinstance(light_raw, dict) else {}
    weather = dict(weather_raw) if isinstance(weather_raw, dict) else {}
    if not light and isinstance(light_raw, str): light["light"] = light_raw
    weather_text = str(weather.get("weather") or (weather_raw if isinstance(weather_raw, str) else ""))
    chunk = light.get("chunk") if isinstance(light.get("chunk"), dict) else {}
    weather_chunk = weather.get("chunk") if isinstance(weather.get("chunk"), dict) else {}
    scene_condition = str(chunk.get("scene_condition") or weather_chunk.get("scene_condition") or frame.get("scene_condition") or "")
    progression = str(chunk.get("progression") or weather_chunk.get("progression") or frame.get("progression") or "")
    return light, weather_text, "\n".join(value for value in (scene_condition, progression) if value)


_LIVING_WORLD_MAX_ACTIVITIES = 2


def _expression_prose(value: Any) -> list[str]:
    """One line per authored face: ``cast_x: <expression>; eyes on <gaze>``."""
    lines: list[str] = []
    for row in _as_list(value):
        if not isinstance(row, dict):
            continue
        cast_id = str(row.get("cast_id") or "").strip()
        expression = str(row.get("expression") or "").strip()
        gaze = str(row.get("gaze") or "").strip()
        if not cast_id or not expression:
            continue
        lines.append(f"- {cast_id}: {expression}" + (f"; eyes on {gaze}" if gaze else ""))
    return lines


def _living_world_prose(value: Any) -> list[str]:
    """Serialize Atmosphere's authored living-world field without inference.

    The renderer reads one sentence of world condition and at most two
    background activities. The audit fields (social context, density
    reasoning, depth balance, relationship, continuity) stay on the node for
    the reader; printed, they said "empty" four ways on every frame of a quiet
    river path and spent the prompt budget the picture needed (2026-09-02).
    """
    if not isinstance(value, dict):
        text = str(value or "").strip()
        return [text] if text else []
    lines = [
        str(value.get(name) or "").strip()
        for name in ("world_condition",)
        if str(value.get(name) or "").strip()
    ]
    for row in list(_as_list(value.get("background_activity")))[:_LIVING_WORLD_MAX_ACTIVITIES]:
        if not isinstance(row, dict):
            continue
        subjects = ", ".join(_ids(row.get("subjects"), "xtr_", "crd_"))
        source = str(row.get("source") or "").strip()
        actor = subjects or source
        activity = str(row.get("activity") or "").strip()
        if not activity:
            continue
        depth = str(row.get("depth") or "").strip().replace("_", " ")
        line = f"{actor}: {activity}" if actor else activity
        lines.append(f"{line} ({depth})" if depth else line)
    return lines


def _blocking_prose(blocking: Any) -> list[str]:
    """Renderer-facing staging lines for one picture.

    ``position`` is a dict, and it used to reach the provider through
    ``str(...)`` -- a Python repr, quotes and braces included, carrying the
    authoring provenance (``from``, ``mark``) that this contract says is never
    stringified into the prompt. Live frames were rendered from prompts holding
    ``{'staging': ..., 'mark': [{... 'from': 'mov_chr_0001_0001 description'}]}``.
    """
    if not isinstance(blocking, dict):
        text = str(blocking or "").strip()
        return [text] if text else []
    lines: list[str] = []
    staging = str(blocking.get("staging") or "").strip()
    if staging: lines.append(staging)
    for row in blocking.get("mark") or []:
        if not isinstance(row, dict): continue
        subject = str(row.get("subject") or "").strip()
        detail = "; ".join(
            value for value in (
                str(row.get("placement") or "").strip(),
                *(
                    f"{name} {str(row.get(name) or '').strip()}"
                    for name in ("facing", "looking")
                    if str(row.get(name) or "").strip()
                ),
            ) if value
        )
        if not detail: continue
        lines.append(f"- {subject}: {detail}" if subject else f"- {detail}")
    return lines


def reuse_edit_line(reuse: dict[str, Any]) -> str:
    """The instruction that leads a continued picture's prompt.

    The renderer receives the earlier still as its first image; the first
    words it reads say what to change in it. Everything after this line
    describes the resulting picture in full, as every frame prompt does.
    """
    if not reuse:
        return ""
    return (
        f"EDIT IMAGE: {str(reuse.get('difference') or '').strip()} "
        f"(edit the provided previous frame {reuse.get('of')}; "
        f"{reuse.get('same')}% of the picture stays as it is)"
    )


def frame_prompt(frame: dict[str, Any]) -> str:
    """Serialize renderer-facing picture prose in canonical field order."""
    lines: list[str] = []
    edit = reuse_edit_line(_reuse_binding(frame))
    if edit:
        lines.extend([edit, ""])
    if frame.get("shot"): lines.append(f"Shot: {frame['shot']}")
    if frame.get("angle"): lines.append(f"Angle: {frame['angle']}")
    if frame.get("composition"): lines.extend(["", str(frame["composition"])])
    if frame.get("focus"): lines.extend(["", "Focus:", str(frame["focus"])])
    expression = _expression_prose(frame.get("expression"))
    if expression: lines.extend(["", "Faces:", *expression])
    blocking = _blocking_prose(frame.get("position") or frame.get("blocking"))
    if blocking: lines.extend(["", "Blocking:", *blocking])

    light, weather, chunk_text = _visual_patch(frame)
    if isinstance(frame.get("light"), dict):
        rendered = [
            f"{name.replace('_', ' ').capitalize()}: {light[name]}"
            for name in ATMOSPHERE_FIELDS if light.get(name)
        ]
    else:
        # Preserve every exact authored flat atmosphere field in its canonical
        # serialization order. A string `light` does not erase its flat sibling
        # `shadow`, and no value is copied into or inferred from another field.
        flat = dict(frame)
        rendered = [
            f"{name.replace('_', ' ').capitalize()}: {flat[name]}"
            for name in ATMOSPHERE_FIELDS if flat.get(name)
        ]
    if rendered: lines.extend(["", "Lighting:", *rendered])
    if weather: lines.extend(["", "Weather:", weather])
    if chunk_text: lines.extend(["", chunk_text])
    living_world = _living_world_prose(frame.get("living_world"))
    if living_world: lines.extend(["", "Living environment:", *living_world])
    return "\n".join(lines).strip() + ("\n" if lines else "")


def frame_package(frames: list[dict[str, Any]]) -> PackageResult:
    out = PackageResult()
    for frame in frames:
        cid = str(frame.get("cid") or "")
        if not cid:
            out.gaps.append(Gap("frame_without_id", "", "a picture has no cid")); continue
        prompt = frame_prompt(frame); ready = bool(prompt.strip())
        if not ready: out.gaps.append(Gap("frame_prompt_empty", cid, "no authored renderer-facing picture prose"))
        bindings = picture_reference_bindings(frame)
        for binding in bindings["cast"]:
            cast_id = str(binding.get("cast_id") or "")
            if cast_id and not _supporting_body_id(cast_id) and not binding.get("age_id"):
                ready = False
                out.gaps.append(Gap("frame_cast_age_missing", cid, f"{cast_id} is manifested but has no age binding"))
        out.packages.append({
            "package_kind": "frame", "sequence": frame.get("delivery_order"), "frame_id": cid,
            "container_id": frame.get("container_id", ""), "scene_id": frame.get("scene_id", ""),
            "beat_id": frame.get("beat_id", ""), "evt_id": frame.get("evt_id", ""),
            "chr_ids": list(_as_list(frame.get("chr_ids"))),
            "location_id": frame.get("location", ""), "sublocation_id": frame.get("sublocation", ""),
            "view": frame.get("view", ""), "subjects": list(_as_list(frame.get("subjects"))),
            "presence": bindings["presence"], "carried": bindings["carried"],
            "movement": list(_as_list(frame.get("movements"))), "motion_phase": frame.get("motion_phase", ""),
            "palette_roles": list(_as_list(frame.get("palette_roles"))), "reference_bindings": bindings,
            "provider_ready": ready, "prompt": prompt if ready else None,
        })
    return out


def cast_base_package(
    cast: dict[str, Any], *, supplied: bool = False,
    primary_age: dict[str, Any] | None = None,
    species: dict[str, Any] | None = None,
) -> PackageResult:
    out = PackageResult(); cid = str(cast.get("cid") or "")
    if not cid:
        out.gaps.append(Gap("cast_without_id", "", "a cast entry has no cid")); return out
    ages = [str(value) for value in _as_list(cast.get("ages")) if isinstance(value, str)]
    primary = str(cast.get("primary_age_id") or ""); ready = bool(primary)
    if not primary:
        out.gaps.append(Gap(
            "primary_age_binding_missing", cid,
            "no agent-authored primary_age_id establishes the root visual identity",
        ))
    elif primary not in ages:
        ready = False
        out.gaps.append(Gap(
            "primary_age_binding_missing", cid,
            f"primary_age_id {primary} is not present in the authored ages[]",
        ))
    description = cast.get("description")
    authored_description = description.strip() if isinstance(description, str) else ""
    identity_fields = cast_identity_fields(
        cast, primary_age=primary_age, species=species,
    )
    assets = list(_as_list(cast.get("reference_assets")))
    contract = _reference_contract(
        entity_id=cid, entity_kind="cast", description=authored_description,
        reference_assets=assets, primary_age_id=primary,
        derivative_plan={"ages": ages}, generation_fields=identity_fields,
    )
    package: dict[str, Any] = {
        "package_kind": "cast_base", "package_id": f"pkg_{cid}", "cast_id": cid,
        "name": cast.get("name", ""), "source_mode": "supplied" if supplied else "generated",
        "primary_age_id": primary, "age_variant_ids": [f"pkg_{cid}_{age}" for age in ages],
        "reference_assets": assets, "entity_id": cid, "entity_kind": "cast",
        "reference_contract": contract,
        "selected_branch": "supplied_reference" if supplied else "gen_reference",
        "reference_contract_type": "supplied_reference" if supplied else "gen_reference",
        "description": authored_description, "generation_fields": identity_fields,
    }
    if supplied:
        package["construction"] = None
        if not package["reference_assets"]:
            ready = False; out.gaps.append(Gap("supplied_cast_without_reference", cid, "supplied root has no reference asset"))
    else:
        package["construction"] = None
        if not authored_description:
            ready = False; out.gaps.append(Gap(
                "cast_base_description_missing", cid,
                "generated base has no complete agent-authored renderer description",
            ))
    package["provider_ready"] = ready; out.packages.append(package); return out


def cast_variant_package(
    cast_id: str, *, variant_kind: str, parent_package_id: str,
    target_age_id: str, target_state_id: str = "", delta: dict[str, Any] | None = None,
    package_id: str | None = None,
) -> PackageResult:
    out = PackageResult(); ready = True
    if variant_kind not in ("age", "state"):
        out.gaps.append(Gap("variant_kind_unknown", cast_id, f"{variant_kind!r} is not age or state")); return out
    if not parent_package_id:
        ready = False; out.gaps.append(Gap("variant_without_parent", cast_id, "variant has no explicit parent package/reference"))
    if not target_age_id:
        ready = False; out.gaps.append(Gap("variant_without_age", cast_id, "variant has no target age"))
    if variant_kind == "state" and not target_state_id:
        ready = False; out.gaps.append(Gap("state_variant_without_state", cast_id, "state variant has no target state"))
    authored_delta = dict(delta or {})
    if variant_kind == "state":
        from storyatom.wardrobe_contract import uncovered_body_slots

        uncovered = uncovered_body_slots(authored_delta.get("wardrobe"))
        if uncovered:
            ready = False
            out.gaps.append(Gap(
                "state_variant_uncovered_body_unsupported", target_state_id or cast_id,
                "wardrobe leaves upper/lower body uncovered in " + ", ".join(uncovered)
                + "; this state cannot be sent to a media provider",
            ))
    if not authored_delta:
        ready = False
        out.gaps.append(Gap(
            "variant_without_renderer_fields", target_state_id or target_age_id or cast_id,
            "variant has no exact agent-authored renderer fields; packaging will not synthesize an instruction from its ids",
        ))
    suffix = target_state_id or target_age_id
    out.packages.append({
        "package_kind": "cast_variant", "package_id": package_id or f"pkg_{cast_id}_{suffix}",
        "variant_kind": variant_kind, "cast_id": cast_id, "parent_package_id": parent_package_id,
        "target_age_id": target_age_id, "target_state_id": target_state_id or None,
        "delta": authored_delta, "provider_ready": ready,
    })
    return out


def clip_package(
    clip: dict[str, Any], *, sequence: int, authored_prompt: str,
    extension_prompt: str = "", dialogue: dict[str, str] | None = None,
    voices: dict[str, dict[str, str]] | None = None, audio_fx: list[str] | None = None,
    dialogue_speakers: dict[str, str] | None = None,
) -> PackageResult:
    out = PackageResult(); dialogue = dialogue or {}; voices = voices or {}; dialogue_speakers = dialogue_speakers or {}
    clip_id = str(clip.get("clip_id") or "")
    frames = [str(value) for value in _as_list(clip.get("frame_ids") or clip.get("frames_consumed")) if isinstance(value, str)]
    blocking = not bool(frames)
    if not frames: out.gaps.append(Gap("clip_consumes_no_frame", clip_id, "authored clip consumes no frame"))
    prompt_ids = _ids([authored_prompt, extension_prompt], "spk_", "dlg_", "dlgx_"); speakers: list[str] = []
    for cid in prompt_ids:
        if not dialogue.get(cid):
            blocking = True; out.gaps.append(Gap("dialogue_text_missing", clip_id, f"{cid} resolves to no exact canonical text"))
        speaker = str(dialogue_speakers.get(cid) or "")
        if not speaker:
            blocking = True; out.gaps.append(Gap("dialogue_speaker_missing", clip_id, f"{cid} resolves to no canonical speaker"))
        elif speaker not in speakers: speakers.append(speaker)
    for speaker in [str(value) for value in _as_list(clip.get("speakers")) if isinstance(value, str)]:
        if speaker not in speakers: speakers.append(speaker)
    voice_lines: list[str] = []
    for speaker in speakers:
        card = voices.get(speaker) or {}; missing = [key for key in VOICE_FIELDS if not card.get(key)]
        if missing:
            blocking = True
            out.gaps.append(Gap("voice_baseline_missing" if not card else "voice_baseline_incomplete",
                                clip_id, f"{speaker} missing canonical voice: {', '.join(missing)}")); continue
        voice_lines.append(f"{speaker}: " + "; ".join(f"{key} {card[key]}" for key in VOICE_FIELDS))

    def rehydrate(text: str) -> str:
        for cid in prompt_ids: text = text.replace(cid, dialogue[cid])
        return text

    def assemble(body: str) -> str:
        parts = [rehydrate(body).rstrip()]
        if voice_lines: parts.extend(["", "Speaker Voice Details", *voice_lines])
        if audio_fx: parts.extend(["", "Audio FX", *[str(value) for value in audio_fx]])
        return "\n".join(parts).strip() + "\n"

    out.packages.append({
        "package_kind": "clip", "sequence": sequence, "clip_id": clip_id,
        "container_id": clip.get("container_id", ""), "frames_consumed": frames,
        "represented_chr": list(_as_list(clip.get("represented_chr") or clip.get("chr_ids"))),
        "duration_s": clip.get("duration_s"), "extension": clip.get("extension"),
        "tail_visible_cast": list(_as_list(clip.get("tail_visible_cast"))),
        "dialogue_ids": prompt_ids, "speakers": speakers,
        "active_arc": list(_as_list(clip.get("active_arc") or clip.get("arc_ids"))),
        "manifested_presence": list(_as_list(clip.get("manifested_presence"))),
        "movement_ids": list(_as_list(clip.get("movement_ids") or clip.get("movements"))),
        "reference_bindings": dict(clip.get("reference_bindings") or {}),
        "provider_ready": not blocking, "authored_prompt": authored_prompt,
        "authored_extension_prompt": extension_prompt or None,
        "prompt": None if blocking else assemble(authored_prompt),
        "extension_prompt": None if blocking or not extension_prompt else assemble(extension_prompt),
    })
    return out


def comic_page_package(page: dict[str, Any], panels: list[dict[str, Any]]) -> PackageResult:
    out = PackageResult(); raw_page_id = page.get("cid"); page_id = raw_page_id if isinstance(raw_page_id, str) else ""; tiling = page.get("tiling"); ready = True
    if not page_id.strip():
        ready = False
        out.gaps.append(Gap(
            "page_id_missing", page_id,
            "page has no agent-authored non-empty page_id",
        ))
    number = page.get("number")
    if not isinstance(number, int) or isinstance(number, bool) or number <= 0:
        ready = False
        out.gaps.append(Gap(
            "page_number_missing", page_id,
            "page has no agent-authored positive integer number",
        ))
    recto_verso = page.get("recto_verso")
    if recto_verso not in {"recto", "verso"}:
        ready = False
        out.gaps.append(Gap(
            "page_recto_verso_invalid", page_id,
            "page recto_verso must be exactly 'recto' or 'verso'",
        ))
    if not tiling:
        ready = False; out.gaps.append(Gap("page_without_tiling", page_id, "page layout has no authored tiling name"))
    elif tiling not in TILINGS:
        ready = False; out.gaps.append(Gap("page_tiling_unknown", page_id, f"{tiling!r} is not canonical"))
    else:
        budget = page.get("panel_budget")
        if not isinstance(budget, int) or budget != TILINGS[tiling]:
            ready = False; out.gaps.append(Gap("page_budget_disagrees_with_tiling", page_id,
                                               f"{tiling} supplies {TILINGS[tiling]} panels; page declares {budget}"))
        if len(panels) != TILINGS[tiling]:
            ready = False; out.gaps.append(Gap("page_panel_count_disagrees_with_tiling", page_id,
                                               f"{tiling} supplies {TILINGS[tiling]} panels; {len(panels)} were authored"))
    bindings = {"cast": [], "presence": [], "props": [], "places": [], "carried": []}
    for panel in panels:
        current = picture_reference_bindings(panel)
        for key in bindings:
            for value in current[key]: _append_unique(bindings[key], value)
    spread = page.get("spread")
    if not isinstance(spread, bool):
        ready = False
        out.gaps.append(Gap(
            "page_spread_missing", page_id,
            "page has no agent-authored boolean spread value",
        ))
    out.packages.append({
        "package_kind": "comic_page", "page_id": raw_page_id, "number": number,
        "recto_verso": recto_verso, "tiling": tiling, "spread": spread,
        "panel_ids": [panel.get("cid", "") for panel in panels], "reference_bindings": bindings,
        "provider_ready": ready,
    })
    return out


def comic_pictures(panels: list[dict[str, Any]], legacy_frames: list[dict[str, Any]] | None = None) -> PackageResult:
    out = PackageResult(); legacy = list(legacy_frames or [])
    if panels:
        if legacy:
            out.gaps.append(Gap("comic_page_has_legacy_frames", str(panels[0].get("page_id", "")),
                                f"{len(legacy)} legacy frame picture(s) exist beside canonical panels"))
        out.packages.extend(panels); return out
    if legacy:
        out.gaps.append(Gap("comic_page_has_no_panels", str(legacy[0].get("cid", "")),
                            "comic has only legacy frame pictures; canonical panel_ art is missing"))
    return out


def compile_packages(store: Any, *, scope: str | None = None, families: set[str] | None = None) -> dict[str, Any]:
    """Compile confirmed package families from graph truth."""
    from storyatom.package.compiler import compile_packages as _compile
    return _compile(store, scope=scope, families=families)
