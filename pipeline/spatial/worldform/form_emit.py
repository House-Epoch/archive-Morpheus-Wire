"""LLM → compact WorldForm / ActForm emission (rich input, short output).

Pipeline (product model / Mapcog.mmap)::

    brief + primer + catalog  →  LLM  →  !mc1 / !a only  →  parse (fail-closed)

The compiler never asks another model what a symbol means. Mock mode maps
keywords to locked packs for offline tests.

No post-emit LLM may reinterpret symbols: once a form is accepted it is
compiled mechanically. Invalid extraction fails closed or repairs, never
silently drops semantics.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Optional

from . import worldform


_FORM_RE = re.compile(
    r"(!mc1(?::[0-9]+)?(?:[ \t]+[^\n#!]+)*)",
    re.IGNORECASE,
)
_ACT_RE = re.compile(
    r"(!(?:a|a1|ma1)(?::[0-9]+)?\s*(?:\n|.)*?)(?=!(?:mc1|a|a1|ma1)|$)",
    re.IGNORECASE,
)


def _normalize_worldform_source(src: str) -> str:
    """Collapse LLM multi-line / fence noise into a single parseable program.

    WorldForm allows whitespace between records; models often emit one record
    per line. Join with single spaces and drop markdown fences / comments.

    Also strips ActForm-only ``~relation`` tokens (models often mix ``~t:h:g``
    into ``!mc1``; those belong on ``!a`` timelines, not world construct).
    """
    lines: list[str] = []
    for line in (src or "").strip().splitlines():
        s = line.strip()
        if not s or s.startswith("```"):
            continue
        if s.startswith("#"):
            continue
        lines.append(s)
    if not lines:
        return ""
    joined = " ".join(lines)
    joined = re.sub(r"\s+", " ", joined).strip()
    # Drop act-only relation statements: ~s:h:tt ~t:h:g etc.
    joined = re.sub(r"(?<!\S)~[^\s]+", "", joined)
    joined = re.sub(r"\s+", " ", joined).strip()
    return joined


def extract_worldform(text: str) -> Optional[str]:
    """Pull the complete !mc1 program from model prose (fail soft).

    Preserves every statement after the header until an ActForm header or
    trailing prose fence. Prefaced / fenced multi-line forms must not be
    truncated to the first ``!mc1`` line alone.
    """
    if not text:
        return None
    cleaned = text.strip()
    # strip markdown fences but keep interior lines
    cleaned = re.sub(r"```(?:\w+)?", "", cleaned)
    if not (worldform.is_worldform_candidate(cleaned) or "!mc1" in cleaned.lower()):
        return None
    m = re.search(r"!mc1(?::[0-9]+)?", cleaned, re.I)
    if not m:
        return None
    chunk = cleaned[m.start():]
    # stop at act header (next magic family)
    stop = re.search(r"\n\s*!(?:a|a1|ma1)\b", chunk, re.I)
    if stop:
        chunk = chunk[: stop.start()]
    # also stop at a second !mc1 header (models sometimes restate)
    second = re.search(r"\n\s*!mc1(?::[0-9]+)?\b", chunk[1:], re.I)
    if second:
        chunk = chunk[: second.start() + 1]
    # drop trailing non-form prose lines that do not look like form tokens
    kept: list[str] = []
    for line in chunk.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("```") or s.startswith("#"):
            continue
        # Form records are sigil-led or single compact tokens; English prose stops.
        formish = bool(re.match(r"^(!mc1(?::\d+)?|[@+&^~])", s, re.I)) or bool(
            re.fullmatch(r"[A-Za-z0-9_.:()>,\-]+", s)
        )
        if kept and not formish:
            break
        kept.append(s)
    norm = _normalize_worldform_source("\n".join(kept) if kept else chunk)
    # Strip trailing non-token prose that may have been joined on one line.
    if norm:
        # Keep from !mc1 through the last form-like token only.
        tokens = norm.split()
        if tokens and tokens[0].lower().startswith("!mc1"):
            end = 1
            for i, tok in enumerate(tokens[1:], start=1):
                if re.match(r"^[@+&^]", tok) or re.fullmatch(
                    r"[A-Za-z0-9_.:()>,\-]+", tok
                ):
                    end = i + 1
                else:
                    break
            norm = " ".join(tokens[:end])
    if norm and worldform.is_worldform_candidate(norm):
        return norm
    return None


def extract_actform(text: str) -> Optional[str]:
    if not text:
        return None
    cleaned = text.strip()
    if worldform.is_actform(cleaned):
        return cleaned
    m = re.search(r"!(?:a|a1|ma1)(?::[0-9]+)?", cleaned, re.I)
    if not m:
        return None
    body = cleaned[m.start():].split("```")[0].strip()
    # stop at next !mc1
    cut = re.search(r"\n\s*!mc1", body)
    if cut:
        body = body[: cut.start()]
    return body if worldform.is_actform(body) else None


def mock_emit(brief: str) -> str:
    """Deterministic offline encoder — keyword → locked micro packs.

    Prefer compact correct aliases. Town amenities beat pure river/valley
    keywords so multi-site stories (plaza + dojo + bridges) do not collapse
    to bare ``@v`` (which always expands the same teahouse valley kit).
    """
    t = (brief or "").lower()
    has_person = bool(
        re.search(r"\b(he|she|they|noah|lived|resident|person|people)\b", t)
    )
    # Town / amenity focus first (dojo, plaza, shops, drive-thru…)
    townish = any(k in t for k in (
        "plaza", "downtown", "urban", "district", "grid", "grocery",
        "drive thru", "drive-thru", "drivethru", "hair cut", "haircut",
        "barber", "dojo", "town", "shop", "store", "market",
    ))
    if townish or any(k in t for k in ("city",)):
        if has_person or "dojo" in t or "plaza" in t:
            # Resident + town amenities → city pack + cast in market room
            # (closest catalog stand-in for plaza / grocery / shops).
            who = "n" if "noah" in t else "h"
            return f"!mc1 @c &{who}@room_market:c ^f>{who}"
        return "!mc1 @c"
    # Explicit regional scale (km / named valley) without town amenities
    if any(k in t for k in (
        "valley", "terrain", "region", "64 km", "48 km",
        "km by", "flood-safe", "flood safe", "river-valley", "river valley",
    )):
        return "!mc1 @v"
    # Rivers/bridges alone are not enough to force bare @v when a home/town exists
    if any(k in t for k in ("river", "stream", "bridge", "mountain", "hill")) and not townish:
        if has_person:
            return "!mc1 @c &h@room_market:c ^f>h"
        return "!mc1 @v"
    if any(k in t for k in ("suburb", "neighborhood", "driveway", "garage")):
        return "!mc1 @u"
    if any(k in t for k in ("apartment", "walk-up", "walkup", "courtyard")):
        return "!mc1 @a"
    if any(k in t for k in ("lantern", "quarter", "market street", "inn")):
        return "!mc1 @q"
    if any(k in t for k in ("farm", "barn", "rural", "countryside")):
        return "!mc1 @f"
    if any(k in t for k in ("kitchen",)):
        return "!mc1 @k"
    if any(k in t for k in ("office", "desk")):
        return "!mc1 @o"
    if any(k in t for k in ("bath", "toilet")):
        return "!mc1 @b"
    # tea + cast
    if any(k in t for k in ("tea", "tatami", "shoji", "ceremony")):
        if any(k in t for k in ("guest", "host", "sit", "talk", "conversation", "two")):
            return (
                "!mc1 @t "
                "&h@tt:w(i,j) &g@tt:e(i,m) ^f>g"
            )
        return "!mc1 @t"
    if any(k in t for k in ("studio", "blank room", "empty room")):
        return "!mc1 @r:studio(8,6,3) +t:desk@0,0 +c:seat@desk:n ^g"
    # default: modest tea room
    return "!mc1 @t"


def build_encoder_messages(
    brief: str,
    *,
    include_catalog: bool = True,
    include_micro: bool = True,
) -> tuple[str, str]:
    """System (cached form language) + user (brief only) for the form agent."""
    from . import form_agent

    cached = form_agent.cached_system_prompt(
        include_catalog=include_catalog,
        include_micro=include_micro,
    )
    return cached["system"], form_agent.user_message(brief)


def _compile_form(form: str) -> dict[str, Any]:
    """Parse + compile; raises WorldFormError on any failure."""
    return worldform.compile_text(form)


def _try_accept(form: Optional[str]) -> tuple[Optional[str], Optional[dict[str, Any]], Optional[Exception]]:
    if not form:
        return None, None, None
    try:
        compiled = _compile_form(form)
        return form, compiled, None
    except Exception as exc:  # noqa: BLE001 — surface as compile failure
        return form, None, exc


def _mechanical_repair_form(form: str, err: Optional[Exception] = None) -> Optional[str]:
    """Deterministic repair when the model invents placement ids (hill, dojo…).

    Maps cast onto real city room anchors so multi-site stories still compile.
    """
    src = _normalize_worldform_source(form or "")
    if not src or not worldform.is_worldform_candidate(src):
        return None
    msg = str(err or "").lower()
    # Regional plate + cast often invents terrain ids; prefer city for town stories.
    if re.search(r"@v\b", src) and re.search(r"&", src):
        src = re.sub(r"@v\b", "@c", src)
    # Rewrite cast/static placements that are not known furniture/room tokens
    # onto the market room (town plaza stand-in).
    known = {
        "room", "room_market", "room_tea", "room_tea_kit", "room_tea_hall",
        "room_inn_lobby", "room_inn_bed", "room_shop", "room_off_a",
        "tea_table", "desk", "lounge", "tatami", "host_seat", "guest_seat",
        "counter_n", "stall_a", "stall_b",
    }

    def _fix_actor_tok(tok: str) -> str:
        if not tok.startswith("&") or "@" not in tok:
            return tok
        left, place = tok.split("@", 1)
        # place may be ref:side:off(args) or ref(args)
        m = re.match(
            r"([A-Za-z_][\w.]*)(?::([nsewc])(?::([\d.]+))?)?(.*)$",
            place,
        )
        if not m:
            return f"{left}@room_market:c"
        ref, side, off, rest = m.group(1), m.group(2), m.group(3), m.group(4) or ""
        if ref in known or ref.startswith("room_"):
            return tok
        # invented id (hill, dojo, plaza…) → market room center
        return f"{left}@room_market:c{rest}"

    parts = src.split()
    fixed: list[str] = []
    for p in parts:
        if p.startswith("&"):
            # strip trailing posture args then reattach via fix that keeps (args)
            fixed.append(_fix_actor_tok(p))
        else:
            fixed.append(p)
    out = " ".join(fixed)
    if out == _normalize_worldform_source(form):
        # force at least city+cast if still bare invalid
        if "unknown placement" in msg or "mcg-e-ref-001" in msg:
            return "!mc1 @c &h@room_market:c ^f>h"
        return None
    return out


def _mock_policy_guard(*, allow_mock: bool, use_provider: str) -> None:
    """Fail closed when mock is requested/resolved but policy forbids it."""
    from . import llm_policy

    if use_provider != "mock":
        return
    if not allow_mock:
        raise RuntimeError(
            "form_emit resolved to provider=mock but allow_mock=False. "
            "Pass an explicit live provider or set allow_mock=True / MAPCOG_ALLOW_MOCK=1."
        )
    llm_policy.assert_live_or_mock_ok("mock", role="form_emit")


def emit_worldform(
    brief: str,
    *,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    include_catalog: bool = False,
    allow_mock: bool = True,
    repair: bool = True,
) -> dict[str, Any]:
    """Emit and validate a WorldForm program from a natural-language brief.

    Returns dict with keys: form, plan, hashes, provider, model, raw, repaired.

    Acceptance requires full extract → parse → compile. Syntax/semantic failures
    attempt one repair pass (live providers only); otherwise fail closed.
    Mock output is still compiled before acceptance.
    """
    from . import agent as agent_mod
    from . import llm_policy

    brief = (brief or "").strip()
    if not brief:
        raise ValueError("brief is required")

    # resolve provider
    agent_mod.load_env_file()
    use_provider = (provider or "").lower() or None
    if use_provider is None:
        # prefer live when keyed
        st = llm_policy.llm_status()
        keys = st.get("keys_present") or {}
        if keys.get("xai"):
            use_provider = "xai"
        elif keys.get("deepseek"):
            use_provider = "deepseek"
        elif keys.get("openai"):
            use_provider = "openai"
        elif allow_mock and llm_policy.allow_mock():
            use_provider = "mock"
        else:
            # no key and mock forbidden → still attempt xai so the live path
            # fails with a clear key error rather than silent mock
            if allow_mock:
                use_provider = "mock"
            else:
                use_provider = "xai"

    # Explicit mock must still respect allow_mock + environment policy.
    if use_provider == "mock":
        _mock_policy_guard(allow_mock=allow_mock, use_provider="mock")

    raw = ""
    form: Optional[str] = None
    compiled: Optional[dict[str, Any]] = None
    repaired = False
    model_name = model or ""
    last_error: Optional[Exception] = None

    if use_provider == "mock":
        form = mock_emit(brief)
        raw = form
        model_name = "mock-keyword-encoder"
        form, compiled, last_error = _try_accept(form)
        if compiled is None:
            raise worldform.WorldFormError(
                "MCG-E-EMIT-002",
                f"mock encoder produced a non-compiling form: {last_error}",
                statement=(form or "")[:200],
            )
    else:
        llm_policy.assert_live_or_mock_ok(use_provider, role="form_emit")
        ag = agent_mod.ScopeAgent(provider=use_provider, model=model)
        model_name = ag.model
        system, user = build_encoder_messages(
            brief, include_catalog=include_catalog, include_micro=True,
        )
        raw = ag._complete(user, sysprompt=system)
        form = extract_worldform(raw)
        form, compiled, last_error = _try_accept(form)

        # Repair when extract fails OR extracted form fails compile/semantics.
        if compiled is None and repair:
            prior = (raw or "")[:800]
            err_note = f"{type(last_error).__name__}: {last_error}" if last_error else "unparseable"
            repair_user = (
                user
                + "\n\nYour previous output was not a valid complete !mc1 program.\n"
                + f"Error: {err_note}\n"
                + "Previous output:\n"
                + prior
                + "\n\nUse ONLY real catalog placement ids (examples: room_market, "
                "room_tea, tea_table, desk, lounge, room_inn_lobby). "
                "Never invent terrain ids like hill/river/dojo/plaza as anchors.\n"
                "Town multi-site example: !mc1 @c &noah@room_market:c ^f>noah\n"
                "Output ONLY the complete !mc1 program. No markdown, no prose."
            )
            raw2 = ag._complete(repair_user, sysprompt=system)
            form2 = extract_worldform(raw2)
            form2, compiled2, last_error2 = _try_accept(form2)
            if compiled2 is not None:
                form, compiled, raw = form2, compiled2, raw2
                repaired = True
                last_error = None
            else:
                form = form2 or form
                raw = raw2
                last_error = last_error2 or last_error
                # Deterministic last resort: rewrite invented anchors to catalog rooms
                mech = _mechanical_repair_form(form or "", last_error)
                if mech:
                    form3, compiled3, last_error3 = _try_accept(mech)
                    if compiled3 is not None:
                        form, compiled, raw = form3, compiled3, (raw or "") + f"\n# mech:{mech}"
                        repaired = True
                        last_error = None
                    else:
                        last_error = last_error3 or last_error

    if not form or compiled is None:
        detail = f"{type(last_error).__name__}: {last_error}" if last_error else "no form"
        raise worldform.WorldFormError(
            "MCG-E-EMIT-001",
            f"model did not return a valid !mc1 WorldForm program ({detail})",
            statement=(raw or form or "")[:200],
        )

    construct = compiled["construct"]
    world = construct.get("world") or construct
    return {
        "form": form,
        "canonical": worldform.render(worldform.parse(form)),
        "plan": compiled["plan"],
        "hashes": compiled["hashes"],
        "construct_root": world.get("root"),
        "node_count": len(world.get("nodes") or {}),
        "provider": use_provider,
        "model": model_name,
        "raw": raw,
        "repaired": repaired,
        "form_chars": len(form.replace(" ", "").replace("\n", "")),
    }


def emit_and_construct(
    brief: str,
    *,
    project: str = "form_emit",
    out_dir: Optional[str] = None,
    width: int = 900,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    include_catalog: bool = False,
    allow_mock: bool = True,
    max_rooms: int = 16,
) -> dict[str, Any]:
    """Product path: brief → !mc1 emit → mechanical construct pack.

    ``max_rooms`` bounds zoom-ladder room renders during pack construction.
    Large plates (city/region) auto-cap rooms so the UI worker does not die.
    """
    from . import pipeline_simple as pipe
    from .paths import DEFAULT_OUT_ROOT, resolve_run_dir

    emitted = emit_worldform(
        brief,
        provider=provider,
        model=model,
        include_catalog=include_catalog,
        allow_mock=allow_mock,
    )
    token = project or "world"
    if out_dir:
        run = out_dir
    else:
        root = os.environ.get("MAPCOG_OUTPUT_DIR") or DEFAULT_OUT_ROOT
        run = resolve_run_dir(root, token, create=True)
    run = os.path.abspath(run)
    os.makedirs(run, exist_ok=True)

    # Persist brief + form for provenance
    try:
        with open(os.path.join(run, "scene.brief.txt"), "w", encoding="utf-8") as f:
            f.write(brief.strip() + "\n")
        with open(os.path.join(run, "world.form"), "w", encoding="utf-8") as f:
            f.write(emitted["form"] + "\n")
        with open(os.path.join(run, "emit.json"), "w", encoding="utf-8") as f:
            json.dump(
                {k: v for k, v in emitted.items() if k not in ("plan",)},
                f, indent=2, default=str,
            )
    except OSError:
        pass

    # High-ROI render policy: per-scale width + max_rooms (soft-GL safety)
    from . import render_policy
    form_s = str(emitted.get("form") or "")
    # Infer scale hint from form aliases before construct (node_count may be post-compile)
    scale_hint = ""
    if any(t in form_s for t in ("@c", "@city")):
        scale_hint = "city"
    elif any(t in form_s for t in ("@v", "@valley", "@region")):
        scale_hint = "regional"
    elif any(t in form_s for t in ("@q", "@a", "@u", "@f")):
        scale_hint = "provenance"
    elif any(t in form_s for t in ("@t", "@k", "@o", "@b", "@h", "@r")):
        scale_hint = "room"
    pol = render_policy.policy_for_scale(scale_hint or "default")
    rooms_cap = min(int(max_rooms), int(pol["max_rooms"]))
    nodes = int(emitted.get("node_count") or 0)
    if nodes >= 80:
        rooms_cap = min(rooms_cap, 4)
    elif nodes >= 40:
        rooms_cap = min(rooms_cap, 6)
    width_use = min(int(width or 900), int(pol["width_3d"]) + 80)
    width_use = max(256, width_use)

    built = pipe.construct(
        emitted["form"],
        project=token,
        out_dir=run,
        width=width_use,
        max_rooms=rooms_cap,
    )
    # Flatten product response (UI-friendly)
    body = {k: v for k, v in built.items() if k not in ("world", "world_doc", "plan")}
    body["complete"] = bool(built.get("complete"))
    body["ok"] = body["complete"]
    body["form"] = emitted["form"]
    body["form_chars"] = emitted.get("form_chars")
    body["canonical_form"] = emitted.get("canonical")
    body["emit"] = {
        "provider": emitted.get("provider"),
        "model": emitted.get("model"),
        "repaired": emitted.get("repaired"),
        "form_chars": emitted.get("form_chars"),
        "raw_head": (emitted.get("raw") or "")[:400],
    }
    body["pipeline"] = {
        "mode": "worldform_emit",
        "product": "form-do",
        "steps": ["brief", "llm_emit", "parse", "compile", "render"],
        "max_rooms": int(rooms_cap),
        "render_width": int(width_use),
        "render_policy": pol,
        **(body.get("pipeline") or {}),
    }
    body["product_contact"] = "form_agent"
    body["brief_chars"] = len(brief.strip())
    body["out_dir"] = run
    body["max_rooms"] = int(rooms_cap)
    body["render_width"] = int(width_use)
    body["render_policy"] = pol
    # Gallery for immediate UI paint (absolute paths; delivery /api/artifacts serves them)
    body["gallery"] = _gallery_from_run(run, built)
    body["preview"] = _preview_from_run(run, built)
    body["fresh"] = True
    body["world_id"] = f"{token}/{os.path.basename(run)}"
    return body


def _gallery_from_run(run: str, built: dict[str, Any]) -> list[dict[str, str]]:
    """Collect plan/3d stills from a just-built construct pack."""
    gallery: list[dict[str, str]] = []
    seen: set[str] = set()

    def add(entry: dict[str, str]) -> None:
        key = entry.get("view3d") or entry.get("plan") or entry.get("id") or ""
        if not key or key in seen:
            return
        seen.add(key)
        gallery.append(entry)

    for z in built.get("zooms") or []:
        if not isinstance(z, dict):
            continue
        entry: dict[str, str] = {
            "id": str(z.get("id") or ""),
            "label": str(z.get("label") or z.get("id") or "zoom"),
            "scale": str(z.get("scale") or ""),
        }
        for k in ("plan", "view3d"):
            p = z.get(k)
            if p and os.path.isfile(str(p)):
                entry[k] = str(p)
        if entry.get("plan") or entry.get("view3d"):
            add(entry)

    # Mechanical camera pack stills (interior orbits + exterior angles)
    for c in built.get("cameras") or []:
        if not isinstance(c, dict):
            continue
        p = c.get("path") or c.get("view3d")
        if p and os.path.isfile(str(p)):
            add({
                "id": str(c.get("id") or p),
                "label": str(c.get("label") or c.get("id") or "camera"),
                "scale": str(c.get("scope") or "camera"),
                "view3d": str(p),
            })

    # Hero / block / camera stills
    for label, key in (
        ("block 3d", "construct_block_3d"),
        ("block plan", "construct_block_plan"),
        ("camera", "worldform_camera"),
        ("world 3d", "zoom_world_3d"),
        ("room 3d", "zoom_room_3d"),
    ):
        p = built.get(key)
        if p and os.path.isfile(str(p)):
            add({
                "id": key,
                "label": label,
                "scale": "preview",
                "view3d": str(p) if "plan" not in key else "",
                "plan": str(p) if "plan" in key else "",
            })

    # Fallback: cam_* and zoom png under views/
    views_dir = os.path.join(run, "views")
    if os.path.isdir(views_dir):
        for name in sorted(os.listdir(views_dir)):
            if not name.lower().endswith(".png"):
                continue
            if not (name.startswith("cam_") or name.startswith("zoom_")):
                continue
            path = os.path.join(views_dir, name)
            add({
                "id": name,
                "label": name.replace(".png", "").replace("cam_", "").replace("_", " "),
                "scale": "camera" if name.startswith("cam_") else "zoom",
                "view3d": path,
            })
    return gallery


def _preview_from_run(run: str, built: dict[str, Any]) -> Optional[str]:
    for key in (
        "construct_block_3d",
        "zoom_world_3d",
        "zoom_room_3d",
        "worldform_camera",
        "construct_block_plan",
    ):
        p = built.get(key)
        if p and os.path.isfile(str(p)):
            return str(p)
    gal = _gallery_from_run(run, built)
    if gal:
        return gal[0].get("view3d") or gal[0].get("plan")
    return None
