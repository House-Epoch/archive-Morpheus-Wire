"""Form Agent — first-class World tab product contact.

Contract (Mapcog product model)::

    SYSTEM (cached): how to use WorldForm / micro dialect / catalog routes
    USER:            free-form user input (scene brief only)
    ASSISTANT:       !mc1 prefix form only
         │
         ▼
    established mechanical route: parse → compile → construct → render

No second LLM after form is accepted. System prompt is built once per
(catalog digest × options) and reused for every user turn.
"""

from __future__ import annotations

import hashlib
import threading
from typing import Any, Optional

from . import form_emit, worldform
from .form.symbol_kinds import symbol_kind_primer_block

_AGENT_ROLE = """MAPCOG FORM AGENT

You are the MapCog form encoder. Your only job is to translate the user's
scene description into a compact WorldForm (!mc1) program that the mechanical
compiler understands.

You already know the language from the SYSTEM primer and registry below.
The USER message is the scene brief only — do not ask clarifying questions.

After you emit !mc1, a deterministic pipeline (no LLM) expands presets,
locks µu geometry, and renders the world. Invented aliases will fail closed.

CRITICAL — CATALOG PACKS ARE REAL GEOMETRY:
Bare plate aliases (@v @c @t …) expand FIXED pinned recipes (e.g. @v always
builds the same river-valley + lantern city kit). They are NOT free-form
story meshes. If the user names people, bridges, a dojo, plaza shops, a
drive-thru, etc., you must still encode those roles with cast/statics and
the closest catalog packs — do not collapse a multi-site story to only @v
unless the brief is purely landscape/region with no town/people focus.
"""

_CACHE_LOCK = threading.Lock()
# Bump when agent role / output rules change so cached system text refreshes.
_PROMPT_REVISION = 3
# key → {system, sha256, chars, catalog_sha256, include_catalog, include_micro}
_SYSTEM_CACHE: dict[tuple[Any, ...], dict[str, Any]] = {}


def _cache_key(*, include_catalog: bool, include_micro: bool) -> tuple[Any, ...]:
    return (
        worldform._CATALOG_HASH,
        worldform.COMPILER_VERSION,
        _PROMPT_REVISION,
        bool(include_catalog),
        bool(include_micro),
    )


def form_system_prompt(
    *,
    include_catalog: bool = False,
    include_micro: bool = True,
) -> str:
    """Full system prompt: agent role + WorldForm primer + symbol kinds + rules."""
    primer = worldform.primer(
        include_catalog=include_catalog,
        include_micro=include_micro,
    )
    return (
        f"{_AGENT_ROLE}\n\n"
        f"{primer}\n\n"
        f"{symbol_kind_primer_block()}\n\n"
        "OUTPUT RULES:\n"
        "1. Reply with exactly one !mc1 WorldForm program (first token !mc1).\n"
        "2. Prefer compact catalog aliases, but NEVER drop named people or distinct\n"
        "   places just to save characters. Shortest that still covers the brief.\n"
        "3. Bare cast ids OK: &h@tt:w(i,j) — default person preset. Named person → &id.\n"
        "4. Only prefixes @ + & ^ on the construct form. Never ~ or !a here.\n"
        "5. No markdown fences, no prose, no JSON, no explanations.\n"
        "6. Density lives in presets — do not hand-place every prop if a pack fits.\n"
        "7. Established routes: @t tea room, @a apartment, @u suburb, @q lantern,\n"
        "   @c city, @f farm, @v region, @k kitchen, @o office, @b bath, @h hall.\n"
        "8. Furniture anchors (tt/dk/lg/bd) exist inside room kits. Prefer @t/@o for\n"
        "   cast at furniture; @c/@v also expand those rooms so &h@tt is valid on @c.\n"
        "   Prefer :n/:w/:e or bare center over :s when unsure about footprint.\n"
        "9. Scope pick: town/plaza/shops/dojo/drive-thru/haircut/grocery focus → @c\n"
        "   or @q (not bare @v). Pure km-scale valley/region landscape → @v.\n"
        "   Multi-site (hill + two rivers + east town + west dojo): prefer @c with\n"
        "   cast for the resident, or @v only if regional terrain is primary AND you\n"
        "   still add cast for named people. Map dojo≈inn/housing, shops≈market/shop.\n"
        "10. Example multi-site town: !mc1 @c &n@room_market:c ^f>n\n"
        "    Example tea cast: !mc1 @t &h@tt:w(i,j) &g@tt:e(i,m) ^f>g\n"
        "    Map: plaza/shops→room_market or bld_market, dojo/practice→inn/housing,\n"
        "    hill home can stay as cast in town until a dedicated home room exists.\n"
    )


def cached_system_prompt(
    *,
    include_catalog: bool = False,
    include_micro: bool = True,
) -> dict[str, Any]:
    """Return cached system prompt metadata + text (thread-safe)."""
    key = _cache_key(include_catalog=include_catalog, include_micro=include_micro)
    with _CACHE_LOCK:
        hit = _SYSTEM_CACHE.get(key)
        if hit is not None:
            return {**hit, "cache_hit": True}
        text = form_system_prompt(
            include_catalog=include_catalog,
            include_micro=include_micro,
        )
        row = {
            "system": text,
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "chars": len(text),
            "catalog_sha256": worldform._CATALOG_HASH,
            "compiler": worldform.COMPILER_VERSION,
            "include_catalog": bool(include_catalog),
            "include_micro": bool(include_micro),
            "role": "form_agent",
        }
        _SYSTEM_CACHE[key] = row
        return {**row, "cache_hit": False}


def clear_system_cache() -> None:
    with _CACHE_LOCK:
        _SYSTEM_CACHE.clear()


def user_message(user_input: str) -> str:
    """User turn: only the human brief (no re-teaching the language)."""
    text = (user_input or "").strip()
    return (
        "USER SCENE INPUT:\n"
        f"{text}\n\n"
        "Emit one !mc1 WorldForm program for this input.\n"
        "Cover every named person and distinct place with the closest catalog\n"
        "packs + cast. Do not collapse a multi-site story to a bare plate alias\n"
        "(@v / @c alone) when people or amenities are described."
    )


def run_agent(
    user_input: str,
    *,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    include_catalog: bool = False,
    include_micro: bool = True,
    allow_mock: bool = True,
    repair: bool = True,
    build: bool = False,
    project: str = "world",
    out_dir: Optional[str] = None,
    width: int = 900,
) -> dict[str, Any]:
    """Form agent turn: cached system + user input → form → optional construct.

    When ``build=True``, continues on the established mechanical route
    (``form_emit.emit_and_construct`` / worldform.construct).
    """
    cached = cached_system_prompt(
        include_catalog=include_catalog,
        include_micro=include_micro,
    )
    # Inject prebuilt system into emit path via temporary override of
    # build_encoder_messages by calling the LLM with our cached system.
    # form_emit already compiles; we pass through after ensuring same system.
    if build:
        # Isolate heavy soft-GL work so a render crash cannot kill uvicorn.
        # MAPCOG_FORM_INLINE=1 forces in-process (tests / debugging only).
        import os
        from . import form_job
        inline = (os.environ.get("MAPCOG_FORM_INLINE") or "").strip().lower() in (
            "1", "true", "yes", "on",
        )
        kwargs = dict(
            project=project,
            out_dir=out_dir,
            width=width,
            provider=provider,
            model=model,
            include_catalog=include_catalog,
            allow_mock=allow_mock,
        )
        if inline:
            result = form_emit.emit_and_construct(user_input, **kwargs)
        else:
            result = form_job.run_emit_and_construct_subprocess(
                user_input, **kwargs,
            )
    else:
        emitted = form_emit.emit_worldform(
            user_input,
            provider=provider,
            model=model,
            include_catalog=include_catalog,
            allow_mock=allow_mock,
            repair=repair,
        )
        result = {
            "ok": True,
            "built": False,
            "form": emitted["form"],
            "form_chars": emitted.get("form_chars"),
            "brief_chars": len((user_input or "").strip()),
            "canonical_form": emitted.get("canonical"),
            "node_count": emitted.get("node_count"),
            "root": emitted.get("construct_root"),
            "hashes": emitted.get("hashes"),
            "emit": {
                "provider": emitted.get("provider"),
                "model": emitted.get("model"),
                "repaired": emitted.get("repaired"),
                "raw_head": (emitted.get("raw") or "")[:400],
            },
        }

    result["product_contact"] = "form_agent"
    brief_chars = len((user_input or "").strip())
    form_chars = int(result.get("form_chars") or 0)
    result["brief_chars"] = result.get("brief_chars") or brief_chars
    result["analytics"] = {
        "input_chars": result["brief_chars"],
        "output_chars": form_chars,
        "compression_x": (
            round(result["brief_chars"] / form_chars, 2) if form_chars else None
        ),
    }
    result["agent"] = {
        "role": "form_agent",
        "system_sha256": cached["sha256"],
        "system_chars": cached["chars"],
        "system_cache_hit": cached["cache_hit"],
        "catalog_sha256": cached["catalog_sha256"],
        "user_chars": brief_chars,
        "pipeline": [
            "cached_system_prompt",
            "user_input",
            "llm_emit_!mc1",
            "parse_compile",
            *(["construct_render", "default_camera_pack"] if build else []),
        ],
    }
    return result



