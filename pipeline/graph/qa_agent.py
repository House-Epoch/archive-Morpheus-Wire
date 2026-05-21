"""QA tidy-up pass — runs after Phase 2 quality gates to fill the kind of
gap they only report as warnings.

Product philosophy: phase gates stay warning-only so the pipeline doesn't
block on soft signals. A pluggable registry of ``QATidier`` implementations
runs at the tail of Phase 2, each one inspecting the narrative graph for a
specific class of gap (dialogue density, missing cast profile fields,
unsettled staging drift, etc.), optionally calling Grok with tight
contextual prompts, and writing results back through the standard
``graph.store.save()`` path. Every inference is logged through the
structured event sink so the UI can show "QA filled 29 reaction beats in
Phase 2".

This module ships ``DialogueDensityTidier`` as the first concrete case —
the one Interknotted tripped in production (19/85 frames carried dialogue,
target 45%+). More tidiers slot in against the same protocol; add them to
``TIDIERS`` at the bottom of this file.
"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Awaitable, Callable, Protocol

from pipeline.graph.frame_dialogue import (
    dialogue_records_by_id,
    frame_dialogue_ids,
    iter_frame_dialogue_records,
)
from pipeline.graph.schema import FrameNode, NarrativeGraph
from pipeline.llm.xai_client import XAIClient, build_prompt_cache_key

logger = logging.getLogger(__name__)

# ─── Tidier protocol ─────────────────────────────────────────────────────────


@dataclass
class QAGap:
    """A single gap the tidier wants to fix. Free-form context via ``data``
    so tidiers don't fight over a rigid schema."""

    tidier: str
    gap_id: str  # stable id — usually the frame_id / cast_id / etc.
    severity: str  # "warn" | "error"
    description: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class QAApplied:
    """A single applied fix. Echoed into pipeline_events so ops can audit."""

    gap_id: str
    action: str  # tidier-defined — e.g. "link_reaction", "fill_profile"
    rationale: str = ""
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class TidyResult:
    name: str
    gaps_found: int = 0
    resolved: int = 0
    skipped: int = 0
    failed: int = 0
    applied: list[QAApplied] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def summary(self) -> str:
        return (
            f"{self.name}: {self.resolved}/{self.gaps_found} resolved, "
            f"{self.skipped} skipped, {self.failed} failed"
        )


class QATidier(Protocol):
    name: str

    def check(self, graph: NarrativeGraph) -> list[QAGap]: ...

    async def tidy(
        self,
        graph: NarrativeGraph,
        gaps: list[QAGap],
        *,
        api_key: str,
        concurrency: int,
    ) -> TidyResult: ...


# ─── Dialogue density tidier ─────────────────────────────────────────────────

# Same reasoning family used by the primary graph pipeline so QA inferences
# follow its cost and quality envelope.
_QA_MODEL = os.getenv("MORPHEUSWIRE_QA_MODEL", "grok-4.3-latest")
_QA_TEMPERATURE = 0.2
_QA_MAX_TOKENS = 512

_DIALOGUE_TARGET_RATIO = 0.45  # matches the Phase 2 gate's 45% floor
_MAX_WINDOW_DIALOGUES = 8  # frames look at up to this many dialogue options

_DIALOGUE_TIDY_SYSTEM_PROMPT = """You are a post-production continuity editor cleaning up a narrative graph.

Your only job: for a given silent frame, decide whether it naturally plays UNDER an adjacent dialogue line as a listener / reaction beat, and if so which one.

Rules:
- Pick a dialogue only if the cast on-screen in the silent frame could plausibly be hearing the line (same beat, not the speaker).
- Prefer dialogue whose primary_visual_frame is within ±2 frames of the silent frame.
- If the silent frame is obviously an action beat (a cut to a prop, a transition, no cast present, a POV shot of something unrelated), return action=skip.
- Never invent a new dialogue line. Never change what someone says. You only LINK an existing dialogue to a silent frame as reaction coverage.

Return strict JSON matching the schema you receive."""

_DIALOGUE_TIDY_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["frame_id", "action", "rationale"],
    "properties": {
        "frame_id": {"type": "string"},
        "action": {
            "type": "string",
            "enum": ["link_reaction", "skip"],
        },
        "dialogue_id": {
            "type": ["string", "null"],
            "description": "Required when action=link_reaction. Must match one of the candidate_dialogues dialogue_id values.",
        },
        "rationale": {"type": "string"},
    },
}

_DIALOGUE_TIDY_CACHE_KEY = build_prompt_cache_key(
    "dialogue_tidy",
    _DIALOGUE_TIDY_SYSTEM_PROMPT,
)


@lru_cache(maxsize=4)
def _xai_client(api_key: str) -> XAIClient:
    return XAIClient(api_key=api_key or os.environ.get("XAI_API_KEY", ""))


def _frame_carries_dialogue(frame: FrameNode) -> bool:
    return bool(frame.is_dialogue or frame_dialogue_ids(frame))


def _frame_window(graph: NarrativeGraph, frame_id: str, radius: int = 3) -> list[str]:
    try:
        idx = graph.frame_order.index(frame_id)
    except ValueError:
        return []
    lo = max(0, idx - radius)
    hi = min(len(graph.frame_order), idx + radius + 1)
    return [fid for fid in graph.frame_order[lo:hi] if fid != frame_id]


def _summarize_dialogue(record: dict[str, Any]) -> dict[str, Any]:
    text = str(record.get("raw_line") or record.get("line") or "").strip()
    if len(text) > 240:
        text = text[:237] + "..."
    return {
        "dialogue_id": record.get("dialogue_id", ""),
        "beat_id": record.get("beat_id", ""),
        "scene_id": record.get("beat_id", ""),
        "speaker_cast_id": record.get("cast_id", ""),
        "primary_visual_frame": record.get("primary_visual_frame", ""),
        "text": text,
    }


def _summarize_frame(graph: NarrativeGraph, frame_id: str) -> dict[str, Any]:
    frame = graph.frames.get(frame_id)
    if frame is None:
        return {"frame_id": frame_id}
    cast_ids = list(getattr(frame, "cast_ids", []) or [])
    if not cast_ids:
        cast_ids = [
            record.cast_id
            for record in getattr(frame, "cast_visible", []) or []
            if getattr(record, "cast_id", "")
        ]
    return {
        "frame_id": frame.frame_id,
        "beat_id": frame.beat_id,
        "scene_id": frame.beat_id,
        "source_text": (frame.source_text or frame.narrative_beat or "")[:200],
        "is_dialogue": frame.is_dialogue,
        "cast_on_screen": sorted(cast_ids),
    }


class DialogueDensityTidier:
    """Link silent frames to adjacent dialogue lines as reaction coverage
    when overall density is below the Phase 2 gate's 45% target.

    Never creates new dialogue text and never rewrites what someone says.
    Only mutation is ``frame.dialogue_ids`` so the frame carries reaction
    coverage through the frame-owned dialogue compatibility surface.
    """

    name = "dialogue_density"

    def check(self, graph: NarrativeGraph) -> list[QAGap]:
        frames = graph.frame_order
        total = len(frames)
        if total < 2:
            return []
        dialogue_frames = [
            fid
            for fid in frames
            if (frame := graph.frames.get(fid)) is not None
            and _frame_carries_dialogue(frame)
        ]
        ratio = len(dialogue_frames) / total
        if ratio >= _DIALOGUE_TARGET_RATIO:
            return []

        # Only queue frames that (a) are silent, (b) belong to a beat that
        # actually contains at least one dialogue record — a silent frame in
        # a totally silent beat isn't a coverage gap, it's just action.
        beats_with_dialogue: set[str] = {
            str(record.get("beat_id") or "")
            for record in iter_frame_dialogue_records(graph)
            if str(record.get("beat_id") or "")
        }

        gaps: list[QAGap] = []
        for fid in frames:
            frame = graph.frames.get(fid)
            if frame is None or _frame_carries_dialogue(frame):
                continue
            if frame.beat_id not in beats_with_dialogue:
                continue
            gaps.append(
                QAGap(
                    tidier=self.name,
                    gap_id=fid,
                    severity="warn",
                    description=(
                        f"Silent frame {fid} in beat {frame.beat_id}; "
                        f"overall density {ratio:.0%} below {_DIALOGUE_TARGET_RATIO:.0%} target."
                    ),
                    data={"beat_id": frame.beat_id},
                )
            )
        return gaps

    async def tidy(
        self,
        graph: NarrativeGraph,
        gaps: list[QAGap],
        *,
        api_key: str,
        concurrency: int,
    ) -> TidyResult:
        result = TidyResult(name=self.name, gaps_found=len(gaps))
        if not gaps:
            return result

        # Progress markers so the UI shows which silent frame we're
        # currently inferring coverage for, not just a generic "QA tidy".
        try:
            from pipeline.graph.progress_markers import emit_activity, emit_checkpoint, emit_substage  # type: ignore

            emit_substage(
                phase=2,
                stage="2d",
                label=f"QA dialogue tidy ({len(gaps)} silent frames)",
            )
            _emit_activity = emit_activity
            _emit_checkpoint = emit_checkpoint
        except Exception:  # noqa: BLE001,bare-except-ok
            def _emit_activity(**_: object) -> None:  # type: ignore[misc]
                pass

            def _emit_checkpoint(**_: object) -> None:  # type: ignore[misc]
                pass

        # Pre-index dialogues by beat so the Grok prompt can enumerate
        # realistic candidates per gap without round-tripping the whole list.
        dialogues_by_beat: dict[str, list[dict[str, Any]]] = {}
        for record in iter_frame_dialogue_records(graph):
            beat_id = str(record.get("beat_id") or "")
            if beat_id:
                dialogues_by_beat.setdefault(beat_id, []).append(record)

        client = _xai_client(api_key)
        semaphore = asyncio.Semaphore(max(1, concurrency))
        total = len(gaps)
        completed = 0
        completed_lock = asyncio.Lock()

        async def classify(gap: QAGap) -> dict[str, Any]:
            nonlocal completed
            frame_id = gap.gap_id
            _emit_activity(
                kind="frame",
                id=frame_id,
                action="qa_dialogue_tidy",
                done=completed,
                total=total,
            )
            beat_id = str(gap.data.get("beat_id") or gap.data.get("scene_id") or "")
            candidates = dialogues_by_beat.get(beat_id, [])
            # Rank candidates by proximity to the silent frame, cap to
            # _MAX_WINDOW_DIALOGUES so the prompt stays small.
            if candidates and frame_id in graph.frame_order:
                frame_idx = graph.frame_order.index(frame_id)

                def _distance(record: dict[str, Any]) -> int:
                    try:
                        primary_frame = str(record.get("primary_visual_frame") or "")
                        return abs(graph.frame_order.index(primary_frame) - frame_idx)
                    except ValueError:
                        return 10_000

                candidates = sorted(candidates, key=_distance)[:_MAX_WINDOW_DIALOGUES]

            if not candidates:
                _emit_checkpoint(
                    kind="frame",
                    id=frame_id,
                    status="succeeded",
                    action="qa_dialogue_tidy",
                    resolution="skip",
                    reason="no-candidates",
                )
                async with completed_lock:
                    completed += 1
                return {"frame_id": frame_id, "action": "skip", "rationale": "no-candidates"}

            frame_summary = _summarize_frame(graph, frame_id)
            window = [_summarize_frame(graph, fid) for fid in _frame_window(graph, frame_id)]
            dialogues = [_summarize_dialogue(d) for d in candidates]

            user_payload = {
                "frame": frame_summary,
                "adjacent_frames": window,
                "candidate_dialogues": dialogues,
            }

            async with semaphore:
                try:
                    import json as _json

                    response = await client.generate_json(
                        system_prompt=_DIALOGUE_TIDY_SYSTEM_PROMPT,
                        prompt=_json.dumps(user_payload, ensure_ascii=False),
                        schema=_DIALOGUE_TIDY_SCHEMA,
                        model=_QA_MODEL,
                        temperature=_QA_TEMPERATURE,
                        max_tokens=_QA_MAX_TOKENS,
                        cache_key=_DIALOGUE_TIDY_CACHE_KEY,
                        task_hint="qa_dialogue_tidy",
                        schema_name="dialogue_tidy",
                    )
                    response["frame_id"] = frame_id
                    _emit_checkpoint(
                        kind="frame",
                        id=frame_id,
                        status="succeeded",
                        action="qa_dialogue_tidy",
                        resolution=str(response.get("action") or "skip"),
                    )
                    async with completed_lock:
                        completed += 1
                    return response
                except Exception as exc:  # noqa: BLE001
                    logger.warning("qa_dialogue_tidy frame %s failed: %s", frame_id, exc)
                    _emit_checkpoint(
                        kind="frame",
                        id=frame_id,
                        status="failed",
                        action="qa_dialogue_tidy",
                        error_type=type(exc).__name__,
                    )
                    async with completed_lock:
                        completed += 1
                    return {"frame_id": frame_id, "action": "skip", "rationale": f"api_error:{exc}"}

        responses = await asyncio.gather(*(classify(g) for g in gaps), return_exceptions=False)

        records_by_id = dialogue_records_by_id(graph)
        valid_dialogue_ids = set(records_by_id.keys())
        for payload in responses:
            frame_id = str(payload.get("frame_id") or "")
            action = str(payload.get("action") or "skip")
            rationale = str(payload.get("rationale") or "")
            if action == "skip":
                result.skipped += 1
                result.applied.append(
                    QAApplied(
                        gap_id=frame_id,
                        action="skip",
                        rationale=rationale,
                    )
                )
                continue
            if action != "link_reaction":
                result.failed += 1
                result.errors.append(f"{frame_id}: unknown action '{action}'")
                continue
            dialogue_id = payload.get("dialogue_id")
            if not dialogue_id or dialogue_id not in valid_dialogue_ids:
                result.failed += 1
                result.errors.append(
                    f"{frame_id}: link_reaction referenced unknown dialogue_id={dialogue_id}"
                )
                continue
            frame = graph.frames.get(frame_id)
            dialogue = records_by_id.get(dialogue_id)
            if frame is None or dialogue is None:
                result.failed += 1
                result.errors.append(f"{frame_id}: frame or dialogue no longer present")
                continue

            # Apply the tidy: add dialogue_id to the frame. The frame-owned
            # graph no longer mutates a separate dialogue reaction list.
            if dialogue_id not in frame.dialogue_ids:
                frame.dialogue_ids.append(dialogue_id)

            result.resolved += 1
            result.applied.append(
                QAApplied(
                    gap_id=frame_id,
                    action="link_reaction",
                    rationale=rationale,
                    details={"dialogue_id": dialogue_id, "speaker": dialogue.get("cast_id", "")},
                )
            )
        return result


# ─── Registry + entry point ──────────────────────────────────────────────────

TIDIERS: list[QATidier] = [DialogueDensityTidier()]


async def run_qa_tidy(
    graph: NarrativeGraph,
    *,
    api_key: str = "",
    concurrency: int = 40,
    event_sink: Callable[[str, dict[str, Any]], Awaitable[None]] | None = None,
    store: object | None = None,
) -> list[TidyResult]:
    """Run every registered tidier against ``graph`` in order.

    ``graph`` is mutated in place. When ``store`` is passed, the graph is
    saved after each tidier that resolved >0 gaps — so a crash between
    tidiers doesn't lose the earlier tidiers' work. The caller can still
    save once at the end for the final state; saves are idempotent.

    ``event_sink`` (optional) receives (event_name, payload) for every
    resolved / skipped / failed gap so the caller can route them into the
    ``screenwire_pipeline_events`` sink without this module taking a hard
    dependency on ``persistence.runtime``.
    """
    results: list[TidyResult] = []
    for tidier in TIDIERS:
        gaps = tidier.check(graph)
        if not gaps:
            results.append(TidyResult(name=tidier.name))
            continue
        logger.info(
            "qa_tidy.start tidier=%s gaps=%d concurrency=%d",
            tidier.name,
            len(gaps),
            concurrency,
        )
        result = await tidier.tidy(graph, gaps, api_key=api_key, concurrency=concurrency)
        results.append(result)
        logger.info("qa_tidy.done %s", result.summary())
        # Per-tidier save: if this tidier actually resolved gaps, persist
        # immediately so a later tidier's crash doesn't roll back its
        # contribution. checkpoint() is fingerprint-gated and atomic,
        # fires the Supabase snapshot sync fire-and-forget.
        if store is not None and result.resolved > 0:
            try:
                store.checkpoint(graph, reason=f"qa_tidy:{tidier.name}")  # type: ignore[union-attr]
                logger.info(
                    "qa_tidy.persisted %s (%d frame(s) linked)",
                    tidier.name,
                    result.resolved,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "qa_tidy.persist_failed tidier=%s error=%s", tidier.name, exc
                )
        if event_sink is not None:
            for applied in result.applied:
                try:
                    await event_sink(
                        "qa_inference",
                        {
                            "tidier": tidier.name,
                            "gap_id": applied.gap_id,
                            "action": applied.action,
                            "rationale": applied.rationale,
                            "details": applied.details,
                        },
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.debug("qa_tidy event_sink failed: %s", exc)
    return results
