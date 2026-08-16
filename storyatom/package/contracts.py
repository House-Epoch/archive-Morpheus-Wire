"""Deterministic generation-package primitives.

The graph is authored truth. These helpers gather, dereference, validate and
serialize facts that another layer already authored. They never choose story,
performance, composition, presence, state, clip timing, page layout, or provider
creative behavior. Missing dependencies become :class:`Gap` records.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from storyatom import canon

__all__ = [
    "TILINGS", "Gap", "PackageResult", "cast_base_package",
    "cast_variant_package", "clip_package", "comic_page_package",
    "comic_pictures", "compile_packages", "frame_package", "frame_prompt",
    "picture_reference_bindings",
]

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
    if value is None:
        return []
    if isinstance(value, list):
        return list(value)
    if isinstance(value, tuple):
        return list(value)
    return [value]


def _ids(value: Any, *prefixes: str) -> list[str]:
    found: list[str] = []

    def walk(item: Any) -> None:
        if isinstance(item, str):
            for _, _, cid in canon.find_cids(item):
                if (not prefixes or cid.startswith(prefixes)) and cid not in found:
                    found.append(cid)
        elif isinstance(item, dict):
            for child in item.values():
                walk(child)
        elif isinstance(item, (list, tuple)):
            for child in item:
                walk(child)

    walk(value)
    return found


def _append_unique(rows: list[Any], row: Any) -> None:
    if row not in rows:
        rows.append(row)


def _surface_patch(picture: dict[str, Any]) -> dict[str, Any]:
    surface = picture.get("resolved_surface")
    return dict(surface) if isinstance(surface, dict) else {}


def _legacy_state_patch(picture: dict[str, Any]) -> dict[str, Any]:
    state = picture.get("state")
    return dict(state) if isinstance(state, dict) else {}


def _age_from_subject(picture: dict[str, Any], cast_id: str) -> str:
    ages = picture.get("cast_ages") if isinstance(picture.get("cast_ages"), dict) else {}
    if ages.get(cast_id):
        return str(ages[cast_id])
    for value in _as_list(picture.get("subjects")) + _as_list(picture.get("cast_age_state")):
        ids = _ids(value, "cast_", "age_", "state_")
        if cast_id in ids:
            found = next((cid for cid in ids if cid.startswith("age_")), "")
            if found:
                return found
    return ""


def picture_reference_bindings(picture: dict[str, Any]) -> dict[str, Any]:
    """Return final manifested reference combinations for one picture.

    Current production resolves appearance from canonical ``state_.applies`` and
    supplies it as ``resolved_surface``. Older packaged artifacts may carry a
    nested Wave-7 ``state`` patch; flattened fields remain fallback-only. Raw
    Presence ``applies[]`` is never walked here: picture packages contain what
    Frame/Panel manifested, not everyone factually present off camera.
    """
    surface = _surface_patch(picture)
    legacy = _legacy_state_patch(picture)

    cast: list[dict[str, Any]] = []
    by_cast: dict[str, dict[str, Any]] = {}

    # Current surface resolver: one wardrobe base plus zero or more condition
    # overlays can cover a story moment. Preserve both ids rather than choosing
    # a condition to replace the wardrobe reference.
    for row in _as_list(surface.get("wardrobe")):
        if not isinstance(row, dict) or not row.get("cast_id"):
            continue
        cast_id = str(row.get("cast_id"))
        binding = by_cast.setdefault(cast_id, {
            "cast_id": cast_id,
            "age_id": str(row.get("age_id") or _age_from_subject(picture, cast_id)),
            "state_id": str(row.get("cid") or ""),
            "condition_state_ids": [],
        })
        if not binding["state_id"] and row.get("cid"):
            binding["state_id"] = str(row["cid"])
    for row in _as_list(surface.get("conditions")):
        if not isinstance(row, dict) or not row.get("cast_id"):
            continue
        cast_id = str(row.get("cast_id"))
        binding = by_cast.setdefault(cast_id, {
            "cast_id": cast_id,
            "age_id": str(row.get("age_id") or _age_from_subject(picture, cast_id)),
            "state_id": "",
            "condition_state_ids": [],
        })
        condition_id = str(row.get("cid") or "")
        if condition_id and condition_id not in binding["condition_state_ids"]:
            binding["condition_state_ids"].append(condition_id)

    # Legacy nested state-tracker shape.
    subject_states = legacy.get("subject_states")
    if isinstance(subject_states, list):
        for row in subject_states:
            if not isinstance(row, dict) or not row.get("cast_id"):
                continue
            cast_id = str(row.get("cast_id"))
            by_cast.setdefault(cast_id, {
                "cast_id": cast_id,
                "age_id": str(row.get("age_id") or _age_from_subject(picture, cast_id)),
                "state_id": str(row.get("state_id") or ""),
                "condition_state_ids": [],
            })

    # Every manifested cast subject still needs at least the age/base binding,
    # even when no authored wardrobe state applies.
    for cast_id in _ids([picture.get("subjects"), picture.get("cast_age_state")], "cast_"):
        by_cast.setdefault(cast_id, {
            "cast_id": cast_id,
            "age_id": _age_from_subject(picture, cast_id),
            "state_id": "",
            "condition_state_ids": [],
        })
    cast.extend(by_cast.values())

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
            for value in _as_list(picture.get("prop_state")):
                ids = _ids(value, "prop_", "mode_")
                if prop_id in ids:
                    mode_id = mode_id or next((cid for cid in ids if cid.startswith("mode_")), "")
            _append_unique(props, {"prop_id": prop_id, "mode_id": mode_id})

    presence = _ids([picture.get("presence"), picture.get("subjects")], "xtr_", "crd_")
    places = _ids([picture.get("location"), picture.get("sublocation")], "loc_", "subloc_")

    carried: list[Any] = []
    if "carried" in legacy:
        carried.extend(_as_list(legacy.get("carried")))
    for row in _as_list(surface.get("wardrobe")) + _as_list(surface.get("conditions")):
        if isinstance(row, dict):
            for value in _as_list(row.get("carried")):
                _append_unique(carried, value)
    if not carried:
        carried.extend(_as_list(picture.get("carried")))

    return {
        "cast": cast,
        "presence": presence,
        "props": props,
        "places": places,
        "carried": carried,
    }


def _visual_patch(frame: dict[str, Any]) -> tuple[dict[str, Any], str, str]:
    light_raw = frame.get("light")
    weather_raw = frame.get("weather")
    light = dict(light_raw) if isinstance(light_raw, dict) else {}
    weather = dict(weather_raw) if isinstance(weather_raw, dict) else {}
    if not light and isinstance(light_raw, str):
        light["light"] = light_raw
    weather_text = str(weather.get("weather") or (weather_raw if isinstance(weather_raw, str) else ""))
    chunk = light.get("chunk") if isinstance(light.get("chunk"), dict) else {}
    weather_chunk = weather.get("chunk") if isinstance(weather.get("chunk"), dict) else {}
    scene_condition = str(
        chunk.get("scene_condition") or weather_chunk.get("scene_condition")
        or frame.get("scene_condition") or ""
    )
    progression = str(
        chunk.get("progression") or weather_chunk.get("progression")
        or frame.get("progression") or ""
    )
    return light, weather_text, "\n".join(x for x in (scene_condition, progression) if x)


def frame_prompt(frame: dict[str, Any]) -> str:
    """Serialize only authored renderer-facing picture prose."""
    lines: list[str] = []
    if frame.get("shot"):
        lines.append(f"Shot: {frame['shot']}")
    if frame.get("angle"):
        lines.append(f"Angle: {frame['angle']}")
    if frame.get("composition"):
        lines.extend(["", str(frame["composition"])])
    if frame.get("focus"):
        lines.extend(["", "Focus:", str(frame["focus"])])
    blocking = frame.get("position") or frame.get("blocking")
    if blocking:
        lines.extend(["", "Blocking:", str(blocking)])

    light, weather, chunk_text = _visual_patch(frame)
    rendered = [
        f"{name.replace('_', ' ').capitalize()}: {light[name]}"
        for name in ATMOSPHERE_FIELDS
        if light.get(name)
    ]
    if not rendered:
        rendered = [
            f"{name.replace('_', ' ').capitalize()}: {frame[name]}"
            for name in ATMOSPHERE_FIELDS
            if name != "light" and frame.get(name)
        ]
        if isinstance(frame.get("light"), str) and frame.get("light"):
            rendered.insert(1 if rendered else 0, f"Light: {frame['light']}")
    if rendered:
        lines.extend(["", "Lighting:", *rendered])
    if weather:
        lines.extend(["", "Weather:", weather])
    if chunk_text:
        lines.extend(["", chunk_text])
    return "\n".join(lines).strip() + ("\n" if lines else "")


def frame_package(frames: list[dict[str, Any]]) -> PackageResult:
    out = PackageResult()
    for sequence, frame in enumerate(frames, start=1):
        cid = str(frame.get("cid") or "")
        if not cid:
            out.gaps.append(Gap("frame_without_id", "", "a picture has no cid"))
            continue
        prompt = frame_prompt(frame)
        ready = bool(prompt.strip())
        if not ready:
            out.gaps.append(Gap("frame_prompt_empty", cid, "no authored renderer-facing picture prose"))
        bindings = picture_reference_bindings(frame)
        for binding in bindings["cast"]:
            if binding.get("cast_id") and not binding.get("age_id"):
                ready = False
                out.gaps.append(Gap(
                    "frame_cast_age_missing", cid,
                    f"{binding['cast_id']} is manifested but has no age binding",
                ))
        out.packages.append({
            "package_kind": "frame",
            "sequence": sequence,
            "frame_id": cid,
            "container_id": frame.get("container_id", ""),
            "scene_id": frame.get("scene_id", ""),
            "beat_id": frame.get("beat_id", ""),
            "evt_id": frame.get("evt_id", ""),
            "chr_ids": list(_as_list(frame.get("chr_ids"))),
            "location_id": frame.get("location", ""),
            "sublocation_id": frame.get("sublocation", ""),
            "view": frame.get("view", ""),
            "subjects": list(_as_list(frame.get("subjects"))),
            "presence": bindings["presence"],
            "carried": bindings["carried"],
            "movement": list(_as_list(frame.get("movements"))),
            "motion_phase": frame.get("motion_phase", ""),
            "palette_roles": list(_as_list(frame.get("palette_roles"))),
            "reference_bindings": bindings,
            "provider_ready": ready,
            "prompt": prompt if ready else None,
        })
    return out


def cast_base_package(cast: dict[str, Any], *, supplied: bool = False) -> PackageResult:
    out = PackageResult()
    cid = str(cast.get("cid") or "")
    if not cid:
        out.gaps.append(Gap("cast_without_id", "", "a cast entry has no cid"))
        return out
    ages = [str(x) for x in _as_list(cast.get("ages")) if isinstance(x, str)]
    primary = str(cast.get("primary_age_id") or (ages[0] if ages else ""))
    ready = bool(primary)
    if not primary:
        out.gaps.append(Gap("cast_without_primary_age", cid, "no authored age establishes the root visual identity"))

    package: dict[str, Any] = {
        "package_kind": "cast_base",
        "package_id": f"pkg_{cid}",
        "cast_id": cid,
        "name": cast.get("name", ""),
        "source_mode": "supplied" if supplied else "generated",
        "primary_age_id": primary,
        "age_variant_ids": [f"pkg_{cid}_{age}" for age in ages],
        "reference_assets": list(_as_list(cast.get("reference_assets"))),
    }
    if supplied:
        package["construction"] = None
        if not package["reference_assets"]:
            ready = False
            out.gaps.append(Gap("supplied_cast_without_reference", cid, "supplied root has no reference asset"))
    else:
        construction = {
            key: cast[key]
            for key in ("genotype", "build", "face", "hair", "color", "coloration", "marks", "bearing")
            if cast.get(key) not in (None, "", [], {})
        }
        package["construction"] = construction
        if not construction:
            ready = False
            out.gaps.append(Gap("cast_base_has_no_construction", cid, "generated base has no authored visual construction truth"))
    package["provider_ready"] = ready
    out.packages.append(package)
    return out


def cast_variant_package(
    cast_id: str,
    *,
    variant_kind: str,
    parent_package_id: str,
    target_age_id: str,
    target_state_id: str = "",
    delta: dict[str, Any] | None = None,
    package_id: str | None = None,
) -> PackageResult:
    out = PackageResult()
    ready = True
    if variant_kind not in ("age", "state"):
        out.gaps.append(Gap("variant_kind_unknown", cast_id, f"{variant_kind!r} is not age or state"))
        return out
    if not parent_package_id:
        ready = False
        out.gaps.append(Gap("variant_without_parent", cast_id, "variant has no explicit parent package/reference"))
    if not target_age_id:
        ready = False
        out.gaps.append(Gap("variant_without_age", cast_id, "variant has no target age"))
    if variant_kind == "state" and not target_state_id:
        ready = False
        out.gaps.append(Gap("state_variant_without_state", cast_id, "state variant has no target state"))
    suffix = target_state_id or target_age_id
    out.packages.append({
        "package_kind": "cast_variant",
        "package_id": package_id or f"pkg_{cast_id}_{suffix}",
        "variant_kind": variant_kind,
        "cast_id": cast_id,
        "parent_package_id": parent_package_id,
        "target_age_id": target_age_id,
        "target_state_id": target_state_id or None,
        "delta": dict(delta or {}),
        "provider_ready": ready,
    })
    return out


def clip_package(
    clip: dict[str, Any],
    *,
    sequence: int,
    authored_prompt: str,
    extension_prompt: str = "",
    dialogue: dict[str, str] | None = None,
    voices: dict[str, dict[str, str]] | None = None,
    audio_fx: list[str] | None = None,
    dialogue_speakers: dict[str, str] | None = None,
) -> PackageResult:
    """Compile one authored clip and fail closed on any provider dependency."""
    out = PackageResult()
    dialogue = dialogue or {}
    voices = voices or {}
    dialogue_speakers = dialogue_speakers or {}
    clip_id = str(clip.get("clip_id") or "")
    frames = [
        str(x)
        for x in _as_list(clip.get("frame_ids") or clip.get("frames_consumed"))
        if isinstance(x, str)
    ]
    blocking = not bool(frames)
    if not frames:
        out.gaps.append(Gap("clip_consumes_no_frame", clip_id, "authored clip consumes no frame"))

    prompt_ids = _ids([authored_prompt, extension_prompt], "dlg_", "dlgx_")
    speakers: list[str] = []
    for cid in prompt_ids:
        if not dialogue.get(cid):
            blocking = True
            out.gaps.append(Gap("dialogue_text_missing", clip_id, f"{cid} resolves to no exact canonical text"))
        speaker = str(dialogue_speakers.get(cid) or "")
        if not speaker:
            blocking = True
            out.gaps.append(Gap("dialogue_speaker_missing", clip_id, f"{cid} resolves to no canonical speaker"))
        elif speaker not in speakers:
            speakers.append(speaker)

    for speaker in [str(x) for x in _as_list(clip.get("speakers")) if isinstance(x, str)]:
        if speaker not in speakers:
            speakers.append(speaker)

    voice_lines: list[str] = []
    for speaker in speakers:
        card = voices.get(speaker) or {}
        missing = [key for key in VOICE_FIELDS if not card.get(key)]
        if missing:
            blocking = True
            out.gaps.append(Gap(
                "voice_baseline_missing" if not card else "voice_baseline_incomplete",
                clip_id,
                f"{speaker} missing canonical voice: {', '.join(missing)}",
            ))
            continue
        voice_lines.append(
            f"{speaker}: " + "; ".join(f"{key} {card[key]}" for key in VOICE_FIELDS)
        )

    def rehydrate(text: str) -> str:
        for cid in prompt_ids:
            text = text.replace(cid, dialogue[cid])
        return text

    def assemble(body: str) -> str:
        parts = [rehydrate(body).rstrip()]
        if voice_lines:
            parts.extend(["", "Speaker Voice Details", *voice_lines])
        if audio_fx:
            parts.extend(["", "Audio FX", *[str(x) for x in audio_fx]])
        return "\n".join(parts).strip() + "\n"

    out.packages.append({
        "package_kind": "clip",
        "sequence": sequence,
        "clip_id": clip_id,
        "container_id": clip.get("container_id", ""),
        "frames_consumed": frames,
        "represented_chr": list(_as_list(clip.get("represented_chr") or clip.get("chr_ids"))),
        "duration_s": clip.get("duration_s"),
        "extension": clip.get("extension"),
        "tail_visible_cast": list(_as_list(clip.get("tail_visible_cast"))),
        "dialogue_ids": prompt_ids,
        "speakers": speakers,
        "active_arc": list(_as_list(clip.get("active_arc") or clip.get("arc_ids"))),
        "manifested_presence": list(_as_list(clip.get("manifested_presence"))),
        "movement_ids": list(_as_list(clip.get("movement_ids") or clip.get("movements"))),
        "reference_bindings": dict(clip.get("reference_bindings") or {}),
        "provider_ready": not blocking,
        "authored_prompt": authored_prompt,
        "authored_extension_prompt": extension_prompt or None,
        "prompt": None if blocking else assemble(authored_prompt),
        "extension_prompt": None if blocking or not extension_prompt else assemble(extension_prompt),
    })
    return out


def comic_page_package(page: dict[str, Any], panels: list[dict[str, Any]]) -> PackageResult:
    out = PackageResult()
    page_id = str(page.get("cid") or "")
    tiling = page.get("tiling")
    ready = True
    if not tiling:
        ready = False
        out.gaps.append(Gap("page_without_tiling", page_id, "page layout has no authored tiling name"))
    elif tiling not in TILINGS:
        ready = False
        out.gaps.append(Gap("page_tiling_unknown", page_id, f"{tiling!r} is not canonical"))
    else:
        budget = page.get("panel_budget")
        if not isinstance(budget, int) or budget != TILINGS[tiling]:
            ready = False
            out.gaps.append(Gap(
                "page_budget_disagrees_with_tiling",
                page_id,
                f"{tiling} supplies {TILINGS[tiling]} panels; page declares {budget}",
            ))
        if len(panels) != TILINGS[tiling]:
            ready = False
            out.gaps.append(Gap(
                "page_panel_count_disagrees_with_tiling",
                page_id,
                f"{tiling} supplies {TILINGS[tiling]} panels; {len(panels)} were authored",
            ))

    bindings = {"cast": [], "presence": [], "props": [], "places": [], "carried": []}
    for panel in panels:
        panel_bindings = picture_reference_bindings(panel)
        for key in bindings:
            for value in panel_bindings[key]:
                _append_unique(bindings[key], value)

    out.packages.append({
        "package_kind": "comic_page",
        "page_id": page_id,
        "number": page.get("number"),
        "recto_verso": page.get("recto_verso", ""),
        "tiling": tiling,
        "spread": bool(page.get("spread")),
        "panel_ids": [p.get("cid", "") for p in panels],
        "reference_bindings": bindings,
        "provider_ready": ready,
    })
    return out


def comic_pictures(
    panels: list[dict[str, Any]],
    legacy_frames: list[dict[str, Any]] | None = None,
) -> PackageResult:
    out = PackageResult()
    legacy = list(legacy_frames or [])
    if panels:
        if legacy:
            out.gaps.append(Gap(
                "comic_page_has_legacy_frames",
                str(panels[0].get("page_id", "")),
                f"{len(legacy)} legacy frame picture(s) exist beside canonical panels",
            ))
        out.packages.extend(panels)
        return out
    if legacy:
        out.gaps.append(Gap(
            "comic_page_has_no_panels",
            str(legacy[0].get("cid", "")),
            "comic has only legacy frame pictures; canonical panel_ art is missing",
        ))
    return out


def compile_packages(
    store: Any,
    *,
    scope: str | None = None,
    families: set[str] | None = None,
) -> dict[str, Any]:
    """Compile confirmed package families from graph truth.

    ``families`` enables deterministic checkpoints, for example cast packages
    as soon as entity/state truth is ready, without creating another compiler.
    """
    from storyatom.package.compiler import compile_packages as _compile

    return _compile(store, scope=scope, families=families)
