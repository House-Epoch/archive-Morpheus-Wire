"""Targeted delta-agent repair for phase graph findings.

Deterministic fixes run first. Remaining hard semantic findings can request a
bounded LLM delta that patches only the cited paths — never a full rewrite.
"""

from __future__ import annotations

import json
import logging
from copy import deepcopy
from typing import Any, Awaitable, Callable

from storyatom.v12.dialogue import sanitize_dialogue_turns, validate_dialogue, validate_source_exactness
from storyatom.v12.findings import Finding

log = logging.getLogger("storyatom.v12.delta_repair")

ChatJson = Callable[..., Awaitable[Any]]


def dialogue_findings(turns: list[dict[str, Any]], *, cast_ids: set[str], source_text: str | None = None, accepted_delta_ids: set[str] | None = None) -> list[Finding]:
    findings: list[Finding] = []
    try:
        validate_dialogue(turns, cast_ids=cast_ids)
    except ValueError as exc:
        findings.append(
            Finding(
                severity="error",
                code="DIALOGUE_SEMANTIC_INVALID",
                phase_owner="story",
                path="$.dialogue_turns",
                evidence={"message": str(exc)},
                repair_route="story",
                message=str(exc),
            )
        )
    if source_text is not None:
        try:
            validate_source_exactness(turns, source_text, accepted_delta_ids=accepted_delta_ids)
        except ValueError as exc:
            findings.append(
                Finding(
                    severity="error",
                    code="DIALOGUE_SOURCE_EXACTNESS",
                    phase_owner="story",
                    path="$.dialogue_turns",
                    evidence={"message": str(exc)},
                    repair_route="story",
                    message=str(exc),
                )
            )
    return findings


def apply_deterministic_story_deltas(
    story: dict[str, Any],
    *,
    cast_ids: set[str],
    source_text: str | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    out = deepcopy(story)
    turns, deltas = sanitize_dialogue_turns(
        out.get("dialogue_turns") or [],
        cast_ids=cast_ids,
        source_text=source_text,
    )
    out["dialogue_turns"] = turns
    return out, deltas


async def repair_story_with_delta_agent(
    story: dict[str, Any],
    *,
    findings: list[Finding],
    cast_ids: set[str],
    source_excerpt: str,
    chat_json: ChatJson,
    max_rounds: int = 2,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Ask a delta agent to patch only failing dialogue paths, then re-sanitize."""
    current = deepcopy(story)
    lineage: list[dict[str, Any]] = []
    remaining = list(findings)
    for round_number in range(1, max_rounds + 1):
        if not remaining:
            break
        repair_system = (
            "You are a targeted Story Atom delta repair agent. "
            "Return ONLY a JSON object: "
            '{"schema_version":"1.2","patches":[{"op":"replace","path":"/dialogue_turns/<index>/<field>","value":...}]}. '
            "Rules: never invent new plot; never rewrite unrelated turns; "
            "speaker_cast_id must never appear in listener_cast_ids; "
            "source-origin dialogue text must remain an exact source substring; "
            "use only cast ids from the allowed set."
        )
        repair_user = json.dumps(
            {
                "findings": [item.to_dict() for item in remaining],
                "allowed_cast_ids": sorted(cast_ids),
                "dialogue_turns": current.get("dialogue_turns") or [],
                "source_excerpt_head": source_excerpt[:12000],
                "round": round_number,
            },
            ensure_ascii=False,
        )
        result = await chat_json(repair_system, repair_user, temperature=0.2, max_tokens=8192)
        content = getattr(result, "content", None) or str(result)
        try:
            document = json.loads(content)
        except json.JSONDecodeError:
            lineage.append({"round": round_number, "status": "parse_failed", "raw_head": content[:2000]})
            continue
        patches = document.get("patches") if isinstance(document, dict) else None
        if not isinstance(patches, list):
            lineage.append({"round": round_number, "status": "no_patches"})
            continue
        applied = 0
        turns = list(current.get("dialogue_turns") or [])
        for patch in patches:
            if not isinstance(patch, dict) or patch.get("op") != "replace":
                continue
            path = str(patch.get("path") or "")
            # Supported: /dialogue_turns/<index>/<field>
            parts = [part for part in path.split("/") if part]
            if len(parts) != 3 or parts[0] != "dialogue_turns":
                continue
            try:
                index = int(parts[1])
            except ValueError:
                continue
            field = parts[2]
            if index < 0 or index >= len(turns) or field in {"id", "order"}:
                continue
            if field == "text" and turns[index].get("origin") == "source":
                # Never let delta invent source wording; only allow exact source substrings.
                value = patch.get("value")
                if not isinstance(value, str) or value not in source_excerpt:
                    continue
            turns[index] = dict(turns[index])
            turns[index][field] = patch.get("value")
            applied += 1
        current["dialogue_turns"] = turns
        current, det = apply_deterministic_story_deltas(current, cast_ids=cast_ids, source_text=source_excerpt)
        remaining = dialogue_findings(
            current.get("dialogue_turns") or [],
            cast_ids=cast_ids,
            source_text=source_excerpt,
        )
        lineage.append(
            {
                "round": round_number,
                "status": "applied",
                "patches_applied": applied,
                "deterministic_deltas": det,
                "remaining": [item.to_dict() for item in remaining],
            }
        )
        if not remaining:
            break
    return current, lineage
