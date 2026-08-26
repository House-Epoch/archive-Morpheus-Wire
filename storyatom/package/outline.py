"""Deterministic outline packet after wave 3.5.

Serializes authored strings in a fixed order. Never summarizes, infers, or
repairs. A missing edge target stays a gap with the id still visible.

`dlgx_` is the delivered line when it exists: a line whose `rewords` names a
`dlg_` replaces that extract in this packet. Remaining `dlg_` still appear.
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
    "OUTLINE_WAVE",
    "compile_outline",
    "render_outline_text",
    "write_outline",
]

FORMAT = "storyatom.outline_package.v1"
OUTLINE_WAVE = "3.5"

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
_CHR_KEYS = ("lane", "line", "grain", "lane_seq", "extent")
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
_PLACE_KEYS = ("name", "description", "scale")


def compile_outline(store: Any) -> dict[str, Any]:
    """Build the packet from the store. Read-only."""
    index = {node.cid: node for node in store.nodes()}
    events = sorted(
        (n for n in store.nodes(prefix="chr_") if n.cid.startswith("chr_")),
        key=lambda n: n.cid,
    )
    synopsis = [_record(n, _SYN_KEYS) for n in store.nodes(prefix="syn_")]
    arcs = [_record(n, _ARC_KEYS, extra=_progression(n)) for n in store.nodes(prefix="arc_")]
    packed = [_event(store, node, index) for node in events]
    payload = {
        "format": FORMAT,
        "wave": OUTLINE_WAVE,
        "synopsis": synopsis,
        "arcs": arcs,
        "events": packed,
    }
    payload["text"] = render_outline_text(payload)
    return payload


def write_outline(
    store: Any, out: Path, payload: dict[str, Any] | None = None,
) -> Path:
    """Write `graph/outline_package.json` atomically."""
    path = Path(out) / P.OUTLINE_PACKAGE
    path.parent.mkdir(parents=True, exist_ok=True)
    document = payload if payload is not None else compile_outline(store)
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


def render_outline_text(payload: dict[str, Any]) -> str:
    """Machine-parsable packet: `#kind\\tcid` then `key\\tvalue` lines."""
    lines: list[str] = []
    for row in payload.get("synopsis") or []:
        _block(lines, "synopsis", row)
    for row in payload.get("arcs") or []:
        _block(lines, "arc", row)
    for event in payload.get("events") or []:
        cid = str(event.get("cid") or "")
        lines.append(f"#event\t{cid}")
        _block(lines, "chr", event.get("chr") or {"cid": cid})
        for row in event.get("dialogue") or []:
            _block(lines, "dialogue", row)
        for row in event.get("motion") or []:
            _block(lines, "motion", row)
        for row in event.get("bodies") or []:
            _block(lines, "body", row)
        for row in event.get("props") or []:
            _block(lines, "prop", row)
        for row in event.get("places") or []:
            _block(lines, "place", row)
        for gap in event.get("gaps") or []:
            lines.append(f"#gap\t{gap.get('cid') or ''}")
            lines.append(f"what\t{gap.get('what') or ''}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _event(store: Any, node: Any, index: dict[str, Any]) -> dict[str, Any]:
    outgoing = list(store.edges_from(node.cid))
    incoming = list(store.edges_to(node.cid))
    gaps: list[dict[str, str]] = []

    dialogue = _dialogue(node, outgoing, incoming, index, gaps)
    motion = _collect(
        [e.from_cid for e in incoming if e.type == "performs_on"],
        index, _MOV_KEYS, gaps, "motion",
    )
    participant_ids = [
        e.to_cid for e in outgoing if e.type == "participates_in"
    ]
    if not participant_ids:
        participant_ids = [
            cid for cid in _as_cids(node.fields.get("participants"))
        ]

    casts = [cid for cid in participant_ids if cid.startswith("cast_")]
    extras = [
        cid for cid in participant_ids
        if cid.startswith(("xtr_", "crd_"))
    ]
    props = [cid for cid in participant_ids if cid.startswith("prop_")]
    places = [
        cid for cid in participant_ids
        if cid.startswith(("loc_", "subloc_"))
    ]
    states = [
        e.from_cid for e in incoming
        if e.type == "applies_over" and e.from_cid.startswith("state_")
    ]

    bodies: list[dict[str, Any]] = []
    for cid in casts:
        bodies.append(_lookup(cid, index, _CAST_KEYS, gaps, "cast"))
        age_cid = _age_for(cid, states, index)
        if age_cid:
            bodies.append(_lookup(age_cid, index, _AGE_KEYS, gaps, "age"))
    for cid in states:
        bodies.append(_lookup(cid, index, _STATE_KEYS, gaps, "state"))
    for cid in extras:
        kind = "xtr" if cid.startswith("xtr_") else "crd"
        bodies.append(_lookup(cid, index, ("label", "appearance", "branch"), gaps, kind))

    return {
        "cid": node.cid,
        "chr": _record(node, _CHR_KEYS),
        "dialogue": dialogue,
        "motion": motion,
        "bodies": [row for row in bodies if row],
        "props": _collect(props, index, _PROP_KEYS, gaps, "prop"),
        "places": _collect(places, index, _PLACE_KEYS, gaps, "place"),
        "gaps": gaps,
    }


def _dialogue(
    node: Any,
    outgoing: list[Any],
    incoming: list[Any],
    index: dict[str, Any],
    gaps: list[dict[str, str]],
) -> list[dict[str, Any]]:
    """Prefer `dlgx_` whenever it exists; `rewords` drops that `dlg_` here.

    The source `dlg_` stays in the store. This packet delivers the authored
    line. A leftover `dlg_` that no `dlgx_` rewords still appears after them.
    Overwrite is only the `rewords` pointer — never speaker matching.
    """
    tagged = _as_cids(node.fields.get("dialogue"))
    dlgx_ids = [
        e.from_cid for e in incoming
        if e.type == "belongs_to" and e.from_cid.startswith("dlgx_")
    ]
    dlgx_ids.extend(cid for cid in tagged if cid.startswith("dlgx_"))
    if not dlgx_ids:
        dlgx_ids = [
            cid for cid, other in index.items()
            if cid.startswith("dlgx_")
            and str((other.fields or {}).get("chr_id") or "") == node.cid
        ]
    dlg_ids = [
        e.to_cid
        for e in outgoing
        if e.type == "delivers" and e.to_cid.startswith(("spk_", "dlg_"))
    ]
    if not dlg_ids:
        dlg_ids = [cid for cid in tagged if cid.startswith(("spk_", "dlg_"))]

    dlgx_ids = _stable(dlgx_ids, key=lambda cid: _dlgx_order(cid, index))
    replaced: set[str] = set()
    rows: list[dict[str, Any]] = []
    for cid in dlgx_ids:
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

    for cid in _stable(dlg_ids):
        if cid in replaced:
            continue
        kind = "spk" if cid.startswith("spk_") else "dlg"
        rows.append(_lookup(cid, index, _DLG_KEYS, gaps, kind))
    return rows


def _age_for(cast_cid: str, state_cids: list[str], index: dict[str, Any]) -> str:
    """The age this event's covering state names, else the cast's primary age."""
    for cid in state_cids:
        node = index.get(cid)
        if node is None:
            continue
        fields = node.fields or {}
        if str(fields.get("cast_id") or "") != cast_cid:
            continue
        age = fields.get("age_id")
        if isinstance(age, str) and age.startswith("age_"):
            return age
    cast = index.get(cast_cid)
    if cast is None:
        return ""
    primary = (cast.fields or {}).get("primary_age_id")
    if isinstance(primary, str) and primary.startswith("age_"):
        return primary
    return ""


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
        gaps.append({"cid": cid, "what": f"{kind} edged here is not in the store"})
        return {"cid": cid, "kind": kind, "missing": True}
    row = _record(node, keys)
    row["kind"] = kind
    return row


def _record(
    node: Any, keys: tuple[str, ...], extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    fields = dict(node.fields or {})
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
    row: dict[str, Any] = {"cid": node.cid, "strings": strings}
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
    if isinstance(value, list) and all(isinstance(item, (str, int)) and not isinstance(item, bool) for item in value):
        return value
    return None


def _as_cids(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, (list, tuple)):
        return [item for item in value if isinstance(item, str) and item]
    return []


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


def _one_line(value: Any) -> str:
    """One record per line, with newlines escaped rather than interpolated.

    Callers must flatten before the f-string: Python 3.11 rejects a backslash
    inside an f-string expression, and the deploy runtime is 3.11.
    """
    return str(value).replace("\n", "\\n")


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
