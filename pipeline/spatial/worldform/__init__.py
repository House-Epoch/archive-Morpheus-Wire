"""In-process WorldForm: symbols → geometry + meshes (cut machine envelopes).

Public ops
----------
- ``compile_command`` — parse/compile ``!mc1`` → hashes + geometry_index + mesh_index
- ``emit_command`` — World/Location slides → command line only (mock or LLM)
- ``primer`` — agent system primer (optional; not returned on compile)

Doctrine: LLM emits registry symbols only. Compiler expands to µu geometry and
mesh kinds. Results never embed nodes, vertices, or base64 images.
"""

from __future__ import annotations

from typing import Any, Mapping, Optional

from . import envelopes
from .adapters.geometry_index import index_construct
from .envelopes import (
    SPATIAL_CMD_RESULT_SCHEMA,
    assert_cut_envelope,
    command_hash,
    fail,
    ok_compile,
    ok_emit,
)

__all__ = [
    "SPATIAL_CMD_RESULT_SCHEMA",
    "assert_cut_envelope",
    "command_hash",
    "compile_command",
    "emit_command",
    "fail",
    "ok_compile",
    "ok_emit",
    "primer",
]


def primer(*, include_catalog: bool = False, include_micro: bool = True) -> str:
    from . import worldform as wf

    return wf.primer(include_catalog=include_catalog, include_micro=include_micro)


def compile_command(
    command: str,
    *,
    op: str = "spatial.form.compile",
) -> dict[str, Any]:
    """Compile a WorldForm command into a cut spatial_cmd_result envelope.

    Symbols resolve to geometry and/or meshes. Full construct is not returned
    in the envelope (load via construct_hash side channel if needed).
    """
    text = " ".join(str(command or "").split())
    if not text:
        return fail("EMPTY_COMMAND", "command is empty", op=op)
    try:
        from . import worldform as wf

        compiled = wf.compile_text(text)
    except Exception as exc:  # noqa: BLE001 — map to machine error codes
        code = getattr(exc, "code", None) or type(exc).__name__
        msg = getattr(exc, "message", None) or str(exc)
        # Unknown / invalid symbols fail closed
        code_s = str(code)
        if "UNKNOWN" in code_s.upper() or "ALIAS" in code_s.upper():
            code_s = "UNKNOWN_SYMBOL"
        elif not str(code).startswith("MCG-") and code_s == type(exc).__name__:
            code_s = "COMPILE_ERROR"
        return fail(code_s, str(msg)[:500], op=op, command=text, where="compile_text")

    plan = compiled.get("plan") if isinstance(compiled.get("plan"), Mapping) else {}
    construct = compiled.get("construct") if isinstance(compiled.get("construct"), Mapping) else {}
    hashes = compiled.get("hashes") if isinstance(compiled.get("hashes"), Mapping) else {}
    indexed = index_construct(construct, plan)

    return ok_compile(
        text,
        plan_hash=str(hashes.get("plan_sha256") or ""),
        construct_hash=str(hashes.get("construct_sha256") or ""),
        catalog_sha256=str(hashes.get("catalog_sha256") or ""),
        geometry=indexed.get("geometry_index"),
        meshes=indexed.get("mesh_index"),
        bindings=indexed.get("symbol_bindings"),
        op=op,
    )


def emit_command(
    world_slide: Optional[Mapping[str, Any]] = None,
    location_slide: Optional[Mapping[str, Any]] = None,
    *,
    brief: str = "",
    mock: bool = True,
    provider: str = "mock",
    op: str = "spatial.form.emit",
) -> dict[str, Any]:
    """Emit a single ``!mc1`` command from world/location slides (or free brief).

    Default ``mock=True`` uses keyword → locked packs (offline). Live LLM path
    requires provider keys and is opt-in via ``mock=False``.
    """
    text_brief = (brief or "").strip()
    if not text_brief:
        text_brief = _slides_to_brief(world_slide, location_slide)
    if not text_brief:
        return fail("EMPTY_BRIEF", "no world/location slide content", op=op)

    try:
        if mock or provider == "mock":
            from . import form_emit

            command = form_emit.mock_emit(text_brief)
        else:
            from . import form_emit

            result = form_emit.emit_worldform(text_brief, provider=provider)
            command = str(
                (result or {}).get("form")
                or (result or {}).get("command")
                or (result or {}).get("worldform")
                or ""
            )
            if not command and isinstance(result, str):
                command = result
    except Exception as exc:  # noqa: BLE001
        return fail(
            "EMIT_ERROR",
            f"{type(exc).__name__}: {exc}"[:500],
            op=op,
            where="emit",
        )

    command = " ".join(str(command or "").split())
    if not command.lower().startswith("!mc1"):
        return fail(
            "NOT_WORLD_FORM",
            "emit did not produce a !mc1 command",
            op=op,
            command=command,
        )
    # Hard char budget for clean machine read of agent output
    if len(command) > 280:
        return fail(
            "COMMAND_TOO_LONG",
            f"command length {len(command)} exceeds 280 char budget",
            op=op,
            command=command[:280],
        )
    return ok_emit(command, op=op)


def _slides_to_brief(
    world_slide: Optional[Mapping[str, Any]],
    location_slide: Optional[Mapping[str, Any]],
) -> str:
    """Compact brief from graph node slides (ids/names/domain only)."""
    bits: list[str] = []
    for slide, label in ((world_slide, "world"), (location_slide, "location")):
        if not isinstance(slide, Mapping):
            continue
        name = str(slide.get("name") or slide.get("id") or "").strip()
        domain = str(
            slide.get("domain")
            or slide.get("architecture_style")
            or slide.get("kind")
            or slide.get("function")
            or ""
        ).strip()
        desc = str(slide.get("description") or slide.get("appearance") or "").strip()
        interior = slide.get("interior")
        exterior = slide.get("exterior")
        scope = ""
        if exterior is True or str(slide.get("scope") or "").lower() == "exterior":
            scope = "exterior"
        elif interior is True or str(slide.get("scope") or "").lower() == "interior":
            scope = "interior"
        chunk = " ".join(p for p in (label, name, domain, scope, desc[:160]) if p)
        if chunk:
            bits.append(chunk)
    return ". ".join(bits)
