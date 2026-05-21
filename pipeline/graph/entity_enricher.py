"""
Entity Enricher — Phase 2 historical / world / customs grounding.

Phase 1 emits ///CAST, ///LOCATION, ///PROP tags with mechanical visual
fields (age, build, hair, clothing, materials). Phase 2 prose writes the
scenes. Between converged Phase 2 prose and the Phase 3 graph build, this
module reads the story context (pitch + first scene drafts) and asks Grok
to rewrite the wardrobe / description fields so they include the era,
cultural setting, period customs, and world-grounded visual cues that
the downstream image models (nano-banana for cast composites, locations,
prop refs) need to produce period-correct visuals.

Without this step, Phase 4's reference build hands nano-banana a generic
"silk robe, dark hair, pale skin" prompt that the model resolves toward
a generic Hollywood face. With this step, the same character carries
"Heian-era court silk in layered junihitoe with hand-painted plum
blossom motif, oiled black hair pinned in osuberakashi style, period
courtesan makeup with high-set eyebrows" — the model now has enough
specificity to land in the right cultural / temporal envelope.

Wired in at the tail of `phase_2_creative_writer_rep` in run_pipeline.py
(after schema convergence + auto-coerce, before advance_phase 2->3).
Failures here log_warn and never block Phase 2 — this is enhancement,
not gating. A manifest.autoResolved entry is appended on success so the
Studio surfaces an "auto-resolved by pipeline" badge for transparency.

Toggle: MORPHEUSWIRE_PHASE2_ENTITY_ENRICH_ENABLE (default "0" = off).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from pipeline.llm.xai_client import DEFAULT_REASONING_MODEL, XAIClient


logger = logging.getLogger("graph.entity_enricher")

ENTITY_ENRICHER_MODEL = os.getenv("MORPHEUSWIRE_ENTITY_ENRICHER_MODEL", DEFAULT_REASONING_MODEL)
ENTITY_ENRICHER_TEMPERATURE = 0.4
ENTITY_ENRICHER_MAX_TOKENS = 1400
ENTITY_ENRICHER_MAX_CONCURRENT = 24

# Keep the line-anchored regexes in sync with pipeline/graph/parser/core.py.
_RE_CAST_LINE = re.compile(r"^(///CAST:\s*)(.+)$", re.MULTILINE)
_RE_LOCATION_LINE = re.compile(r"^(///LOCATION:\s*)(.+)$", re.MULTILINE)
_RE_PROP_LINE = re.compile(r"^(///PROP:\s*)(.+)$", re.MULTILINE)

# Captures key=value where value runs to the next pipe / EOL. Pipe is the
# canonical field separator in cc_parser._parse_tag_fields, so values are
# guaranteed pipe-free.
def _field_re(key: str) -> re.Pattern[str]:
    """Capture key=value where value runs to the next pipe / EOL.

    Three groups: (key=) (inner_value_stripped) (trailing_whitespace_or_empty).
    Splitting trailing whitespace lets us preserve the original ' | ' spacing
    when we re-emit the line — otherwise a sanitized .strip()'d new value
    would collapse the gap to 'value| next' which still parses but reads
    ugly in the file and is harder to diff.
    """
    return re.compile(rf"(\b{re.escape(key)}=)([^|\n]*?)(\s*)(?=\||$)")


# ════════════════════════════════════════════════════════════════════════
# RESPONSE SCHEMA
# ════════════════════════════════════════════════════════════════════════

_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["entity_id", "era", "cultural_grounding", "enriched_value"],
    "properties": {
        "entity_id": {"type": "string", "minLength": 1},
        "era": {
            "type": "string",
            "minLength": 1,
            "description": (
                "Time period and setting in 6-12 words. e.g. 'Heian Japan, 11th century, "
                "imperial court' or 'Tang dynasty silk-road merchant city, 9th century'."
            ),
        },
        "cultural_grounding": {
            "type": "string",
            "minLength": 1,
            "description": (
                "1-2 sentences naming the cultural / social customs that shape this "
                "entity's visual identity (e.g., courtesan-class dress codes, mourning "
                "rites, guild signifiers, religious orthodoxy)."
            ),
        },
        "enriched_value": {
            "type": "string",
            "minLength": 1,
            "description": (
                "The rewritten field value — period-correct, culturally grounded, "
                "concrete visual detail. NEVER include the pipe character '|'. "
                "For cast wardrobe: garment names, fabrics, period-correct silhouettes, "
                "hair treatments, accessories. For location: architecture vocabulary, "
                "materials, period-correct fixtures, era-specific atmosphere. For prop: "
                "make/material/origin in cultural terms. Stay under 320 characters."
            ),
        },
    },
}


_CAST_SYSTEM_PROMPT = """You enrich character visual descriptions with historical, cultural, and world-grounded period detail so downstream image models produce period-correct, culturally faithful visuals.

You will receive:
- A short story-world brief (era, setting, tone) inferred from the screenplay.
- The character's existing tag fields (id, name, role, age, gender, build, hair, skin, clothing, wardrobe, accessories, personality, arc).

Your job: rewrite the WARDROBE field so it carries the period and cultural signal the existing wardrobe is missing. Keep every concrete detail the original wardrobe already established (color, fit, distinguishing items) — do not contradict it. Add: era-correct garment names (junihitoe, kimono, qipao, doublet, kaftan, etc.), fabric and dye specificity (raw silk dyed with safflower; brocaded gold thread), hair and makeup treatment of the period (oiled coiffure with kanzashi pins; powdered queue), footwear of the period (geta, embroidered slippers, leather riding boots), and at most one signature accessory rooted in the world (a jade hairpin, a lacquered fan, a guild insignia).

Do NOT invent a new era if the brief is explicit — match the brief. Stay concrete and visual. Do not editorialize about character emotion. Keep it under 320 characters. NEVER include the pipe character '|' in the value.

Also return:
- era: the period in 6-12 words.
- cultural_grounding: 1-2 sentences naming the customs / class / rituals shaping this character's look.
"""

_LOCATION_SYSTEM_PROMPT = """You enrich location descriptions with historical, cultural, and world-grounded period detail so downstream image models render period-correct sets.

You will receive:
- A short story-world brief.
- The location's existing tag fields (id, name, type, atmosphere, material_palette, architecture, flora, description).

Your job: rewrite the DESCRIPTION field so it carries period and cultural signal. Keep every concrete detail in the existing description — do not contradict it. Add: era-correct architecture vocabulary (shoji screens, tatami matting, vaulted timber rafters; Roman travertine columns; carved jade lattice), period-correct fixtures (oil-paper lanterns, brass oil lamps, clay charcoal braziers), and material/finishing language matching the period (lacquered cedar, lime-washed plaster, hand-knotted wool). Anchor the atmosphere with a 1-2 word sensory cue rooted in the era (incense smoke, beeswax candles, sea-salt damp).

Do NOT invent a new era if the brief is explicit — match the brief. Stay concrete and visual. Keep it under 320 characters. NEVER include the pipe character '|' in the value.

Also return:
- era: the period in 6-12 words.
- cultural_grounding: 1-2 sentences naming the customs / function / class associated with this location.
"""

_PROP_SYSTEM_PROMPT = """You enrich prop descriptions with historical, cultural, and world-grounded period detail so downstream image models render period-correct objects.

You will receive:
- A short story-world brief.
- The prop's existing tag fields (id, name, description, significance, materials, associated_cast).

Your job: rewrite the DESCRIPTION field so it carries period and cultural signal. Keep every concrete detail in the existing description — do not contradict it. Add: era-correct make and origin (hand-blown Murano glass; Heian-era lacquerware with mother-of-pearl inlay; Tang dynasty bronze with patina), maker / guild / class implications, and period-correct visible wear or finish (verdigris on bronze; kintsugi gold seam on porcelain).

Do NOT invent a new era if the brief is explicit — match the brief. Stay concrete and visual. Keep it under 280 characters. NEVER include the pipe character '|' in the value.

Also return:
- era: the period in 6-12 words.
- cultural_grounding: 1-2 sentences naming the cultural function / ritual / status this prop signals.
"""


_WORLD_INFERENCE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["era", "cultural_envelope", "consistency_directive"],
    "properties": {
        "era": {
            "type": "string",
            "minLength": 1,
            "description": (
                "The single canonical period the project is set in, in 6-12 words. "
                "e.g. 'Tang Dynasty China, 9th century, imperial silk-road court' or "
                "'Edo Japan, 18th century, Yoshiwara pleasure district'. PICK ONE — "
                "if the source mixes cultural cues, choose the one most strongly "
                "supported by the prose / cast names / locations and lock it."
            ),
        },
        "cultural_envelope": {
            "type": "string",
            "minLength": 1,
            "description": (
                "2-3 sentences naming the cultural and social customs that shape "
                "the world: dress codes, social hierarchy, religious / ritual frame, "
                "vernacular architecture, material palette."
            ),
        },
        "consistency_directive": {
            "type": "string",
            "minLength": 1,
            "description": (
                "1-2 sentences specifying what every cast / location / prop must "
                "share to read as one coherent world. e.g. 'Every character wears "
                "Edo-period Japanese garments — kimono with obi, geta or zori "
                "footwear, oiled chignon hair. Every location uses shoji screens, "
                "tatami, paper lanterns. Do NOT mix in Chinese or Korean elements.' "
                "This is the rule the per-entity enrichment will be held to."
            ),
        },
    },
}


_WORLD_INFERENCE_SYSTEM_PROMPT = """You are a story-world historian. Given a story brief that may carry mixed or ambiguous cultural cues, you LOCK IN one canonical era and one cultural envelope that the entire project will be rendered against.

Many briefs accidentally mix cultures (e.g. Chinese names alongside the word "kimono"; "Madame" alongside Asian titles; characters described with Western terms living in an Eastern setting). Your job is to read past those slips, identify the period and culture that most strongly anchors the story, and pick that one.

Return:
- era: 6-12 words pinning the period and place. Pick ONE.
- cultural_envelope: 2-3 sentences on the dress codes, social hierarchy, ritual frame, and material palette of that world.
- consistency_directive: 1-2 sentences in imperative voice, telling a downstream visual artist what every character / location / prop in this project MUST share to belong to one coherent world. Be explicit about what to include AND what to exclude (e.g. "do not mix in Korean elements").

Be decisive. The downstream pipeline will follow your call exactly — every cast member, every set, every prop will be enriched against this single envelope. Do not hedge."""


# ════════════════════════════════════════════════════════════════════════
# STORY-WORLD CONTEXT BRIEF
# ════════════════════════════════════════════════════════════════════════

def _read_text_safe(path: Path, max_bytes: int = 200_000) -> str:
    try:
        if path.exists() and path.is_file():
            return path.read_text(encoding="utf-8", errors="replace")[:max_bytes]
    except Exception:  # noqa: bare-except-ok
        return ""
    return ""


def _gather_story_world_brief(project_dir: Path) -> str:
    """Build a short story-world brief from pitch + scene drafts.

    The brief gives Grok enough context to infer era/setting without
    feeding it the full screenplay (which would burn tokens and risk
    Grok lifting wardrobe verbatim from prose, which we want to grow
    BEYOND, not transcribe). Targets ~6-10K chars total.
    """

    fragments: list[str] = []

    # Web gateway uploads land in source_files/ via /api/projects/{id}/concept/upload,
    # so source_files takes precedence — that's where production pitches actually
    # live. Local pipeline tests sometimes use root pitch.md / seed.md / inputs/.
    candidates = [
        project_dir / "source_files" / "pitch.md",
        project_dir / "source_files" / "seed.md",
        project_dir / "source_files" / "source.md",
        project_dir / "source_files" / "story_seed.txt",
        project_dir / "pitch.md",
        project_dir / "seed.md",
        project_dir / "source.md",
        project_dir / "inputs" / "pitch.md",
        project_dir / "inputs" / "seed.md",
        project_dir / "inputs" / "source.md",
    ]
    for cand in candidates:
        text = _read_text_safe(cand, max_bytes=20_000)
        if text.strip():
            fragments.append(f"### {cand.name}\n{text.strip()}\n")
            break

    # Catch-all for source_files/*.md and inputs/*.md uploads with arbitrary
    # filenames. The web upload preserves the user's original filename, so a
    # pitch named "pitch-flower-courtesan.md" or "MyScript.md" would slip
    # past the named-candidate list above. This sweep grabs every markdown
    # in source_files / inputs / and the project root that we haven't already
    # picked up, capped so we don't burn the entire token budget on one file.
    sweep_dirs = [
        project_dir / "source_files",
        project_dir / "inputs",
    ]
    for sweep in sweep_dirs:
        if not sweep.exists():
            continue
        for path in sorted(sweep.glob("*.md")):
            if any(path == c for c in candidates):
                continue
            text = _read_text_safe(path, max_bytes=12_000)
            if text.strip():
                fragments.append(f"### {sweep.name}/{path.name}\n{text.strip()}\n")
            if sum(len(f) for f in fragments) > 25_000:
                break

    onboarding_candidates = [
        project_dir / "source_files" / "onboarding_config.json",
        project_dir / "onboarding_config.json",
    ]
    onboarding = next((p for p in onboarding_candidates if p.exists()), onboarding_candidates[-1])
    raw_onboarding = _read_text_safe(onboarding, max_bytes=12_000)
    if raw_onboarding.strip():
        try:
            data = json.loads(raw_onboarding)
            era_hints = []
            for key in ("era", "world", "setting", "tone", "genre", "logline"):
                val = data.get(key) if isinstance(data, dict) else None
                if isinstance(val, str) and val.strip():
                    era_hints.append(f"- {key}: {val.strip()}")
            if era_hints:
                fragments.append("### onboarding_config.json (extracted)\n" + "\n".join(era_hints) + "\n")
        except Exception:  # noqa: bare-except-ok
            pass

    scenes_dir = project_dir / "creative_output" / "scenes"
    if scenes_dir.exists():
        scene_files = sorted(scenes_dir.glob("scene_*_draft.md"))[:2]
        for sf in scene_files:
            text = _read_text_safe(sf, max_bytes=12_000)
            if text.strip():
                fragments.append(f"### {sf.name}\n{text.strip()}\n")

    if not fragments:
        skel = _read_text_safe(project_dir / "creative_output" / "outline_skeleton.md", max_bytes=8_000)
        if skel.strip():
            fragments.append("### outline_skeleton.md (excerpt)\n" + skel.strip() + "\n")

    brief = "\n".join(fragments).strip()
    if len(brief) > 30_000:
        brief = brief[:30_000] + "\n\n[truncated]"
    return brief


# ════════════════════════════════════════════════════════════════════════
# TAG PARSING (lightweight — separate from cc_parser to avoid cycles)
# ════════════════════════════════════════════════════════════════════════

def _split_fields(line_body: str) -> list[tuple[str, str]]:
    segments = line_body.split(" | ")
    if len(segments) == 1:
        segments = line_body.split("|")
    pairs: list[tuple[str, str]] = []
    for seg in segments:
        seg = seg.strip()
        m = re.match(r"([\w\-]+)\s*=\s*(.*)$", seg)
        if m:
            pairs.append((m.group(1).strip(), m.group(2).strip()))
    return pairs


def _fields_to_dict(line_body: str) -> dict[str, str]:
    return {k: v for k, v in _split_fields(line_body)}


def _replace_field_value(line_body: str, key: str, new_value: str) -> tuple[str, bool]:
    """Replace key=value in line_body with key=new_value. Pipe-safe.

    Returns (new_line_body, replaced). If the key isn't present, returns
    line_body unchanged with replaced=False — the caller can choose to
    append.
    """

    sanitized = new_value.replace("|", "/").strip()
    pattern = _field_re(key)
    matched = False

    def _sub(m: re.Match[str]) -> str:
        nonlocal matched
        matched = True
        # Preserve the original trailing whitespace (group 3) so ' | '
        # spacing stays intact across replacement.
        return m.group(1) + sanitized + m.group(3)

    new_body = pattern.sub(_sub, line_body, count=1)
    return new_body, matched


def _append_field(line_body: str, key: str, value: str) -> str:
    sanitized = value.replace("|", "/").strip()
    if not sanitized:
        return line_body
    sep = " | " if " | " in line_body else "|"
    return f"{line_body.rstrip()}{sep}{key}={sanitized}"


# ════════════════════════════════════════════════════════════════════════
# GROK CALL
# ════════════════════════════════════════════════════════════════════════

async def _infer_world(
    *,
    client: XAIClient,
    world_brief: str,
) -> dict[str, str]:
    """Lock in one canonical era + cultural envelope for the project.

    Without this pre-pass, each per-entity enrichment call infers its
    own era from the brief, and a brief with mixed cues (the
    flower-courtesan pitch uses Chinese names alongside "kimono")
    yields one cast in Edo Japan, another in Ming China, a third in
    Qing China — all in the same project. Locking the era here and
    threading it into every per-entity prompt keeps the world
    coherent.
    """
    user_message = (
        "STORY-WORLD BRIEF:\n"
        f"{world_brief}\n\n"
        "---\n\nLock the canonical era and cultural envelope for this project."
    )
    try:
        result = await client.generate_json(
            system_prompt=_WORLD_INFERENCE_SYSTEM_PROMPT,
            prompt=user_message,
            schema=_WORLD_INFERENCE_SCHEMA,
            model=ENTITY_ENRICHER_MODEL,
            temperature=0.2,
            max_tokens=900,
            cache_key="entity_enricher:world_inference",
            task_hint="entity_enrichment",
            schema_name="world_inference",
        )
    except Exception as exc:
        logger.warning("entity_enricher world inference failed: %s: %s",
                       type(exc).__name__, exc)
        return {}
    return {
        "era": str(result.get("era") or "").strip(),
        "cultural_envelope": str(result.get("cultural_envelope") or "").strip(),
        "consistency_directive": str(result.get("consistency_directive") or "").strip(),
    }


async def _enrich_one(
    *,
    client: XAIClient,
    api_key: str,
    system_prompt: str,
    entity_kind: str,
    entity_id: str,
    entity_payload: dict[str, Any],
    world_brief: str,
    world_lock: dict[str, str] | None = None,
) -> dict[str, Any]:
    locked_section = ""
    if world_lock and world_lock.get("era"):
        locked_section = (
            "WORLD LOCK — every entity in this project must belong to this exact world. "
            "Use this era and stay inside its cultural envelope. Do not drift to a "
            "neighboring culture or period.\n"
            f"  era: {world_lock['era']}\n"
            f"  cultural_envelope: {world_lock.get('cultural_envelope','')}\n"
            f"  consistency_directive: {world_lock.get('consistency_directive','')}\n\n"
            "Set the response 'era' field to the locked era VERBATIM.\n\n---\n\n"
        )
    user_message = (
        f"{locked_section}"
        "STORY-WORLD BRIEF:\n"
        f"{world_brief}\n\n"
        f"---\n\nENTITY ({entity_kind}):\n"
        f"{json.dumps(entity_payload, ensure_ascii=False, indent=2)}\n\n"
        "Return the JSON object only. The 'enriched_value' must be the "
        "rewritten target field, not a wrapper."
    )
    try:
        result = await client.generate_json(
            system_prompt=system_prompt,
            prompt=user_message,
            schema=_RESPONSE_SCHEMA,
            model=ENTITY_ENRICHER_MODEL,
            temperature=ENTITY_ENRICHER_TEMPERATURE,
            max_tokens=ENTITY_ENRICHER_MAX_TOKENS,
            cache_key=f"entity_enricher:{entity_kind}:{entity_id}",
            task_hint="entity_enrichment",
            schema_name="entity_enrichment",
        )
    except Exception as exc:
        logger.warning("entity_enricher %s %s failed: %s: %s",
                       entity_kind, entity_id, type(exc).__name__, exc)
        return {"entity_id": entity_id, "error": f"{type(exc).__name__}: {exc}"}

    result["entity_id"] = entity_id
    enriched = str(result.get("enriched_value") or "").strip()
    if not enriched:
        return {"entity_id": entity_id, "error": "empty_enriched_value"}
    if "|" in enriched:
        enriched = enriched.replace("|", "/")
        result["enriched_value"] = enriched
    if len(enriched) > 600:
        result["enriched_value"] = enriched[:600].rstrip()
    return result


async def _gather_results(
    *,
    api_key: str,
    cast_jobs: list[dict[str, Any]],
    location_jobs: list[dict[str, Any]],
    prop_jobs: list[dict[str, Any]],
    world_brief: str,
    max_concurrent: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, str]]:
    client = XAIClient(api_key=api_key)

    # Step 1: lock the world. Single sequential call so the per-entity
    # fan-out below has the canonical era to enforce. If it fails we
    # fall back to per-entity inference (legacy behavior) — better
    # than blocking enrichment entirely.
    world_lock = await _infer_world(client=client, world_brief=world_brief)

    semaphore = asyncio.Semaphore(max_concurrent)

    async def _bounded(system_prompt: str, kind: str, job: dict[str, Any]) -> dict[str, Any]:
        async with semaphore:
            return await _enrich_one(
                client=client,
                api_key=api_key,
                system_prompt=system_prompt,
                entity_kind=kind,
                entity_id=job["id"],
                entity_payload=job["fields"],
                world_brief=world_brief,
                world_lock=world_lock,
            )

    cast_coros = [_bounded(_CAST_SYSTEM_PROMPT, "cast", j) for j in cast_jobs]
    loc_coros = [_bounded(_LOCATION_SYSTEM_PROMPT, "location", j) for j in location_jobs]
    prop_coros = [_bounded(_PROP_SYSTEM_PROMPT, "prop", j) for j in prop_jobs]

    cast_results = await asyncio.gather(*cast_coros) if cast_coros else []
    loc_results = await asyncio.gather(*loc_coros) if loc_coros else []
    prop_results = await asyncio.gather(*prop_coros) if prop_coros else []
    return cast_results, loc_results, prop_results, world_lock


# ════════════════════════════════════════════════════════════════════════
# REWRITE OUTLINE SKELETON
# ════════════════════════════════════════════════════════════════════════

def _rewrite_skeleton(
    skeleton_text: str,
    *,
    cast_results: list[dict[str, Any]],
    location_results: list[dict[str, Any]],
    prop_results: list[dict[str, Any]],
) -> tuple[str, list[dict[str, Any]]]:
    """Apply enrichment results back to the outline_skeleton.md text.

    Returns (new_text, applied_log). The applied_log is a list of
    {kind, id, era, target_field} dicts for manifest stamping.
    """

    cast_by_id = {r["entity_id"]: r for r in cast_results if "error" not in r}
    loc_by_id = {r["entity_id"]: r for r in location_results if "error" not in r}
    prop_by_id = {r["entity_id"]: r for r in prop_results if "error" not in r}

    applied: list[dict[str, Any]] = []

    def _apply(line_re: re.Pattern[str], lookup: dict[str, dict[str, Any]],
               kind: str, target_field: str) -> str:
        nonlocal skeleton_text

        def _sub(m: re.Match[str]) -> str:
            prefix = m.group(1)
            body = m.group(2)
            fields = _fields_to_dict(body)
            entity_id = (fields.get("id") or "").strip()
            if not entity_id or entity_id not in lookup:
                return m.group(0)
            result = lookup[entity_id]
            new_value = str(result.get("enriched_value") or "").strip()
            if not new_value:
                return m.group(0)
            new_body, replaced = _replace_field_value(body, target_field, new_value)
            if not replaced:
                new_body = _append_field(body, target_field, new_value)
            era = str(result.get("era") or "").strip()
            cultural = str(result.get("cultural_grounding") or "").strip()
            if era and "era=" not in new_body:
                new_body = _append_field(new_body, "era", era)
            if cultural and "cultural_grounding=" not in new_body:
                new_body = _append_field(new_body, "cultural_grounding", cultural)
            applied.append({
                "kind": kind,
                "id": entity_id,
                "era": era,
                "target_field": target_field,
            })
            return f"{prefix}{new_body}"

        return line_re.sub(_sub, skeleton_text)

    skeleton_text = _apply(_RE_CAST_LINE, cast_by_id, "cast", "wardrobe")
    skeleton_text = _apply(_RE_LOCATION_LINE, loc_by_id, "location", "description")
    skeleton_text = _apply(_RE_PROP_LINE, prop_by_id, "prop", "description")

    return skeleton_text, applied


# ════════════════════════════════════════════════════════════════════════
# PUBLIC ENTRY POINT
# ════════════════════════════════════════════════════════════════════════

class EntityEnrichmentResult:
    def __init__(
        self,
        *,
        applied: list[dict[str, Any]],
        cast_count: int,
        location_count: int,
        prop_count: int,
        errors: list[dict[str, Any]],
        skipped_already_enriched: int,
        world_lock: dict[str, str] | None = None,
    ) -> None:
        self.applied = applied
        self.cast_count = cast_count
        self.location_count = location_count
        self.prop_count = prop_count
        self.errors = errors
        self.skipped_already_enriched = skipped_already_enriched
        self.world_lock = world_lock or {}

    def summary(self) -> dict[str, Any]:
        return {
            "applied": len(self.applied),
            "cast": self.cast_count,
            "location": self.location_count,
            "prop": self.prop_count,
            "errors": len(self.errors),
            "skipped_already_enriched": self.skipped_already_enriched,
            "world_lock_era": self.world_lock.get("era", ""),
        }


def _collect_jobs(
    skeleton_text: str,
    line_re: re.Pattern[str],
    *,
    target_field: str,
) -> tuple[list[dict[str, Any]], int]:
    """Return (jobs_to_run, skipped_count). A line that already carries an
    era= field is treated as already-enriched and skipped."""
    jobs: list[dict[str, Any]] = []
    skipped = 0
    for m in line_re.finditer(skeleton_text):
        body = m.group(2)
        fields = _fields_to_dict(body)
        entity_id = (fields.get("id") or "").strip()
        if not entity_id:
            continue
        if "era=" in body:
            skipped += 1
            continue
        jobs.append({"id": entity_id, "fields": fields, "target_field": target_field})
    return jobs, skipped


def run_entity_enrichment(
    project_dir: Path,
    *,
    api_key: Optional[str] = None,
    max_concurrent: int = ENTITY_ENRICHER_MAX_CONCURRENT,
    dry_run: bool = False,
) -> EntityEnrichmentResult:
    """Phase 2 tail: enrich CAST/LOCATION/PROP descriptions with era + cultural grounding.

    Reads outline_skeleton.md, calls Grok per entity, rewrites the
    target field in-place, writes the file back atomically. Idempotent
    via the era= sentinel — a re-run skips entities already carrying it.
    """

    project_dir = Path(project_dir)
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    if not skeleton_path.exists():
        raise FileNotFoundError(f"outline_skeleton.md not found at {skeleton_path}")

    skeleton_text = skeleton_path.read_text(encoding="utf-8")

    cast_jobs, cast_skipped = _collect_jobs(skeleton_text, _RE_CAST_LINE, target_field="wardrobe")
    loc_jobs, loc_skipped = _collect_jobs(skeleton_text, _RE_LOCATION_LINE, target_field="description")
    prop_jobs, prop_skipped = _collect_jobs(skeleton_text, _RE_PROP_LINE, target_field="description")

    total_jobs = len(cast_jobs) + len(loc_jobs) + len(prop_jobs)
    skipped_total = cast_skipped + loc_skipped + prop_skipped

    if total_jobs == 0:
        return EntityEnrichmentResult(
            applied=[],
            cast_count=0,
            location_count=0,
            prop_count=0,
            errors=[],
            skipped_already_enriched=skipped_total,
        )

    if dry_run:
        return EntityEnrichmentResult(
            applied=[
                {"kind": "cast", "id": j["id"], "era": "(dry-run)", "target_field": "wardrobe"}
                for j in cast_jobs
            ] + [
                {"kind": "location", "id": j["id"], "era": "(dry-run)", "target_field": "description"}
                for j in loc_jobs
            ] + [
                {"kind": "prop", "id": j["id"], "era": "(dry-run)", "target_field": "description"}
                for j in prop_jobs
            ],
            cast_count=len(cast_jobs),
            location_count=len(loc_jobs),
            prop_count=len(prop_jobs),
            errors=[],
            skipped_already_enriched=skipped_total,
        )

    if not api_key:
        api_key = os.environ.get("XAI_API_KEY", "") or os.environ.get("GROK_API_KEY", "")
    if not api_key:
        raise RuntimeError(
            "entity_enricher requires XAI_API_KEY (or GROK_API_KEY) to be set."
        )

    world_brief = _gather_story_world_brief(project_dir)
    if not world_brief.strip():
        world_brief = (
            "[no project pitch / scene drafts located — infer setting from the entity "
            "fields themselves and the names of other entities in the brief.]"
        )

    cast_results, location_results, prop_results, world_lock = asyncio.run(
        _gather_results(
            api_key=api_key,
            cast_jobs=cast_jobs,
            location_jobs=loc_jobs,
            prop_jobs=prop_jobs,
            world_brief=world_brief,
            max_concurrent=max_concurrent,
        )
    )

    new_text, applied = _rewrite_skeleton(
        skeleton_text,
        cast_results=cast_results,
        location_results=location_results,
        prop_results=prop_results,
    )

    errors: list[dict[str, Any]] = []
    for kind, results in (("cast", cast_results),
                          ("location", location_results),
                          ("prop", prop_results)):
        for r in results:
            if "error" in r:
                errors.append({
                    "kind": kind,
                    "id": r.get("entity_id"),
                    "error": r["error"],
                })

    if new_text != skeleton_text:
        backup = skeleton_path.with_suffix(skeleton_path.suffix + ".pre_enrich.bak")
        try:
            backup.write_text(skeleton_text, encoding="utf-8")
        except Exception:  # noqa: bare-except-ok
            pass
        tmp = skeleton_path.with_suffix(skeleton_path.suffix + ".tmp")
        tmp.write_text(new_text, encoding="utf-8")
        tmp.replace(skeleton_path)

    return EntityEnrichmentResult(
        applied=applied,
        cast_count=len(cast_jobs),
        location_count=len(loc_jobs),
        prop_count=len(prop_jobs),
        errors=errors,
        skipped_already_enriched=skipped_total,
        world_lock=world_lock,
    )


# ════════════════════════════════════════════════════════════════════════
# CLI ENTRY (for smoke-testing)
# ════════════════════════════════════════════════════════════════════════

def _cli() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Phase 2 entity enrichment (cast/location/prop).")
    parser.add_argument("--project-dir", required=True, type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--max-concurrent", type=int, default=ENTITY_ENRICHER_MAX_CONCURRENT)
    args = parser.parse_args()

    result = run_entity_enrichment(
        args.project_dir,
        max_concurrent=args.max_concurrent,
        dry_run=args.dry_run,
    )
    summary = result.summary()
    summary["timestamp"] = datetime.now(timezone.utc).isoformat()
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
