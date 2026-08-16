"""Store-wide deterministic generation-package compiler.

This is the only orchestration layer for the confirmed handoff families. It
reads authored graph state, validates mechanical contracts, resolves exact
references, and serializes. It does not plan, rank, infer, restage, summarize,
or repair creative truth.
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
from storyatom.package.video_prompt import agent_clip_plan, validate_agent_clip_plan

__all__ = ["compile_packages"]

VOICE_FIELDS = ("pitch", "timbre", "tone", "delivery")
_META = {
    "cid", "tags", "edges", "cast_id", "age_id", "applies", "cause",
    "first_seen", "first_shown", "lane", "kind", "name",
}


def _base(store: Any) -> Any:
    return getattr(store, "base", store)


def _order(row: dict[str, Any]) -> int:
    try:
        return int(row.get("delivery_order") or row.get("number") or 0)
    except (TypeError, ValueError):
        return 0


def _rows(store: Any, prefix: str, scope: str | None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for node in _base(store).nodes(prefix=prefix):
        if scope is not None and node.scope not in (None, scope):
            continue
        rows.append({"cid": node.cid, **(node.fields or {})})
    rows.sort(key=lambda row: (_order(row), str(row.get("cid", ""))))
    return rows


def _node(store: Any, cid: str) -> Any | None:
    return _base(store).node(cid)


def _fields(store: Any, cid: str) -> dict[str, Any]:
    node = _node(store, cid)
    return {} if node is None else dict(node.fields or {})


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


def _dialogue_text(store: Any, cid: str) -> tuple[str, str]:
    fields = _fields(store, cid)
    text = fields.get("line") or fields.get("text") or fields.get("dialogue") or ""
    speaker = fields.get("speaker") or ""
    return str(text), str(speaker)


def _voice_for(store: Any, cast_id: str, age_id: str = "") -> dict[str, str]:
    """Resolve canonical voice identity; age may override only declared fields."""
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
        key: value for key, value in age.items()
        if key not in excluded and value not in (None, "", [], {})
    }


def _state_delta(state: dict[str, Any]) -> dict[str, Any]:
    return {
        key: state[key]
        for key in ("wardrobe", "condition", "carried")
        if state.get(key) not in (None, "", [], {})
    }


# ---------------------------------------------------------------------------
# Cast hierarchy
# ---------------------------------------------------------------------------

def _compile_cast(store: Any, scope: str | None, out: PackageResult) -> None:
    ages = {row["cid"]: row for row in _rows(store, "age_", scope)}
    states = _rows(store, "state_", scope)

    for cast in _rows(store, "cast_", scope):
        cast_id = str(cast.get("cid") or "")
        base = cast_base_package(cast, supplied=bool(cast.get("reference_assets")))
        out.packages.extend(base.packages)
        out.gaps.extend(base.gaps)

        declared_ages = [
            str(value) for value in _as_list(cast.get("ages"))
            if isinstance(value, str)
        ]
        produced_ages: set[str] = set()
        for age_id in declared_ages:
            age = ages.get(age_id)
            if age is None:
                out.gaps.append(Gap(
                    "cast_age_missing", cast_id,
                    f"{age_id} is declared in ages[] but no age_ node exists",
                ))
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
            produced_ages.add(age_id)

        for state in states:
            if str(state.get("cast_id") or "") != cast_id:
                continue
            state_id = str(state.get("cid") or "")
            age_id = str(state.get("age_id") or "")
            if not age_id:
                out.gaps.append(Gap(
                    "state_without_age", state_id,
                    "state variant has no canonical age_id",
                ))
                continue
            if age_id not in produced_ages:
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


# ---------------------------------------------------------------------------
# Clip packages: consume #44, never plan it
# ---------------------------------------------------------------------------

def _containers(store: Any, scope: str | None) -> list[str]:
    found: list[str] = []
    for frame in _rows(store, "frame_", scope):
        container = frame.get("container_id")
        if isinstance(container, str) and container and container not in found:
            found.append(container)
    return found


def _merge_bindings(target: dict[str, Any], source: dict[str, Any]) -> None:
    for row in source.get("cast", []):
        if row not in target["cast"]:
            target["cast"].append(row)
    for row in source.get("props", []):
        if row not in target["props"]:
            target["props"].append(row)
    for key in ("presence", "places", "carried"):
        for value in source.get(key, []):
            if value not in target[key]:
                target[key].append(value)


def _clip_reference_bindings(store: Any, frame_ids: list[str]) -> dict[str, Any]:
    bindings = {"cast": [], "presence": [], "props": [], "places": [], "carried": []}
    for frame_id in frame_ids:
        _merge_bindings(bindings, picture_reference_bindings(_fields(store, frame_id)))
    return bindings


def _clip_audio_fx(store: Any, row: dict[str, Any], opener: dict[str, Any]) -> list[str]:
    """Preserve authored order and duplicates; never normalize a soundtrack."""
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
                text = (
                    fields.get("text") or fields.get("description")
                    or fields.get("sound") or fields.get("body")
                )
                values.append(str(text) if text else cid)
    return values


def _compile_clips(store: Any, scope: str | None, out: PackageResult) -> None:
    sequence = 0
    for container_id in _containers(store, scope):
        plan, intake = agent_clip_plan(_base(store), container_id)
        if plan is None:
            for finding in intake:
                out.gaps.append(Gap(finding.kind, finding.where, finding.detail))
            continue

        validation = validate_agent_clip_plan(_base(store), container_id)
        for finding in validation:
            out.gaps.append(Gap(finding.kind, finding.where, finding.detail))

        rows = plan.get("clips")
        if not isinstance(rows, list):
            out.gaps.append(Gap(
                "clip_rows_missing", container_id,
                "video_prompt_plan.clips must be a list",
            ))
            continue

        for row in rows:
            if not isinstance(row, dict):
                continue
            frame_ids = [
                str(value)
                for value in _as_list(row.get("frame_ids") or row.get("frames_consumed"))
                if isinstance(value, str)
            ]
            clip_id = str(row.get("clip_id") or "")
            if not frame_ids:
                out.gaps.append(Gap(
                    "clip_consumes_no_frame", clip_id or container_id,
                    "authored clip owns no frame",
                ))
                continue

            opener = _fields(store, f"video_{frame_ids[0]}")
            authored_prompt = opener.get("video_prompt")
            if not isinstance(authored_prompt, str) or not authored_prompt.strip():
                out.gaps.append(Gap(
                    "primary_prompt_missing", clip_id,
                    f"video_{frame_ids[0]} carries no authored video_prompt",
                ))
                continue
            extension_prompts = opener.get("video_extension_prompts")
            if not isinstance(extension_prompts, list):
                extension_prompts = []
            extension_prompt = str(extension_prompts[0]) if extension_prompts else ""

            dialogue_ids = _ids(
                [authored_prompt, extension_prompt, row.get("timeline"), row.get("extension")],
                "dlg_", "dlgx_",
            )
            dialogue: dict[str, str] = {}
            speakers: list[str] = []
            for cid in dialogue_ids:
                text, speaker = _dialogue_text(store, cid)
                dialogue[cid] = text
                if speaker and speaker not in speakers:
                    speakers.append(speaker)

            voices: dict[str, dict[str, str]] = {}
            for voice in _as_list(row.get("voices")):
                if not isinstance(voice, dict):
                    continue
                cast_id = str(voice.get("cast_id") or "")
                if not cast_id:
                    continue
                card = {
                    key: str(voice[key])
                    for key in VOICE_FIELDS if voice.get(key)
                }
                if voice.get("age_id"):
                    card["age_id"] = str(voice["age_id"])
                voices[cast_id] = card

            bindings = _clip_reference_bindings(store, frame_ids)
            for speaker in speakers:
                if speaker in voices:
                    continue
                binding = next(
                    (row for row in bindings["cast"] if row["cast_id"] == speaker),
                    None,
                )
                voices[speaker] = _voice_for(
                    store, speaker, "" if binding is None else binding["age_id"]
                )

            sequence += 1
            package_row = dict(row)
            package_row.setdefault("container_id", container_id)
            package_row.setdefault("frame_ids", frame_ids)
            package_row["speakers"] = speakers
            package_row["reference_bindings"] = bindings
            found = clip_package(
                package_row,
                sequence=sequence,
                authored_prompt=authored_prompt,
                extension_prompt=extension_prompt,
                dialogue=dialogue,
                voices=voices,
                audio_fx=_clip_audio_fx(store, row, opener),
            )
            # Partition/timeline/tail/dialogue validation is container-global.
            # A structurally invalid authored plan is inspectable, never ready.
            if validation:
                for package in found.packages:
                    package["provider_ready"] = False
                    package["prompt"] = None
                    package["extension_prompt"] = None
            out.packages.extend(found.packages)
            out.gaps.extend(found.gaps)


# ---------------------------------------------------------------------------
# Comic page packages: page -> panel, never page -> frame
# ---------------------------------------------------------------------------

def _panel_prompt(panel: dict[str, Any]) -> str:
    visual = dict(panel)
    if panel.get("description") and not visual.get("composition"):
        visual["composition"] = panel["description"]
    visual.pop("shot", None)
    visual.pop("angle", None)
    visual.pop("focus", None)
    return frame_prompt(visual)


def _resolved_lettering(
    store: Any, panel: dict[str, Any], out: PackageResult
) -> tuple[list[dict[str, Any]], bool]:
    resolved: list[dict[str, Any]] = []
    ready = True
    for item in _as_list(panel.get("dialogue")):
        if isinstance(item, str):
            cid, style = item, "balloon"
        elif isinstance(item, dict):
            cid = str(item.get("id") or item.get("dialogue_id") or "")
            style = str(item.get("lettering") or "balloon")
        else:
            continue
        if not cid:
            continue
        text, speaker = _dialogue_text(store, cid)
        if not text:
            out.gaps.append(Gap(
                "comic_dialogue_missing", str(panel.get("cid") or ""),
                f"{cid} resolves to no canonical text",
            ))
            ready = False
        if not speaker:
            out.gaps.append(Gap(
                "comic_speaker_missing", str(panel.get("cid") or ""),
                f"{cid} resolves to no canonical speaker",
            ))
            ready = False
        resolved.append({
            "id": cid,
            "text": text,
            "speaker": speaker,
            "lettering": style,
        })
    return resolved, ready


def _panel_entry(
    store: Any, panel: dict[str, Any], out: PackageResult
) -> tuple[dict[str, Any], bool]:
    dialogue, ready = _resolved_lettering(store, panel, out)
    return ({
        "panel_id": panel.get("cid", ""),
        "page_id": panel.get("page_id", ""),
        "delivery_order": panel.get("delivery_order"),
        "size": panel.get("size"),
        "shape": panel.get("shape"),
        "source_events": list(_as_list(panel.get("source_events") or panel.get("events"))),
        "location": panel.get("location", ""),
        "cast_age_state": list(_as_list(panel.get("cast_age_state"))),
        "presence": list(_as_list(panel.get("presence"))),
        "prop_state": list(_as_list(panel.get("prop_state"))),
        "reference_bindings": picture_reference_bindings(panel),
        "movements": list(_as_list(panel.get("movements") or panel.get("movement"))),
        "motion_phase": panel.get("motion_phase", ""),
        "active_arc": list(_as_list(panel.get("active_arc") or panel.get("arc_ids"))),
        "gutter_jump": panel.get("gutter_jump", ""),
        "visual_prompt": _panel_prompt(panel),
        "dialogue": dialogue,
        "sfx_lettering": list(_as_list(panel.get("sfx_lettering"))),
    }, ready)


def _compile_comic(
    store: Any, scope: str | None, frames: list[dict[str, Any]], out: PackageResult
) -> None:
    panels_by_page: dict[str, list[dict[str, Any]]] = {}
    for panel in _rows(store, "panel_", scope):
        panels_by_page.setdefault(str(panel.get("page_id") or ""), []).append(panel)

    for page in _rows(store, "page_", scope):
        page_id = str(page.get("cid") or "")
        pictures = comic_pictures(
            panels_by_page.get(page_id, []),
            [
                frame for frame in frames
                if str(frame.get("cid", "")).startswith(f"frame_{page_id}_")
            ],
        )
        out.gaps.extend(pictures.gaps)
        found = comic_page_package(page, pictures.packages)
        out.gaps.extend(found.gaps)
        if not found.packages:
            continue

        package = found.packages[0]
        ordered = sorted(
            pictures.packages,
            key=lambda panel: (_order(panel), str(panel.get("cid", ""))),
        )
        panel_entries: list[dict[str, Any]] = []
        provider_ready = not bool(found.gaps or pictures.gaps)
        for panel in ordered:
            entry, ready = _panel_entry(store, panel, out)
            panel_entries.append(entry)
            provider_ready = provider_ready and ready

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
            "panels": panel_entries,
            "provider_ready": provider_ready,
        })
        package["lettering"] = [
            {"panel_id": entry["panel_id"], **line}
            for entry in panel_entries for line in entry["dialogue"]
        ]
        out.packages.append(package)


# ---------------------------------------------------------------------------
# Public compile pass
# ---------------------------------------------------------------------------

def compile_packages(store: Any, *, scope: str | None = None) -> dict[str, Any]:
    """Compile every confirmed package family and every unresolved dependency."""
    out = PackageResult()
    frames = _rows(store, "frame_", scope)
    if frames:
        found = frame_package(frames)
        out.packages.extend(found.packages)
        out.gaps.extend(found.gaps)

    _compile_cast(store, scope, out)
    _compile_clips(store, scope, out)
    _compile_comic(store, scope, frames, out)

    return {
        "format": "storyatom.generation_packages.v1",
        "package_count": len(out.packages),
        "packages": out.packages,
        "gaps": [
            {"kind": gap.kind, "where": gap.where, "detail": gap.detail}
            for gap in out.gaps
        ],
    }
