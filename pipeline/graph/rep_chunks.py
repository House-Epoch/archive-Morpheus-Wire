"""REP chunk engine — tag grammar, chunk extraction, lint suite, routing table,
and the mechanical contract assembler for the hybrid authoring path.

Implements Stage 3.1 + 3.3 of ``docs/rep_migration_workflow.md`` against the
approved spec in ``docs/rep_stage1_design_lock.md`` (§1.1 triage, §1.3
grammar/bijection/lints) and ``docs/rep_deepseek_execution_plan.md`` §2 M2/M3.

This module is INERT until ``MORPHEUSWIRE_PHASE2_AUTHORING_FORMAT=hybrid``:
nothing here is imported by the live pipeline yet. Everything is pure Python —
no LLM calls, no I/O beyond env reads (performed at call time so tests can
monkeypatch).

A *chunk* is one DeepSeek plain-text response: a labeled prose body followed by
terminal tag lines. Four chunk kinds exist per frame per round:
``story`` | ``blocking`` | ``image_start`` | ``video_resolve``.
"""

from __future__ import annotations

import copy
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any, Optional, Union

logger = logging.getLogger(__name__)

# ─── Env flags (design lock / execution plan §4) ────────────────────────────
# Names are module constants; VALUES are read at call time so tests (and the
# rollback story: "env flags only, no reverts") can flip behavior live.

ENV_AUTHORING_FORMAT = "MORPHEUSWIRE_PHASE2_AUTHORING_FORMAT"
ENV_CHUNK_MODEL = "MORPHEUSWIRE_PHASE2_CHUNK_MODEL"
ENV_REP_ROUNDS = "MORPHEUSWIRE_PHASE2_REP_ROUNDS"
ENV_REP_CONF_THRESHOLD = "MORPHEUSWIRE_PHASE2_REP_CONF_THRESHOLD"

DEFAULT_AUTHORING_FORMAT = "json"
DEFAULT_CHUNK_MODEL = ""  # empty → provider layer resolves the DeepSeek profile
DEFAULT_REP_ROUNDS = 2
DEFAULT_REP_CONF_THRESHOLD = 0.75


def authoring_format() -> str:
    """``json`` (today's behavior) or ``hybrid`` (chunk path). Read per call."""
    value = os.environ.get(ENV_AUTHORING_FORMAT, "").strip().lower()
    return value if value in ("json", "hybrid") else DEFAULT_AUTHORING_FORMAT


def chunk_model() -> str:
    """Chunk model override; empty string means 'use the DeepSeek profile'."""
    return os.environ.get(ENV_CHUNK_MODEL, DEFAULT_CHUNK_MODEL).strip()


def rep_rounds() -> int:
    raw = os.environ.get(ENV_REP_ROUNDS, "").strip()
    try:
        return int(raw) if raw else DEFAULT_REP_ROUNDS
    except ValueError:
        logger.warning("%s=%r is not an int; using default %d", ENV_REP_ROUNDS, raw, DEFAULT_REP_ROUNDS)
        return DEFAULT_REP_ROUNDS


def rep_conf_threshold() -> float:
    raw = os.environ.get(ENV_REP_CONF_THRESHOLD, "").strip()
    try:
        return float(raw) if raw else DEFAULT_REP_CONF_THRESHOLD
    except ValueError:
        logger.warning(
            "%s=%r is not a float; using default %s",
            ENV_REP_CONF_THRESHOLD, raw, DEFAULT_REP_CONF_THRESHOLD,
        )
        return DEFAULT_REP_CONF_THRESHOLD


# ─── Chunk kinds ─────────────────────────────────────────────────────────────

CHUNK_STORY = "story"
CHUNK_BLOCKING = "blocking"
CHUNK_IMAGE_START = "image_start"
CHUNK_VIDEO_RESOLVE = "video_resolve"
CHUNK_KINDS: tuple[str, ...] = (CHUNK_STORY, CHUNK_BLOCKING, CHUNK_IMAGE_START, CHUNK_VIDEO_RESOLVE)


# ─── Tag grammar (design lock §1.3) ─────────────────────────────────────────
# Extraction regex applied to terminal tag lines only; key=value tokens are
# order-free; unknown keys ignored (forward-compatible); a missing tag means
# deterministic fill downstream, never a parse failure.

TAG_RE = re.compile(r"\[(\w+)\s+([^\]]*)\]")
# key=value where value is either "double quoted" (spaces allowed) or a bare
# token (spaces via `_` by author convention; values kept verbatim — ids like
# cast_zane must never have their underscores rewritten).
_TOKEN_RE = re.compile(r'(\w+)=("[^"]*"|\S+)')
# A trailing unterminated `[` run (truncated model output).
_TRUNCATED_TAIL_RE = re.compile(r"\[[^\[\]]*$")
# [sens ...] content is exempt from motion-verb + world-space lints (§1.3).
_SENS_TAG_RE = re.compile(r"\[sens\s[^\]]*\]?", re.IGNORECASE)


@dataclass
class LintFinding:
    kind: str
    message: str
    severity: str = "warning"  # "error" | "warning" | "info"


@dataclass
class CastTag:
    """``[cast id= x= z= face= look= posture= ...]`` — world-space only."""
    id: Optional[str] = None
    x: Optional[float] = None
    z: Optional[float] = None
    face: Optional[str] = None       # cardinal or cast_id
    look: Optional[str] = None       # cast_id | camera | object
    posture: Optional[str] = None
    extras: dict[str, str] = field(default_factory=dict)


@dataclass
class CamTag:
    """``[cam mode= pos= face= h= targets= ...]`` — invalid ⇒ engine fallback."""
    mode: Optional[str] = None       # rig | focus | global
    pos: Optional[str] = None        # anchor:cardinal:dist
    face: Optional[str] = None       # cardinal
    h: Optional[float] = None        # metres
    targets: list[str] = field(default_factory=list)
    extras: dict[str, str] = field(default_factory=dict)


@dataclass
class PropTag:
    """``[prop id= at= holder= interact=]``."""
    id: Optional[str] = None
    at: Optional[str] = None         # anchor | "x,z"
    holder: Optional[str] = None     # cast_id | none
    interact: list[str] = field(default_factory=list)
    extras: dict[str, str] = field(default_factory=dict)


@dataclass
class SensTag:
    """``[sens if= then= conf= to=]`` → ``field_sensitivities`` item (1:1)."""
    condition: Optional[str] = None  # if  → counterfactual
    delta: Optional[str] = None      # then → predicted_delta
    conf: Optional[float] = None     # conf → confidence
    to: Optional[str] = None         # to  → communication_target
    extras: dict[str, str] = field(default_factory=dict)


Tag = Union[CastTag, CamTag, PropTag, SensTag]


@dataclass
class ChunkResult:
    kind: str
    prose: str
    tags: list[Tag] = field(default_factory=list)
    lint_notes: list[LintFinding] = field(default_factory=list)

    @property
    def cast_tags(self) -> list[CastTag]:
        return [t for t in self.tags if isinstance(t, CastTag)]

    @property
    def cam_tags(self) -> list[CamTag]:
        return [t for t in self.tags if isinstance(t, CamTag)]

    @property
    def prop_tags(self) -> list[PropTag]:
        return [t for t in self.tags if isinstance(t, PropTag)]

    @property
    def sens_tags(self) -> list[SensTag]:
        return [t for t in self.tags if isinstance(t, SensTag)]


def _unquote(value: str) -> str:
    if len(value) >= 2 and value.startswith('"') and value.endswith('"'):
        return value[1:-1]
    return value


def _parse_tokens(body: str) -> dict[str, str]:
    """key=value tokens, order-free; later duplicates win; values verbatim."""
    tokens: dict[str, str] = {}
    for match in _TOKEN_RE.finditer(body):
        tokens[match.group(1).lower()] = _unquote(match.group(2))
    return tokens


def _coerce_float(
    tokens: dict[str, str], key: str, tag_kind: str, notes: list[LintFinding],
) -> Optional[float]:
    """Numeric coercion: invalid value → None + lint note, never an exception."""
    raw = tokens.get(key)
    if raw is None or raw == "":
        return None
    try:
        return float(raw)
    except ValueError:
        notes.append(LintFinding(
            kind="invalid_numeric",
            message=f"[{tag_kind}] {key}={raw!r} is not numeric; field dropped",
            severity="warning",
        ))
        return None


def _split_ids(raw: Optional[str]) -> list[str]:
    if not raw:
        return []
    return [part.strip() for part in raw.split(",") if part.strip()]


def _parse_tag(kind: str, body: str, notes: list[LintFinding]) -> Optional[Tag]:
    tokens = _parse_tokens(body)
    if kind == "cast":
        known = {"id", "x", "z", "face", "look", "posture"}
        return CastTag(
            id=tokens.get("id"),
            x=_coerce_float(tokens, "x", "cast", notes),
            z=_coerce_float(tokens, "z", "cast", notes),
            face=tokens.get("face"),
            look=tokens.get("look"),
            posture=tokens.get("posture"),
            extras={k: v for k, v in tokens.items() if k not in known},
        )
    if kind == "cam":
        known = {"mode", "pos", "face", "h", "targets"}
        return CamTag(
            mode=tokens.get("mode"),
            pos=tokens.get("pos"),
            face=tokens.get("face"),
            h=_coerce_float(tokens, "h", "cam", notes),
            targets=_split_ids(tokens.get("targets")),
            extras={k: v for k, v in tokens.items() if k not in known},
        )
    if kind == "prop":
        known = {"id", "at", "holder", "interact"}
        return PropTag(
            id=tokens.get("id"),
            at=tokens.get("at"),
            holder=tokens.get("holder"),
            interact=_split_ids(tokens.get("interact")),
            extras={k: v for k, v in tokens.items() if k not in known},
        )
    if kind == "sens":
        known = {"if", "then", "conf", "to"}
        return SensTag(
            condition=tokens.get("if"),
            delta=tokens.get("then"),
            conf=_coerce_float(tokens, "conf", "sens", notes),
            to=tokens.get("to"),
            extras={k: v for k, v in tokens.items() if k not in known},
        )
    # Unknown tag kind: ignored (forward-compatible), noted for telemetry.
    notes.append(LintFinding(
        kind="unknown_tag",
        message=f"unknown tag kind [{kind} ...] ignored",
        severity="info",
    ))
    return None


def normalize_chunk_kind(kind: str) -> str:
    normalized = str(kind or "").strip().lower().replace("-", "_")
    if normalized not in CHUNK_KINDS:
        raise ValueError(f"unknown chunk kind {kind!r}; expected one of {CHUNK_KINDS}")
    return normalized


def extract_chunk(kind: str, raw_text: str) -> ChunkResult:
    """Extract prose + terminal tags from one chunk response.

    Rules (design lock §1.3, kept deliberately simple):
    - any line consisting solely of one or more complete tag expressions is a
      tag line; every other non-blank line is prose;
    - a trailing unterminated ``[`` run on the last non-blank line is dropped
      with a ``truncated_tag`` note (truncation loses trailing tags only);
    - a tag-shaped substring inside a prose line stays prose (tags are only
      recognized on tag lines); the ``[sens]`` lint exemption still applies to
      such inline text at lint time.
    """
    kind = normalize_chunk_kind(kind)
    notes: list[LintFinding] = []
    tags: list[Tag] = []
    prose_lines: list[str] = []

    lines = (raw_text or "").splitlines()
    last_nonblank = max((i for i, ln in enumerate(lines) if ln.strip()), default=-1)

    for i, line in enumerate(lines):
        if not line.strip():
            continue
        matches = list(TAG_RE.finditer(line))
        residue = TAG_RE.sub(" ", line)

        if i == last_nonblank:
            tail = _TRUNCATED_TAIL_RE.search(residue)
            if tail:
                notes.append(LintFinding(
                    kind="truncated_tag",
                    message=f"trailing unterminated tag dropped: {tail.group(0)[:80]!r}",
                    severity="warning",
                ))
                residue = residue[: tail.start()]
        if residue.strip():
            # Mixed or pure prose line: keep the original text (minus a trailing
            # truncated run when this is the last line).
            if i == last_nonblank:
                cut = _TRUNCATED_TAIL_RE.search(line)
                prose_lines.append(line[: cut.start()].rstrip() if cut else line)
            else:
                prose_lines.append(line)
            continue
        for match in matches:
            tag = _parse_tag(match.group(1).lower(), match.group(2), notes)
            if tag is not None:
                tags.append(tag)

    prose = "\n".join(prose_lines).strip()
    return ChunkResult(kind=kind, prose=prose, tags=tags, lint_notes=notes)


def strip_sens_text(text: str) -> str:
    """Remove ``[sens ...]`` content before motion-verb / screen-space lints
    (the design lock's [sens]-text exemption: counterfactuals legitimately
    name motion and screen framing)."""
    return _SENS_TAG_RE.sub(" ", text or "")


# ─── Lint suite (pure functions → list[LintFinding]) ────────────────────────

# Motion-verb family: extends scripts/drift_report.py MOTION_VERB_RE (keep the
# two in sync when adding verbs — drift_report is the report-side twin).
MOTION_VERB_RE = re.compile(
    r"\b("
    r"walk(?:s|ing)?|run(?:s|ning)?|turn(?:s|ing)|mov(?:es|ing)|"
    r"step(?:s|ping)?|reach(?:es|ing)|ris(?:es|ing)|approach(?:es|ing)|"
    r"cross(?:es|ing)|enter(?:s|ing)?|exit(?:s|ing)?|lift(?:s|ing)|"
    r"throw(?:s|ing)|spin(?:s|ning)|strid(?:es|ing)|lung(?:es|ing)|"
    r"sweep(?:s|ing)|dash(?:es|ing)|leap(?:s|ing)|climb(?:s|ing)|"
    r"stumbl(?:es|ing)|rush(?:es|ing)|"
    # rep_chunks extensions beyond the drift-report family:
    r"sprint(?:s|ing)?|jog(?:s|ging)?|crawl(?:s|ing)?|slid(?:es|ing)|"
    r"glid(?:es|ing)|dart(?:s|ing)?|march(?:es|ing)|pac(?:es|ing)|"
    r"charg(?:es|ing)|bolt(?:s|ing)?|stagger(?:s|ing)?|shuffl(?:es|ing)"
    r")\b",
    re.IGNORECASE,
)

# Screen-relative vocabulary (blocking must be world-space only, §1.3).
SCREEN_SPACE_RE = re.compile(
    r"\b(?:"
    r"(?:screen|frame|camera)[\s\-]+(?:left|right)"
    r"|(?:left|right)\s+of\s+(?:the\s+)?frame"
    r"|(?:foreground|background)\s+of\s+(?:the\s+)?(?:frame|shot)"
    r")\b",
    re.IGNORECASE,
)

# Motivated-light heuristic for IMAGE-START coverage.
LIGHT_SOURCE_RE = re.compile(
    r"\b(?:lantern|lamp(?:light)?|sun(?:light|rise|set)?|moon(?:light)?|"
    r"window(?:s)?|candle(?:s|light)?|fire(?:light)?|torch(?:es|light)?|"
    r"daylight|glow(?:ing)?)\b",
    re.IGNORECASE,
)

# Landing / held end-state heuristic for VIDEO-RESOLVE coverage.
LANDING_STATE_RE = re.compile(
    r"\b(?:settl(?:es|ed|ing)|land(?:s|ed|ing)?|com(?:es?|ing)\s+to\s+(?:a\s+)?rest|"
    r"rest(?:s|ing)?|still(?:ness)?|hold(?:s|ing)?|held|motionless|"
    r"com(?:es?|ing)\s+to\s+a\s+stop)\b",
    re.IGNORECASE,
)

STRICT_DIALOGUE_TIERS = ("strict", "balanced")


def lint_image_start(prose: str) -> list[LintFinding]:
    """IMAGE-START is a held state: motion verbs are a lint error."""
    hits = sorted({m.group(0).lower() for m in MOTION_VERB_RE.finditer(strip_sens_text(prose))})
    if not hits:
        return []
    return [LintFinding(
        kind="motion_verb",
        message="image_start must be motionless; motion verbs found: " + ", ".join(hits),
        severity="error",
    )]


def lint_blocking(prose: str) -> list[LintFinding]:
    """BLOCKING is world-space only: screen-relative vocabulary is an error."""
    hits = sorted({m.group(0).lower() for m in SCREEN_SPACE_RE.finditer(strip_sens_text(prose))})
    if not hits:
        return []
    return [LintFinding(
        kind="screen_space",
        message="blocking must use world-space vocabulary; screen-relative terms found: " + ", ".join(hits),
        severity="error",
    )]


def _work_order_cast_ids(work_order: dict[str, Any]) -> list[str]:
    ids = work_order.get("cast_in_frame")
    if isinstance(ids, list) and ids:
        return [str(c) for c in ids if str(c or "").strip()]
    bundles = work_order.get("cast_bundles")
    if isinstance(bundles, list):
        return [str(b.get("cast_id")) for b in bundles
                if isinstance(b, dict) and str(b.get("cast_id") or "").strip()]
    return []


def _mentions(prose: str, candidate: str) -> bool:
    if not candidate:
        return False
    return re.search(rf"\b{re.escape(candidate)}\b", prose, re.IGNORECASE) is not None


def _declared_light_source(work_order: dict[str, Any]) -> str:
    direct = str(work_order.get("motivated_light_source") or "").strip()
    if direct:
        return direct
    env = work_order.get("environment") if isinstance(work_order.get("environment"), dict) else {}
    lighting = env.get("lighting") if isinstance(env.get("lighting"), dict) else {}
    return str(lighting.get("motivated_source") or "").strip()


def _normalize_ws(text: str) -> str:
    return " ".join(str(text or "").split())


def lint_coverage(kind: str, prose: str, work_order: dict[str, Any]) -> list[LintFinding]:
    """Deterministic coverage checklist per chunk (design lock §1.3).

    - BLOCKING names every cast id in the frame (id with/without ``cast_``
      prefix, or the human name when ``work_order['cast_names']`` maps it);
    - IMAGE-START names a motivated light source and has zero motion verbs;
    - VIDEO-RESOLVE references a landing/held end state (heuristic keywords or
      the next frame's opening pose text if the work order provides it);
    - STORY carries no absorbed-field demands (structured dialogue
      pass-through only).
    """
    kind = normalize_chunk_kind(kind)
    findings: list[LintFinding] = []
    clean = strip_sens_text(prose)

    if kind == CHUNK_BLOCKING:
        names = work_order.get("cast_names") if isinstance(work_order.get("cast_names"), dict) else {}
        for cast_id in _work_order_cast_ids(work_order):
            bare = cast_id[len("cast_"):] if cast_id.startswith("cast_") else cast_id
            human = str(names.get(cast_id) or "").strip()
            if _mentions(clean, cast_id) or _mentions(clean, bare) or _mentions(clean, human):
                continue
            findings.append(LintFinding(
                kind="coverage_blocking_cast",
                message=f"blocking prose never names cast id {cast_id!r}",
                severity="error",
            ))
        return findings

    if kind == CHUNK_IMAGE_START:
        declared = _declared_light_source(work_order)
        if not (LIGHT_SOURCE_RE.search(clean) or (declared and declared.lower() in clean.lower())):
            findings.append(LintFinding(
                kind="coverage_image_start_light",
                message="image_start prose never names a motivated light source",
                severity="error",
            ))
        findings.extend(
            LintFinding(kind="coverage_image_start_motion", message=f.message, severity="error")
            for f in lint_image_start(prose)
        )
        return findings

    if kind == CHUNK_VIDEO_RESOLVE:
        next_pose = _normalize_ws(
            work_order.get("next_frame_opening_pose") or work_order.get("next_image_start_text") or ""
        )
        prose_norm = _normalize_ws(clean).lower()
        landed = bool(LANDING_STATE_RE.search(clean))
        if not landed and next_pose:
            landed = next_pose.lower() in prose_norm
        if not landed:
            findings.append(LintFinding(
                kind="coverage_video_resolve_landing",
                message="video_resolve prose never references a landing/held end state",
                severity="error",
            ))
        return findings

    # STORY: no coverage demands (demands_story.md has no absorbed fields).
    return findings


def lint_dialogue_verbatim(prose: str, dialogue_lines: list[str], tier: str) -> list[LintFinding]:
    """On strict/balanced tiers every dialogue line must appear verbatim
    (whitespace-normalized) in the STORY prose. Other tiers: no findings."""
    if str(tier or "").strip().lower() not in STRICT_DIALOGUE_TIERS:
        return []
    prose_norm = _normalize_ws(prose)
    findings: list[LintFinding] = []
    for line in dialogue_lines or []:
        line_norm = _normalize_ws(line)
        if line_norm and line_norm not in prose_norm:
            findings.append(LintFinding(
                kind="dialogue_verbatim",
                message=f"dialogue line missing verbatim from story prose: {line_norm[:120]!r}",
                severity="error",
            ))
    return findings


# ─── Routing table (design lock §1.3 — THE single source of truth) ──────────
# Every absorbed FCW field maps to exactly one (chunk, demand_line_slug). The
# truth-pass CI test asserts this dict ↔ the demand-block lines stay in
# bijection, and that RETIRED_FIELDS appear nowhere.

FIELD_ROUTING: dict[str, tuple[str, str]] = {
    # demands_story.md — structured dialogue pass-through only; no absorbed
    # FCW fields (the block exists for spine/beat demands from M1).

    # demands_blocking.md
    "composition.placement": (CHUNK_BLOCKING, "subject_arrangement_in_world_space"),
    "composition.grouping": (CHUNK_BLOCKING, "who_clusters_with_whom"),
    "composition.blocking": (CHUNK_BLOCKING, "movement_business_staging"),
    "composition.depth_of_field": (CHUNK_BLOCKING, "focal_plane_intent"),
    "directing.dramatic_purpose": (CHUNK_BLOCKING, "why_this_shot_exists"),
    "directing.beat_turn": (CHUNK_BLOCKING, "what_turns"),
    "directing.pov_owner": (CHUNK_BLOCKING, "whose_shot_it_is"),
    "directing.power_dynamic": (CHUNK_BLOCKING, "spatial_power_reading"),
    "directing.camera_motivation": (CHUNK_BLOCKING, "why_the_camera_is_here"),
    "directing.movement_motivation": (CHUNK_BLOCKING, "why_anything_moves"),
    "directing.movement_path": (CHUNK_BLOCKING, "path_through_the_space"),
    "directing.reaction_target": (CHUNK_BLOCKING, "who_reacts_to_what"),
    "shot_variation.variation_reason": (CHUNK_BLOCKING, "why_this_framing_differs_from_prior"),
    "prop.spatial_position": (CHUNK_BLOCKING, "prop_placement_relative_to_subjects"),

    # demands_image_start.md
    "frame_state": (CHUNK_IMAGE_START, "held_opening_pose"),
    "environment.lighting.direction": (CHUNK_IMAGE_START, "motivated_light_source_named"),
    "environment.lighting.quality": (CHUNK_IMAGE_START, "motivated_light_source_named"),
    "environment.lighting.color_temp": (CHUNK_IMAGE_START, "motivated_light_source_named"),
    "environment.lighting.motivated_source": (CHUNK_IMAGE_START, "motivated_light_source_named"),
    "environment.atmosphere.weather": (CHUNK_IMAGE_START, "atmosphere_state"),
    "environment.materials_present": (CHUNK_IMAGE_START, "surface_material_palette"),
    "environment.foreground_objects": (CHUNK_IMAGE_START, "three_plane_depth"),
    "environment.midground_detail": (CHUNK_IMAGE_START, "three_plane_depth"),
    "environment.background_depth": (CHUNK_IMAGE_START, "three_plane_depth"),
    "background.visible_description": (CHUNK_IMAGE_START, "locked_view_background_restated"),
    "background.background_action": (CHUNK_IMAGE_START, "frozen_background_life"),
    "background.depth_layers": (CHUNK_IMAGE_START, "layer_order"),
    "directing.background_life": (CHUNK_IMAGE_START, "ambient_population"),
    # NOTE: prop `condition` merges into `condition_or_action` per §1.1 (one
    # demand line, "prop state") — only the merged field is listed here.
    "cast.emotion": (CHUNK_IMAGE_START, "visible_expression_per_cast_id"),
    "cast.action": (CHUNK_IMAGE_START, "held_action_per_cast_id"),
    "prop.condition_or_action": (CHUNK_IMAGE_START, "prop_state"),

    # demands_video_resolve.md
    "action_summary": (CHUNK_VIDEO_RESOLVE, "one_line_motion_arc"),
    "video_optimized_prompt_block": (CHUNK_VIDEO_RESOLVE, "motion_prompt_body"),
    "transition_action": (CHUNK_VIDEO_RESOLVE, "motion_lands_on_next_opening_still"),
    "background.background_sound": (CHUNK_VIDEO_RESOLVE, "diegetic_bed"),
    "background.background_music": (CHUNK_VIDEO_RESOLVE, "score_cue"),
    "environment.atmosphere.ambient_motion": (CHUNK_VIDEO_RESOLVE, "background_movement"),
    "cast.movement": (CHUNK_VIDEO_RESOLVE, "per_cast_locomotion"),
    "cast.acting_cue": (CHUNK_VIDEO_RESOLVE, "delivery_through_motion"),
}

# field → chunk, exported for the bijection CI test.
ABSORBED_FIELDS: dict[str, str] = {f: chunk for f, (chunk, _slug) in FIELD_ROUTING.items()}

# Retired-without-demand (design lock §1.1 DROP list / §1.3 retired list):
# gone, not absorbed — must appear in no demand block.
RETIRED_FIELDS: tuple[str, ...] = (
    "rationale",
    "directing.viewer_knowledge_delta",
    "directing.tension_source",
    "cast.emotion_intensity",
    "cast.voice_quality",
    "prop.screen_position",
    "emotional_arc",  # frame-level; relocated to the scene contract (§1.1)
)

# chunk → slim-contract destination fields the assembler materializes.
# blocking must still materialize `shot_description` and image_start
# `background_visual_description` (readiness gate, design lock §1.1 caveat 2).
CHUNK_CONTRACT_DESTINATIONS: dict[str, tuple[str, ...]] = {
    CHUNK_STORY: ("story_text",),  # consumed by script assembly
    CHUNK_BLOCKING: ("blocking_text", "shot_description"),
    CHUNK_IMAGE_START: (
        "image_start_text", "frame_state", "background_visual_description", "lighting",
    ),
    CHUNK_VIDEO_RESOLVE: (
        "video_resolve_text", "transition_action", "action_summary",
        "video_optimized_prompt_block", "sfx_description", "atmospheric_sound_description",
    ),
}

# Structured fields copied verbatim from the work order (§1.1 STRUCTURED).
STRUCTURED_PASSTHROUGH_KEYS: tuple[str, ...] = (
    "frame_id", "scene_id", "beat_id", "local_frame",
    "suggested_duration", "anchor_role",
    "composition", "shot_variation", "dialogue", "camera_intent",
    "cast_bundles", "prop_bundles",
    "field_sensitivities", "shot_type_sensitivities",
)

# ─── Work-order schema slimming (hybrid ROUND 0) ────────────────────────────
# The Grok round-0 call in hybrid mode authors a WORK ORDER, not a form of 50
# required strings (execution plan §2 M2). Its schema is derived
# programmatically from the live full frame-contract schema so the two can
# never drift: every ABSORBED_FIELDS entry (prose a chunk now owns) and every
# RETIRED_FIELDS entry is dropped — from `properties` AND `required` — and
# container objects left empty by the drops are removed entirely. Everything
# else (the §1.1 STRUCTURED partition) keeps its exact type and required
# status.


def _schema_field_container(schema: dict[str, Any], field_path: str) -> tuple[Optional[dict[str, Any]], str]:
    """Resolve a FIELD_ROUTING-style path to (owning object schema, leaf key).

    ``cast.<field>`` / ``prop.<field>`` address the bundle ``fields`` object
    inside ``cast_bundles``/``prop_bundles`` items; every other path walks
    nested ``properties`` (e.g. ``environment.lighting.direction``). Missing
    paths resolve to (None, "") — the caller treats that as already-slim.
    """
    segments = field_path.split(".")
    if segments[0] in ("cast", "prop") and len(segments) == 2:
        bundle_key = "cast_bundles" if segments[0] == "cast" else "prop_bundles"
        try:
            node = schema["properties"][bundle_key]["items"]["properties"]["fields"]
        except (KeyError, TypeError):
            return None, ""
        return (node, segments[1]) if isinstance(node, dict) else (None, "")
    node: Any = schema
    for segment in segments[:-1]:
        props = node.get("properties") if isinstance(node, dict) else None
        if not isinstance(props, dict) or segment not in props:
            return None, ""
        node = props[segment]
    return (node, segments[-1]) if isinstance(node, dict) else (None, "")


def _drop_schema_field(node: dict[str, Any], key: str) -> None:
    props = node.get("properties")
    if isinstance(props, dict):
        props.pop(key, None)
    required = node.get("required")
    if isinstance(required, list) and key in required:
        node["required"] = [k for k in required if k != key]


def _prune_empty_object_schemas(node: dict[str, Any]) -> None:
    """Bottom-up removal of object subschemas whose properties emptied out
    (e.g. ``environment``/``background``/``directing`` after every prose
    subfield routed to a chunk), including their ``required`` entries."""
    props = node.get("properties")
    if not isinstance(props, dict):
        return
    for key in list(props):
        child = props[key]
        if not isinstance(child, dict):
            continue
        items = child.get("items")
        if isinstance(items, dict):
            _prune_empty_object_schemas(items)
        _prune_empty_object_schemas(child)
        if child.get("type") == "object" and child.get("properties") == {}:
            del props[key]
            required = node.get("required")
            if isinstance(required, list) and key in required:
                node["required"] = [k for k in required if k != key]


def slim_work_order_schema(full_schema: dict[str, Any]) -> dict[str, Any]:
    """Pure derivation of the hybrid ROUND-0 work-order schema.

    ``full_schema`` is the live full frame-contract schema; the result is a
    deep copy with every absorbed prose macro-field and every retired field
    removed (properties + required), and emptied container objects pruned.
    Structured fields stay required exactly as in the input. The input is
    never mutated.
    """
    schema = copy.deepcopy(full_schema)
    for field_path in tuple(ABSORBED_FIELDS) + RETIRED_FIELDS:
        node, leaf = _schema_field_container(schema, field_path)
        if node is not None and leaf:
            _drop_schema_field(node, leaf)
    _prune_empty_object_schemas(schema)
    return schema


# Schema-local char caps (soft-wrap at a sentence boundary, never mid-word).
FRAME_STATE_CHAR_CAP = 600
TRANSITION_ACTION_CHAR_CAP = 600
CHUNK_FIELD_CAPS: dict[str, int] = {
    "frame_state": FRAME_STATE_CHAR_CAP,
    "transition_action": TRANSITION_ACTION_CHAR_CAP,
}


# ─── Mechanical assembler ────────────────────────────────────────────────────

_SENTENCE_END_RE = re.compile(r"[.!?](?=[\s\"')\]]|$)")

# Deterministic sentence filters for the two flat sound fields the
# video_resolve chunk absorbs (background_sound → sfx_description,
# background_music + ambient_motion → atmospheric_sound_description).
_SFX_SENTENCE_RE = re.compile(
    r"\b(?:sound(?:s)?|sfx|noise|clatter(?:s|ing)?|creak(?:s|ing)?|thud(?:s)?|"
    r"footsteps|hum(?:s|ming)?|rustle(?:s)?|rustling|echo(?:es|ing)?|"
    r"rumble(?:s)?|rumbling|hiss(?:es|ing)?|crackle(?:s)?|crackling|"
    r"slam(?:s|ming)?|ring(?:s|ing)?|buzz(?:es|ing)?|silence|silent)\b",
    re.IGNORECASE,
)
_ATMOS_SENTENCE_RE = re.compile(
    r"\b(?:music|score|melody|theme|ambien(?:t|ce)|drone(?:s)?|atmosphere|"
    r"wind|rain(?:fall)?|distant)\b",
    re.IGNORECASE,
)


def _sentences(text: str) -> list[str]:
    """Split prose into sentences on terminal punctuation (deterministic)."""
    out: list[str] = []
    start = 0
    flat = " ".join(str(text or "").split())
    for match in _SENTENCE_END_RE.finditer(flat):
        out.append(flat[start:match.end()].strip())
        start = match.end()
    tail = flat[start:].strip()
    if tail:
        out.append(tail)
    return [s for s in out if s]


def soft_wrap(text: str, cap: int) -> tuple[str, bool]:
    """Truncate ``text`` to ``cap`` chars at a sentence boundary (fallback:
    last word boundary), never mid-word. Returns (text, truncated?)."""
    text = str(text or "")
    if len(text) <= cap:
        return text, False
    window = text[:cap]
    ends = [m.end() for m in _SENTENCE_END_RE.finditer(window)]
    if ends:
        return window[: ends[-1]].rstrip(), True
    if re.search(r"\s", window):
        return re.split(r"\s+\S*$", window)[0].rstrip(), True
    return window, True  # single unbroken token longer than the cap


def _first_sentence(text: str) -> str:
    sentences = _sentences(text)
    return sentences[0] if sentences else ""


def _matching_sentences(text: str, pattern: re.Pattern[str]) -> str:
    return " ".join(s for s in _sentences(text) if pattern.search(s))


def _capped_field(
    contract: dict[str, Any], field_name: str, prose: str, chunk: ChunkResult,
) -> None:
    cap = CHUNK_FIELD_CAPS.get(field_name)
    if cap is None:
        contract[field_name] = prose
        return
    wrapped, truncated = soft_wrap(prose, cap)
    contract[field_name] = wrapped
    if truncated:
        chunk.lint_notes.append(LintFinding(
            kind="soft_wrap",
            message=f"{field_name} soft-wrapped to {cap} chars at a sentence boundary",
            severity="info",
        ))


def _find_bundle(bundles: list[dict[str, Any]], id_key: str, entity_id: str,
                 frame_id: str) -> dict[str, Any]:
    for bundle in bundles:
        if isinstance(bundle, dict) and str(bundle.get(id_key) or "") == entity_id:
            bundle.setdefault("fields", {})
            return bundle
    bundle = {id_key: entity_id, "frame_id": frame_id, "fields": {}}
    bundles.append(bundle)
    return bundle


def _apply_cast_tag(contract: dict[str, Any], tag: CastTag) -> None:
    if not tag.id:
        return
    bundles = contract.setdefault("cast_bundles", [])
    fields = _find_bundle(bundles, "cast_id", tag.id, str(contract.get("frame_id") or ""))["fields"]
    if tag.x is not None:
        fields["x"] = tag.x
    if tag.z is not None:
        fields["z"] = tag.z
    if tag.face:
        fields["facing"] = tag.face  # cardinal or cast_id; engine resolves
    if tag.look:
        fields["looking_at"] = tag.look
    if tag.posture:
        fields["posture"] = tag.posture


def _apply_prop_tag(contract: dict[str, Any], tag: PropTag) -> None:
    if not tag.id:
        return
    bundles = contract.setdefault("prop_bundles", [])
    fields = _find_bundle(bundles, "prop_id", tag.id, str(contract.get("frame_id") or ""))["fields"]
    if tag.at:
        parts = tag.at.split(",")
        coords: list[float] = []
        if len(parts) == 2:
            try:
                coords = [float(parts[0]), float(parts[1])]
            except ValueError:
                coords = []
        if coords:
            fields["x"], fields["z"] = coords
        else:
            fields["anchor"] = tag.at
    if tag.holder is not None:
        fields["holder_cast_id"] = "" if tag.holder.lower() == "none" else tag.holder
    if tag.interact:
        fields["interacting_cast"] = list(tag.interact)


def _apply_cam_tag(contract: dict[str, Any], tag: CamTag) -> None:
    intent = contract.get("camera_intent")
    if not isinstance(intent, dict):
        intent = {}
        contract["camera_intent"] = intent
    if tag.mode:
        intent["mode"] = tag.mode
    if tag.pos:
        intent["position"] = tag.pos
    if tag.face:
        intent["facing"] = tag.face
    if tag.h is not None:
        intent["elevation_m"] = tag.h
    if tag.targets:
        intent["targets"] = list(tag.targets)


def _apply_sens_tag(contract: dict[str, Any], tag: SensTag) -> None:
    """1:1 onto the existing `field_sensitivities` item shape (§1.3):
    if→counterfactual, then→predicted_delta, conf→confidence,
    to→communication_target — ledger publish keeps working unchanged
    (phase2_node_rep._publish_frame_writer_sensitivities)."""
    items = contract.setdefault("field_sensitivities", [])
    items.append({
        "counterfactual": tag.condition or "",
        "predicted_delta": tag.delta or "",
        "confidence": tag.conf if tag.conf is not None else 0.0,
        "communication_target": tag.to or "scene",
    })


def assemble_contract(work_order: dict[str, Any], chunks: dict[str, ChunkResult]) -> dict[str, Any]:
    """Mechanically assemble the slim frame contract from the Grok work order
    plus the four extracted chunks. No LLM, no inference:

    - structured fields copy verbatim from the work order;
    - prose routes into destination string fields per CHUNK_CONTRACT_DESTINATIONS
      (soft-wrapped where a schema-local cap exists; a `soft_wrap` note lands on
      the source chunk's lint_notes rather than losing text mid-word);
    - [cast]/[prop] tags → bundle coordinate/posture fields, [cam] → camera_intent;
    - [sens] → field_sensitivities items (existing consumer shape).
    """
    contract: dict[str, Any] = {}
    for key in STRUCTURED_PASSTHROUGH_KEYS:
        if key in work_order:
            contract[key] = copy.deepcopy(work_order[key])

    story = chunks.get(CHUNK_STORY)
    if story and story.prose:
        contract["story_text"] = story.prose

    blocking = chunks.get(CHUNK_BLOCKING)
    if blocking and blocking.prose:
        contract["blocking_text"] = blocking.prose
        # Readiness gate (§1.1 caveat 2): shot_description must materialize.
        contract["shot_description"] = blocking.prose

    image_start = chunks.get(CHUNK_IMAGE_START)
    if image_start and image_start.prose:
        contract["image_start_text"] = image_start.prose
        _capped_field(contract, "frame_state", image_start.prose, image_start)
        # Readiness gate (§1.1 caveat 2): background_visual_description must
        # materialize; the flat lighting field materializes from the same chunk
        # (it absorbed environment.lighting.* — Stage 4 barrier may refine).
        contract["background_visual_description"] = image_start.prose
        contract["lighting"] = image_start.prose

    video = chunks.get(CHUNK_VIDEO_RESOLVE)
    if video and video.prose:
        contract["video_resolve_text"] = video.prose
        _capped_field(contract, "transition_action", video.prose, video)
        contract["action_summary"] = _first_sentence(video.prose)
        contract["video_optimized_prompt_block"] = video.prose
        contract["sfx_description"] = _matching_sentences(video.prose, _SFX_SENTENCE_RE)
        contract["atmospheric_sound_description"] = _matching_sentences(video.prose, _ATMOS_SENTENCE_RE)

    for chunk in chunks.values():
        if not isinstance(chunk, ChunkResult):
            continue
        for tag in chunk.tags:
            if isinstance(tag, CastTag):
                _apply_cast_tag(contract, tag)
            elif isinstance(tag, PropTag):
                _apply_prop_tag(contract, tag)
            elif isinstance(tag, CamTag):
                _apply_cam_tag(contract, tag)
            elif isinstance(tag, SensTag):
                _apply_sens_tag(contract, tag)

    logger.debug(
        "assembled slim contract for frame %s from chunks %s",
        contract.get("frame_id"), sorted(k for k in chunks),
    )
    return contract


__all__ = [
    "ENV_AUTHORING_FORMAT", "ENV_CHUNK_MODEL", "ENV_REP_ROUNDS", "ENV_REP_CONF_THRESHOLD",
    "DEFAULT_AUTHORING_FORMAT", "DEFAULT_CHUNK_MODEL", "DEFAULT_REP_ROUNDS",
    "DEFAULT_REP_CONF_THRESHOLD",
    "authoring_format", "chunk_model", "rep_rounds", "rep_conf_threshold",
    "CHUNK_STORY", "CHUNK_BLOCKING", "CHUNK_IMAGE_START", "CHUNK_VIDEO_RESOLVE", "CHUNK_KINDS",
    "TAG_RE", "MOTION_VERB_RE", "SCREEN_SPACE_RE", "LIGHT_SOURCE_RE", "LANDING_STATE_RE",
    "LintFinding", "CastTag", "CamTag", "PropTag", "SensTag", "ChunkResult",
    "normalize_chunk_kind", "extract_chunk", "strip_sens_text",
    "lint_image_start", "lint_blocking", "lint_coverage", "lint_dialogue_verbatim",
    "FIELD_ROUTING", "ABSORBED_FIELDS", "RETIRED_FIELDS", "slim_work_order_schema",
    "CHUNK_CONTRACT_DESTINATIONS", "STRUCTURED_PASSTHROUGH_KEYS",
    "FRAME_STATE_CHAR_CAP", "TRANSITION_ACTION_CHAR_CAP", "CHUNK_FIELD_CAPS",
    "soft_wrap", "assemble_contract",
]
