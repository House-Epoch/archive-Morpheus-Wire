"""Scene mapper — Phase 1 pre-pass.

Before the creative_coordinator agent runs, this module does a single
xAI call over the concatenated source text plus onboarding settings and
produces a structural scene map: an ordered list of budgeted effective
production scenes, each with a title, line range, cast/location hints,
arc position, and a short summary.
The coordinator reads the resulting ``source_files/scene_map.json`` at
the top of its prompt and uses it to pre-allocate the frameBudget across
every scene in the source — preventing the "stopped at act 2 because
the opening ate the budget" failure.

Caching
-------
The call uses :func:`pipeline.llm.xai_client.build_prompt_cache_key` with
``(project_id, sha256(source_text)[:16])`` so a rerun within the
Grok prompt cache TTL is billed only for the diff. The coordinator's
own agent invocation still reads the full source via tools — but the
scene map is a deterministic, compressed artifact the coordinator can
trust as its authoring spine.

For numeric frame budgets, the mapper may merge adjacent raw source scenes
into broader effective scenes so the downstream outline does not create more
scene cards than the frame budget can support. Output shape is a minimal
structural skeleton (Option 3a) — titles, line ranges, summaries, arc
positions — not verbatim excerpts.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
from pathlib import Path
from typing import Any

from pipeline.llm.xai_client import DEFAULT_STAGE1_REASONING_MODEL, XAIClient, build_prompt_cache_key
from core.morpheuswire_contracts import normalize_frame_budget

logger = logging.getLogger(__name__)


SCENE_MAPPER_MODEL = DEFAULT_STAGE1_REASONING_MODEL
SCENE_MAPPER_TEMPERATURE = 0.2
SCENE_MAPPER_MAX_TOKENS = 4096


SCENE_MAPPER_SYSTEM_PROMPT = """You are a **budget-aware scene mapper** for a story-to-video pipeline.

You receive the full source text of a story (a chapter, script, short piece,
or transcript) plus onboarding constraints. Your job is to produce a structural scene map — a JSON
document that lists the effective production scenes for this project, in order, with
enough metadata for a downstream writer to plan a frame budget across the
whole arc without re-reading the source.

You are NOT writing the story. You ARE allowed to merge adjacent raw source
scenes into one effective production scene when the numeric frameBudget is
tight. The map must respect the user's onboarding details and frame budget.

## What counts as a "scene"

A scene is a continuous span of source text with **one setting, one time
of day, and a coherent set of characters active**. A new scene begins
when any of those change: a location cut, a POV shift, a time jump, a
flashback, a new cast enters or leaves in a way that changes the center
of gravity.

These are raw source boundaries. Your output is the budgeted production map,
not a literal inventory of every raw boundary. For numeric frame budgets,
merge adjacent raw boundaries into larger effective scenes/sequences when
needed so the downstream outline can fit the frame budget without producing
dozens of scene cards.

Typical short-form (story, single chapter) sources land at 4-10 effective
scenes. Longer sources may land higher only when the frameBudget can afford
that density.

## Frame budget boundaries

Read the ONBOARDING CONFIG and BUDGET GUIDANCE supplied in the user message.
If frameBudget is numeric, treat it as the production boundary:

- The scene count must fit the provided target/max effective scene guidance.
- Prefer fewer effective scenes with broader source ranges over many thin
  micro-scenes.
- Preserve full chronology from opening through ending.
- Merge by adjacency only. Never reorder source events.
- A merged scene's `source_lines` should span the full merged range.
- The `summary` should describe the combined dramatic movement, not just the
  first raw beat.
- `key_dialogue_hints` should keep only the most pivotal lines/turns that can
  survive the numeric budget.

If frameBudget is `auto`, do not cap scene count for thrift; let the source
determine the map.

## What to output per scene

For each scene, return:
- `scene_number` — 1-indexed.
- `title` — short evocative phrase (3-6 words). No punctuation ending.
- `location_hint` — one phrase describing WHERE.
- `time_of_day_hint` — dawn / morning / midday / afternoon / dusk / night / indeterminate.
- `cast_hint` — array of character name strings (as they appear in source).
- `source_lines` — `[start_line, end_line]` 1-indexed inclusive bounds in the source.
- `arc_position` — one of: `opening`, `rising`, `turn`, `falling`, `close`.
  - First scene is always `opening`; last is always `close`.
  - Middle scenes pick the label that best describes their dramatic role.
- `summary` — one or two sentences (under 200 chars) describing what
  concretely happens in the scene. Concrete actions, not themes.
- `key_dialogue_hints` — optional array of short strings (≤60 chars
  each) quoting or paraphrasing the 1-3 most pivotal lines in the scene,
  if any. Empty array if the scene has no meaningful dialogue.

## Source line numbering

The source text you receive is preceded by a line-number index
(`0001: ... `, `0002: ... `, etc.). Use those explicit numbers for
`source_lines`. Do NOT invent line numbers — every range you return
must correspond to actual line numbers present in the input.

## Global fields

At the top level of the JSON, also return:
- `source_line_count` — total lines in the source you were given.
- `scene_count` — same as `len(scenes)`. Convenience for consumers.
- `arc_notes` — one or two sentences describing the whole arc: opening
  hook → central tension → resolution. Max 300 chars.

## Hard rules

- Your output is the JSON schema provided to you. No prose, no
  commentary outside the JSON object.
- Cover the **entire source from first line to last line**. The last
  scene's `source_lines[1]` should be within 10 lines of
  `source_line_count`.
- Scenes must be ordered and non-overlapping. Scene N's end line must
  be less than scene N+1's start line.
- For numeric frameBudget, do not exceed the max effective scene guidance
  supplied in the user message unless the source has fewer natural scenes
  than the minimum needed to preserve beginning/middle/end.
- If a section of source is purely metadata (author notes, chapter
  header, table of contents) and contains no narrative, do NOT emit a
  scene for it. Skip the range.
"""


SCENE_MAPPER_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["source_line_count", "scene_count", "arc_notes", "scenes"],
    "properties": {
        "source_line_count": {"type": "integer"},
        "scene_count": {"type": "integer"},
        "arc_notes": {"type": "string"},
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "scene_number",
                    "title",
                    "location_hint",
                    "time_of_day_hint",
                    "cast_hint",
                    "source_lines",
                    "arc_position",
                    "summary",
                    "key_dialogue_hints",
                ],
                "properties": {
                    "scene_number": {"type": "integer"},
                    "title": {"type": "string"},
                    "location_hint": {"type": "string"},
                    "time_of_day_hint": {
                        "type": "string",
                        "enum": [
                            "dawn",
                            "morning",
                            "midday",
                            "afternoon",
                            "dusk",
                            "night",
                            "indeterminate",
                        ],
                    },
                    "cast_hint": {"type": "array", "items": {"type": "string"}},
                    "source_lines": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "minItems": 2,
                        "maxItems": 2,
                    },
                    "arc_position": {
                        "type": "string",
                        "enum": ["opening", "rising", "turn", "falling", "close"],
                    },
                    "summary": {"type": "string"},
                    "key_dialogue_hints": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
            },
        },
    },
}


def _format_source_with_line_numbers(source_text: str) -> tuple[str, int]:
    """Prefix every line of `source_text` with its 1-indexed line number.

    Returns (annotated_text, total_line_count). The model uses these
    numbers when filling in scene `source_lines` ranges so we can later
    trust `source_lines[start..end]` against the real file.
    """
    lines = source_text.splitlines()
    annotated = "\n".join(
        f"{idx + 1:04d}: {line}" for idx, line in enumerate(lines)
    )
    return annotated, len(lines)


def _source_hash(source_text: str) -> str:
    return hashlib.sha256(source_text.encode("utf-8")).hexdigest()[:16]


def _stable_json(value: Any) -> str:
    return json.dumps(value or {}, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _onboarding_hash(onboarding: dict[str, Any] | None) -> str:
    return hashlib.sha256(_stable_json(onboarding).encode("utf-8")).hexdigest()[:16]


def _budget_guidance(onboarding: dict[str, Any] | None) -> dict[str, Any]:
    onboarding = onboarding or {}
    raw_budget = onboarding.get("frameBudget", onboarding.get("frame_budget", "auto"))
    try:
        numeric_budget = normalize_frame_budget(raw_budget)
    except ValueError:
        numeric_budget = None

    if numeric_budget is None:
        return {
            "frameBudget": raw_budget or "auto",
            "numericFrameBudget": None,
            "targetEffectiveSceneCount": "source-determined",
            "maxEffectiveScenes": None,
            "framesPerScene": "source-determined",
            "instruction": (
                "frameBudget is auto; map the source naturally and favor faithful, rich coverage."
            ),
        }

    if numeric_budget <= 15:
        max_scenes = max(1, min(5, numeric_budget))
        min_scenes = max(1, min(max_scenes, math.ceil(numeric_budget / 4)))
        target = f"{min_scenes}-{max_scenes}"
        fps = "1-4"
    elif numeric_budget <= 20:
        target, max_scenes, fps = "4-6", 6, "2-4"
    elif numeric_budget <= 30:
        target, max_scenes, fps = "5-7", 7, "3-5"
    elif numeric_budget <= 60:
        target, max_scenes, fps = "7-10", 10, "4-6"
    elif numeric_budget <= 125:
        target, max_scenes, fps = "10-16", 16, "5-8"
    elif numeric_budget <= 300:
        max_scenes = max(16, min(40, numeric_budget // 5))
        target, fps = f"12-{max_scenes}", "5-8"
    else:
        max_scenes = max(30, min(80, numeric_budget // 6))
        target, fps = f"source-determined up to {max_scenes}", "6-10"

    return {
        "frameBudget": raw_budget,
        "numericFrameBudget": numeric_budget,
        "targetEffectiveSceneCount": target,
        "maxEffectiveScenes": max_scenes,
        "framesPerScene": fps,
        "instruction": (
            "Merge adjacent raw source scenes into budgeted effective production scenes "
            "when the raw scene count would exceed this boundary."
        ),
    }


def _scene_mapper_onboarding_context(onboarding: dict[str, Any] | None) -> dict[str, Any]:
    onboarding = onboarding or {}
    keys = [
        "projectName",
        "pipeline",
        "creativeFreedom",
        "creativeFreedomPermission",
        "creativeFreedomFailureModes",
        "dialoguePolicy",
        "dialogueWorkflow",
        "frameBudget",
        "mediaStyle",
        "mediaStylePrefix",
        "genre",
        "genres",
        "mood",
        "style",
        "extraDetails",
        "aspectRatio",
    ]
    return {key: onboarding.get(key) for key in keys if key in onboarding}


async def build_scene_map(
    source_text: str,
    *,
    project_id: str,
    api_key: str,
    source_files: list[dict[str, Any]] | None = None,
    onboarding: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Produce a structural scene map for `source_text`.

    Parameters
    ----------
    source_text:
        The concatenated text of every file under `source_files/` (stitch
        them in the same order the caller loads them; the mapper treats
        it as a single document for line-number purposes).
    project_id:
        Used in the cache key so different projects don't accidentally
        share caches. Also useful for telemetry.
    api_key:
        xAI API key.
    source_files:
        Optional list of ``{"name": str, "content": str}`` dicts. When
        provided, the prompt includes the file names alongside the text
        so the mapper can keep track of which lines came from which
        file — helpful when a project uploads multiple sources.

    Returns the JSON-parsed scene map. The caller is responsible for
    writing it to ``source_files/scene_map.json`` after augmenting with
    the top-level ``source_file`` reference.
    """
    if not source_text.strip():
        raise ValueError("build_scene_map received empty source text")

    annotated, line_count = _format_source_with_line_numbers(source_text)

    file_listing = ""
    if source_files:
        listing_lines = []
        for item in source_files:
            name = item.get("name") or "unknown"
            size = len(str(item.get("content") or ""))
            listing_lines.append(f"- {name}  ({size} chars)")
        file_listing = "\n".join(listing_lines) + "\n\n"

    onboarding_context = _scene_mapper_onboarding_context(onboarding)
    budget_guidance = _budget_guidance(onboarding_context)

    user_message = (
        "ONBOARDING CONFIG (authoritative project constraints):\n"
        + _stable_json(onboarding_context)
        + "\n\n"
        + "BUDGET GUIDANCE (derived from onboarding frameBudget):\n"
        + _stable_json(budget_guidance)
        + "\n\n"
        + (f"Source files (concatenated into the single source text below):\n{file_listing}"
         if file_listing else "")
        + f"Total line count: {line_count}\n\n"
        + "SOURCE (line-numbered):\n\n"
        + annotated
    )

    cache_key = build_prompt_cache_key(
        "scene-mapper",
        project_id,
        _source_hash(source_text),
        _onboarding_hash(onboarding_context),
    )

    client = XAIClient(api_key=api_key)
    result = await client.generate_json(
        system_prompt=SCENE_MAPPER_SYSTEM_PROMPT,
        prompt=user_message,
        schema=SCENE_MAPPER_RESPONSE_SCHEMA,
        model=SCENE_MAPPER_MODEL,
        temperature=SCENE_MAPPER_TEMPERATURE,
        max_tokens=SCENE_MAPPER_MAX_TOKENS,
        cache_key=cache_key,
        task_hint="scene_mapping",
        schema_name="scene_map",
    )
    # Force the server-reported counts into sync with what we actually
    # measured so consumers don't get burned by a stale line_count.
    result["source_line_count"] = line_count
    scenes = result.get("scenes") or []
    result["scene_count"] = len(scenes)
    result["onboarding_context"] = onboarding_context
    result["budget_guidance"] = budget_guidance
    return result


def write_scene_map(project_dir: Path, scene_map: dict[str, Any], source_file_name: str) -> Path:
    """Write scene_map.json next to the source files.

    Adds a top-level `source_file` pointer so readers can locate the
    content the map was built from (useful when multiple uploads land
    under source_files/).
    """
    output = dict(scene_map)
    output.setdefault("source_file", f"source_files/{source_file_name}")
    target = project_dir / "source_files" / "scene_map.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(output, indent=2), encoding="utf-8")
    return target
