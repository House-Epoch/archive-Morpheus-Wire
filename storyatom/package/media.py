"""Frame → media packaging / assemble (wave 8, mechanical).

**Assemble** mints real graph nodes:

```
picture (frame_ | panel_)
  └─ media_{picture}          hub
       ├─ image_{picture}     composition · staging/blocking · camera · surface…
       ├─ sound_{picture}     dialogue (ids + delivered lines) · audio…
       └─ video_{picture}     motion · evt→beat→scene chain · movements…
```

`package_picture` builds the tree as a dict (for JSON index / serving).
`assemble` **writes the nodes into the store** under author `assemble` at wave 8.
Nothing invents content: fields are routed from the picture (and joins).
"""

from __future__ import annotations

from typing import Any

from storyatom.package.rehydrate import DELIVERY, build_resolver, rehydrate_value
from storyatom.package.surface import surface_for_frame
from storyatom.store.db import Node, Store

__all__ = [
    "IMAGE_FIELDS",
    "SOUND_FIELDS",
    "VIDEO_FIELDS",
    "assemble",
    "assemble_picture",
    "package_frame",
    "package_panel",
    "package_picture",
    "package_all_media",
    "attach_media_index",
]

PACKAGE_AUTHOR = "assemble"
PACKAGE_WAVE = "8"
PACKAGE_RUN = "package"

# Video-directing agents write these onto the current opening video_ leaf.
# Mechanical assemble must copy them forward. It may not invent or drop them.
AUTHORED_VIDEO_PLAN_FIELDS: tuple[str, ...] = (
    "video_clip_plan_v2",
    "video_acting_plan_v2",
    "video_motion_plan_v2",
    "video_prompt_plan",
    "video_prompt",
    "video_extension_prompts",
)

# Source keys on the picture that feed leaves. Residual unclaimed keys go to
# media.other (audit only — not for generators).
IMAGE_SOURCE_FIELDS: tuple[str, ...] = (
    "composition",
    "position",
    "shot",
    "angle",
    "view",
    "bearing",
    "focus",
    "subjects",
    "props",
    "location",
    "light",
    "weather",
    "palette_roles",
    "size",
    "shape",
    "gutter_jump",
    "sfx_lettering",
)
SOUND_FIELDS: tuple[str, ...] = (
    "dialogue",
    "sound",
    "sfx_lettering",
)
VIDEO_SOURCE_FIELDS: tuple[str, ...] = (
    "motion_phase",
    "evt_id",
    "of",
    "delivery_order",
    "composition",
    "subjects",
)

# Back-compat aliases (tests / external imports may still name these).
IMAGE_FIELDS = IMAGE_SOURCE_FIELDS
VIDEO_FIELDS = VIDEO_SOURCE_FIELDS
SOUND_PROMPT_ORDER: tuple[str, ...] = ("speakers", "lines", "sound", "dialogue_ids")


def package_frame(store: Store, frame: Node | str, *, resolve: Any = None) -> dict[str, Any]:
    """Build the media package for one `frame_` node."""
    return package_picture(store, frame, picture_kind="frame", resolve=resolve)


def package_panel(store: Store, panel: Node | str, *, resolve: Any = None) -> dict[str, Any]:
    """Build the media package for one comic `panel_` (the drawn unit)."""
    return package_picture(store, panel, picture_kind="panel", resolve=resolve)


def package_picture(
    store: Store,
    picture: Node | str,
    *,
    picture_kind: str = "frame",
    resolve: Any = None,
) -> dict[str, Any]:
    """Route one picture unit into media → image / sound / video leaves."""
    node = picture if isinstance(picture, Node) else store.node(str(picture))
    if node is None:
        cid = str(picture) if not isinstance(picture, Node) else picture.cid
        return {
            "picture_id": cid,
            "picture_kind": picture_kind,
            "missing": True,
            "media": None,
        }

    fields = dict(node.fields or {})
    if resolve is None:
        resolve = build_resolver(store, mode=DELIVERY)
    base = _base(store)

    # Subjects once (cast / xtr / crd) — shared by image voice cards and video.
    subject_bindings = fields.get("cast_age_state") or fields.get("subjects")
    subjects = _resolve_subjects(base, subject_bindings, resolve)
    cast_ids = [
        s["cast_id"]
        for s in subjects
        if isinstance(s, dict) and str(s.get("cast_id") or "").startswith("cast_")
    ]
    surface_by = _surface_for_casts(base, node, cast_ids)

    # --- image: clean gen-ready prompt (no nested metadata dumps) ----------
    image_payload = _build_image_leaf(
        base, node, fields, subjects, surface_by, resolve, picture_kind=picture_kind
    )

    # --- sound: full sfx + dialogue (ambience, perspective, effects, voice) -
    dialogue_ids = _ids(fields.get("dialogue"))
    if not dialogue_ids:
        evt = base.node(str(fields.get("evt_id") or ""))
        if evt is not None:
            dialogue_ids = _ids((evt.fields or {}).get("dialogue"))
    lines = _deliver_lines(base, dialogue_ids, resolve)
    speakers = _speakers_container(base, lines, subjects, resolve)
    sound_fields = _build_sound_leaf(
        fields, subjects, surface_by, speakers, lines, dialogue_ids, resolve
    )

    # --- video: motion + composition + event + sound details + linkage ------
    chain = _happening_chain(base, node, picture_kind)
    movements = _movements_for_chain(base, chain, resolve)
    video_fields = _build_video_leaf(
        base,
        node,
        fields,
        subjects,
        surface_by,
        chain,
        movements,
        lines,
        speakers,
        sound_fields,
        resolve,
    )

    claimed = set(IMAGE_SOURCE_FIELDS) | set(SOUND_FIELDS) | set(VIDEO_SOURCE_FIELDS)
    other = {
        key: value
        for key, value in fields.items()
        if key not in claimed
        and key not in ("tags", "cid", "edges", "chunk", "inherited_from")
        and value not in (None, "", [], {})
    }

    media_cid = f"media_{node.cid}"
    return {
        "picture_id": node.cid,
        "picture_kind": picture_kind,
        "scope": node.scope,
        "missing": False,
        "media": {
            "cid": media_cid,
            "of": node.cid,
            "image": {
                "cid": f"image_{node.cid}",
                "of": media_cid,
                "kind": "image",
                "fields": image_payload,
            },
            "sound": {
                "cid": f"sound_{node.cid}",
                "of": media_cid,
                "kind": "sound",
                "fields": sound_fields,
            },
            "video": {
                "cid": f"video_{node.cid}",
                "of": media_cid,
                "kind": "video",
                "fields": video_fields,
            },
            "other": other,
        },
    }


def package_all_media(store: Store) -> dict[str, Any]:
    """Every frame (and panel) media package as a dict index (no store write)."""
    resolve = build_resolver(store, mode=DELIVERY)
    out: dict[str, Any] = {"format": "storyatom.media_package.v1", "by_picture": {}}
    for node in store.nodes(prefix="frame_"):
        out["by_picture"][node.cid] = package_frame(store, node, resolve=resolve)
    for node in store.nodes(prefix="panel_"):
        out["by_picture"][node.cid] = package_panel(store, node, resolve=resolve)
    out["counts"] = {
        "pictures": len(out["by_picture"]),
        "frames": sum(1 for n in store.nodes(prefix="frame_")),
        "panels": sum(1 for n in store.nodes(prefix="panel_")),
    }
    return out


def assemble(
    store: Store,
    *,
    run: str | None = None,
    pictures: list[str] | None = None,
) -> dict[str, Any]:
    """Mint media_ / image_ / sound_ / video_ nodes for each picture.

    This **is** assemble: write the delivery tree into the store so consumers
    read nodes, not only a JSON side-file. Idempotent supersede on re-package.

    Returns the same shape as `package_all_media`, plus `assembled` counts.
    """
    resolve = build_resolver(store, mode=DELIVERY)
    run_id = (run or PACKAGE_RUN).strip() or PACKAGE_RUN
    by_picture: dict[str, Any] = {}
    written = 0

    targets: list[tuple[Node, str]] = []
    if pictures:
        for cid in pictures:
            node = store.node(cid)
            if node is None:
                by_picture[cid] = {
                    "picture_id": cid,
                    "missing": True,
                    "media": None,
                }
                continue
            kind = "panel" if cid.startswith("panel_") else "frame"
            targets.append((node, kind))
    else:
        for node in store.nodes(prefix="frame_"):
            targets.append((node, "frame"))
        for node in store.nodes(prefix="panel_"):
            targets.append((node, "panel"))

    for node, kind in targets:
        pack = package_picture(store, node, picture_kind=kind, resolve=resolve)
        by_picture[node.cid] = pack
        if pack.get("missing") or not pack.get("media"):
            continue
        written += assemble_picture(store, pack, run=run_id)

    from storyatom.package.comic_page import assemble_comic_pages

    page_pack = assemble_comic_pages(store, run=run_id)
    written += int((page_pack.get("counts") or {}).get("nodes_written") or 0)

    return {
        "format": "storyatom.media_package.v1",
        "by_picture": by_picture,
        "by_page": page_pack.get("by_page") or {},
        "counts": {
            "pictures": len(by_picture),
            "nodes_written": written,
            "frames": sum(1 for n in store.nodes(prefix="frame_")),
            "panels": sum(1 for n in store.nodes(prefix="panel_")),
            "pages": sum(1 for n in store.nodes(prefix="page_")),
            "media": sum(1 for _ in store.nodes(prefix="media_")),
            "image": sum(1 for _ in store.nodes(prefix="image_")),
            "sound": sum(1 for _ in store.nodes(prefix="sound_")),
            "video": sum(1 for _ in store.nodes(prefix="video_")),
            "comic_page": sum(1 for n in store.nodes(prefix="comic_page_")),
            "speech_tag": sum(1 for n in store.nodes(prefix="spk_")),
        },
        "assembled": True,
    }


def assemble_picture(
    store: Store,
    pack: dict[str, Any],
    *,
    run: str = PACKAGE_RUN,
) -> int:
    """Write four nodes for one packaged picture. Returns nodes written (0–4)."""
    media = pack.get("media")
    if not isinstance(media, dict):
        return 0
    picture_id = str(pack.get("picture_id") or media.get("of") or "")
    scope = pack.get("scope")
    if scope is not None:
        scope = str(scope)

    image = media.get("image") or {}
    sound = media.get("sound") or {}
    video = media.get("video") or {}
    media_cid = str(media.get("cid") or f"media_{picture_id}")
    image_cid = str(image.get("cid") or f"image_{picture_id}")
    sound_cid = str(sound.get("cid") or f"sound_{picture_id}")
    video_cid = str(video.get("cid") or f"video_{picture_id}")

    n = 0
    # Leaves first so media hub can point at them even mid-write.
    n += _write(
        store,
        cid=image_cid,
        type="image",
        scope=scope,
        run=run,
        fields={
            "of": media_cid,
            "picture": picture_id,
            "kind": "image",
            **(image.get("fields") if isinstance(image.get("fields"), dict) else {}),
        },
    )
    n += _write(
        store,
        cid=sound_cid,
        type="sound",
        scope=scope,
        run=run,
        fields={
            "of": media_cid,
            "picture": picture_id,
            "kind": "sound",
            **(sound.get("fields") if isinstance(sound.get("fields"), dict) else {}),
        },
    )
    n += _write(
        store,
        cid=video_cid,
        type="video",
        scope=scope,
        run=run,
        fields={
            "of": media_cid,
            "picture": picture_id,
            "kind": "video",
            **(video.get("fields") if isinstance(video.get("fields"), dict) else {}),
            **_preserved_video_plans(store, video_cid),
        },
    )
    n += _write(
        store,
        cid=media_cid,
        type="media",
        scope=scope,
        run=run,
        fields={
            "of": picture_id,
            "picture": picture_id,
            "picture_kind": pack.get("picture_kind"),
            "image": image_cid,
            "sound": sound_cid,
            "video": video_cid,
            "other": media.get("other") or {},
        },
    )
    return n


def attach_media_index(store: Store) -> dict[str, Any]:
    """JSON side-index (same tree as assemble, without requiring a write)."""
    return package_all_media(store)


def _preserved_video_plans(store: Store, video_cid: str) -> dict[str, Any]:
    """Copy already-authored directing fields from the current video leaf.

    Assemble rebuilds motion/prompt routing from the picture. That rewrite
    must not erase clip/acting/motion plans agents already wrote.
    """
    existing = store.node(video_cid)
    if existing is None:
        return {}
    fields = dict(existing.fields or {})
    return {
        key: fields[key]
        for key in AUTHORED_VIDEO_PLAN_FIELDS
        if key in fields
    }


def _write(
    store: Store,
    *,
    cid: str,
    type: str,
    scope: str | None,
    run: str,
    fields: dict[str, Any],
) -> int:
    store.write_node(
        cid=cid,
        type=type,
        wave=PACKAGE_WAVE,
        authored_by=PACKAGE_AUTHOR,
        run=run,
        fields=fields,
        scope=scope,
        tags={
            "wave": PACKAGE_WAVE,
            "kind": "render",
            "authored_by": PACKAGE_AUTHOR,
        },
    )
    return 1


# --------------------------------------------------------------------------- #
# Internals
# --------------------------------------------------------------------------- #


def _pick(fields: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in keys:
        if key in fields and fields[key] not in (None, "", [], {}):
            out[key] = fields[key]
    return out


# --------------------------------------------------------------------------- #
# Clean generation leaves — tags + prose only (ready as a gen prompt)
# --------------------------------------------------------------------------- #


def _build_image_leaf(
    store: Store,
    picture: Node,
    fields: dict[str, Any],
    subjects: list[dict[str, Any]],
    surface_by: dict[str, Any],
    resolve: Any,
    *,
    picture_kind: str,
) -> dict[str, Any]:
    """Image leaf — gen prompt in the wave-6 field order a renderer needs.

    Sections (when present)::

        [cast] / [extra] / [crowd]
        register (aes) — aes_id + register prose
        composition
        focus
        position / staging — staging + mark (subject, placement, facing, looking)
        camera — shot, angle, view
        place — name · id · wrap · view · wrap_slice
        light / weather / palette_roles
        props

    No inherited_from, multi-place bearing essays, or prompt_order dumps.
    """
    cast_tags: list[str] = []
    extras: list[str] = []
    crowds: list[str] = []
    for subj in subjects:
        if not isinstance(subj, dict):
            continue
        cid = str(subj.get("cast_id") or "")
        if cid.startswith("cast_"):
            age_id = str(subj.get("age_id") or "")
            state_id = _state_id_for_cast(surface_by, cid)
            tag = cid
            if age_id:
                tag = f"{cid} at {age_id}"
            if state_id:
                tag = f"{tag} · {state_id}"
            cast_tags.append(tag)
        elif cid.startswith("xtr_"):
            extras.append(cid)
        elif cid.startswith("crd_"):
            crowds.append(cid)
        elif str(subj.get("raw") or "").startswith("xtr_"):
            extras.append(str(subj["raw"]).split()[0])
        elif str(subj.get("raw") or "").startswith("crd_"):
            crowds.append(str(subj["raw"]).split()[0])

    for raw in _presence_ids(
        fields.get("subjects"), fields.get("presence"),
        fields.get("extras"), fields.get("crowds"),
    ):
        if raw.startswith("xtr_") and raw not in extras:
            extras.append(raw)
        elif raw.startswith("crd_") and raw not in crowds:
            crowds.append(raw)
        elif raw.startswith("cast_") and not any(raw in t for t in cast_tags):
            cast_tags.append(raw)

    location = _first_place_id(fields)
    view_s = str(fields.get("view") or "").strip()
    place = _resolve_place(store, location, fields.get("view"), resolve)
    place_line = _place_line(place)

    register = _register_bits(store)
    composition_s = _resolve_prose(fields.get("composition"), resolve)
    focus_s = _resolve_prose(fields.get("focus"), resolve)
    staging_s = _staging_block(fields.get("position"), resolve)
    light_s = _light_field_line(fields.get("light"))
    weather_s = _weather_field_line(fields.get("weather"))
    living_world_s = _living_world_field_line(fields.get("living_world"))
    palette_s = _palette_prose(fields.get("palette_roles"))
    props = _prop_tags(fields.get("props"), resolve)

    camera: dict[str, str] = {}
    for key in ("shot", "angle", "view"):
        val = fields.get(key)
        if val not in (None, "", [], {}):
            camera[key] = str(val).strip()

    comic: list[str] = []
    for key in ("size", "shape", "gutter_jump", "sfx_lettering"):
        if fields.get(key) not in (None, "", [], {}):
            comic.append(f"{key}: {_one_line_str(fields.get(key))}")

    prompt = _format_image_prompt(
        cast=cast_tags,
        extras=extras,
        crowds=crowds,
        props=props,
        register=register,
        composition=composition_s,
        focus=focus_s,
        staging=staging_s,
        camera=camera,
        place_line=place_line,
        light=light_s,
        weather=weather_s,
        living_world=living_world_s,
        palette=palette_s,
        comic=comic,
    )

    out: dict[str, Any] = {
        "prompt": prompt,
        "cast": cast_tags,
        "extras": extras,
        "crowds": crowds,
        "props": props,
        "register": register,
        "composition": composition_s,
        "focus": focus_s,
        "staging": staging_s,
        "camera": camera,
        "place": place_line,
        "location": location,
        "view": view_s,
        "light": light_s,
        "weather": weather_s,
        "living_world": living_world_s,
        "palette_roles": palette_s,
    }
    if comic:
        out["comic"] = comic
    return out


def _build_sound_leaf(
    fields: dict[str, Any],
    subjects: list[dict[str, Any]],
    surface_by: dict[str, Any],
    speakers: list[dict[str, Any]],
    lines: list[dict[str, Any]],
    dialogue_ids: list[str],
    resolve: Any,
) -> dict[str, Any]:
    """Full sound package: ambience, effects, perspective, silence, dialogue/voice."""
    raw = fields.get("sound") if isinstance(fields.get("sound"), dict) else {}
    ambience = _resolve_prose(raw.get("ambience"), resolve) if raw else ""
    perspective = _resolve_prose(raw.get("perspective"), resolve) if raw else ""
    silence = _resolve_prose(raw.get("silence"), resolve) if raw else ""
    voice_treatment = _resolve_prose(raw.get("voice_treatment"), resolve) if raw else ""
    effects = _sound_effects(raw.get("effects") if raw else None, resolve)

    # Dialogue text lines for the mix
    dialogue_lines: list[str] = []
    for line in lines:
        if not isinstance(line, dict):
            continue
        if line.get("missing") and not line.get("text"):
            continue
        who = line.get("speaker_name") or line.get("speaker") or ""
        text = _one_line_str(line.get("text") or "")
        if not text:
            continue
        dialogue_lines.append(f"{who}: {text}" if who else text)

    # Voice cards (keep structured for TTS consumers)
    voice_cards: list[dict[str, Any]] = []
    for sp in speakers:
        if not isinstance(sp, dict):
            continue
        voice = sp.get("voice") if isinstance(sp.get("voice"), dict) else {}
        voice_cards.append(
            {
                "cast_id": sp.get("cast_id") or "",
                "name": sp.get("name") or "",
                "voice": {
                    k: voice[k]
                    for k in ("pitch", "timbre", "tone", "delivery")
                    if voice.get(k) not in (None, "", [], {})
                },
                "lines": [
                    _one_line_str(ln.get("text") or "")
                    for ln in (sp.get("lines") or [])
                    if isinstance(ln, dict) and ln.get("text")
                ],
            }
        )

    prompt = _format_sound_prompt(
        ambience=ambience,
        perspective=perspective,
        effects=effects,
        silence=silence,
        voice_treatment=voice_treatment,
        dialogue=dialogue_lines,
        speakers=voice_cards,
    )

    return {
        "prompt": prompt,
        "ambience": ambience,
        "perspective": perspective,
        "effects": effects,
        "silence": silence,
        "voice_treatment": voice_treatment,
        "dialogue": dialogue_lines if dialogue_lines else [],
        "dialogue_ids": dialogue_ids,
        "speakers": speakers,
        "lines": lines,
    }


def _build_video_leaf(
    store: Store,
    picture: Node,
    fields: dict[str, Any],
    subjects: list[dict[str, Any]],
    surface_by: dict[str, Any],
    chain: dict[str, Any],
    movements: list[dict[str, Any]],
    lines: list[dict[str, Any]],
    speakers: list[dict[str, Any]],
    sound_fields: dict[str, Any],
    resolve: Any,
) -> dict[str, Any]:
    """Video leaf: motion + composition + event + sound details + frame links."""
    cast_tags: list[str] = []
    extras: list[str] = []
    crowds: list[str] = []
    for subj in subjects:
        if not isinstance(subj, dict):
            continue
        cid = str(subj.get("cast_id") or "")
        if cid.startswith("cast_"):
            age_id = str(subj.get("age_id") or "")
            state_id = _state_id_for_cast(surface_by, cid)
            tag = f"{cid} at {age_id}" if age_id else cid
            if state_id:
                tag = f"{tag} · {state_id}"
            cast_tags.append(tag)
        elif cid.startswith("xtr_"):
            extras.append(cid)
        elif cid.startswith("crd_"):
            crowds.append(cid)

    for raw in _presence_ids(
        fields.get("subjects"), fields.get("presence"),
        fields.get("extras"), fields.get("crowds"),
    ):
        if raw.startswith("xtr_") and raw not in extras:
            extras.append(raw)
        elif raw.startswith("crd_") and raw not in crowds:
            crowds.append(raw)

    motion = fields.get("motion_phase")
    if motion in (None, "", "null", "None"):
        motion = ""
    if isinstance(motion, str) and resolve is not None and motion:
        motion = resolve(motion) or motion
    motion_s = _one_line_str(motion)

    event_desc = ""
    if isinstance(chain.get("evt_description"), str) and chain["evt_description"].strip():
        event_desc = _one_line_str(chain["evt_description"])
    # Full movement_action_agent output (structured) for video gen
    mov_structs: list[dict[str, Any]] = []
    mov_bits: list[str] = []
    for mov in movements:
        if not isinstance(mov, dict):
            continue
        cleaned = _movement_struct(mov)
        if cleaned:
            mov_structs.append(cleaned)
        line = _movement_one_line(cleaned or mov)
        if line:
            mov_bits.append(line)
    if resolve is not None and event_desc:
        event_desc = _one_line_str(resolve(event_desc) or event_desc)

    composition_s = _resolve_prose(fields.get("composition"), resolve)
    focus_s = _resolve_prose(fields.get("focus"), resolve)
    staging_s = _staging_block(fields.get("position"), resolve)
    # Authored picture environment; legacy light/weather remain readable.
    light_s = _light_field_line(fields.get("light"))
    weather_s = _weather_field_line(fields.get("weather"))
    living_world_s = _living_world_field_line(fields.get("living_world"))

    delivery_order = fields.get("delivery_order")
    evt_id = str(fields.get("evt_id") or fields.get("of") or chain.get("evt") or "")
    location = _first_place_id(fields)
    place = _resolve_place(store, location, fields.get("view"), resolve)
    place_line = _place_line(place) if (place.get("id") or place.get("name")) else location

    edges = _view_edges(fields.get("edges"), resolve)
    camera: dict[str, str] = {}
    for key in ("shot", "angle", "view"):
        if fields.get(key) not in (None, "", [], {}):
            camera[key] = str(fields.get(key)).strip()

    dialogue: list[str] = list(sound_fields.get("dialogue") or [])
    if not dialogue:
        for line in lines:
            if not isinstance(line, dict):
                continue
            if line.get("missing") and not line.get("text"):
                continue
            who = line.get("speaker_name") or line.get("speaker") or ""
            text = _one_line_str(line.get("text") or "")
            if text:
                dialogue.append(f"{who}: {text}" if who else text)

    sound_block = {
        "ambience": sound_fields.get("ambience") or "",
        "perspective": sound_fields.get("perspective") or "",
        "effects": sound_fields.get("effects") or [],
        "silence": sound_fields.get("silence") or "",
        "voice_treatment": sound_fields.get("voice_treatment") or "",
        "speakers": sound_fields.get("speakers") or [],
        "dialogue_ids": sound_fields.get("dialogue_ids") or [],
    }

    prompt = _format_video_prompt(
        cast=cast_tags,
        extras=extras,
        crowds=crowds,
        picture_id=picture.cid,
        delivery_order=delivery_order,
        evt_id=evt_id,
        event_desc=event_desc,
        motion=motion_s,
        movements=mov_bits,
        movement_structs=mov_structs,
        composition=composition_s,
        focus=focus_s,
        staging=staging_s,
        camera=camera,
        place_line=place_line,
        light=light_s,
        weather=weather_s,
        living_world=living_world_s,
        edges=edges,
        sound=sound_block,
        dialogue=dialogue,
    )

    out: dict[str, Any] = {
        "prompt": prompt,
        "cast": cast_tags,
        "extras": extras,
        "crowds": crowds,
        "picture_id": picture.cid,
        "delivery_order": delivery_order,
        "evt_id": evt_id,
        "event": event_desc,
        "motion": motion_s,
        "movements": mov_structs,
        "composition": composition_s,
        "focus": focus_s,
        "staging": staging_s,
        "camera": camera,
        "place": place_line,
        "light": light_s,
        "weather": weather_s,
        "living_world": living_world_s,
        "edges": edges,
        "sound": sound_block,
        "dialogue": dialogue,
    }
    # Video authoring owns the plan.  Packaging may add delivery fields to the
    # same leaf, but it must never erase the plan and silently downgrade the
    # canonical handoff to the legacy clip compiler.
    existing = store.node(f"video_{picture.cid}", scope=picture.scope)
    if existing is not None:
        authored = dict(existing.fields or {})
        for key in (
            "video_prompt",
            "video_prompt_plan",
            "video_extension_prompts",
            "video_clip_plan_v2",
            "video_acting_plan_v2",
            "video_motion_plan_v2",
        ):
            value = authored.get(key)
            if value not in (None, "", [], {}):
                out[key] = value
    return out


def _format_image_prompt(
    *,
    cast: list[str],
    extras: list[str],
    crowds: list[str],
    props: list[str],
    register: dict[str, Any],
    composition: str,
    focus: str,
    staging: str,
    camera: dict[str, str],
    place_line: str,
    light: str,
    weather: str,
    living_world: str,
    palette: str,
    comic: list[str],
) -> str:
    """Gen prompt: composition → focus → blocking first, then tags and rest."""
    lines: list[str] = []

    # 1 · composition  2 · focus  3 · blocking — lead the prompt for image models
    if composition:
        lines.append("composition")
        lines.append(composition)
    if focus:
        if lines:
            lines.append("")
        lines.append("focus")
        lines.append(focus)
    if staging:
        if lines:
            lines.append("")
        lines.append("position / staging")
        lines.append(staging)

    # Subjects / presence tags
    tag_lines: list[str] = []
    for tag in cast:
        tag_lines.append(f"[cast] {tag}")
    for tag in extras:
        tag_lines.append(f"[extra] {tag}")
    for tag in crowds:
        tag_lines.append(f"[crowd] {tag}")
    if tag_lines:
        if lines:
            lines.append("")
        lines.extend(tag_lines)

    if register:
        lines.append("")
        lines.append("register (aes)")
        if register.get("aes_id"):
            lines.append(f"aes_id={register['aes_id']}")
        reg = register.get("register") or register.get("look") or register.get("description")
        if reg:
            lines.append(f"register={_one_line_str(reg)}")
        restraint = register.get("restraint") or register.get("refusals") or register.get("refuses")
        if restraint:
            lines.append(f"restraint={_one_line_str(restraint)}")

    if camera:
        lines.append("")
        lines.append("camera")
        for key in ("shot", "angle", "view"):
            if camera.get(key):
                lines.append(f"{key}={camera[key]}")

    if place_line:
        lines.append("")
        lines.append("place")
        lines.append(place_line)

    if light:
        lines.append("")
        lines.append("light")
        lines.append(light)

    if weather:
        lines.append("")
        lines.append("weather")
        lines.append(weather)

    if living_world:
        lines.append("")
        lines.append("living environment")
        lines.append(living_world)

    if palette:
        lines.append("")
        lines.append("palette_roles")
        lines.append(palette)

    if props:
        lines.append("")
        lines.append("props")
        for tag in props:
            lines.append(tag)

    for bit in comic:
        lines.append(bit)

    return "\n".join(lines).strip()


def _format_sound_prompt(
    *,
    ambience: str,
    perspective: str,
    effects: list[str],
    silence: str,
    voice_treatment: str,
    dialogue: list[str],
    speakers: list[dict[str, Any]],
) -> str:
    lines: list[str] = []
    lines.append("sound")
    if ambience:
        lines.append(f"ambience {ambience}")
    if perspective:
        lines.append(f"perspective {perspective}")
    if effects:
        lines.append("effects")
        for fx in effects:
            lines.append(f"  {fx}")
    if silence:
        lines.append(f"silence {silence}")
    if voice_treatment:
        lines.append(f"voice_treatment {voice_treatment}")
    if dialogue:
        lines.append("dialogue")
        for line in dialogue:
            lines.append(f"  {line}")
    else:
        lines.append("dialogue (none)")
    if speakers:
        lines.append("speakers")
        for sp in speakers:
            name = sp.get("name") or sp.get("cast_id") or ""
            voice = sp.get("voice") or {}
            voice_bits = ", ".join(f"{k}={v}" for k, v in voice.items() if v)
            head = name
            if voice_bits:
                head = f"{name} ({voice_bits})" if name else voice_bits
            lines.append(f"  {head}")
            for ln in sp.get("lines") or []:
                if ln:
                    lines.append(f"    {ln}")
    return "\n".join(lines).strip()


def _format_video_prompt(
    *,
    cast: list[str],
    extras: list[str],
    crowds: list[str],
    picture_id: str,
    delivery_order: Any,
    evt_id: str,
    event_desc: str,
    motion: str,
    movements: list[str],
    movement_structs: list[dict[str, Any]] | None = None,
    composition: str,
    focus: str,
    staging: str,
    camera: dict[str, str],
    place_line: str,
    light: str = "",
    weather: str = "",
    living_world: str = "",
    edges: list[str],
    sound: dict[str, Any],
    dialogue: list[str],
) -> str:
    lines: list[str] = []
    for tag in cast:
        lines.append(f"[cast] {tag}")
    for tag in extras:
        lines.append(f"[extra] {tag}")
    for tag in crowds:
        lines.append(f"[crowd] {tag}")

    if picture_id:
        lines.append(f"[{picture_id}]")
    if delivery_order not in (None, "", [], {}):
        lines.append(f"delivery_order {delivery_order}")
    if evt_id:
        lines.append(f"evt_id {evt_id}")

    # Sound node details (sfx_agent → frame.sound → sound_ leaf)
    lines.append("")
    lines.append("sound")
    if sound.get("ambience"):
        lines.append(f"ambience {sound['ambience']}")
    if sound.get("perspective"):
        lines.append(f"perspective {sound['perspective']}")
    effects = sound.get("effects") or []
    if effects:
        lines.append("effects")
        for fx in effects:
            lines.append(f"  {fx}")
    if sound.get("silence"):
        lines.append(f"silence {sound['silence']}")
    if sound.get("voice_treatment"):
        lines.append(f"voice_treatment {sound['voice_treatment']}")
    if dialogue:
        lines.append("dialogue")
        for line in dialogue:
            lines.append(f"  {line}")
    else:
        lines.append("dialogue (none)")
    speakers = sound.get("speakers") or []
    if speakers:
        lines.append("speakers")
        for sp in speakers:
            if not isinstance(sp, dict):
                continue
            name = sp.get("name") or sp.get("cast_id") or ""
            voice = sp.get("voice") if isinstance(sp.get("voice"), dict) else {}
            voice_bits = ", ".join(f"{k}={v}" for k, v in voice.items() if v)
            head = name
            if voice_bits:
                head = f"{name} ({voice_bits})" if name else voice_bits
            if head:
                lines.append(f"  {head}")
            for ln in sp.get("lines") or []:
                if ln:
                    lines.append(f"    {_one_line_str(ln)}")

    if edges:
        lines.append("")
        lines.append("edges")
        for edge in edges:
            lines.append(edge)

    if event_desc:
        lines.append("")
        lines.append("event")
        lines.append(f"description {event_desc}")

    # motion_phase on the frame (sampled instant) + full mov_ agent output
    if motion:
        lines.append("")
        lines.append("motion")
        lines.append(motion)
    structs = movement_structs or []
    if structs:
        lines.append("")
        lines.append("movements")
        for mov in structs:
            lines.extend(_format_movement_block(mov, indent=""))
    elif movements:
        lines.append("")
        lines.append("movements")
        for m in movements:
            lines.append(m)

    if composition:
        lines.append("")
        lines.append("composition")
        lines.append(composition)
    if focus:
        lines.append("")
        lines.append("focus")
        lines.append(focus)
    if staging:
        lines.append("")
        lines.append("position / staging")
        lines.append(staging)
    if camera:
        lines.append("")
        lines.append("camera")
        for key in ("shot", "angle", "view"):
            if camera.get(key):
                lines.append(f"{key}={camera[key]}")
    if place_line:
        lines.append("")
        lines.append("place")
        lines.append(place_line)

    if living_world:
        lines.append("")
        lines.append("living environment")
        lines.append(living_world)

    # Legacy authored light/weather remain available on older graphs.
    if light or weather:
        lines.append("")
        lines.append("atmosphere")
        if light:
            lines.append(f"light {light}")
        if weather:
            lines.append(f"weather {weather}")

    return "\n".join(lines).strip()


def _sound_effects(value: Any, resolve: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for fx in value:
        if isinstance(fx, str) and fx.strip():
            out.append(_one_line_str(fx))
            continue
        if not isinstance(fx, dict):
            continue
        what = fx.get("what") or fx.get("description") or ""
        if resolve is not None and isinstance(what, str) and what:
            what = resolve(what) or what
        bits = []
        if what:
            bits.append(_one_line_str(what))
        if fx.get("weight"):
            bits.append(f"weight={_one_line_str(fx.get('weight'))}")
        if fx.get("source"):
            bits.append(f"source={_one_line_str(fx.get('source'))}")
        if bits:
            out.append("; ".join(bits))
    return out


def _view_edges(value: Any, resolve: Any) -> list[str]:
    """Frame edges[] (views) as to=…; type=…; view=… lines."""
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for edge in value:
        if not isinstance(edge, dict):
            continue
        bits: list[str] = []
        for key in ("to", "type", "view", "from"):
            val = edge.get(key)
            if val in (None, "", [], {}):
                continue
            text = str(val)
            if resolve is not None and key == "to" and text.startswith(("loc_", "subloc_")):
                named = resolve(text)
                if isinstance(named, str) and named:
                    text = f"{named} ({val})" if named != val else text
            bits.append(f"{key}={text}")
        if bits:
            out.append("; ".join(bits))
    return out


def _state_id_for_cast(surface_by: dict[str, Any], cast_id: str) -> str:
    surface = surface_by.get(cast_id) if isinstance(surface_by, dict) else None
    if not isinstance(surface, dict):
        return ""
    wardrobe = surface.get("wardrobe") or []
    if isinstance(wardrobe, list) and wardrobe:
        first = wardrobe[0]
        if isinstance(first, dict):
            return str(first.get("cid") or first.get("name") or "")
    return ""


def _register_bits(store: Store) -> dict[str, Any]:
    """Aesthetic register for the image prompt — look + restraint, not craft."""
    base = _base(store)
    node = base.node("aes_main")
    if node is None:
        nodes = list(base.nodes(prefix="aes_"))
        node = nodes[0] if nodes else None
    if node is None:
        return {}
    f = node.fields or {}
    out: dict[str, Any] = {"aes_id": node.cid}
    for key in ("register", "look", "description", "restraint", "refusals", "refuses"):
        if f.get(key) not in (None, "", [], {}):
            out[key] = f.get(key)
    if len(out) == 1:
        return {}
    return out


def _staging_block(position: Any, resolve: Any) -> str:
    """position/staging section: staging=…; mark=subject=…; placement=…; facing=…"""
    if position in (None, "", [], {}):
        return ""
    if isinstance(position, str):
        text = position.strip()
        if resolve is not None:
            text = resolve(text) or text
        return f"staging={_one_line_str(text)}"

    if not isinstance(position, dict):
        return _one_line_str(position)

    parts: list[str] = []
    staging = ""
    for key in ("staging", "position", "blocking", "description"):
        val = position.get(key)
        if isinstance(val, str) and val.strip():
            staging = val.strip()
            break
    if not staging:
        raw = position.get("positions")
        if isinstance(raw, list) and raw:
            staging = "; ".join(str(x) for x in raw if x)
    if staging:
        if resolve is not None:
            staging = resolve(staging) or staging
        parts.append(f"staging={_one_line_str(staging)}")

    reuse = position.get("reuse")
    if isinstance(reuse, dict):
        of = str(reuse.get("of") or reuse.get("frame") or "").strip()
        difference = str(reuse.get("difference") or "").strip()
        same = reuse.get("same")
        if of and difference:
            same_bit = f"; same={same}" if same not in (None, "") else ""
            parts.append(
                f"reuse=of {of}{same_bit}; difference={_one_line_str(difference)}"
            )

    marks = position.get("mark")
    if isinstance(marks, list):
        for m in marks:
            if not isinstance(m, dict):
                continue
            bits: list[str] = []
            # Gen-facing only — skip audit keys (mark/attested, from coords).
            for key in ("subject", "placement", "facing", "looking"):
                val = m.get(key)
                if val not in (None, "", [], {}):
                    bits.append(f"{key}={_one_line_str(val)}")
            if bits:
                parts.append("mark=" + "; ".join(bits))

    return " ".join(parts) if len(parts) == 1 else "; ".join(parts)


def _place_line(place: dict[str, Any]) -> str:
    """Lu Xian Pavilion · loc_pavilion · orbital · orb_240 · West service wall…"""
    if not place:
        return ""
    bits: list[str] = []
    if place.get("name"):
        bits.append(str(place["name"]))
    if place.get("id"):
        bits.append(str(place["id"]))
    if place.get("wrap_kind"):
        bits.append(str(place["wrap_kind"]))
    if place.get("view"):
        bits.append(str(place["view"]))
    if place.get("wrap_slice"):
        bits.append(_one_line_str(place["wrap_slice"]))
    return " · ".join(bits)


def _light_field_line(value: Any) -> str:
    """hour=…; light=…; shadow=…; mood=… — skip inherited_from / chunk."""
    if value in (None, "", [], {}):
        return ""
    if isinstance(value, str):
        return _one_line_str(value)
    if isinstance(value, dict):
        parts: list[str] = []
        for key in ("hour", "light", "shadow", "temperature", "air", "mood", "palette_shift"):
            val = value.get(key)
            if isinstance(val, str) and val.strip():
                parts.append(f"{key}={_one_line_str(val)}")
        return "; ".join(parts)
    return ""


def _weather_field_line(value: Any) -> str:
    """weather=… only — drop inherited_from."""
    if value in (None, "", [], {}):
        return ""
    if isinstance(value, str):
        return f"weather={_one_line_str(value)}"
    if isinstance(value, dict):
        val = value.get("weather")
        if isinstance(val, str) and val.strip():
            return f"weather={_one_line_str(val)}"
    return ""


def _living_world_field_line(value: Any) -> str:
    """Renderer prose plus exact xtr_/crd_ identities authored by Atmosphere."""
    if value in (None, "", [], {}):
        return ""
    if isinstance(value, str):
        return _one_line_str(value)
    if not isinstance(value, dict):
        return ""
    parts = [
        _one_line_str(value.get(key))
        for key in (
            "world_condition", "social_context", "population_density",
            "depth_balance", "relationship_to_foreground", "continuity",
        )
        if value.get(key) not in (None, "", [], {})
    ]
    for row in value.get("background_activity") or []:
        if not isinstance(row, dict):
            continue
        subjects = [
            cid for cid in _ids(row.get("subjects"))
            if cid.startswith(("xtr_", "crd_"))
        ]
        source = str(row.get("source") or "").strip()
        activity = str(row.get("activity") or "").strip()
        if not activity:
            continue
        actor = ", ".join(subjects) or source
        detail = "; ".join(
            _one_line_str(row.get(key))
            for key in (
                "depth", "area", "attention", "event_relation",
                "continuity", "prominence",
            )
            if row.get(key) not in (None, "", [], {})
        )
        sentence = f"{actor}: {activity}" if actor else activity
        parts.append(f"{sentence}; {detail}" if detail else sentence)
    return " | ".join(part for part in parts if part)


def _palette_prose(value: Any) -> str:
    if value in (None, "", [], {}):
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (list, tuple)):
        return "; ".join(str(x).strip() for x in value if x)
    return ""


def _prop_tags(value: Any, resolve: Any) -> list[str]:
    raw = value if isinstance(value, (list, tuple)) else ([value] if value else [])
    out: list[str] = []
    for item in raw:
        text = str(item).strip()
        if not text:
            continue
        if text.startswith("prop_"):
            name = ""
            if resolve is not None:
                named = resolve(text)
                name = named if isinstance(named, str) else ""
            out.append(name if name and name != text else text)
        else:
            out.append(text)
    return out


def _resolve_prose(value: Any, resolve: Any) -> str:
    if value in (None, "", [], {}):
        return ""
    if isinstance(value, str):
        text = value.strip()
        if resolve is not None and text:
            text = resolve(text) or text
        return _one_line_str(text)
    return _one_line_str(value)


def _one_line_str(value: Any) -> str:
    if value in (None, "", [], {}):
        return ""
    if isinstance(value, str):
        return " ".join(value.split())
    if isinstance(value, (list, tuple)):
        return "; ".join(_one_line_str(v) for v in value if v not in (None, "", [], {}))
    if isinstance(value, dict):
        parts = [
            f"{k}={_one_line_str(v)}"
            for k, v in value.items()
            if k not in ("inherited_from", "chunk", "bearings", "mark")
            and isinstance(v, str)
            and v.strip()
        ]
        return "; ".join(parts)
    return str(value).strip()


def _ids(value: Any) -> list[str]:
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if isinstance(item, str) and item.strip()]
    return []


def _presence_ids(*values: Any) -> list[str]:
    """Exact authored xtr_/crd_ ids across the accepted picture shapes."""
    out: list[str] = []

    def visit(value: Any) -> None:
        if isinstance(value, str):
            cid = value.strip().split()[0] if value.strip() else ""
            if cid.startswith(("xtr_", "crd_")) and cid not in out:
                out.append(cid)
            return
        if isinstance(value, dict):
            for key in ("xtr_id", "crd_id", "cast_id", "cid", "id"):
                if key in value:
                    visit(value.get(key))
            return
        if isinstance(value, (list, tuple)):
            for item in value:
                visit(item)

    for value in values:
        visit(value)
    return out


def _base(store: Store) -> Store:
    """Unwrap ScopedStore so shared dlg_/cast_ spine is always reachable."""
    return getattr(store, "base", store)


def _deliver_lines(store: Store, ids: list[str], resolve: Any) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    base = _base(store)
    for cid in ids:
        node = base.node(cid)
        if node is None:
            # Run may cite dlg_ ids never minted (empty extract) — keep the claim.
            lines.append({
                "id": cid,
                "missing": True,
                "text": "",
                "speaker": "",
                "speaker_name": "",
                "mode": "",
                "authored": cid.startswith("dlgx_"),
            })
            continue
        f = node.fields or {}
        delivered = resolve(cid) if resolve is not None else None
        text = delivered if isinstance(delivered, str) and delivered.strip() else (
            f.get("line") or f.get("text") or ""
        )
        speaker = str(f.get("speaker") or "")
        speaker_name = ""
        if speaker and resolve is not None:
            named = resolve(speaker)
            speaker_name = named if isinstance(named, str) else ""
        lines.append(
            {
                "id": cid,
                "speaker": speaker,
                "speaker_name": speaker_name,
                "text": text,
                "mode": f.get("mode"),
                "authored": cid.startswith("dlgx_"),
            }
        )
    return lines


def _speakers_container(
    store: Store,
    lines: list[dict[str, Any]],
    subjects_resolved: list[dict[str, Any]],
    resolve: Any,
) -> list[dict[str, Any]]:
    """speakers[]: cast vocal description + the lines they speak on this picture.

    Sound leaf maps dialogue through this container so TTS/mix gets voice baseline
    (pitch/timbre/tone/delivery) with each speaker, not bare text.
    """
    by_cast: dict[str, dict[str, Any]] = {}

    def ensure(cast_id: str) -> dict[str, Any]:
        if cast_id in by_cast:
            return by_cast[cast_id]
        card = _cast_voice_card(store, cast_id, resolve)
        by_cast[cast_id] = card
        return card

    for line in lines:
        speaker = str(line.get("speaker") or "")
        if speaker.startswith("cast_") or speaker.startswith("xtr_"):
            card = ensure(speaker)
            card.setdefault("lines", []).append({
                "id": line.get("id"),
                "text": line.get("text"),
                "mode": line.get("mode"),
                "authored": line.get("authored"),
            })
        elif line.get("id"):
            # Unknown speaker — still list the line under a placeholder
            key = f"unknown:{line.get('id')}"
            if key not in by_cast:
                by_cast[key] = {
                    "cast_id": "",
                    "name": line.get("speaker_name") or "UNKNOWN",
                    "voice": {},
                    "lines": [],
                    "missing_speaker": True,
                }
            by_cast[key]["lines"].append({
                "id": line.get("id"),
                "text": line.get("text"),
                "mode": line.get("mode"),
                "authored": line.get("authored"),
            })

    # Always include cast subjects as speaker cards (voice baseline available even
    # when dlg_ nodes are missing — common when frames cite dialogue ids not
    # present in the store). Silent subjects get empty lines[].
    for subj in subjects_resolved:
        cid = str(subj.get("cast_id") or "")
        if cid.startswith("cast_") or cid.startswith("xtr_"):
            ensure(cid)

    return list(by_cast.values())


def _cast_voice_card(store: Store, cast_id: str, resolve: Any) -> dict[str, Any]:
    base = _base(store)
    node = base.node(cast_id)
    f = (node.fields or {}) if node is not None else {}
    name = ""
    if resolve is not None:
        named = resolve(cast_id)
        name = named if isinstance(named, str) else ""
    if not name:
        name = str(f.get("name") or f.get("label") or cast_id)
    voice = {
        "pitch": f.get("pitch"),
        "timbre": f.get("timbre"),
        "tone": f.get("tone"),
        "delivery": f.get("delivery"),
    }
    # drop empties
    voice = {k: v for k, v in voice.items() if v not in (None, "", [], {})}
    return {
        "cast_id": cast_id,
        "name": name,
        "branch": f.get("branch") or "person",
        "voice": voice,
        "disposition": f.get("disposition"),
        "under_pressure": f.get("under_pressure"),
        "lines": [],
        "missing": node is None,
    }


def _resolve_subjects(store: Store, value: Any, resolve: Any) -> list[dict[str, Any]]:
    """subjects → body cards for image prompt (cast@age)."""
    from storyatom import canon

    base = _base(store)
    raw = value if isinstance(value, (list, tuple)) else ([value] if value else [])
    out: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, dict):
            cast_id = str(item.get("cast_id") or "")
            age_id = str(item.get("age_id") or "")
            state_id = str(item.get("state_id") or "")
            if not cast_id:
                continue
            card: dict[str, Any] = {
                "raw": dict(item),
                "cast_id": cast_id,
                "age_id": age_id,
                "state_id": state_id,
                "condition_state_ids": [
                    str(cid) for cid in (item.get("condition_state_ids") or [])
                    if str(cid or "")
                ],
            }
            cn = base.node(cast_id)
            cf = (cn.fields or {}) if cn else {}
            named = resolve(cast_id) if resolve else None
            card["name"] = named if isinstance(named, str) else (cf.get("name") or cast_id)
            card["genotype"] = cf.get("genotype")
            card["color"] = cf.get("color")
            card["branch"] = cf.get("branch") or "person"
            if age_id:
                an = base.node(age_id)
                af = (an.fields or {}) if an else {}
                card["age"] = {
                    "band": af.get("band"), "build": af.get("build"),
                    "height": af.get("height"), "face": af.get("face"),
                    "hair": af.get("hair"), "marks": af.get("marks"),
                }
            out.append(card)
            continue
        text = str(item).strip()
        if not text:
            continue
        cast_id = ""
        age_id = ""
        # Prefer cid scan so rehydrated or mixed strings still yield handles.
        for _, _, cid in canon.find_cids(text):
            if cid.startswith(("cast_", "xtr_", "crd_")) and not cast_id:
                cast_id = cid
            if cid.startswith("age_") and not age_id:
                age_id = cid
        if " at " in text and not (cast_id and age_id):
            left, _, right = text.partition(" at ")
            left, right = left.strip(), right.strip()
            if not cast_id and (left.startswith("cast_") or left.startswith("xtr_")):
                cast_id = left
            if not age_id and right.startswith("age_"):
                age_id = right
        if not cast_id and (text.startswith("cast_") or text.startswith("xtr_")):
            cast_id = text.split()[0]
        card: dict[str, Any] = {
            "raw": text,
            "cast_id": cast_id,
            "age_id": age_id,
        }
        if cast_id:
            cn = base.node(cast_id)
            cf = (cn.fields or {}) if cn else {}
            named = resolve(cast_id) if resolve else None
            card["name"] = named if isinstance(named, str) else (cf.get("name") or cast_id)
            card["genotype"] = cf.get("genotype")
            card["color"] = cf.get("color")
            card["branch"] = cf.get("branch") or "person"
        if age_id:
            an = base.node(age_id)
            af = (an.fields or {}) if an else {}
            card["age"] = {
                "band": af.get("band"),
                "build": af.get("build"),
                "height": af.get("height"),
                "face": af.get("face"),
                "hair": af.get("hair"),
                "marks": af.get("marks"),
            }
        out.append(card)
    return out


def _resolve_props(store: Store, value: Any, resolve: Any) -> list[dict[str, Any]]:
    base = _base(store)
    raw = value if isinstance(value, (list, tuple)) else ([value] if value else [])
    out: list[dict[str, Any]] = []
    for item in raw:
        text = str(item).strip()
        if not text:
            continue
        prop_id = text if text.startswith("prop_") else ""
        name = (resolve(prop_id) if prop_id and resolve else None) or text
        row: dict[str, Any] = {"raw": text, "prop_id": prop_id, "name": name}
        if prop_id:
            pn = base.node(prop_id)
            if pn is not None:
                row["description"] = (pn.fields or {}).get("description") or (pn.fields or {}).get("form")
        out.append(row)
    return out


def _first_place_id(fields: dict[str, Any]) -> str:
    loc = fields.get("location")
    if isinstance(loc, str) and loc.strip():
        return loc.strip()
    if isinstance(loc, dict):
        for key in ("cid", "id", "expression"):
            if isinstance(loc.get(key), str) and loc[key].strip():
                return loc[key].strip()
    return ""


def _resolve_place(
    store: Store, place_id: str, view: Any, resolve: Any
) -> dict[str, Any]:
    base = _base(store)
    out: dict[str, Any] = {"id": place_id or "", "name": "", "wrap_slice": ""}
    if not place_id:
        return out
    if place_id.startswith(("loc_", "subloc_")):
        node = base.node(place_id)
        if node is not None:
            f = node.fields or {}
            out["name"] = (resolve(place_id) if resolve else None) or f.get("name") or place_id
            out["description"] = f.get("description")
            out["facing"] = f.get("facing")
            # wrap slice for camera view
            if isinstance(view, str) and "_" in view:
                head, _, degrees = view.partition("_")
                wrap_key = {"orb": "orbital", "rad": "radial"}.get(head.lower())
                wrap = f.get(wrap_key) if wrap_key else None
                if isinstance(wrap, dict) and degrees in wrap:
                    out["wrap_slice"] = wrap[degrees]
                    out["wrap_kind"] = wrap_key
                    out["view"] = view
        else:
            out["name"] = place_id
    else:
        out["name"] = place_id
    return out


def _surface_for_casts(
    store: Store, picture: Node, cast_ids: list[str]
) -> dict[str, Any]:
    """Wardrobe/condition per cast on this picture (for image prompt).

    Only explicitly linked progress points may route a state here.  Looking for
    the first state anywhere in the project merely because its ``cast_id``
    matches would choose a story lane the picture never named.
    """
    from storyatom.package.surface import surface_for_chr

    base = _base(store)
    # Try chr ids from chain
    chain = _happening_chain(base, picture, "frame" if picture.cid.startswith("frame_") else "panel")
    chr_ids = list(chain.get("chr_events") or [])
    # Also try beat source_events
    beat_id = chain.get("beat")
    if beat_id:
        beat = base.node(str(beat_id))
        if beat is not None:
            for key in ("source_events", "events"):
                raw = (beat.fields or {}).get(key)
                if isinstance(raw, (list, tuple)):
                    for item in raw:
                        if isinstance(item, str) and item.startswith("chr_") and item not in chr_ids:
                            chr_ids.append(item)
    by_cast: dict[str, Any] = {}
    for cast_id in cast_ids:
        best = {"chr_id": None, "wardrobe": [], "conditions": [], "triggers": []}
        for chr_id in chr_ids:
            surface = surface_for_chr(base, chr_id, cast_id=cast_id)
            if surface.get("wardrobe") or surface.get("conditions"):
                best = surface
                break
        by_cast[cast_id] = best
    return by_cast


def _happening_chain(
    store: Store, picture: Node, picture_kind: str
) -> dict[str, Any]:
    """Spine chain under the picture: event → beat → scene (film) or panel → page.

    Also carries `chr_events` and `movements` from the beat (wave-5 bags), so
    package can join `mov_` (movement_action_agent) and atmosphere for video.
    """
    chain: dict[str, Any] = {"picture": picture.cid, "kind": picture_kind}
    fields = picture.fields or {}

    if picture_kind == "panel":
        chain["panel"] = picture.cid
        page_id = fields.get("page_id")
        if page_id:
            chain["page"] = page_id
        for key in ("source_events", "events", "chr_events"):
            raw = fields.get(key)
            if isinstance(raw, (list, tuple)):
                chain["chr_events"] = [
                    x for x in raw if isinstance(x, str) and x.startswith("chr_")
                ]
                break
        for key in ("movements", "mov_", "motion"):
            raw = fields.get(key)
            if isinstance(raw, (list, tuple)):
                movs = [x for x in raw if isinstance(x, str) and x.startswith("mov_")]
                if movs:
                    chain["movements"] = movs
                    break
        return chain

    evt_id = fields.get("evt_id") or fields.get("of")
    if isinstance(evt_id, str) and evt_id:
        chain["evt"] = evt_id
        evt = store.node(evt_id)
        if evt is not None:
            chain["evt_description"] = (evt.fields or {}).get("description")
            # A beat is reachable only through an exact authored field/edge.
            beat_id = _authored_parent(
                store, evt, field="beat_id", prefix="beat_"
            )
            if beat_id and str(beat_id).startswith("beat_"):
                chain["beat"] = beat_id
                beat = store.node(str(beat_id))
                if beat is not None:
                    bf = beat.fields or {}
                    chain["beat_intent"] = bf.get("intent")
                    scene_id = _authored_parent(
                        store, beat, field="scene_id", prefix="scene_"
                    )
                    if scene_id and str(scene_id).startswith("scene_"):
                        chain["scene"] = scene_id
                    # Wave-5 beat bags: source_events = chr_, movements = mov_
                    for key in ("source_events", "chr_events", "events"):
                        raw = bf.get(key)
                        if isinstance(raw, (list, tuple)):
                            chrs = [
                                x
                                for x in raw
                                if isinstance(x, str) and x.startswith("chr_")
                            ]
                            if chrs:
                                chain["chr_events"] = chrs
                                break
                    for key in ("movements", "mov_", "motion"):
                        raw = bf.get(key)
                        if isinstance(raw, (list, tuple)):
                            movs = [
                                x
                                for x in raw
                                if isinstance(x, str) and x.startswith("mov_")
                            ]
                            if movs:
                                chain["movements"] = movs
                                break
            # source chr on evt if present (prefer beat bag if already set)
            if not chain.get("chr_events"):
                for key in ("source_events", "chr_events", "events"):
                    raw = (evt.fields or {}).get(key)
                    if isinstance(raw, (list, tuple)):
                        chrs = [
                            x
                            for x in raw
                            if isinstance(x, str) and x.startswith("chr_")
                        ]
                        if chrs:
                            chain["chr_events"] = chrs
                            break
    return chain


def _authored_parent(
    store: Store,
    node: Node,
    *,
    field: str,
    prefix: str,
) -> str:
    """Return one agreeing agent-authored parent pointer, otherwise no answer.

    A field and a ``belongs_to`` edge are both authored graph facts. Packaging
    may dereference either, but it must not choose between conflicting facts or
    reconstruct a missing parent from the child's cid.
    """
    candidates: list[str] = []
    declared = (node.fields or {}).get(field)
    if declared not in (None, ""):
        if not isinstance(declared, str) or not declared.startswith(prefix):
            return ""
        candidates.append(declared)
    for edge in store.edges_from(node.cid):
        if edge.type != "belongs_to":
            continue
        if not edge.to_cid.startswith(prefix):
            return ""
        candidates.append(edge.to_cid)
    unique = list(dict.fromkeys(candidates))
    return unique[0] if len(unique) == 1 else ""


def _movements_for_chain(
    store: Store, chain: dict[str, Any], resolve: Any
) -> list[dict[str, Any]]:
    """Movements that cover any chr_/evt on the chain, or listed on the beat.

    Returns full movement_action_agent fields so video leaves and scene
    `video_prompt` can use action, performance, phases, kind, actors, path.
    """
    targets: set[str] = set()
    for key in ("evt", "beat", "scene"):
        if chain.get(key):
            targets.add(str(chain[key]))
    for cid in chain.get("chr_events") or ():
        if isinstance(cid, str):
            targets.add(cid)
    # Explicit mov_ ids bagged on the beat / panel
    named: set[str] = set()
    for cid in chain.get("movements") or ():
        if isinstance(cid, str) and cid.startswith("mov_"):
            named.add(cid)

    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for mov in store.nodes(prefix="mov_"):
        f = mov.fields or {}
        hits = mov.cid in named
        if not hits:
            for key in ("chr_events", "events", "of"):
                raw = f.get(key)
                if isinstance(raw, str) and raw in targets:
                    hits = True
                    break
                if isinstance(raw, (list, tuple)) and any(
                    isinstance(x, str) and x in targets for x in raw
                ):
                    hits = True
                    break
        if not hits or mov.cid in seen:
            continue
        seen.add(mov.cid)
        # Prefer description (physical order) as action when action field absent
        action = f.get("action")
        if action in (None, "", [], {}):
            action = f.get("description")
        found.append(
            {
                "cid": mov.cid,
                "action": rehydrate_value(action, resolve),
                "description": rehydrate_value(f.get("description"), resolve),
                "performance": rehydrate_value(f.get("performance"), resolve),
                "phases": rehydrate_value(f.get("phases"), resolve),
                "kind": f.get("kind"),
                "actors": f.get("actors") or [],
                "objects": f.get("objects") or [],
                "from": rehydrate_value(f.get("from"), resolve),
                "to": rehydrate_value(f.get("to"), resolve),
                "means": f.get("means"),
                "duration": rehydrate_value(f.get("duration"), resolve),
                "attested": f.get("attested"),
                "chr_events": f.get("chr_events") or f.get("events"),
            }
        )
    found.sort(key=lambda row: row["cid"])
    return found


def _movement_struct(mov: dict[str, Any]) -> dict[str, Any]:
    """Drop empty keys from a movement row for storage / prompt."""
    out: dict[str, Any] = {}
    for key in (
        "cid",
        "kind",
        "actors",
        "objects",
        "from",
        "to",
        "means",
        "duration",
        "action",
        "description",
        "performance",
        "phases",
        "attested",
        "chr_events",
    ):
        val = mov.get(key)
        if val in (None, "", [], {}):
            continue
        out[key] = val
    return out


def _movement_one_line(mov: dict[str, Any]) -> str:
    """Single-line summary of a mov_ for compact lists."""
    if not isinstance(mov, dict):
        return ""
    cid = mov.get("cid") or ""
    kind = mov.get("kind") or ""
    body = (
        mov.get("action")
        or mov.get("description")
        or mov.get("performance")
        or ""
    )
    body_s = _one_line_str(body)
    if not body_s and not cid:
        return ""
    head = cid
    if kind:
        head = f"{cid} kind={kind}" if cid else f"kind={kind}"
    return f"{head}: {body_s}" if body_s else head


def _format_movement_block(mov: dict[str, Any], *, indent: str = "") -> list[str]:
    """Multi-line mov_ block for video prompts (full agent output)."""
    if not isinstance(mov, dict):
        return []
    lines: list[str] = []
    cid = mov.get("cid") or "mov"
    kind = mov.get("kind") or ""
    head = f"{indent}{cid}"
    if kind:
        head = f"{head} kind={kind}"
    lines.append(head)
    for key in ("actors", "objects"):
        raw = mov.get(key)
        if isinstance(raw, (list, tuple)) and raw:
            lines.append(f"{indent}  {key}={','.join(str(x) for x in raw)}")
        elif isinstance(raw, str) and raw.strip():
            lines.append(f"{indent}  {key}={raw.strip()}")
    for key in ("from", "to", "means", "duration", "attested"):
        val = mov.get(key)
        if val not in (None, "", [], {}):
            lines.append(f"{indent}  {key}={_one_line_str(val)}")
    for key in ("description", "action", "performance"):
        val = mov.get(key)
        if val not in (None, "", [], {}):
            lines.append(f"{indent}  {key}={_one_line_str(val)}")
    phases = mov.get("phases")
    if isinstance(phases, dict) and phases:
        lines.append(f"{indent}  phases")
        for phase in ("anticipation", "execution", "aftermath"):
            pval = phases.get(phase)
            if pval not in (None, "", [], {}):
                lines.append(f"{indent}    {phase}={_one_line_str(pval)}")
        for phase, pval in phases.items():
            if phase in ("anticipation", "execution", "aftermath"):
                continue
            if pval not in (None, "", [], {}):
                lines.append(f"{indent}    {phase}={_one_line_str(pval)}")
    elif isinstance(phases, str) and phases.strip():
        lines.append(f"{indent}  phases={_one_line_str(phases)}")
    return lines


def _surface_for_panel(store: Store, panel: Node) -> dict[str, Any]:
    """Wardrobe walk for a panel via bagged source_events / events."""
    fields = panel.fields or {}
    for key in ("source_events", "events", "chr_events"):
        raw = fields.get(key)
        if isinstance(raw, (list, tuple)):
            for item in raw:
                if isinstance(item, str) and item.startswith("chr_"):
                    from storyatom.package.surface import surface_for_chr

                    return surface_for_chr(store, item)
    return {"chr_id": None, "wardrobe": [], "conditions": [], "triggers": []}
