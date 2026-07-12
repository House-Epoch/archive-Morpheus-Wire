"""Ultra-compact WorldForm / ActForm dialect — unique short tokens.

Canonical plan remains source of truth. Micro strings are a replaceable
rendering optimized for LLM *output* token count.

World packs (scene alias):
  t tea | a apartment | u suburb | c city | q lantern | f farm | k kitchen | o office

Act magic:
  !a  or  !a1  or  !ma1   (all accepted)

Actor posture tokens (unique, 1 char):
  i sitting | n standing | e leaning | w walking | r running | c crouching

Interaction type tokens (unique, 1 char) — always first after ~:
  s sit | k lean | t talk | f face | g argue | v follow (trail)

Relation micro-forms (preferred):
  ~s:h:T          host sits on tea_table (default seat socket)
  ~s:h:T:seat     explicit socket
  ~t:h:g          host talks to guest (mutual face)

Actor micro (defaults: standing, azure, m):
  &h@T:w          host at tea_table west
  &h@T:w(i,j)     sitting jade
  &h@T:w(i)       sitting only

Camera:
  ^f>g            focus on guest
  ^g              global
"""

from __future__ import annotations

from typing import Any, Optional

# Unique 1-char tokens — never overload across the same namespace.
POSTURE_TOKEN: dict[str, str] = {
    "i": "sitting",
    "n": "standing",
    "e": "leaning",
    "w": "walking",
    "r": "running",
    "c": "crouching",
    "k": "kneeling",
    "y": "lying",
}
POSTURE_TO_TOKEN: dict[str, str] = {v: k for k, v in POSTURE_TOKEN.items()}

# Unique interaction tokens
INTERACT_TOKEN: dict[str, str] = {
    "s": "sit",
    "k": "lean",
    "t": "talk",
    "f": "face",
    "g": "argue",
    "v": "follow",
}
INTERACT_TO_TOKEN: dict[str, str] = {v: k for k, v in INTERACT_TOKEN.items()}

# Optional color 1-char (unique within color space)
COLOR_TOKEN: dict[str, str] = {
    "a": "azure",
    "v": "vermilion",
    "j": "jade",
    "m": "amber",  # m for amber (gold) — size uses full 'm' only in 3-arg form
    "p": "violet",
    "s": "slate",
    "r": "rose",
    "t": "teal",
}
COLOR_TO_TOKEN: dict[str, str] = {v: k for k, v in COLOR_TOKEN.items()}

SIZE_TOKEN: dict[str, str] = {
    "x": "xs", "s": "s", "m": "m", "l": "l", "z": "xl",
}
SIZE_TO_TOKEN: dict[str, str] = {
    "xs": "x", "s": "s", "m": "m", "l": "l", "xl": "z",
}

# Preferred single-char pack aliases (scene family) — registered in catalog too
PACK_MICRO: dict[str, str] = {
    "t": "tea",
    "a": "apartment",
    "u": "suburb",
    "c": "city",
    "q": "lantern",
    "f": "farm",
    "k": "kitchen",
    "o": "office",
    "b": "bathroom",
    "h": "hallway",
}

# Act-anchor micro tokens → structure ids (unique within anchor space).
# Prefer shortest that stays collision-free across common room kits.
ANCHOR_MICRO: dict[str, str] = {
    "tt": "tea_table",
    "ts": "tea_set",
    "hs": "host_seat",
    "gs": "guest_seat",
    "ss": "side_seat",
    "tm": "tatami",
    "dk": "desk",
    "lg": "lounge",
    "bd": "bed",
    "ct": "counter",
    "bc": "bookcase",
    "fc": "file_cab",
    "sh": "tea_shelf",
    "lp": "lantern",
    "pl": "bonsai",
}


def expand_posture(tok: str) -> str:
    t = (tok or "").strip().lower()
    if t in POSTURE_TOKEN:
        return POSTURE_TOKEN[t]
    return t  # allow full word


def expand_interact(tok: str) -> str:
    t = (tok or "").strip().lower()
    if t in INTERACT_TOKEN:
        return INTERACT_TOKEN[t]
    return t


def expand_color(tok: str) -> str:
    t = (tok or "").strip().lower()
    if t in COLOR_TOKEN:
        return COLOR_TOKEN[t]
    return t


def expand_size(tok: str) -> str:
    t = (tok or "").strip().lower()
    if t in SIZE_TOKEN:
        return SIZE_TOKEN[t]
    return t


def expand_anchor(ref: str, known: Optional[set[str]] = None) -> str:
    """Expand act-anchor micro token (e.g. ``tt`` → ``tea_table``).

    If ``known`` is provided, prefer an expansion that exists in the construct.
    Exact matches always win.
    """
    r = (ref or "").strip()
    if not r:
        return r
    if known is not None and r in known:
        return r
    expanded = ANCHOR_MICRO.get(r.lower(), r)
    if known is not None and expanded != r and expanded not in known:
        # leave as-is if expansion not present (later validation may fail)
        return r
    return expanded


def expand_place_at(at: str, known: Optional[set[str]] = None) -> str:
    """Expand structure micro in ``ref``, ``ref:side``, or ``ref:side:offset``."""
    if not at:
        return at
    if ":" not in at:
        return expand_anchor(at, known)
    parts = at.split(":")
    parts[0] = expand_anchor(parts[0], known)
    return ":".join(parts)


def parse_relation_micro(statement: str) -> Optional[dict[str, str]]:
    """Parse ``~s:h:tt`` or ``~s:h:tt:seat`` or legacy ``~h:sit:tea_table``.

    Preferred: type-token first (unique).
    Legacy: from:type:to still accepted.
    """
    if not statement.startswith("~"):
        return None
    body = statement[1:]
    parts = [p for p in body.split(":") if p != ""]
    if len(parts) < 2:
        return None
    # Preferred: ~TYPE:FROM:TO[:SOCKET]
    if parts[0] in INTERACT_TOKEN or parts[0] in INTERACT_TO_TOKEN:
        typ = expand_interact(parts[0])
        if len(parts) < 3:
            return None
        rel = {
            "type": typ,
            "from": parts[1],
            "to": expand_anchor(parts[2]),
        }
        if len(parts) >= 4:
            rel["socket"] = parts[3]
        return rel
    # Legacy: ~FROM:TYPE:TO[:SOCKET]
    if len(parts) >= 3:
        typ = expand_interact(parts[1])
        rel = {
            "type": typ,
            "from": parts[0],
            "to": expand_anchor(parts[2]),
        }
        if len(parts) >= 4:
            rel["socket"] = parts[3]
        return rel
    return None


# reverse anchor map for compress
ANCHOR_TO_TOKEN: dict[str, str] = {v: k for k, v in ANCHOR_MICRO.items()}


def compress_anchor(ref: str) -> str:
    r = (ref or "").strip()
    return ANCHOR_TO_TOKEN.get(r, r)


def compress_relation(rel: dict[str, Any]) -> str:
    """Emit preferred micro relation ``~s:h:tt``."""
    typ = str(rel.get("type") or "")
    tok = INTERACT_TO_TOKEN.get(typ, typ[:1] if typ else "?")
    src = str(rel.get("from") or "")
    dst = compress_anchor(str(rel.get("to") or ""))
    sock = rel.get("socket")
    # drop default seat socket for sit
    if typ == "sit" and (not sock or sock == "seat"):
        return f"~{tok}:{src}:{dst}"
    if sock:
        return f"~{tok}:{src}:{dst}:{sock}"
    return f"~{tok}:{src}:{dst}"


def compress_actor_args(posture: str, color: str, size: str,
                        *, defaults: tuple[str, str, str] = (
                            "standing", "azure", "m")) -> str:
    """Minimal (posture,color,size) using unique tokens; elide defaults."""
    dp, dc, ds = defaults
    p_tok = POSTURE_TO_TOKEN.get(posture, posture)
    c_tok = COLOR_TO_TOKEN.get(color, color)
    s_tok = SIZE_TO_TOKEN.get(size, size)
    # if all default — empty
    if posture == dp and color == dc and size == ds:
        return ""
    parts: list[str] = []
    # always include posture token if non-default OR if color/size set
    if posture != dp or color != dc or size != ds:
        parts.append(p_tok if posture != dp else POSTURE_TO_TOKEN.get(dp, "n"))
    if color != dc or size != ds:
        # if we already forced posture token as default, still add color
        if len(parts) == 0:
            parts.append(POSTURE_TO_TOKEN.get(posture, posture))
        parts.append(c_tok)
    if size != ds:
        if len(parts) == 1:
            parts.append(COLOR_TO_TOKEN.get(color, color))
        parts.append(s_tok)
    # strip trailing defaults that snuck in
    while parts and (
        (len(parts) == 1 and parts[0] == POSTURE_TO_TOKEN.get(dp, "n") and posture == dp)
    ):
        parts.pop()
    if not parts:
        return ""
    # if only posture default was added because of color — fine
    if len(parts) == 1 and posture == dp and color == dc:
        return ""
    return "(" + ",".join(parts) + ")"


def compress_act_doc(act_doc: dict[str, Any]) -> str:
    """Best-effort shortest ActForm from an act_instance dict."""
    act = act_doc.get("act_instance") or act_doc
    lines = ["!a"]
    for beat in act.get("beats") or []:
        t = beat.get("t", 0)
        if float(t) == int(float(t)):
            t_s = str(int(float(t)))
        else:
            t_s = str(t)
        toks = [f"@{t_s}"]
        place = beat.get("place") or {}
        # people first
        for iid, patch in sorted(place.items()):
            if not isinstance(patch, dict):
                continue
            kind = str(patch.get("kind") or "")
            # skip cameras here
            if kind == "camera" or iid.startswith("cam"):
                continue
            if patch.get("kind") == "object":
                continue
            at = patch.get("at")
            if isinstance(at, str):
                # compress structure head: tea_table:w → tt:w
                parts = at.split(":")
                parts[0] = compress_anchor(parts[0])
                place_s = ":".join(parts)
            elif isinstance(at, dict):
                place_s = f"{at.get('x', 0)},{at.get('z', 0)}"
            else:
                place_s = "0,0"
            posture = str(patch.get("posture") or "standing")
            color = str(patch.get("color") or "azure")
            size = str(patch.get("size") or "m")
            args = compress_actor_args(posture, color, size)
            toks.append(f"&{iid}@{place_s}{args}")
        # omit auto-inferable sit when posture already sitting on that ref
        place_map = beat.get("place") or {}
        for rel in beat.get("relations") or []:
            typ = str(rel.get("type") or "")
            src = str(rel.get("from") or "")
            if typ == "sit":
                prow = place_map.get(src) if isinstance(place_map, dict) else None
                if isinstance(prow, dict) and str(prow.get("posture") or "") == "sitting":
                    continue  # posture i already implies sit
            toks.append(compress_relation(rel))
        # camera
        cam = beat.get("camera")
        if cam and cam in place:
            cp = place[cam]
            look = cp.get("look")
            if look:
                toks.append(f"^f>{look}")
            else:
                toks.append("^g")
        elif cam:
            toks.append("^g")
        lines.append(" ".join(toks))
    return "\n".join(lines)


def micro_primer_snippet() -> str:
    return (
        "MICRO TOKENS (prefer unique short):\n"
        "  packs: @t tea @a apt @u suburb @c city @q lantern @f farm @k kit @o off @b bath @h hall\n"
        "  act: !a   bare actor id defaults to person: &h@tt:w not &p:host@tea_table:w\n"
        "  posture: i sit n stand e lean w walk r run c crouch k kneel y lie\n"
        "  color: a azure j jade m amber v vermilion p violet s slate r rose t teal\n"
        "  size: x xs | s s | m m | l l | z xl\n"
        "  interact (type FIRST): ~s sit ~k lean ~t talk ~f face ~g argue ~v follow\n"
        "  anchors: tt tea_table ts tea_set hs host_seat gs guest_seat dk desk lg lounge bd bed\n"
        "  ~s:h:tt  host sits table | ~t:h:g talk | ^f>g focus | sit auto if posture=i\n"
        "Example: !a\\n@0 &h@tt:w(i,j) &g@tt:e(i,m) ~t:h:g ^f>g\n"
    )
