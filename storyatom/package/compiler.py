"""Store-wide deterministic generation-package compiler.

This is the only orchestration layer for confirmed handoff families. It reads
authored graph state, validates mechanical contracts, resolves exact references,
and serializes. It does not plan, rank, infer, restage, summarize, or repair
creative truth.
"""
from __future__ import annotations

from typing import Any

from storyatom import canon
from storyatom.package.contracts import (
    Gap,
    PackageResult,
    cast_base_package,
    cast_variant_package,
    clip_package,
    comic_page_package,
    comic_pictures,
    frame_package,
    frame_prompt,
    picture_reference_bindings,
)
from storyatom.package.scoped import scoped
from storyatom.package.surface import surface_for_frame
from storyatom.package.video_prompt import agent_clip_plan, validate_agent_clip_plan

__all__ = ["compile_packages"]

VOICE_FIELDS = ("pitch", "timbre", "tone", "delivery")
_META = {
    "cid", "tags", "edges", "cast_id", "age_id", "applies", "cause",
    "first_seen", "first_shown", "lane", "kind", "name",
}
_FAMILIES = frozenset({"cast", "frame", "clip", "comic"})


def _view(store: Any, scope: str | None) -> Any:
    if scope is None or getattr(store, "scope", None) == scope:
        return store
    return scoped(getattr(store, "base", store), scope)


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


def _order(row: dict[str, Any]) -> int | None:
    value = row.get("delivery_order")
    if value is None:
        value = row.get("number")
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _rows(store: Any, prefix: str) -> list[dict[str, Any]]:
    rows = [{"cid": node.cid, **(node.fields or {})} for node in store.nodes(prefix=prefix)]
    rows.sort(key=lambda row: (_order(row) is None, _order(row) or 0, str(row.get("cid", ""))))
    return rows


def _fields(store: Any, cid: str) -> dict[str, Any]:
    node = store.node(cid)
    return {} if node is None else dict(node.fields or {})


def _prop_mode_pairs(value: Any) -> dict[str, str]:
    """Exact prop→mode pairs already written together in one authored value."""
    out: dict[str, str] = {}
    if isinstance(value, str):
        ids = _ids(value, "prop_", "mode_")
        props = [cid for cid in ids if cid.startswith("prop_")]
        modes = [cid for cid in ids if cid.startswith("mode_")]
        if len(props) == 1 and len(modes) == 1:
            out[props[0]] = modes[0]
        return out
    if isinstance(value, dict):
        # Structured forms may state the pair explicitly.
        prop_id = value.get("prop_id")
        mode_id = value.get("mode_id")
        if isinstance(prop_id, str) and isinstance(mode_id, str):
            out[prop_id] = mode_id
        for child in value.values():
            out.update(_prop_mode_pairs(child))
    elif isinstance(value, (list, tuple)):
        for child in value:
            out.update(_prop_mode_pairs(child))
    return out


def _upstream_prop_modes(store: Any, row: dict[str, Any]) -> dict[str, str]:
    """Resolve authored prop modes without asking the picture agent to restate them.

    Film frames point at an authored ``evt_``. Beat Agent already writes the
    exact ``prop_state`` there, e.g. ``prop_ledger in mode_ledger_shut``. Frame
    is not required to duplicate that state. Package compilation dereferences
    it mechanically, just as appearance state is resolved through state_.applies.
    Picture-local prop_modes/prop_state remain authoritative when present.
    """
    modes: dict[str, str] = {}
    if isinstance(row.get("prop_modes"), dict):
        modes.update({str(k): str(v) for k, v in row["prop_modes"].items() if k and v})
    for prop_id, mode_id in _prop_mode_pairs(row.get("prop_state")).items():
        modes.setdefault(prop_id, mode_id)

    event_id = row.get("evt_id") or row.get("of")
    if isinstance(event_id, str) and event_id.startswith("evt_"):
        event = _fields(store, event_id)
        for prop_id, mode_id in _prop_mode_pairs(event.get("prop_state")).items():
            modes.setdefault(prop_id, mode_id)
    return modes


def _picture(store: Any, row: dict[str, Any]) -> dict[str, Any]:
    """Attach deterministic surface and upstream prop-mode resolution."""
    enriched = dict(row)
    node = store.node(str(row.get("cid") or ""))
    if not isinstance(enriched.get("resolved_surface"), dict) and node is not None:
        enriched["resolved_surface"] = surface_for_frame(store, node)
    resolved_modes = _upstream_prop_modes(store, enriched)
    if resolved_modes:
        local = dict(enriched.get("prop_modes") or {}) if isinstance(enriched.get("prop_modes"), dict) else {}
        for prop_id, mode_id in resolved_modes.items():
            local.setdefault(prop_id, mode_id)
        enriched["prop_modes"] = local
    return enriched


def _dialogue(store: Any, cid: str) -> tuple[str, str]:
    fields = _fields(store, cid)
    return (
        str(fields.get("line") or fields.get("text") or fields.get("dialogue") or ""),
        str(fields.get("speaker") or ""),
    )


def _voice_for(store: Any, cast_id: str, age_id: str = "") -> dict[str, str]:
    cast = _fields(store, cast_id)
    age = _fields(store, age_id) if age_id else {}
    card: dict[str, str] = {}
    for key in VOICE_FIELDS:
        value = age.get(key) or cast.get(key)
        if value:
            card[key] = str(value)
    if age_id:
        card["age_id"] = age_id
    return card


def _age_delta(age: dict[str, Any]) -> dict[str, Any]:
    excluded = _META | set(VOICE_FIELDS) | {"band", "stage"}
    return {
        key: value
        for key, value in age.items()
        if key not in excluded and value not in (None, "", [], {})
    }


def _state_delta(state: dict[str, Any]) -> dict[str, Any]:
    return {
        key: state[key]
        for key in ("wardrobe", "condition", "carried")
        if state.get(key) not in (None, "", [], {})
    }


def _compile_cast(store: Any, out: PackageResult) -> None:
    ages = {row["cid"]: row for row in _rows(store, "age_")}
    states = _rows(store, "state_")
    for cast in _rows(store, "cast_"):
        cast_id = str(cast.get("cid") or "")
        base = cast_base_package(cast, supplied=bool(cast.get("reference_assets")))
        out.packages.extend(base.packages)
        out.gaps.extend(base.gaps)
        declared = [str(value) for value in _as_list(cast.get("ages")) if isinstance(value, str)]
        produced: set[str] = set()
        for age_id in declared:
            age = ages.get(age_id)
            if age is None:
                out.gaps.append(Gap("cast_age_missing", cast_id, f"{age_id} is declared but no age_ node exists"))
                continue
            found = cast_variant_package(
                cast_id,
                variant_kind="age",
                parent_package_id=f"pkg_{cast_id}",
                target_age_id=age_id,
                delta=_age_delta(age),
            )
            out.packages.extend(found.packages)
            out.gaps.extend(found.gaps)
            produced.add(age_id)
        for state in states:
            if str(state.get("cast_id") or "") != cast_id:
                continue
            state_id = str(state.get("cid") or "")
            age_id = str(state.get("age_id") or "")
            if not age_id:
                out.gaps.append(Gap("state_without_age", state_id, "state variant has no canonical age_id"))
                continue
            if age_id not in produced:
                out.gaps.append(Gap(
                    "state_age_variant_missing", state_id,
                    f"required parent age variant pkg_{cast_id}_{age_id} does not exist",
                ))
                continue
            found = cast_variant_package(
                cast_id,
                variant_kind="state",
                parent_package_id=f"pkg_{cast_id}_{age_id}",
                target_age_id=age_id,
                target_state_id=state_id,
                delta=_state_delta(state),
            )
            out.packages.extend(found.packages)
            out.gaps.extend(found.gaps)


def _merge_bindings(target: dict[str, Any], source: dict[str, Any]) -> None:
    for key in ("cast", "presence", "props", "places", "carried"):
        for value in source.get(key, []):
            if value not in target[key]:
                target[key].append(value)


def _clip_bindings(store: Any, frame_ids: list[str], out: PackageResult, where: str) -> dict[str, Any]:
    bindings = {"cast": [], "presence": [], "props": [], "places": [], "carried": []}
    for frame_id in frame_ids:
        fields = _fields(store, frame_id)
        if not fields:
            out.gaps.append(Gap("clip_frame_missing", where, f"{frame_id} does not resolve through the current scope"))
            continue
        _merge_bindings(bindings, picture_reference_bindings(_picture(store, {"cid": frame_id, **fields})))
    return bindings


def _clip_audio_fx(store: Any, row: dict[str, Any], opener: dict[str, Any]) -> list[str]:
    explicit = row.get("audio_fx")
    if isinstance(explicit, list):
        return [str(value) for value in explicit if value not in (None, "")]
    values: list[str] = []
    sources = [row.get("sfx"), row.get("ambience")]
    if all(value in (None, "", [], {}) for value in sources):
        sources = [opener.get("audio_fx")]
    for source in sources:
        for value in _as_list(source):
            if not isinstance(value, str) or not value:
                continue
            ids = _ids(value, "sfx_", "amb_")
            if not ids:
                values.append(value)
                continue
            for cid in ids:
                fields = _fields(store, cid)
                text = fields.get("text") or fields.get("description") or fields.get("sound") or fields.get("body")
                values.append(str(text) if text else cid)
    return values


def _containers(store: Any) -> list[str]:
    found: list[str] = []
    for frame in _rows(store, "frame_"):
        container = frame.get("container_id")
        if isinstance(container, str) and container and container not in found:
            found.append(container)
    return found


def _compile_clips(store: Any, out: PackageResult) -> None:
    sequence = 0
    for container_id in _containers(store):
        plan, intake = agent_clip_plan(store, container_id)
        if plan is None:
            for finding in intake:
                out.gaps.append(Gap(finding.kind, finding.where, finding.detail))
            continue
        validation = validate_agent_clip_plan(store, container_id)
        for finding in validation:
            out.gaps.append(Gap(finding.kind, finding.where, finding.detail))
        rows = plan.get("clips")
        if not isinstance(rows, list):
            out.gaps.append(Gap("clip_rows_missing", container_id, "video_prompt_plan.clips must be a list"))
            continue
        for index, row in enumerate(rows, start=1):
            if not isinstance(row, dict):
                out.gaps.append(Gap("clip_row_invalid", container_id, f"clips[{index - 1}] is not an object"))
                continue
            clip_id = str(row.get("clip_id") or f"{container_id}:{index}")
            frame_ids = [
                str(value)
                for value in _as_list(row.get("frame_ids") or row.get("frames_consumed"))
                if isinstance(value, str)
            ]
            if not frame_ids:
                out.gaps.append(Gap("clip_consumes_no_frame", clip_id, "authored clip owns no frame"))
                continue
            opener = _fields(store, f"video_{frame_ids[0]}")
            authored = opener.get("video_prompt")
            if not isinstance(authored, str) or not authored.strip():
                out.gaps.append(Gap("primary_prompt_missing", clip_id, f"video_{frame_ids[0]} carries no authored video_prompt"))
                continue
            extension_rows = opener.get("video_extension_prompts")
            if extension_rows is None:
                extension_rows = []
            if not isinstance(extension_rows, list):
                out.gaps.append(Gap("extension_prompts_invalid", clip_id, "video_extension_prompts must be a list"))
                extension_rows = []
            if len(extension_rows) > 1:
                out.gaps.append(Gap(
                    "extension_prompt_count", clip_id,
                    f"{len(extension_rows)} authored extension prompts cannot be consumed by one declared extension",
                ))
            extension = str(extension_rows[0]) if extension_rows else ""
            dialogue_ids = _ids(
                [authored, extension, row.get("timeline"), row.get("extension")],
                "dlg_", "dlgx_",
            )
            dialogue: dict[str, str] = {}
            dialogue_speakers: dict[str, str] = {}
            for cid in dialogue_ids:
                text, speaker = _dialogue(store, cid)
                dialogue[cid] = text
                dialogue_speakers[cid] = speaker
            bindings = _clip_bindings(store, frame_ids, out, clip_id)
            voice_age: dict[str, str] = {}
            for voice in _as_list(row.get("voices")):
                if isinstance(voice, dict) and voice.get("cast_id"):
                    voice_age[str(voice["cast_id"])] = str(voice.get("age_id") or "")
            voices: dict[str, dict[str, str]] = {}
            for speaker in {value for value in dialogue_speakers.values() if value}:
                binding = next((item for item in bindings["cast"] if item.get("cast_id") == speaker), None)
                age_id = voice_age.get(speaker) or (str(binding.get("age_id") or "") if binding else "")
                voices[speaker] = _voice_for(store, speaker, age_id)
            sequence += 1
            package_row = dict(row)
            package_row.setdefault("container_id", container_id)
            package_row.setdefault("frame_ids", frame_ids)
            package_row["reference_bindings"] = bindings
            found = clip_package(
                package_row,
                sequence=sequence,
                authored_prompt=authored,
                extension_prompt=extension,
                dialogue=dialogue,
                dialogue_speakers=dialogue_speakers,
                voices=voices,
                audio_fx=_clip_audio_fx(store, row, opener),
            )
            if validation or len(extension_rows) > 1:
                for package in found.packages:
                    package["provider_ready"] = False
                    package["prompt"] = None
                    package["extension_prompt"] = None
            out.packages.extend(found.packages)
            out.gaps.extend(found.gaps)


def _panel_prompt(panel: dict[str, Any]) -> str:
    visual = dict(panel)
    if panel.get("description") and not visual.get("composition"):
        visual["composition"] = panel["description"]
    visual.pop("shot", None)
    visual.pop("angle", None)
    visual.pop("focus", None)
    return frame_prompt(visual)


def _lettering(store: Any, panel: dict[str, Any], out: PackageResult) -> tuple[list[dict[str, Any]], bool]:
    resolved: list[dict[str, Any]] = []
    ready = True
    panel_id = str(panel.get("cid") or "")
    for index, item in enumerate(_as_list(panel.get("dialogue"))):
        if isinstance(item, str):
            cid, style = item, "balloon"
        elif isinstance(item, dict):
            cid = str(item.get("id") or item.get("dialogue_id") or "")
            style = str(item.get("lettering") or "balloon")
        else:
            ready = False
            out.gaps.append(Gap("comic_dialogue_invalid", panel_id, f"dialogue[{index}] is not a string/object"))
            continue
        if not cid:
            ready = False
            out.gaps.append(Gap("comic_dialogue_id_missing", panel_id, f"dialogue[{index}] has no id"))
            continue
        text, speaker = _dialogue(store, cid)
        if not text:
            ready = False
            out.gaps.append(Gap("comic_dialogue_missing", panel_id, f"{cid} resolves to no canonical text"))
        if not speaker:
            ready = False
            out.gaps.append(Gap("comic_speaker_missing", panel_id, f"{cid} resolves to no canonical speaker"))
        resolved.append({"id": cid, "text": text, "speaker": speaker, "lettering": style})
    return resolved, ready


def _panel_entry(store: Any, panel: dict[str, Any], out: PackageResult) -> tuple[dict[str, Any], bool]:
    enriched = _picture(store, panel)
    dialogue, ready = _lettering(store, enriched, out)
    prompt = _panel_prompt(enriched)
    if not prompt.strip():
        ready = False
        out.gaps.append(Gap("panel_prompt_empty", str(panel.get("cid") or ""), "panel has no renderer-facing visual prompt"))
    bindings = picture_reference_bindings(enriched)
    for binding in bindings["cast"]:
        if binding.get("cast_id") and not binding.get("age_id"):
            ready = False
            out.gaps.append(Gap(
                "panel_cast_age_missing", str(panel.get("cid") or ""),
                f"{binding['cast_id']} is manifested but has no age binding",
            ))
    return ({
        "panel_id": enriched.get("cid", ""),
        "page_id": enriched.get("page_id", ""),
        "delivery_order": enriched.get("delivery_order"),
        "size": enriched.get("size"),
        "shape": enriched.get("shape"),
        "source_events": list(_as_list(enriched.get("source_events") or enriched.get("events"))),
        "location": enriched.get("location", ""),
        "reference_bindings": bindings,
        "movements": list(_as_list(enriched.get("movements") or enriched.get("movement"))),
        "motion_phase": enriched.get("motion_phase", ""),
        "active_arc": list(_as_list(enriched.get("active_arc") or enriched.get("arc_ids"))),
        "gutter_jump": enriched.get("gutter_jump", ""),
        "visual_prompt": prompt if prompt.strip() else None,
        "dialogue": dialogue,
        "sfx_lettering": list(_as_list(enriched.get("sfx_lettering"))),
    }, ready)


def _compile_comic(store: Any, frames: list[dict[str, Any]], out: PackageResult) -> None:
    pages = _rows(store, "page_")
    page_ids = {str(page.get("cid") or "") for page in pages}
    panels_by_page: dict[str, list[dict[str, Any]]] = {}
    for panel in _rows(store, "panel_"):
        page_id = str(panel.get("page_id") or "")
        if not page_id:
            out.gaps.append(Gap("panel_page_missing", str(panel.get("cid") or ""), "panel has no page_id"))
            continue
        if page_id not in page_ids:
            out.gaps.append(Gap("panel_page_orphan", str(panel.get("cid") or ""), f"{page_id} does not resolve to a page"))
            continue
        panels_by_page.setdefault(page_id, []).append(panel)

    for page in pages:
        page_id = str(page.get("cid") or "")
        panels = panels_by_page.get(page_id, [])
        order_ready = True
        seen: set[int] = set()
        for panel in panels:
            order = _order(panel)
            if order is None:
                order_ready = False
                out.gaps.append(Gap("panel_delivery_order_missing", str(panel.get("cid") or ""), "panel has no authored delivery_order"))
            elif order in seen:
                order_ready = False
                out.gaps.append(Gap("panel_delivery_order_duplicate", page_id, f"delivery_order {order} is duplicated"))
            else:
                seen.add(order)
        ordered = sorted(
            [panel for panel in panels if _order(panel) is not None],
            key=lambda panel: _order(panel) or 0,
        )
        enriched = [_picture(store, panel) for panel in ordered]
        legacy = [frame for frame in frames if str(frame.get("cid", "")).startswith(f"frame_{page_id}_")]
        pictures = comic_pictures(enriched, legacy)
        out.gaps.extend(pictures.gaps)
        found = comic_page_package(page, pictures.packages)
        out.gaps.extend(found.gaps)
        if not found.packages:
            continue
        package = found.packages[0]
        entries: list[dict[str, Any]] = []
        ready = bool(package.get("provider_ready")) and order_ready and not pictures.gaps
        for panel in ordered:
            entry, entry_ready = _panel_entry(store, panel, out)
            entries.append(entry)
            ready = ready and entry_ready
        package.update({
            "panel_budget": page.get("panel_budget"),
            "balloon_budget": page.get("balloon_budget"),
            "lettering_chars": page.get("lettering_chars"),
            "turn_hook": page.get("turn_hook", ""),
            "turn_payoff": page.get("turn_payoff", ""),
            "events": list(_as_list(page.get("events"))),
            "dialogue_ids": list(_as_list(page.get("dialogue"))),
            "movements": list(_as_list(page.get("movements"))),
            "disclosure": page.get("disclosure", ""),
            "panels": entries,
            "provider_ready": ready,
        })
        package["lettering"] = [
            {"panel_id": entry["panel_id"], **line}
            for entry in entries
            for line in entry["dialogue"]
        ]
        out.packages.append(package)


def compile_packages(
    store: Any,
    *,
    scope: str | None = None,
    families: set[str] | None = None,
) -> dict[str, Any]:
    """Compile requested package families and every unresolved dependency.

    ``families={"cast"}`` is the deterministic entity checkpoint used before
    downstream media execution. The default compiles the final aggregate
    manifest; there is still one compiler and no package agent deciding content.
    """
    selected = set(_FAMILIES if families is None else families)
    unknown = selected - _FAMILIES
    if unknown:
        raise ValueError("unknown package families: " + ", ".join(sorted(unknown)))
    view = _view(store, scope)
    out = PackageResult()
    raw_frames = _rows(view, "frame_") if ({"frame", "clip", "comic"} & selected) else []
    frames = [_picture(view, frame) for frame in raw_frames]
    if "frame" in selected and frames:
        found = frame_package(frames)
        out.packages.extend(found.packages)
        out.gaps.extend(found.gaps)
    if "cast" in selected:
        _compile_cast(view, out)
    if "clip" in selected:
        _compile_clips(view, out)
    if "comic" in selected:
        _compile_comic(view, frames, out)
    return {
        "format": "storyatom.generation_packages.v1",
        "families": sorted(selected),
        "package_count": len(out.packages),
        "packages": out.packages,
        "gaps": [
            {"kind": gap.kind, "where": gap.where, "detail": gap.detail}
            for gap in out.gaps
        ],
    }
