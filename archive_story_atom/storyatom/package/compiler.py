"""Store-wide deterministic generation-package compiler.

Reads authored graph state, resolves exact references and serializes confirmed
handoff families. It never plans, infers, restages, summarizes or repairs
creative truth; unresolved authored dependencies become explicit gaps.
"""
from __future__ import annotations

from typing import Any

from storyatom import canon
from storyatom.package.contracts import (
    Gap, PackageResult, cast_base_package, cast_identity_fields,
    cast_variant_package, clip_package,
    comic_page_package, comic_pictures, entity_base_package,
    entity_variant_package, frame_package, frame_prompt,
    picture_reference_bindings,
)
from storyatom.package.scoped import scoped
from storyatom.package.surface import surface_for_frame
from storyatom.package.video_prompt import (
    agent_clip_plan, frames_for_container, validate_agent_clip_plan,
)

__all__ = ["compile_packages"]

VOICE_FIELDS = ("pitch", "timbre", "tone", "delivery")
_META = {"cid","tags","edges","cast_id","age_id","applies","cause","first_seen","first_shown","lane","kind","name"}
_FAMILIES = frozenset({"cast", "frame", "clip", "comic"})


def _view(store: Any, scope: str | None) -> Any:
    if scope is None or getattr(store, "scope", None) == scope: return store
    return scoped(getattr(store, "base", store), scope)


def _as_list(value: Any) -> list[Any]:
    if value is None: return []
    if isinstance(value, list): return list(value)
    if isinstance(value, tuple): return list(value)
    return [value]


def _belongs_to(row: dict[str, Any], *prefixes: str) -> list[str]:
    """Explicit parent pointers on a child node — field, edges, or owned cid."""
    found: list[str] = []
    for key in ("cast_id", "prop_id", "parent"):
        token = str(row.get(key) or "").strip()
        if token.startswith(prefixes) and token not in found:
            found.append(token)
    for cid in _ids([row.get("edges")], *prefixes):
        if cid not in found:
            found.append(cid)
    return found


def _owned_cid_parent(cid: str, known: set[str], prefix: str) -> str:
    slugs = [canon.owner_slug_of(owner) for owner in known]
    parsed = canon.parse(cid, owner_slugs=slugs)
    owner = str(getattr(parsed, "owner_cid", "") or "")
    return owner if owner.startswith(prefix) and owner in known else ""


def _age_ids_for_cast(
    cast_id: str,
    cast: dict[str, Any],
    ages: dict[str, dict[str, Any]],
    states: list[dict[str, Any]],
) -> list[str]:
    """Every existing ``age_`` this cast already authored or its states cite.

    ``cast.ages[]`` is the roster list. Agents also emit the ``age_`` node and
    copy that id onto ``state.age_id``. Packaging indexes those pointers; it
    does not mint an age that is not in the store.
    """
    known = {cast_id}
    ordered: list[str] = []

    def add(age_id: str) -> None:
        token = str(age_id or "").strip()
        if token in ages and token not in ordered:
            ordered.append(token)

    for value in _as_list(cast.get("ages")):
        if isinstance(value, str):
            add(value)
    for age_id, age in ages.items():
        if cast_id in _belongs_to(age, "cast_") or _owned_cid_parent(age_id, known, "cast_") == cast_id:
            add(age_id)
    for state in states:
        add(str(state.get("age_id") or ""))
    return ordered


def _mode_owner(mode_id: str, mode: dict[str, Any], known_props: set[str]) -> str:
    owners = [
        cid for cid in _belongs_to(mode, "prop_")
        if cid in known_props
    ]
    parsed_owner = _owned_cid_parent(mode_id, known_props, "prop_")
    if parsed_owner:
        owners.append(parsed_owner)
    owners = list(dict.fromkeys(owners))
    return owners[0] if len(owners) == 1 else ""


def _ids(value: Any, *prefixes: str) -> list[str]:
    found: list[str] = []
    def walk(item: Any) -> None:
        if isinstance(item, str):
            for _, _, cid in canon.find_cids(item):
                if (not prefixes or cid.startswith(prefixes)) and cid not in found: found.append(cid)
        elif isinstance(item, dict):
            for child in item.values(): walk(child)
        elif isinstance(item, (list, tuple)):
            for child in item: walk(child)
    walk(value); return found


def _order(row: dict[str, Any]) -> int | None:
    value = row.get("delivery_order")
    if value is None: value = row.get("number")
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        return None
    return value


def _rows(store: Any, prefix: str) -> list[dict[str, Any]]:
    rows = [{"cid": node.cid, **(node.fields or {})} for node in store.nodes(prefix=prefix)]
    rows.sort(key=lambda row: (_order(row) is None, _order(row) or 0, str(row.get("cid", ""))))
    return rows


def _species_for(
    entity: dict[str, Any], species_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    pointers = _ids(entity.get("genotype") or entity.get("species"), "spc_")
    return species_by_id.get(pointers[0]) if pointers else None


def _frame_rows(store: Any) -> list[dict[str, Any]]:
    """Frames ordered only by authored container and local positions.

    Cid is a stable final tie-break for inspectability when authored order is
    malformed.  Readiness checks below block that case, so lexical order never
    becomes an executable replacement.
    """
    rows = [{"cid": node.cid, **(node.fields or {})} for node in store.nodes(prefix="frame_")]

    def key(row: dict[str, Any]) -> tuple[bool, int, bool, int, str]:
        container_id = row.get("container_id")
        container = _fields(store, container_id) if isinstance(container_id, str) else {}
        container_order = container.get("delivery_order")
        if container_order is None:
            container_order = container.get("number")
        if not isinstance(container_order, int) or isinstance(container_order, bool):
            container_order = None
        local_order = row.get("delivery_order")
        if not isinstance(local_order, int) or isinstance(local_order, bool):
            local_order = None
        return (
            container_order is None, container_order or 0,
            local_order is None, local_order or 0,
            str(row.get("cid") or ""),
        )

    rows.sort(key=key)
    return rows


def _fields(store: Any, cid: str) -> dict[str, Any]:
    node = store.node(cid)
    return {} if node is None else dict(node.fields or {})


def _prop_mode_pairs(value: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    if isinstance(value, str):
        ids = _ids(value, "prop_", "mode_")
        props = [cid for cid in ids if cid.startswith("prop_")]
        modes = [cid for cid in ids if cid.startswith("mode_")]
        if len(props) == 1 and len(modes) == 1: out[props[0]] = modes[0]
    elif isinstance(value, dict):
        prop_id, mode_id = value.get("prop_id"), value.get("mode_id")
        if isinstance(prop_id, str) and isinstance(mode_id, str): out[prop_id] = mode_id
        for child in value.values(): out.update(_prop_mode_pairs(child))
    elif isinstance(value, (list, tuple)):
        for child in value: out.update(_prop_mode_pairs(child))
    return out


def _upstream_prop_modes(store: Any, row: dict[str, Any]) -> dict[str, str]:
    modes: dict[str, str] = {}
    if isinstance(row.get("prop_modes"), dict):
        modes.update({str(k): str(v) for k, v in row["prop_modes"].items() if k and v})
    for prop_id, mode_id in _prop_mode_pairs(row.get("prop_state")).items(): modes.setdefault(prop_id, mode_id)
    event_id = row.get("evt_id") or row.get("of")
    if isinstance(event_id, str) and event_id.startswith("evt_"):
        for prop_id, mode_id in _prop_mode_pairs(_fields(store, event_id).get("prop_state")).items():
            modes.setdefault(prop_id, mode_id)
    return modes


def _scene_atmosphere_patch(store: Any, row: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """The scene's authored light for a frame that carries none of its own.

    Scene authors ``atmosphere`` once (time of day, weather, key light, fill,
    visibility); a frame inherits it unless it authored its own ``light`` /
    ``weather``. Before this every frame prompt went out without a light
    line, and on 2026-09-02 a storm-night lamp room rendered at noon.
    """
    container_id = row.get("container_id")
    if not isinstance(container_id, str) or not container_id.strip():
        return {}, ""
    atmosphere = _fields(store, container_id).get("atmosphere")
    if not isinstance(atmosphere, dict):
        return {}, ""
    hour = str(atmosphere.get("time_of_day") or "").strip()
    key = str(atmosphere.get("key_light") or "").strip()
    fill = str(atmosphere.get("fill") or "").strip()
    light_text = "; ".join(part for part in (key, f"fill: {fill}" if fill and fill.lower() != "none" else "") if part)
    light: dict[str, Any] = {}
    if hour: light["hour"] = hour
    if light_text: light["light"] = light_text
    visibility = str(atmosphere.get("visibility") or "").strip()
    if visibility: light["air"] = visibility
    return light, str(atmosphere.get("weather") or "").strip()


def _picture(store: Any, row: dict[str, Any]) -> dict[str, Any]:
    enriched = dict(row)
    node = store.node(str(row.get("cid") or ""))
    if not isinstance(enriched.get("resolved_surface"), dict) and node is not None:
        enriched["resolved_surface"] = surface_for_frame(store, node)
    if not enriched.get("light") or not enriched.get("weather"):
        light, weather = _scene_atmosphere_patch(store, enriched)
        if light and not enriched.get("light"): enriched["light"] = light
        if weather and not enriched.get("weather"): enriched["weather"] = weather
    modes = _upstream_prop_modes(store, enriched)
    if modes:
        local = dict(enriched.get("prop_modes") or {}) if isinstance(enriched.get("prop_modes"), dict) else {}
        for prop_id, mode_id in modes.items(): local.setdefault(prop_id, mode_id)
        enriched["prop_modes"] = local
    return enriched


def _dialogue(store: Any, cid: str) -> tuple[str, str]:
    fields = _fields(store, cid)
    return str(fields.get("line") or fields.get("text") or fields.get("dialogue") or ""), str(fields.get("speaker") or "")


def _voice_for(store: Any, cast_id: str, age_id: str = "") -> dict[str, str]:
    cast = _fields(store, cast_id); age = _fields(store, age_id) if age_id else {}; card: dict[str, str] = {}
    for key in VOICE_FIELDS:
        value = age.get(key) or cast.get(key)
        if value: card[key] = str(value)
    if age_id: card["age_id"] = age_id
    return card


def _age_delta(age: dict[str, Any]) -> dict[str, Any]:
    excluded = _META | set(VOICE_FIELDS) | {"band", "stage"}
    return {key:value for key,value in age.items() if key not in excluded and value not in (None,"",[],{})}


def _state_delta(state: dict[str, Any]) -> dict[str, Any]:
    return {key:state[key] for key in ("wardrobe","condition","carried") if state.get(key) not in (None,"",[],{})}


def _append_blocked_state(
    out: PackageResult, state: dict[str, Any], *, cast_id: str, age_id: str,
) -> None:
    """Keep malformed authored state truth inspectable without executing it."""
    state_id = str(state.get("cid") or "")
    found = cast_variant_package(
        cast_id,
        variant_kind="state",
        parent_package_id=f"pkg_{cast_id}_{age_id}" if cast_id and age_id else "",
        target_age_id=age_id,
        target_state_id=state_id,
        delta=_state_delta(state),
    )
    for package in found.packages:
        package["provider_ready"] = False
    out.packages.extend(found.packages)
    out.gaps.extend(found.gaps)


def _compile_cast(store: Any, out: PackageResult) -> None:
    ages = {row["cid"]: row for row in _rows(store, "age_")}
    species_by_id = {row["cid"]: row for row in _rows(store, "spc_")}
    states_by_cast: dict[str, list[dict[str, Any]]] = {}
    for state in _rows(store, "state_"):
        states_by_cast.setdefault(str(state.get("cast_id") or ""), []).append(state)
    casts = _rows(store, "cast_"); known_cast = {str(cast.get("cid") or "") for cast in casts}
    for cast_id, orphan_states in states_by_cast.items():
        if cast_id in known_cast: continue
        for state in orphan_states:
            out.gaps.append(Gap("state_cast_missing", str(state.get("cid") or ""),
                                f"{cast_id or '(none)'} is named by this state but no cast_ node exists"))
            _append_blocked_state(
                out, state, cast_id=cast_id,
                age_id=str(state.get("age_id") or ""),
            )
    for cast in casts:
        cast_id = str(cast.get("cid") or "")
        primary_age_id = str(cast.get("primary_age_id") or "")
        base = cast_base_package(
            cast,
            supplied=bool(cast.get("reference_assets")),
            primary_age=ages.get(primary_age_id),
            species=_species_for(cast, species_by_id),
        )
        if base.packages:
            plan = base.packages[0]["reference_contract"]["gen_reference"]["derivative_plan"]
            plan["states"] = [
                str(state.get("cid") or "")
                for state in states_by_cast.get(cast_id, [])
                if str(state.get("cid") or "")
            ]
        out.packages.extend(base.packages); out.gaps.extend(base.gaps)
        declared = [str(value) for value in _as_list(cast.get("ages")) if isinstance(value, str)]
        owned_ages = _age_ids_for_cast(
            cast_id, cast, ages, states_by_cast.get(cast_id, []),
        )
        for age_id in declared:
            if age_id not in ages:
                out.gaps.append(Gap("cast_age_missing", cast_id, f"{age_id} is declared but no age_ node exists"))
        produced: set[str] = set()
        for age_id in owned_ages:
            age = ages.get(age_id)
            if age is None:
                continue
            found = cast_variant_package(cast_id, variant_kind="age", parent_package_id=f"pkg_{cast_id}",
                                         target_age_id=age_id, delta=_age_delta(age))
            out.packages.extend(found.packages); out.gaps.extend(found.gaps); produced.add(age_id)
        for state in states_by_cast.get(cast_id, []):
            state_id = str(state.get("cid") or ""); age_id = str(state.get("age_id") or "")
            if not age_id:
                out.gaps.append(Gap("state_without_age", state_id, "state variant has no canonical age_id"))
                _append_blocked_state(out, state, cast_id=cast_id, age_id="")
                continue
            if age_id not in produced:
                out.gaps.append(Gap("state_age_variant_missing", state_id,
                                    f"required parent age variant pkg_{cast_id}_{age_id} does not exist"))
                _append_blocked_state(out, state, cast_id=cast_id, age_id=age_id)
                continue
            found = cast_variant_package(cast_id, variant_kind="state", parent_package_id=f"pkg_{cast_id}_{age_id}",
                                         target_age_id=age_id, target_state_id=state_id, delta=_state_delta(state))
            out.packages.extend(found.packages); out.gaps.extend(found.gaps)

    # Supporting people and crowds are authored identities too.  The roster
    # agent writes their complete renderer-facing identity in ``appearance``;
    # package that exact value into the established cast reference family.
    # They do not own cast-agent age/state graphs, so no primary age or
    # derivative is invented here.
    for supporting in [*_rows(store, "xtr_"), *_rows(store, "crd_")]:
        is_crowd = str(supporting.get("cid") or "").startswith("crd_")
        found = entity_base_package(
            supporting,
            entity_kind="cast",
            description_field="appearance",
            derivative_plan={"ages": [], "states": []},
            generation_fields=cast_identity_fields(
                supporting,
                species=_species_for(supporting, species_by_id),
                include_how_many=is_crowd,
            ),
            reference_role="crowd" if is_crowd else "cast",
        )
        out.packages.extend(found.packages); out.gaps.extend(found.gaps)

    # Props and locations share the same explicit two-branch identity
    # contract.  They live in the established reference/cast checkpoint so a
    # second handoff family or reader is not introduced.
    modes = {row["cid"]: row for row in _rows(store, "mode_")}
    props = _rows(store, "prop_")
    known_props = {str(prop.get("cid") or "") for prop in props}
    packaged_modes: set[str] = set()
    for prop in props:
        prop_id = str(prop.get("cid") or "")
        declared_modes = [
            str(value) for value in _as_list(prop.get("modes"))
            if isinstance(value, str)
        ]
        for mode_id, mode in modes.items():
            if _mode_owner(mode_id, mode, known_props) == prop_id and mode_id not in declared_modes:
                declared_modes.append(mode_id)
        found = entity_base_package(
            prop, entity_kind="prop",
            derivative_plan={"modes": declared_modes},
        )
        out.packages.extend(found.packages); out.gaps.extend(found.gaps)
        for mode_id in declared_modes:
            mode = modes.get(mode_id)
            if mode is None:
                out.gaps.append(Gap("prop_mode_missing", prop_id, f"{mode_id} does not resolve")); continue
            variant = entity_variant_package(
                prop_id, entity_kind="prop", variant_kind="mode",
                parent_package_id=f"pkg_{prop_id}", variant_id=mode_id,
                description=str(mode.get("appearance") or ""),
            )
            out.packages.extend(variant.packages); out.gaps.extend(variant.gaps)
            packaged_modes.add(mode_id)

    # Modes with one exact authored owner are packaged with that prop above.
    # A leftover mode with no unique owner stays a gap; packaging does not
    # guess a parent.
    for mode_id, mode in modes.items():
        if mode_id in packaged_modes:
            continue
        if _mode_owner(mode_id, mode, known_props):
            continue
        out.gaps.append(Gap(
            "prop_mode_owner_missing", mode_id,
            "top-level mode is not listed by a prop and has no one exact authored prop owner",
        ))

    locations = [*_rows(store, "loc_"), *_rows(store, "subloc_")]
    for location in locations:
        location_id = str(location.get("cid") or "")
        parent_id = next(
            (cid for cid in _ids(location.get("edges"), "loc_") if cid != location_id),
            "",
        )
        view_families = [
            family for family in ("radial", "orbital")
            if isinstance(location.get(family), dict) and location.get(family)
        ]
        found = entity_base_package(
            location, entity_kind="location",
            derivative_plan={"views": view_families},
            generation_fields={
                key: location[key]
                for key in ("name", "label", "description")
                if location.get(key) not in (None, "", [], {})
            },
        )
        if found.packages and parent_id:
            found.packages[0]["parent_package_id"] = f"pkg_{parent_id}"
        out.packages.extend(found.packages); out.gaps.extend(found.gaps)
        for family in view_families:
            cells = location.get(family)
            expected = ("000", "060", "120", "180", "240", "300")
            complete = isinstance(cells, dict) and all(
                isinstance(cells.get(key), str) and cells[key].strip() for key in expected
            )
            if not complete:
                out.gaps.append(Gap(
                    "location_view_cells_incomplete", location_id,
                    f"{family} must contain exact authored 000/060/120/180/240/300 cells",
                ))
                continue
            prefix = "rad" if family == "radial" else "orb"
            for key in expected:
                variant = entity_variant_package(
                    location_id, entity_kind="location", variant_kind="view",
                    parent_package_id=f"pkg_{location_id}",
                    variant_id=f"{prefix}_{key}", description=str(cells[key]),
                    view_family=family,
                )
                out.packages.extend(variant.packages); out.gaps.extend(variant.gaps)


def _merge_bindings(target: dict[str, Any], source: dict[str, Any]) -> None:
    for key in ("cast","presence","props","places","place_views","carried"):
        for value in source.get(key, []):
            if value not in target[key]: target[key].append(value)


def _surface_gaps(picture: dict[str, Any], bindings: dict[str, Any], out: PackageResult, *, kind: str) -> bool:
    """Fail closed where manifested cast cannot be mapped to one authored surface."""
    ready = True; where = str(picture.get("cid") or "")
    surface = picture.get("resolved_surface") if isinstance(picture.get("resolved_surface"), dict) else {}
    conflicts = {str(row.get("cast_id") or ""): row for row in _as_list(surface.get("conflicts")) if isinstance(row, dict)}
    for binding in bindings.get("cast", []):
        cast_id = str(binding.get("cast_id") or "")
        if cast_id and not binding.get("age_id"):
            ready = False; out.gaps.append(Gap(f"{kind}_cast_age_missing", where, f"{cast_id} is manifested but has no age binding"))
        if cast_id in conflicts:
            ready = False; out.gaps.append(Gap(f"{kind}_surface_ambiguous", where,
                                               f"{cast_id} resolves to multiple wardrobe states: {conflicts[cast_id].get('state_ids')}"))
        elif cast_id and not binding.get("state_id"):
            ready = False; out.gaps.append(Gap(f"{kind}_surface_missing", where,
                                               f"{cast_id} is manifested but no canonical wardrobe state resolves for this picture"))
    return ready


def _clip_bindings(store: Any, frame_ids: list[str], out: PackageResult, where: str) -> tuple[dict[str, Any], bool]:
    bindings = {"cast":[],"presence":[],"props":[],"places":[],"place_views":[],"carried":[]}; ready = True
    for frame_id in frame_ids:
        fields = _fields(store, frame_id)
        if not fields:
            out.gaps.append(Gap("clip_frame_missing", where, f"{frame_id} does not resolve through the current scope")); ready = False; continue
        picture = _picture(store, {"cid": frame_id, **fields}); current = picture_reference_bindings(picture)
        ready = _surface_gaps(picture, current, out, kind="clip") and ready
        _merge_bindings(bindings, current)
    return bindings, ready


def _clip_audio_fx(store: Any, row: dict[str, Any], opener: dict[str, Any]) -> list[str]:
    explicit = row.get("audio_fx")
    if isinstance(explicit, list): return [str(v) for v in explicit if v not in (None, "")]
    values: list[str] = []; sources = [row.get("sfx"), row.get("ambience")]
    if all(value in (None,"",[],{}) for value in sources): sources=[opener.get("audio_fx")]
    for source in sources:
        for value in _as_list(source):
            if not isinstance(value,str) or not value: continue
            ids = _ids(value,"sfx_","amb_")
            if not ids: values.append(value); continue
            for cid in ids:
                fields=_fields(store,cid); text=fields.get("text") or fields.get("description") or fields.get("sound") or fields.get("body")
                values.append(str(text) if text else cid)
    return values


def _frame_groups(store: Any) -> dict[str, list[Any]]:
    groups: dict[str, list[Any]] = {}
    for node in store.nodes(prefix="frame_"):
        container = str((node.fields or {}).get("container_id") or "")
        if container: groups.setdefault(container, []).append(node)
    for frames in groups.values():
        frames.sort(key=lambda node: (_order(node.fields or {}) is None, _order(node.fields or {}) or 0, node.cid))
    return groups


def _compile_clips(store: Any, out: PackageResult) -> None:
    for container_id, frames in _frame_groups(store).items():
        plan, intake = agent_clip_plan(store, container_id, frames=frames)
        if plan is None:
            for finding in intake: out.gaps.append(Gap(finding.kind, finding.where, finding.detail))
            continue
        validation = validate_agent_clip_plan(store, container_id, plan=plan, frames=frames, intake_findings=intake)
        for finding in validation: out.gaps.append(Gap(finding.kind, finding.where, finding.detail))
        rows = plan.get("clips")
        if not isinstance(rows, list):
            out.gaps.append(Gap("clip_rows_missing",container_id,"video_prompt_plan.clips must be a list")); continue
        authored_sequences = [row.get("sequence") for row in rows if isinstance(row, dict)]
        sequence_ready = (
            len(authored_sequences) == len(rows)
            and all(isinstance(value, int) and not isinstance(value, bool) for value in authored_sequences)
            and authored_sequences == list(range(1, len(rows) + 1))
        )
        if not sequence_ready:
            out.gaps.append(Gap(
                "clip_sequence_order", container_id,
                "clips[] must already be in agent-authored contiguous sequence 1..N; packaging will not renumber or reorder them",
            ))
        for index,row in enumerate(rows,start=1):
            if not isinstance(row,dict):
                out.gaps.append(Gap("clip_row_invalid",container_id,f"clips[{index-1}] is not an object")); continue
            clip_id = str(row.get("clip_id") or "").strip()
            if not clip_id:
                out.gaps.append(Gap(
                    "clip_id_missing", container_id,
                    f"clips[{index-1}] has no agent-authored clip_id; packaging will not mint one from position",
                ))
                continue
            sequence = row.get("sequence")
            if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence <= 0:
                out.gaps.append(Gap(
                    "clip_sequence_missing", clip_id,
                    "clip has no agent-authored positive integer sequence",
                ))
                continue
            authored_container = row.get("container_id")
            if not isinstance(authored_container, str) or not authored_container.strip():
                out.gaps.append(Gap(
                    "clip_container_missing", clip_id,
                    "clip has no agent-authored container_id",
                ))
                continue
            if authored_container.strip() != container_id:
                out.gaps.append(Gap(
                    "clip_container_mismatch", clip_id,
                    f"clip declares {authored_container!r} but its authored frames belong to {container_id}",
                ))
                continue
            frame_ids=[str(v) for v in _as_list(row.get("frame_ids") or row.get("frames_consumed")) if isinstance(v,str)]
            if not frame_ids:
                out.gaps.append(Gap("clip_consumes_no_frame",clip_id,"authored clip owns no frame")); continue
            opener=_fields(store,f"video_{frame_ids[0]}"); authored=opener.get("video_prompt")
            if not isinstance(authored,str) or not authored.strip():
                out.gaps.append(Gap("primary_prompt_missing",clip_id,f"video_{frame_ids[0]} carries no authored video_prompt")); continue
            extension_rows=opener.get("video_extension_prompts")
            if extension_rows is None: extension_rows=[]
            if not isinstance(extension_rows,list):
                out.gaps.append(Gap("extension_prompts_invalid",clip_id,"video_extension_prompts must be a list")); extension_rows=[]
            if len(extension_rows)>1:
                out.gaps.append(Gap("extension_prompt_count",clip_id,f"{len(extension_rows)} authored extension prompts cannot be consumed by one declared extension"))
            extension=str(extension_rows[0]) if extension_rows else ""
            dialogue_ids=_ids([authored,extension,row.get("timeline"),row.get("extension")],"spk_","dlg_","dlgx_")
            dialogue: dict[str,str]={}; dialogue_speakers: dict[str,str]={}
            for cid in dialogue_ids:
                text,speaker=_dialogue(store,cid); dialogue[cid]=text; dialogue_speakers[cid]=speaker
            bindings, bindings_ready = _clip_bindings(store,frame_ids,out,clip_id)
            voice_age={str(v.get("cast_id")):str(v.get("age_id") or "") for v in _as_list(row.get("voices")) if isinstance(v,dict) and v.get("cast_id")}
            voices: dict[str,dict[str,str]]={}
            for speaker in {value for value in dialogue_speakers.values() if value}:
                binding=next((item for item in bindings["cast"] if item.get("cast_id")==speaker),None)
                age_id=voice_age.get(speaker) or (str(binding.get("age_id") or "") if binding else "")
                voices[speaker]=_voice_for(store,speaker,age_id)
            package_row=dict(row); package_row["reference_bindings"]=bindings
            found=clip_package(package_row,sequence=sequence,authored_prompt=authored,extension_prompt=extension,
                               dialogue=dialogue,dialogue_speakers=dialogue_speakers,voices=voices,
                               audio_fx=_clip_audio_fx(store,row,opener))
            if validation or not sequence_ready or len(extension_rows)>1 or not bindings_ready:
                for package in found.packages:
                    package["provider_ready"]=False; package["prompt"]=None; package["extension_prompt"]=None
            out.packages.extend(found.packages); out.gaps.extend(found.gaps)


def _panel_prompt(panel: dict[str, Any]) -> str:
    """Return Panel's one canonical renderer field without reinterpretation."""
    value = panel.get("description")
    return value if isinstance(value, str) else ""


def _lettering(store: Any, panel: dict[str, Any], out: PackageResult) -> tuple[list[dict[str,Any]],bool]:
    resolved=[]; ready=True; panel_id=str(panel.get("cid") or "")
    for index,item in enumerate(_as_list(panel.get("dialogue"))):
        if isinstance(item,str):
            ready=False; out.gaps.append(Gap(
                "comic_dialogue_structure_missing", panel_id,
                f"dialogue[{index}] is a bare id; Panel must author id and lettering explicitly",
            )); continue
        elif isinstance(item,dict):
            cid=str(item.get("id") or ""); style=str(item.get("lettering") or "")
        else:
            ready=False; out.gaps.append(Gap("comic_dialogue_invalid",panel_id,f"dialogue[{index}] is not a string/object")); continue
        if not cid:
            ready=False; out.gaps.append(Gap("comic_dialogue_id_missing",panel_id,f"dialogue[{index}] has no id")); continue
        if not style:
            ready=False; out.gaps.append(Gap(
                "comic_dialogue_lettering_missing", panel_id,
                f"dialogue[{index}] has no agent-authored lettering mode",
            )); continue
        text,speaker=_dialogue(store,cid)
        if not text: ready=False; out.gaps.append(Gap("comic_dialogue_missing",panel_id,f"{cid} resolves to no canonical text"))
        if not speaker: ready=False; out.gaps.append(Gap("comic_speaker_missing",panel_id,f"{cid} resolves to no canonical speaker"))
        resolved.append({"id":cid,"text":text,"speaker":speaker,"lettering":style})
    return resolved,ready


def _panel_entry(store: Any, panel: dict[str, Any], out: PackageResult) -> tuple[dict[str,Any],bool]:
    enriched=_picture(store,panel); dialogue,ready=_lettering(store,enriched,out); prompt=_panel_prompt(enriched)
    if not prompt.strip(): ready=False; out.gaps.append(Gap("panel_prompt_empty",str(panel.get("cid") or ""),"panel has no renderer-facing visual prompt"))
    bindings=picture_reference_bindings(enriched); ready=_surface_gaps(enriched,bindings,out,kind="panel") and ready
    renderer_fields = {
        key: enriched[key]
        for key in ("description", "composition", "shot", "angle", "focus", "position", "blocking")
        if key in enriched
    }
    return ({"panel_id":enriched.get("cid",""),"page_id":enriched.get("page_id",""),"delivery_order":enriched.get("delivery_order"),
             "size":enriched.get("size"),"shape":enriched.get("shape"),
             "source_events":list(_as_list(enriched.get("source_events") or enriched.get("events"))),
             "location":enriched.get("location",""),"reference_bindings":bindings,
             "movements":list(_as_list(enriched.get("movements") or enriched.get("movement"))),
             "motion_phase":enriched.get("motion_phase",""),"active_arc":list(_as_list(enriched.get("active_arc") or enriched.get("arc_ids"))),
             "gutter_jump":enriched.get("gutter_jump",""),"renderer_fields":renderer_fields,
             "visual_prompt":prompt if prompt.strip() else None,
             "dialogue":dialogue,"sfx_lettering":list(_as_list(enriched.get("sfx_lettering")))},ready)


def _compile_comic(store: Any, frames: list[dict[str,Any]], out: PackageResult) -> None:
    pages=[{"cid": node.cid, **(node.fields or {})} for node in store.nodes(prefix="page_")]
    pages.sort(key=lambda page: (
        not isinstance(page.get("number"), int) or isinstance(page.get("number"), bool),
        page.get("number") if isinstance(page.get("number"), int) and not isinstance(page.get("number"), bool) else 0,
        str(page.get("cid") or ""),
    ))
    page_ids={str(p.get("cid") or "") for p in pages}; panels_by_page: dict[str,list[dict[str,Any]]]={}
    page_numbers=[page.get("number") for page in pages if isinstance(page.get("number"), int) and not isinstance(page.get("number"), bool) and page.get("number") > 0]
    page_number_counts={number: page_numbers.count(number) for number in set(page_numbers)}
    page_context_ready: dict[str,bool]={str(page.get("cid") or ""): True for page in pages}
    previous: dict[str,Any] | None=None
    for page in pages:
        page_id=str(page.get("cid") or ""); number=page.get("number"); side=page.get("recto_verso")
        if isinstance(number, int) and not isinstance(number, bool) and number > 0:
            if page_number_counts.get(number,0)>1:
                page_context_ready[page_id]=False; out.gaps.append(Gap("page_number_duplicate",page_id,f"page number {number} is duplicated"))
            expected_side="recto" if number % 2 else "verso"
            if side in {"recto","verso"} and side != expected_side:
                page_context_ready[page_id]=False; out.gaps.append(Gap("page_side_disagrees_with_number",page_id,f"page {number} must be {expected_side}; agent authored {side}"))
            if previous is not None:
                previous_number=previous.get("number")
                expected=previous_number + (2 if previous.get("spread") is True else 1)
                if number != expected:
                    page_context_ready[page_id]=False; out.gaps.append(Gap("page_number_sequence",page_id,f"page number {number} does not follow authored page {previous_number}; expected {expected}"))
            previous=page
    for panel in _rows(store,"panel_"):
        page_id=str(panel.get("page_id") or "")
        if not page_id: out.gaps.append(Gap("panel_page_missing",str(panel.get("cid") or ""),"panel has no page_id")); continue
        if page_id not in page_ids: out.gaps.append(Gap("panel_page_orphan",str(panel.get("cid") or ""),f"{page_id} does not resolve to a page")); continue
        panels_by_page.setdefault(page_id,[]).append(panel)
    for page in pages:
        page_id=str(page.get("cid") or ""); panels=panels_by_page.get(page_id,[]); order_ready=True
        valid_orders = [_order(panel) for panel in panels if _order(panel) is not None]
        order_counts = {order: valid_orders.count(order) for order in set(valid_orders)}
        for panel in panels:
            order=_order(panel)
            if order is None: order_ready=False; out.gaps.append(Gap("panel_delivery_order_missing",str(panel.get("cid") or ""),"panel has no authored delivery_order"))
            elif order_counts.get(order, 0) > 1:
                order_ready=False; out.gaps.append(Gap("panel_delivery_order_duplicate",str(panel.get("cid") or ""),f"delivery_order {order} is duplicated"))
        if len(valid_orders) == len(panels) and sorted(valid_orders) != list(range(1, len(panels) + 1)):
            order_ready=False; out.gaps.append(Gap("panel_delivery_order_sequence",page_id,"panel delivery_order must be the authored contiguous sequence 1..N"))
        ordered=sorted(panels,key=lambda panel:(_order(panel) is None,_order(panel) or 0,str(panel.get("cid") or "")))
        enriched=[_picture(store,panel) for panel in ordered]
        # A legacy frame may participate only when it explicitly names this
        # page.  Its cid is identity, never an implicit ownership pointer.
        legacy=[
            frame for frame in frames
            if str(frame.get("container_id") or frame.get("page_id") or "") == page_id
        ]
        pictures=comic_pictures(enriched,legacy); out.gaps.extend(pictures.gaps)
        found=comic_page_package(page,pictures.packages); out.gaps.extend(found.gaps)
        if not found.packages: continue
        package=found.packages[0]; entries=[]; ready=bool(package.get("provider_ready")) and order_ready and page_context_ready.get(page_id,False) and not pictures.gaps
        for panel in ordered:
            entry,entry_ready=_panel_entry(store,panel,out); entries.append(entry); ready=ready and entry_ready
        package.update({"panel_budget":page.get("panel_budget"),"balloon_budget":page.get("balloon_budget"),
                        "lettering_chars":page.get("lettering_chars"),"turn_hook":page.get("turn_hook",""),
                        "turn_payoff":page.get("turn_payoff",""),"events":list(_as_list(page.get("events"))),
                        "dialogue_ids":list(_as_list(page.get("dialogue"))),"movements":list(_as_list(page.get("movements"))),
                        "disclosure":page.get("disclosure",""),"panels":entries,"provider_ready":ready})
        package["lettering"]=[{"panel_id":entry["panel_id"],**line} for entry in entries for line in entry["dialogue"]]
        out.packages.append(package)


def compile_packages(store: Any, *, scope: str | None = None, families: set[str] | None = None) -> dict[str, Any]:
    selected=set(_FAMILIES if families is None else families); unknown=selected-_FAMILIES
    if unknown: raise ValueError("unknown package families: "+", ".join(sorted(unknown)))
    view=_view(store,scope); out=PackageResult()
    raw_frames=_frame_rows(view) if ({"frame","comic"} & selected) else []
    frames=[_picture(view,frame) for frame in raw_frames]
    if "frame" in selected and frames:
        found=frame_package(frames)
        local_rows: dict[str, list[dict[str, Any]]] = {}
        for picture in frames:
            container_id = picture.get("container_id")
            if isinstance(container_id, str) and container_id.strip():
                local_rows.setdefault(container_id, []).append(picture)
        local_counts: dict[str, dict[int, int]] = {}
        malformed_local_sequence: set[str] = set()
        for container_id, pictures in local_rows.items():
            orders = [picture.get("delivery_order") for picture in pictures]
            valid = [
                value for value in orders
                if isinstance(value, int) and not isinstance(value, bool) and value > 0
            ]
            local_counts[container_id] = {
                order: valid.count(order) for order in set(valid)
            }
            if len(valid) != len(pictures) or sorted(valid) != list(range(1, len(pictures) + 1)):
                malformed_local_sequence.add(container_id)

        container_order_by_id: dict[str, int | None] = {}
        containers_by_order: dict[int, list[str]] = {}
        for container_id in local_rows:
            container = _fields(view, container_id)
            value = container.get("delivery_order")
            if value is None:
                value = container.get("number")
            order = value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None
            container_order_by_id[container_id] = order
            if order is not None:
                containers_by_order.setdefault(order, []).append(container_id)
        # Primitive package checks prompt/age; the compiler additionally owns
        # deterministic state-resolution completeness.
        for package, picture in zip(found.packages, frames):
            frame_id = str(picture.get("cid") or "")
            container_id = picture.get("container_id")
            local_order = picture.get("delivery_order")
            order_ready = True
            if not isinstance(container_id, str) or not container_id.strip():
                order_ready = False
                out.gaps.append(Gap(
                    "frame_container_missing", frame_id,
                    "Frame has no agent-authored container_id",
                ))
            if not isinstance(local_order, int) or isinstance(local_order, bool) or local_order <= 0:
                order_ready = False
                out.gaps.append(Gap(
                    "frame_delivery_order_missing", frame_id,
                    "Frame has no agent-authored positive integer delivery_order",
                ))
            elif isinstance(container_id, str):
                if local_counts.get(container_id, {}).get(local_order, 0) > 1:
                    order_ready = False
                    out.gaps.append(Gap(
                        "frame_delivery_order_duplicate", frame_id,
                        f"delivery_order {local_order} is duplicated inside {container_id}",
                    ))
                if container_id in malformed_local_sequence:
                    order_ready = False
                    out.gaps.append(Gap(
                        "frame_delivery_order_sequence", frame_id,
                        f"{container_id} Frame delivery_order must be the authored contiguous sequence 1..N",
                    ))
            container_order = container_order_by_id.get(container_id) if isinstance(container_id, str) else None
            if container_order is None:
                order_ready = False
                out.gaps.append(Gap(
                    "frame_container_order_missing", frame_id,
                    f"{container_id or '(no container)'} has no authored positive delivery_order/number",
                ))
            elif len(containers_by_order.get(container_order, [])) > 1:
                order_ready = False
                out.gaps.append(Gap(
                    "frame_container_order_duplicate", frame_id,
                    f"container order {container_order} is also authored by "
                    + ", ".join(cid for cid in containers_by_order[container_order] if cid != container_id),
                ))
            bindings=package.get("reference_bindings") or {}
            if not order_ready or not _surface_gaps(picture,bindings,out,kind="frame"):
                package["provider_ready"]=False; package["prompt"]=None
        out.packages.extend(found.packages); out.gaps.extend(found.gaps)
    if "cast" in selected: _compile_cast(view,out)
    if "clip" in selected: _compile_clips(view,out)
    if "comic" in selected: _compile_comic(view,frames,out)
    # An explicit unfinished/interrupted authoring result is not an advisory
    # aesthetic warning. Even manual packaging of a rehydrated checkpoint must
    # refuse production until that exact authoring subject completes.
    read_unfinished = getattr(view, "unfinished_authoring_calls", None)
    unfinished = read_unfinished(scope=getattr(view, "scope", scope)) if callable(read_unfinished) else []
    if unfinished:
        for call in unfinished:
            out.gaps.append(Gap(
                "authoring_incomplete", f"{call['agent']}:{call['target'] or 'main'}",
                f"Story Atom wave {call['wave']} authoring is {call['status']}; "
                "complete this exact subject before production",
            ))
        for package in out.packages:
            package["provider_ready"] = False
    return {"format":"storyatom.generation_packages.v1","families":sorted(selected),"package_count":len(out.packages),
            "packages":out.packages,"gaps":[{"kind":gap.kind,"where":gap.where,"detail":gap.detail} for gap in out.gaps]}
