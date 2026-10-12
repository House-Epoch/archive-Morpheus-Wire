"""Deterministic scripts packet after wave 7.

Spine is container then picture: each `scene_` / `page_` / `cut_` lists its
`frame_` (or `panel_`) in `delivery_order`. Beats and events stay in the store.

`dlgx_` is the delivered line when it exists. Never summarizes, infers, or
repairs. A missing target stays a gap with the id still visible.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from storyatom import canon
from storyatom.sandbox import paths as P

__all__ = [
    "FORMAT",
    "SCRIPTS_WAVE",
    "compile_scripts",
    "render_scripts_text",
    "write_scripts",
]

FORMAT = "storyatom.scripts_package.v1"
SCRIPTS_WAVE = "7"

_META = frozenset({
    "cid", "tags", "edges", "grain_check", "sweep_close",
    "warrant", "authored_from",
})
_SYN_KEYS = (
    "premise", "follows", "turns_on", "changes", "costs", "ends_on", "not_this",
)
_ARC_KEYS = (
    "cast_id", "from", "to", "shape", "cost", "visible",
)
_SCENE_KEYS = ("number", "title", "act_position", "location")
_PAGE_KEYS = (
    "number", "recto_verso", "tiling", "turn_hook", "turn_payoff", "spread",
)
_CUT_KEYS = ("movement", "order", "sells")
_FRAME_KEYS = (
    "delivery_order", "composition", "shot", "angle", "view", "focus",
    "palette_roles", "motion_phase", "evt_id", "container_id",
)
_PANEL_KEYS = (
    "delivery_order", "description", "size", "shape", "gutter_jump",
    "sfx_lettering", "motion_phase", "page_id",
)
_DLG_KEYS = ("speaker", "line", "mode", "tone", "delivery")
_DLGX_KEYS = ("speaker", "text", "mode", "delivery", "rewords")
_MOV_KEYS = (
    "kind", "description", "performance", "from", "to", "means", "attested",
)
_CAST_KEYS = (
    "name", "description", "station", "gender",
    "pitch", "timbre", "tone", "delivery",
)
_AGE_KEYS = ("band", "stage", "build", "height", "face", "hair", "marks")
_STATE_KEYS = ("name", "kind", "cast_id", "age_id", "dress_source", "condition", "cause")
_PROP_KEYS = ("name", "description", "function", "operation")
_MODE_KEYS = ("name", "description", "state")
_PLACE_KEYS = ("name", "description", "scale")
_XTR_KEYS = ("label", "appearance", "branch", "band", "build", "height", "face", "hair", "marks", "dress", "condition", "sex_mix", "age_mix")
_CONTAINERS = ("scene_", "page_", "cut_")
_PICTURES = ("frame_", "panel_")


def compile_scripts(store: Any) -> dict[str, Any]:
    """Build the packet from the store. Read-only."""
    index = {node.cid: node for node in store.nodes()}
    containers = _containers(store)
    assigned: set[str] = set()
    packed = []
    for node in containers:
        row = _container(store, node, index)
        packed.append(row)
        assigned.update(frame.get("cid") or "" for frame in row.get("frames") or [])
    orphans = [
        _picture(store, node, index)
        for node in _pictures(store)
        if node.cid not in assigned
    ]
    payload = {
        "format": FORMAT,
        "wave": SCRIPTS_WAVE,
        "synopsis": [_record(n, _SYN_KEYS) for n in store.nodes(prefix="syn_")],
        "arcs": [_record(n, _ARC_KEYS, extra=_progression(n)) for n in store.nodes(prefix="arc_")],
        "containers": packed,
        "orphans": orphans,
    }
    payload["text"] = render_scripts_text(payload)
    return payload


def write_scripts(
    store: Any, out: Path, payload: dict[str, Any] | None = None,
) -> Path:
    """Write `graph/scripts_package.json` atomically."""
    path = Path(out) / P.SCRIPTS_PACKAGE
    path.parent.mkdir(parents=True, exist_ok=True)
    document = payload if payload is not None else compile_scripts(store)
    text = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    staged: Path | None = None
    try:
        with NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.",
            suffix=".tmp", delete=False,
        ) as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
            staged = Path(handle.name)
        os.replace(staged, path)
        staged = None
    finally:
        if staged is not None:
            try:
                staged.unlink()
            except FileNotFoundError:
                pass
    return path


def render_scripts_text(payload: dict[str, Any]) -> str:
    """Machine-parsable packet: `#kind\\tcid` then `key\\tvalue` lines."""
    lines: list[str] = []
    for row in payload.get("synopsis") or []:
        _block(lines, "synopsis", row)
    for row in payload.get("arcs") or []:
        _block(lines, "arc", row)
    for container in payload.get("containers") or []:
        _block(lines, str(container.get("kind") or "scene"), container)
        for frame in container.get("frames") or []:
            _frame_text(lines, frame)
        for gap in container.get("gaps") or []:
            _gap(lines, gap)
    for frame in payload.get("orphans") or []:
        _gap(lines, {
            "cid": frame.get("cid") or "",
            "what": "picture has no belongs_to / container_id",
        })
        _frame_text(lines, frame)
    return "\n".join(lines).rstrip() + "\n"


def _one_line(value: Any) -> str:
    """One record per line, with newlines escaped rather than interpolated.

    Callers must flatten before the f-string: Python 3.11 rejects a backslash
    inside an f-string expression, and the deploy runtime is 3.11.
    """
    return str(value).replace("\n", "\\n")


def _frame_text(lines: list[str], frame: dict[str, Any]) -> None:
    kind = str(frame.get("kind") or "frame")
    _block(lines, kind, frame.get("picture") or {"cid": frame.get("cid")})
    for row in frame.get("dialogue") or []:
        _block(lines, "dialogue", row)
    for row in frame.get("motion") or []:
        _block(lines, "motion", row)
    if frame.get("staging"):
        staging = _one_line(frame["staging"])
        lines.append("#staging")
        lines.append(f"staging\t{staging}")
        lines.append("")
    for row in frame.get("marks") or []:
        _block(lines, "mark", row)
    if frame.get("bearing"):
        _object_block(lines, "bearing", frame["bearing"])
    for row in frame.get("bodies") or []:
        _block(lines, "body", row)
    for row in frame.get("extras") or []:
        _block(lines, "extra", row)
    for row in frame.get("props") or []:
        _block(lines, "prop", row)
    for row in frame.get("places") or []:
        _block(lines, "place", row)
    if frame.get("light"):
        _object_block(lines, "light", frame["light"])
    if frame.get("weather"):
        _object_block(lines, "weather", frame["weather"])
    if frame.get("sound"):
        _object_block(lines, "sound", frame["sound"])
    for gap in frame.get("gaps") or []:
        _gap(lines, gap)


def _container(store: Any, node: Any, index: dict[str, Any]) -> dict[str, Any]:
    gaps: list[dict[str, str]] = []
    prefix = _prefix(node.cid)
    keys = {"scene_": _SCENE_KEYS, "page_": _PAGE_KEYS, "cut_": _CUT_KEYS}[prefix]
    frames = _frames_of(store, node, index)
    if not frames:
        gaps.append({"cid": node.cid, "what": "container has no pictures"})
    return {
        "cid": node.cid,
        "kind": prefix.rstrip("_"),
        "strings": _record(node, keys)["strings"],
        "frames": [_picture(store, picture, index) for picture in frames],
        "gaps": gaps,
    }


def _picture(store: Any, node: Any, index: dict[str, Any]) -> dict[str, Any]:
    outgoing = list(store.edges_from(node.cid))
    gaps: list[dict[str, str]] = []
    fields = dict(node.fields or {})
    kind = "panel" if node.cid.startswith("panel_") else "frame"
    keys = _PANEL_KEYS if kind == "panel" else _FRAME_KEYS
    picture = _record(node, keys)
    picture["kind"] = kind

    dialogue = _dialogue(node, outgoing, index, gaps)
    motion_ids = [
        e.to_cid for e in outgoing
        if e.type == "cites" and e.to_cid.startswith("mov_")
    ]
    if not motion_ids:
        motion_ids = _ids_in(fields.get("motion_phase"), "mov_")
    motion = _collect(motion_ids, index, _MOV_KEYS, gaps, "motion")
    if fields.get("motion_phase"):
        for row in motion:
            row.setdefault("strings", {})["phase"] = str(fields["motion_phase"])

    bodies, extras, props = _bindings(fields, index, gaps)
    places = _places(node, outgoing, index, gaps)
    position = fields.get("position") if isinstance(fields.get("position"), dict) else {}
    marks = [_mark(row) for row in position.get("mark") or [] if isinstance(row, dict)]
    return {
        "cid": node.cid,
        "kind": kind,
        "picture": picture,
        "dialogue": dialogue,
        "motion": motion,
        "staging": position.get("staging") if isinstance(position.get("staging"), str) else "",
        "marks": marks,
        "bearing": _plain(fields.get("bearing")),
        "bodies": bodies,
        "extras": extras,
        "props": props,
        "places": places,
        "light": _plain(fields.get("light")),
        "weather": _plain(fields.get("weather")),
        "sound": _plain(fields.get("sound")),
        "gaps": gaps,
    }


def _bindings(
    fields: dict[str, Any],
    index: dict[str, Any],
    gaps: list[dict[str, str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    bodies: list[dict[str, Any]] = []
    for row in fields.get("cast_age_state") or []:
        if not isinstance(row, dict):
            continue
        cast_id = row.get("cast_id") if isinstance(row.get("cast_id"), str) else ""
        age_id = row.get("age_id") if isinstance(row.get("age_id"), str) else ""
        state_id = row.get("state_id") if isinstance(row.get("state_id"), str) else ""
        if cast_id:
            bodies.append(_lookup(cast_id, index, _CAST_KEYS, gaps, "cast"))
        if age_id:
            bodies.append(_lookup(age_id, index, _AGE_KEYS, gaps, "age"))
        if state_id:
            bodies.append(_lookup(state_id, index, _STATE_KEYS, gaps, "state"))
        for extra in row.get("condition_state_ids") or []:
            if isinstance(extra, str) and extra.startswith("state_"):
                bodies.append(_lookup(extra, index, _STATE_KEYS, gaps, "state"))
    extras = _collect(
        [cid for cid in _as_cids(fields.get("presence")) if cid.startswith(("xtr_", "crd_"))],
        index, _XTR_KEYS, gaps, "extra",
    )
    props: list[dict[str, Any]] = []
    for row in fields.get("prop_state") or []:
        if not isinstance(row, dict):
            continue
        prop_id = row.get("prop_id") if isinstance(row.get("prop_id"), str) else ""
        mode_id = row.get("mode_id") if isinstance(row.get("mode_id"), str) else ""
        if prop_id:
            props.append(_lookup(prop_id, index, _PROP_KEYS, gaps, "prop"))
        if mode_id:
            props.append(_lookup(mode_id, index, _MODE_KEYS, gaps, "mode"))
    return bodies, extras, props


def _places(
    node: Any,
    outgoing: list[Any],
    index: dict[str, Any],
    gaps: list[dict[str, str]],
) -> list[dict[str, Any]]:
    ids = [
        e.to_cid for e in outgoing
        if e.type == "views" and e.to_cid.startswith(("loc_", "subloc_"))
    ]
    if not ids:
        location = (node.fields or {}).get("location")
        if isinstance(location, str) and location.startswith(("loc_", "subloc_")):
            ids = [location]
    return _collect(ids, index, _PLACE_KEYS, gaps, "place")


def _dialogue(
    node: Any,
    outgoing: list[Any],
    index: dict[str, Any],
    gaps: list[dict[str, str]],
) -> list[dict[str, Any]]:
    tagged = _dialogue_ids(node.fields.get("dialogue"))
    delivered = [
        e.to_cid for e in outgoing
        if e.type == "delivers" and e.to_cid.startswith(("spk_", "dlg_", "dlgx_"))
    ]
    ids = _stable(delivered or tagged)
    dlgx_ids = [cid for cid in ids if cid.startswith("dlgx_")]
    speech_ids = [cid for cid in ids if cid.startswith(("spk_", "dlg_"))]
    if not dlgx_ids:
        dlgx_ids = [cid for cid in tagged if cid.startswith("dlgx_")]
    if not speech_ids:
        speech_ids = [cid for cid in tagged if cid.startswith(("spk_", "dlg_"))]

    replaced: set[str] = set()
    rows: list[dict[str, Any]] = []
    for cid in _stable(dlgx_ids, key=lambda item: _dlgx_order(item, index)):
        other = index.get(cid)
        rewords = ""
        if other is not None:
            value = (other.fields or {}).get("rewords")
            rewords = value if isinstance(value, str) else ""
            if rewords.startswith(("spk_", "dlg_")):
                replaced.add(rewords)
        row = _lookup(cid, index, _DLGX_KEYS, gaps, "dlgx")
        if rewords:
            row["replaces"] = rewords
        rows.append(row)
    for cid in _stable(speech_ids):
        if cid in replaced:
            continue
        kind = "spk" if cid.startswith("spk_") else "dlg"
        rows.append(_lookup(cid, index, _DLG_KEYS, gaps, kind))
    return rows


def _frames_of(store: Any, container: Any, index: dict[str, Any]) -> list[Any]:
    incoming = [
        e.from_cid for e in store.edges_to(container.cid)
        if e.type == "belongs_to" and e.from_cid.startswith(_PICTURES)
    ]
    if not incoming:
        incoming = [
            node.cid for node in _pictures(store)
            if str((node.fields or {}).get("container_id") or "") == container.cid
            or str((node.fields or {}).get("page_id") or "") == container.cid
        ]
    pictures = [index[cid] for cid in _stable(incoming) if cid in index]
    return sorted(pictures, key=_picture_order)


def _containers(store: Any) -> list[Any]:
    rows: list[Any] = []
    for prefix in _CONTAINERS:
        rows.extend(
            n for n in store.nodes(prefix=prefix) if n.cid.startswith(prefix)
        )
    return sorted(rows, key=_container_order)


def _pictures(store: Any) -> list[Any]:
    rows: list[Any] = []
    for prefix in _PICTURES:
        rows.extend(n for n in store.nodes(prefix=prefix) if n.cid.startswith(prefix))
    return rows


def _container_order(node: Any) -> tuple[int, int, str]:
    fields = node.fields or {}
    number = fields.get("number")
    if number is None:
        number = fields.get("order")
    if number is None:
        number = fields.get("delivery_order")
    rank = number if isinstance(number, int) and not isinstance(number, bool) else 10**9
    return (_CONTAINERS.index(_prefix(node.cid)) if _prefix(node.cid) in _CONTAINERS else 9, rank, node.cid)


def _picture_order(node: Any) -> tuple[int, str]:
    value = (getattr(node, "fields", None) or {}).get("delivery_order")
    order = value if isinstance(value, int) and not isinstance(value, bool) else 10**9
    return (order, getattr(node, "cid", ""))


def _mark(row: dict[str, Any]) -> dict[str, Any]:
    strings = {
        key: str(row[key])
        for key in ("subject", "placement", "facing", "looking", "mark", "from")
        if isinstance(row.get(key), str)
    }
    return {"cid": str(row.get("subject") or ""), "kind": "mark", "strings": strings}


def _plain(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    out: dict[str, Any] = {}
    for key, item in value.items():
        text = _stringify(item)
        if text is not None:
            out[key] = text
            continue
        if isinstance(item, list):
            rows = []
            for entry in item:
                if isinstance(entry, dict):
                    rows.append({
                        name: str(entry[name])
                        for name in entry
                        if isinstance(entry[name], (str, int)) and not isinstance(entry[name], bool)
                    })
                elif isinstance(entry, str):
                    rows.append(entry)
            if rows:
                out[key] = rows
        elif isinstance(item, dict):
            nested = {
                name: str(item[name])
                for name in item
                if isinstance(item[name], (str, int)) and not isinstance(item[name], bool)
            }
            if nested:
                out[key] = nested
    return out


def _collect(
    cids: list[str],
    index: dict[str, Any],
    keys: tuple[str, ...],
    gaps: list[dict[str, str]],
    kind: str,
) -> list[dict[str, Any]]:
    return [_lookup(cid, index, keys, gaps, kind) for cid in _stable(cids)]


def _lookup(
    cid: str,
    index: dict[str, Any],
    keys: tuple[str, ...],
    gaps: list[dict[str, str]],
    kind: str,
) -> dict[str, Any]:
    node = index.get(cid)
    if node is None:
        gaps.append({"cid": cid, "what": f"{kind} named here is not in the store"})
        return {"cid": cid, "kind": kind, "missing": True}
    row = _record(node, keys)
    row["kind"] = kind
    return row


def _record(
    node: Any, keys: tuple[str, ...], extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    fields = dict(getattr(node, "fields", None) or {})
    strings: dict[str, Any] = {}
    for key in keys:
        if key in _META or canon.is_audit_field(key):
            continue
        if key not in fields:
            continue
        value = _stringify(fields[key])
        if value is not None:
            strings[key] = value
    wardrobe = fields.get("wardrobe")
    if isinstance(wardrobe, dict):
        for key, value in wardrobe.items():
            text = _stringify(value)
            if text is not None:
                strings[f"wardrobe.{key}"] = text
    row: dict[str, Any] = {"cid": getattr(node, "cid", ""), "strings": strings}
    if extra:
        row.update(extra)
    return row


def _progression(node: Any) -> dict[str, Any]:
    value = (node.fields or {}).get("progression")
    if not isinstance(value, list):
        return {}
    phases: list[dict[str, str]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        phase = {
            key: str(item[key])
            for key in ("from_chr", "to_chr", "text")
            if isinstance(item.get(key), str)
        }
        if phase:
            phases.append(phase)
    return {"progression": phases} if phases else {}


def _stringify(value: Any) -> Any:
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, list) and all(
        isinstance(item, (str, int)) and not isinstance(item, bool) for item in value
    ):
        return value
    return None


def _as_cids(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, (list, tuple)):
        out: list[str] = []
        for item in value:
            if isinstance(item, str) and item:
                out.append(item)
            elif isinstance(item, dict):
                cid = item.get("id") or item.get("cid") or item.get("xtr_id") or item.get("crd_id")
                if isinstance(cid, str) and cid:
                    out.append(cid)
        return out
    return []


def _dialogue_ids(value: Any) -> list[str]:
    return [
        cid for cid in _as_cids(value)
        if cid.startswith(("spk_", "dlg_", "dlgx_"))
    ]


def _ids_in(value: Any, prefix: str) -> list[str]:
    if not isinstance(value, str):
        return []
    return [cid for _, _, cid in canon.find_cids(value) if cid.startswith(prefix)]


def _stable(cids: list[str], key=None) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    ordered = sorted(cids, key=key) if key is not None else cids
    for cid in ordered:
        if cid in seen:
            continue
        seen.add(cid)
        out.append(cid)
    return out


def _dlgx_order(cid: str, index: dict[str, Any]) -> tuple[int, int, str]:
    node = index.get(cid)
    fields = (node.fields or {}) if node is not None else {}
    exchange = fields.get("exchange")
    seq = fields.get("seq")
    return (
        exchange if isinstance(exchange, int) and not isinstance(exchange, bool) else 10**9,
        seq if isinstance(seq, int) and not isinstance(seq, bool) else 10**9,
        cid,
    )


def _prefix(cid: str) -> str:
    ns = canon.namespace_for(cid)
    return ns.prefix if ns is not None else ""


def _block(lines: list[str], kind: str, row: dict[str, Any]) -> None:
    cid = str(row.get("cid") or "")
    header = f"#{kind}\t{cid}"
    if row.get("replaces"):
        header += f"\treplaces={row['replaces']}"
    if row.get("missing"):
        header += "\tmissing=true"
    lines.append(header)
    strings = row.get("strings") or {}
    for key, value in strings.items():
        if isinstance(value, list):
            text = " | ".join(str(item) for item in value)
        else:
            text = _one_line(value)
        lines.append(f"{key}\t{text}")
    for phase in row.get("progression") or []:
        phase_text = _one_line(phase.get("text") or "")
        lines.append(
            "phase\t"
            f"{phase.get('from_chr', '')}..{phase.get('to_chr', '')}\t"
            f"{phase_text}"
        )
    lines.append("")


def _object_block(lines: list[str], kind: str, value: dict[str, Any]) -> None:
    lines.append(f"#{kind}")
    for key, item in value.items():
        if isinstance(item, list):
            if all(isinstance(entry, str) for entry in item):
                lines.append(f"{key}\t{' | '.join(item)}")
            else:
                for entry in item:
                    if isinstance(entry, dict):
                        text = " ".join(f"{name}={entry[name]}" for name in entry)
                        lines.append(f"{key}\t{text}")
                    else:
                        lines.append(f"{key}\t{entry}")
        elif isinstance(item, dict):
            text = " ".join(f"{name}={item[name]}" for name in item)
            lines.append(f"{key}\t{text}")
        else:
            text = _one_line(item)
            lines.append(f"{key}\t{text}")
    lines.append("")


def _gap(lines: list[str], gap: dict[str, str]) -> None:
    lines.append(f"#gap\t{gap.get('cid') or ''}")
    lines.append(f"what\t{gap.get('what') or ''}")
    lines.append("")
