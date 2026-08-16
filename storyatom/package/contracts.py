"""Deterministic generation-package primitives.

The graph is authored truth. These helpers only serialize already-authored
fields into provider handoff packages. Missing dependencies are reported as
``Gap`` objects; nothing here invents or repairs creative truth.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from storyatom import canon

__all__ = [
    "TILINGS",
    "Gap",
    "PackageResult",
    "cast_base_package",
    "cast_variant_package",
    "clip_package",
    "comic_page_package",
    "comic_pictures",
    "compile_packages",
    "frame_package",
    "frame_prompt",
]

TILINGS: dict[str, int] = {
    "spread": 1,
    "splash": 1,
    "two_stack": 2,
    "three_tier": 3,
    "feature_pair": 3,
    "four_grid": 4,
    "feature_row": 4,
    "five_beat": 5,
    "six_grid": 6,
    "seven_beat": 7,
}

ATMOSPHERE_FIELDS = (
    "hour", "light", "shadow", "temperature", "air", "mood", "palette_shift",
)
VOICE_FIELDS = ("pitch", "timbre", "tone", "delivery")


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


# ---------------------------------------------------------------------------
# Frame / image
# ---------------------------------------------------------------------------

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

    light = [
        f"{name.replace('_', ' ').capitalize()}: {frame[name]}"
        for name in ATMOSPHERE_FIELDS
        if frame.get(name)
    ]
    if light:
        lines.extend(["", "Lighting:", *light])
    if frame.get("weather"):
        lines.extend(["", "Weather:", str(frame["weather"])])
    for key in ("scene_condition", "progression"):
        if frame.get(key):
            lines.extend(["", str(frame[key])])
    return "\n".join(lines).strip() + ("\n" if lines else "")


def frame_package(frames: list[dict[str, Any]]) -> PackageResult:
    out = PackageResult()
    for sequence, frame in enumerate(frames, start=1):
        cid = frame.get("cid")
        if not cid:
            out.gaps.append(Gap("frame_without_id", "", "a picture has no cid"))
            continue
        prompt = frame_prompt(frame)
        if not prompt.strip():
            out.gaps.append(Gap("frame_prompt_empty", str(cid), "no authored renderer-facing picture prose"))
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
            "cast_ages": dict(frame.get("cast_ages") or {}),
            "cast_states": dict(frame.get("cast_states") or {}),
            "presence": list(_as_list(frame.get("presence"))),
            "props": list(_as_list(frame.get("props"))),
            "prop_modes": dict(frame.get("prop_modes") or {}),
            "carried": list(_as_list(frame.get("carried"))),
            "movement": list(_as_list(frame.get("movements"))),
            "motion_phase": frame.get("motion_phase", ""),
            "palette_roles": list(_as_list(frame.get("palette_roles"))),
            "prompt": prompt,
        })
    return out


# ---------------------------------------------------------------------------
# Cast base + variants
# ---------------------------------------------------------------------------

def cast_base_package(cast: dict[str, Any], *, supplied: bool = False) -> PackageResult:
    out = PackageResult()
    cid = str(cast.get("cid") or "")
    if not cid:
        out.gaps.append(Gap("cast_without_id", "", "a cast entry has no cid"))
        return out
    ages = [str(x) for x in _as_list(cast.get("ages")) if isinstance(x, str)]
    primary = str(cast.get("primary_age_id") or (ages[0] if ages else ""))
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
    else:
        construction: dict[str, Any] = {}
        for key in ("genotype", "build", "face", "hair", "color", "coloration", "marks", "bearing"):
            if cast.get(key) not in (None, "", [], {}):
                construction[key] = cast[key]
        package["construction"] = construction
        if not construction:
            out.gaps.append(Gap("cast_base_has_no_construction", cid, "generated base has no authored visual construction truth"))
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
) -> PackageResult:
    out = PackageResult()
    if variant_kind not in ("age", "state"):
        out.gaps.append(Gap("variant_kind_unknown", cast_id, f"{variant_kind!r} is not age or state"))
        return out
    if not parent_package_id:
        out.gaps.append(Gap("variant_without_parent", cast_id, "variant has no explicit parent package/reference"))
    if not target_age_id:
        out.gaps.append(Gap("variant_without_age", cast_id, "variant has no target age"))
    if variant_kind == "state" and not target_state_id:
        out.gaps.append(Gap("state_variant_without_state", cast_id, "state variant has no target state"))
    suffix = target_state_id or target_age_id
    out.packages.append({
        "package_kind": "cast_variant",
        "package_id": f"pkg_{cast_id}_{suffix}",
        "variant_kind": variant_kind,
        "cast_id": cast_id,
        "parent_package_id": parent_package_id,
        "target_age_id": target_age_id,
        "target_state_id": target_state_id or None,
        "delta": dict(delta or {}),
    })
    return out


# ---------------------------------------------------------------------------
# Clip / video
# ---------------------------------------------------------------------------

def clip_package(
    clip: dict[str, Any],
    *,
    sequence: int,
    authored_prompt: str,
    extension_prompt: str = "",
    dialogue: dict[str, str] | None = None,
    voices: dict[str, dict[str, str]] | None = None,
    audio_fx: list[str] | None = None,
) -> PackageResult:
    out = PackageResult()
    dialogue = dialogue or {}
    voices = voices or {}
    clip_id = str(clip.get("clip_id") or "")
    frames = [str(x) for x in _as_list(clip.get("frame_ids") or clip.get("frames_consumed")) if isinstance(x, str)]
    if not frames:
        out.gaps.append(Gap("clip_consumes_no_frame", clip_id, "authored clip consumes no frame"))

    prompt_ids = _ids([authored_prompt, extension_prompt], "dlg_", "dlgx_")
    for cid in prompt_ids:
        if not dialogue.get(cid):
            out.gaps.append(Gap("dialogue_text_missing", clip_id, f"{cid} appears in the authored prompt and resolves to no exact canonical text"))

    def rehydrate(text: str) -> str:
        for cid in prompt_ids:
            if dialogue.get(cid):
                text = text.replace(cid, dialogue[cid])
        return text

    speakers = [str(x) for x in _as_list(clip.get("speakers")) if isinstance(x, str)]
    voice_lines: list[str] = []
    for speaker in speakers:
        card = voices.get(speaker) or {}
        missing = [key for key in VOICE_FIELDS if not card.get(key)]
        if missing:
            out.gaps.append(Gap(
                "voice_baseline_missing" if not card else "voice_baseline_incomplete",
                clip_id,
                f"{speaker} has no complete canonical voice: missing {', '.join(missing)}",
            ))
        rendered = [f"{key} {card[key]}" for key in VOICE_FIELDS if card.get(key)]
        if rendered:
            voice_lines.append(f"{speaker}: " + "; ".join(rendered))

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
        "prompt": assemble(authored_prompt),
        "extension_prompt": assemble(extension_prompt) if extension_prompt else None,
    })
    return out


# ---------------------------------------------------------------------------
# Comic page
# ---------------------------------------------------------------------------

def _entity_ids(values: Any) -> list[str]:
    return _ids(values, "cast_", "age_", "state_", "xtr_", "crd_", "prop_", "mode_", "loc_", "subloc_")


def comic_page_package(page: dict[str, Any], panels: list[dict[str, Any]]) -> PackageResult:
    out = PackageResult()
    page_id = str(page.get("cid") or "")
    tiling = page.get("tiling")
    if not tiling:
        out.gaps.append(Gap("page_without_tiling", page_id, "page layout has no authored tiling name"))
    elif tiling not in TILINGS:
        out.gaps.append(Gap("page_tiling_unknown", page_id, f"{tiling!r} is not a canonical tiling"))
    else:
        budget = page.get("panel_budget")
        if isinstance(budget, int) and budget != TILINGS[tiling]:
            out.gaps.append(Gap("page_budget_disagrees_with_tiling", page_id, f"{tiling} supplies {TILINGS[tiling]} panels; page declares {budget}"))
        if len(panels) != TILINGS[tiling]:
            out.gaps.append(Gap("page_panel_count_disagrees_with_tiling", page_id, f"{tiling} supplies {TILINGS[tiling]} panels; {len(panels)} were authored"))

    ordered = sorted(panels, key=lambda row: (int(row.get("delivery_order") or 0), str(row.get("cid", ""))))
    entities = {"cast": [], "presence": [], "props": [], "places": []}
    lettering: list[dict[str, Any]] = []
    sfx: list[Any] = []
    for panel in ordered:
        for cid in _ids(panel.get("cast_age_state"), "cast_", "age_", "state_"):
            if cid not in entities["cast"]:
                entities["cast"].append(cid)
        for cid in _ids(panel.get("presence"), "xtr_", "crd_"):
            if cid not in entities["presence"]:
                entities["presence"].append(cid)
        for cid in _ids(panel.get("prop_state"), "prop_", "mode_"):
            if cid not in entities["props"]:
                entities["props"].append(cid)
        for cid in _ids(panel.get("location"), "loc_", "subloc_"):
            if cid not in entities["places"]:
                entities["places"].append(cid)
        for line in _as_list(panel.get("dialogue")):
            if isinstance(line, str):
                lettering.append({"panel_id": panel.get("cid", ""), "dialogue_id": line, "lettering": "balloon"})
            elif isinstance(line, dict) and (line.get("id") or line.get("dialogue_id")):
                lettering.append({
                    "panel_id": panel.get("cid", ""),
                    "dialogue_id": line.get("id") or line.get("dialogue_id"),
                    "lettering": line.get("lettering", "balloon"),
                })
        sfx.extend(_as_list(panel.get("sfx_lettering")))

    out.packages.append({
        "package_kind": "comic_page",
        "page_id": page_id,
        "number": page.get("number"),
        "recto_verso": page.get("recto_verso", ""),
        "tiling": tiling,
        "spread": bool(page.get("spread")),
        "panel_ids": [panel.get("cid", "") for panel in ordered],
        "entities": entities,
        "lettering": lettering,
        "sfx_lettering": sfx,
    })
    return out


def comic_pictures(
    panels: list[dict[str, Any]], legacy_frames: list[dict[str, Any]] | None = None
) -> PackageResult:
    out = PackageResult()
    legacy = list(legacy_frames or [])
    if panels:
        if legacy:
            out.gaps.append(Gap("comic_page_has_legacy_frames", str(panels[0].get("page_id", "")), f"{len(legacy)} legacy frame picture(s) exist beside canonical panels"))
        out.packages.extend(panels)
        return out
    if legacy:
        out.gaps.append(Gap("comic_page_has_no_panels", str(legacy[0].get("cid", "")), "comic has only legacy frame pictures; canonical panel_ art is missing"))
    return out


def compile_packages(store: Any, *, scope: str | None = None) -> dict[str, Any]:
    """Compile all confirmed package families from graph truth."""
    from storyatom.package.compiler import compile_packages as _compile

    return _compile(store, scope=scope)
