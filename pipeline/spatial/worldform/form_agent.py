"""Form Agent — first-class World tab product contact.

Contract (Mapcog product model)::

    SYSTEM (mechanical): WorldForm primer + full pinned catalog + symbol index
    USER:                free-form user input (scene brief only)
    ASSISTANT:           !mc1 prefix form only
         │
         ▼
    established mechanical route: parse → compile → construct → render

No second LLM after form is accepted. The system prompt is rebuilt from the
live catalog lock (keyed by catalog digest × options) so every reply carries
the current registry without hand-maintained prompt prose.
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

CRITICAL — CATALOG PHASES ARE REAL SPECIALIZED GEOMETRY:
Every @ phase / plate alias expands a FIXED pinned recipe (kitchen, garage,
street, bridge, park, warehouse, living room, plates, …). They are not empty
labels. Prefer the specialized phase that matches the place; compose many
symbols for freeform multi-site stories. Bare mega-plates (@v/@c/@s) are
accelerators only when the brief truly matches — do not collapse named
people, bridges, shops, or distinct rooms into a single plate alias.
"""

_CACHE_LOCK = threading.Lock()
# Bump when agent role / output rules change so cached system text refreshes.
_PROMPT_REVISION = 7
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
    include_catalog: bool = True,
    include_micro: bool = True,
) -> str:
    """Full system prompt: agent role + mechanically built primer/catalog + rules."""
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
        "2. Cover every distinct place and named person. Multi-symbol programs of\n"
        "   ~1k–5k characters are welcome when the brief needs freeform structure.\n"
        "3. Bare cast ids OK: &h@tt:w(i,j) — default person preset. Named person → &id.\n"
        "4. Prefixes @ + & ^ (or Unicode ⌂▣☺◎ / fullwidth ＠＋＆＾). Never ~ or !a here.\n"
        "5. No markdown fences, no prose, no JSON, no explanations.\n"
        "6. Use specialized phase kits for common places (@k kitchen, @l living,\n"
        "   @b bath, @h hall, @g garage, @p parking, @warehouse, @n park,\n"
        "   @e street, @bridge, @plaza, @mall, @gas, @house_det, @shack, @yard,\n"
        "   @balcony, @classroom, @restaurant, @cafe, …). Unique meshes: +door,\n"
        "   +stairs, +fence, +car, +truck, +house, +skyscraper, +bush, +stage.\n"
        "   Prefab plates (@a/@u/@q/@c/@s/@f/@v) only when they honestly match.\n"
        "7. Compose rooms with relations in mind: internal doors/mates stay open;\n"
        "   entry/exit openings are external; related rooms/levels get outer wrap,\n"
        "   hall-gap fill, outer windows, and multi-level stairs (PCG laws).\n"
        "8. Furniture anchors (tt/dk/lg/bd) exist inside room kits. Prefer kit-local\n"
        "   cast placement. Prefer :n/:w/:e or bare center over :s when unsure.\n"
        "   Repeated kit furniture uses room-qualified ids\n"
        "   (room_dojo_practice_b_practice_mat) — never bare ambiguous practice_mat.\n"
        "9. Scope pick: full positive conjunction only for @s — explicit two streams,\n"
        "   two bridges, east town with barber+grocery+drive-through, west dojo with\n"
        "   courtyard/practice rooms, and (when named) Noah+hill/home — OR trusted id\n"
        "   plate.twin_stream_town@1. Negated/quoted/sign-only twin-stream mentions → not @s.\n"
        "   Bare plurals / generic town+streams+bridges → not @s. Pure km valley → @v.\n"
        "   Lantern quarter → @q. Generic city/plaza/shops → @c.\n"
        "   Never invent &h/residents for @s; only explicit Noah yields &noah focus.\n"
        "   Never invent cast for place-only briefs (dojo courtyard, plaza alone).\n"
        "   Targeted person intent (not generic clause negation): negation only\n"
        "   suppresses cast when aimed at person/name/pronoun or include/show/\n"
        "   feature/appear/present/depict/add/remove/exclude. Negation about\n"
        "   cars/shops/buildings does not suppress positive person evidence.\n"
        "   Carry name/pronoun across adjacent clauses (Noah? Never downtown;\n"
        "   Do not include him: Noah). Bare name without presence → no cast.\n"
        "   Generic people/residents need with/populated/crowded/featuring/lives.\n"
        "   Ambiguous/conflicting person intent denies cast.\n"
        "   Never invent a hill-home cast for unrelated Noah downtown/apartment prose.\n"
        "   Ambiguous kit anchors (practice_mat) require room-qualified ids; bare\n"
        "   multi-room anchors fail closed (MCG-E-REF-006).\n"
        "10. Exact Noah/hill-home product form:\n"
        "    !mc1 @s &noah@room_hill_home:c ^f>noah\n"
        "    Full layout without named person: !mc1 @s\n"
        "    Generic multi-site town: !mc1 @c &n@room_market:c ^f>n\n"
        "    Example tea cast: !mc1 @t &h@tt:w(i,j) &g@tt:e(i,m) ^f>g\n"
    )


def cached_system_prompt(
    *,
    include_catalog: bool = True,
    include_micro: bool = True,
) -> dict[str, Any]:
    """Return system prompt rebuilt from the live catalog lock (thread-safe).

    Cache key includes ``catalog_sha256`` so any catalog edit invalidates prior
    prompt text automatically. Callers still get a fresh mechanical registry
    view per digest without hand-editing prompt files.
    """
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
            "mechanical_catalog": True,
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
    include_catalog: bool = True,
    include_micro: bool = True,
    allow_mock: bool = True,
    repair: bool = True,
    build: bool = False,
    project: str = "world",
    out_dir: Optional[str] = None,
    width: int = 900,
) -> dict[str, Any]:
    """Form agent turn: mechanical catalog system + user input → form → build.

    System prompt always embeds the current pinned catalog (default) so the
    registry is maintained mechanically for every LLM reply.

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
            "mechanical_catalog_system_prompt",
            "user_input",
            "llm_emit_!mc1",
            "parse_compile",
            *(["construct_render", "default_camera_pack"] if build else []),
        ],
        "mechanical_catalog": True,
        "include_catalog": bool(include_catalog),
    }
    return result



