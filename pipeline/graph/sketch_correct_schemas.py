"""Structured correction batch schema for grok-latest (post-claim corrector)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from pipeline.graph.sketch_types import CorrectionOp


CorrectionOpName = Literal[
    "patch",
    "confirm",
    "drop",
    "merge",
    "restore",
    "add_entity",
]

TargetKind = Literal[
    "cast",
    "location",
    "prop",
    "beat",
    "frame",
    "scene",
    "thread",
    "graph",
    "spine",
    "story_spine",
    "world",
    "",
]


class CorrectionOpStrict(BaseModel):
    """Strict op shape for xAI structured outputs (subset of CorrectionOp)."""

    op: CorrectionOpName
    target_kind: TargetKind = ""
    target_id: str = ""
    fields: dict[str, Any] = Field(default_factory=dict)
    from_culled: str = ""
    into_id: str = ""
    note: str = ""

    @field_validator("fields", mode="before")
    @classmethod
    def _fields_dict(cls, v: Any) -> dict[str, Any]:
        return dict(v or {}) if isinstance(v, dict) else {}


class CorrectionBatch(BaseModel):
    """LLM / agent output: list of insertable corrections only."""

    ops: list[CorrectionOpStrict] = Field(default_factory=list)
    notes: str = ""
    meta: dict[str, Any] = Field(default_factory=dict)

    def to_ops(self) -> list[CorrectionOp]:
        out: list[CorrectionOp] = []
        for o in self.ops:
            out.append(
                CorrectionOp(
                    op=o.op,
                    target_kind=o.target_kind or "",
                    target_id=o.target_id or "",
                    fields=dict(o.fields or {}),
                    from_culled=o.from_culled or "",
                    into_id=o.into_id or "",
                    note=o.note or "",
                )
            )
        return out


def correction_batch_json_schema() -> dict[str, Any]:
    return CorrectionBatch.model_json_schema()


def parse_correction_batch(data: Any) -> CorrectionBatch:
    if isinstance(data, CorrectionBatch):
        return data
    return CorrectionBatch.model_validate(data or {})


CORRECTOR_SYSTEM_PROMPT = """You are the Morpheus graph corrector.

You receive:
1. SOURCE — original story text
2. DET_ACTIVE_SCHEMA — mechanical extract topology + entity candidates + optional graph shells + culled_items

Your job: emit **insertable corrections only** as strict JSON matching CorrectionBatch.
Do **not** rewrite the whole graph. Do **not** invent blank topology that ignores extract counts
unless creative_freedom (when stated) explicitly allows it.

Supported ops:
- patch: set allowlisted thin fields on beat/frame/scene/cast/location/prop/spine/world
- confirm: mark entity/beat as confirmed
- drop: soft-drop noisy entity (status dropped + culled memory)
- merge: merge target_id into into_id (cast/loc/prop)
- restore: restore a culled name into the graph (from_culled)
- add_entity: add missing entity with fields.name / fields.kind

Prefer:
- fill entry_state / exit_state / beat_intent / what_happens / narrative_beat strings
- patch spine (logline/arc/throughline) and world (era/culture/…) when empty
- confirm real cast/locations; drop obvious noise
- merge alias duplicates
- restore culled names only with source evidence

You **edit the proposed graph file** — do not invent a second blank topology.

Return JSON only: { "ops": [...], "notes": "...", "meta": {} }
"""


def build_corrector_user_prompt(
    *,
    source_text: str,
    det_active_schema_text: str,
    creative_freedom: str = "balanced",
    extra: str = "",
) -> str:
    src = (source_text or "")[:12000]
    schema = det_active_schema_text or "{}"
    parts = [
        f"creative_freedom: {creative_freedom}",
        "",
        "DET_ACTIVE_SCHEMA:",
        schema,
        "",
        "SOURCE:",
        src,
    ]
    if extra.strip():
        parts.extend(["", "EXTRA:", extra.strip()[:2000]])
    parts.append("")
    parts.append("Emit CorrectionBatch JSON only.")
    return "\n".join(parts)


def run_graph_corrector_llm(
    *,
    source_text: str,
    det_active_schema: dict[str, Any] | str,
    model: str = "",
    creative_freedom: str = "balanced",
    extra: str = "",
) -> CorrectionBatch:
    """Call Grok (xAI) structured JSON → CorrectionBatch (graph-edit path)."""
    from pipeline.llm.task_routing import get_sync_graph_edit_client, graph_edit_model

    if isinstance(det_active_schema, dict):
        from pipeline.graph.sketch_packet import render_det_active_schema_for_prompt

        schema_text = render_det_active_schema_for_prompt(det_active_schema, max_chars=10000)
    else:
        schema_text = str(det_active_schema)

    user = build_corrector_user_prompt(
        source_text=source_text,
        det_active_schema_text=schema_text,
        creative_freedom=creative_freedom,
        extra=extra,
    )
    client = get_sync_graph_edit_client()
    result = client.generate_json(
        schema=correction_batch_json_schema(),
        system_prompt=CORRECTOR_SYSTEM_PROMPT,
        prompt=user,
        model=(model or "").strip() or graph_edit_model(),
        task_hint="graph_correction_batch",
        temperature=0.3,
        max_tokens=8192,
        schema_name="correction_batch",
    )
    if not isinstance(result, dict):
        raise RuntimeError(f"Corrector LLM returned {type(result).__name__}, expected object")
    return parse_correction_batch(result)


__all__ = [
    "CORRECTOR_SYSTEM_PROMPT",
    "CorrectionBatch",
    "CorrectionOpStrict",
    "build_corrector_user_prompt",
    "correction_batch_json_schema",
    "parse_correction_batch",
    "run_graph_corrector_llm",
]
