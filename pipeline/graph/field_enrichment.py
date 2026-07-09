"""S4 — Field-contract enrichment runner (Stage 1D).

World-first waves via field contract toposort. One plain-string completion
per field (DeepSeek-class). Injectable completer for tests — no live LLM
required in unit suite.

Ledger statuses: pending | filled | dirty | failed | skipped
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional, Protocol, Sequence

from pipeline.graph.field_contracts import (
    EnrichmentJob,
    FieldContract,
    clamp_words,
    load_prompt_template,
    plan_enrichment_jobs,
    toposort_jobs,
    validate_field_value,
    world_jobs_before_entity_jobs,
)
from pipeline.graph.spine_packet import build_story_spine_packet_from_graph

logger = logging.getLogger("morpheuswire.field_enrichment")

FieldCompleter = Callable[..., str]
# Signature: completer(prompt: str, *, field_key: str, job: EnrichmentJob) -> str


class SupportsComplete(Protocol):
    def __call__(self, prompt: str, *, field_key: str, job: EnrichmentJob) -> str: ...


@dataclass
class EnrichmentMetrics:
    attempted: int = 0
    filled: int = 0
    failed: int = 0
    skipped: int = 0
    retries: int = 0
    order: list[str] = field(default_factory=list)
    fallback_rate: float = 0.0
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "attempted": self.attempted,
            "filled": self.filled,
            "failed": self.failed,
            "skipped": self.skipped,
            "retries": self.retries,
            "fallbackRate": self.fallback_rate,
            "order": list(self.order),
            "notes": list(self.notes),
        }


def build_field_packet(
    graph: Any,
    job: EnrichmentJob,
    *,
    census_evidence: Optional[Mapping[str, Sequence[str]]] = None,
) -> str:
    """Deterministic packet text for one field completion call."""
    contract = job.contract
    parts: list[str] = []
    parts.append(f"FIELD: {job.sort_key}")
    parts.append(f"SCOPE: {contract.scope}")
    parts.append(f"NODE_ID: {job.node_id or '(world)'}")

    if contract.include_world or contract.scope != "world":
        world = getattr(graph, "world", None)
        if world is not None:
            era = getattr(world, "era", None) or ""
            culture = getattr(world, "culture", None) or ""
            tech = getattr(world, "technology_level", None) or ""
            wdesc = getattr(world, "world_description", None) or ""
            visuals = getattr(world, "visuals", None) or ""
            principles = getattr(world, "principles", None) or ""
            parts.append("WORLD:")
            if era:
                parts.append(f"  era: {era}")
            if culture:
                parts.append(f"  culture: {culture}")
            if tech:
                parts.append(f"  technology_level: {tech}")
            if principles:
                parts.append(f"  principles: {principles}")
            if wdesc:
                parts.append(f"  world_description: {_clip(wdesc, 400)}")
            if visuals:
                parts.append(f"  visuals: {_clip(visuals, 300)}")

    if contract.include_spine and hasattr(graph, "story_spine"):
        try:
            packet = build_story_spine_packet_from_graph(graph)
            if packet:
                parts.append(packet[:800])
        except Exception:  # noqa: BLE001
            spine = getattr(graph, "story_spine", None)
            if spine is not None:
                parts.append(
                    f"SPINE: {getattr(spine, 'logline', '')} | {getattr(spine, 'throughline', '')}"
                )

    # Focus entity profile
    node = _resolve_node(graph, job)
    if node is not None:
        name = (
            getattr(node, "display_name", None)
            or getattr(node, "name", None)
            or job.node_id
        )
        parts.append(f"FOCUS: {name}")
        summary = getattr(node, "summary", None) or ""
        if summary:
            parts.append(f"  existing_summary: {_clip(summary, 200)}")
        desc = getattr(node, "description", None) or ""
        if desc:
            parts.append(f"  existing_description: {_clip(desc, 200)}")
        age = getattr(node, "age", None) or ""
        if age:
            parts.append(f"  age: {age}")

    # Sibling fields already filled (same node)
    if contract.include_sibling_fields and job.node_id:
        for other in plan_enrichment_jobs(graph, include_all_contracts=True):
            if other.node_id != job.node_id or other.contract.scope != contract.scope:
                continue
            if other.contract.field_name == contract.field_name:
                continue
            val = _read_field(graph, other)
            if val:
                parts.append(f"SIBLING {other.contract.field_name}: {_clip(val, 200)}")

    if contract.include_census_evidence and census_evidence and job.node_id:
        ev = census_evidence.get(job.node_id) or census_evidence.get(
            str(getattr(node, "display_name", "") or "").lower()
        )
        if ev:
            parts.append("EVIDENCE:")
            for line in list(ev)[:5]:
                parts.append(f"  - {_clip(line, 160)}")

    template = load_prompt_template(contract)
    parts.append("PROMPT_TEMPLATE:")
    parts.append(template.strip())
    parts.append("Respond with ONLY the field value plain text.")
    return "\n".join(parts)


def _clip(text: Any, limit: int = 200) -> str:
    s = re.sub(r"\s+", " ", str(text or "").strip())
    if len(s) <= limit:
        return s
    return s[: max(0, limit - 1)].rstrip() + "…"


def _resolve_node(graph: Any, job: EnrichmentJob) -> Any:
    if job.contract.scope == "world":
        return getattr(graph, "world", None)
    registry_name = {
        "cast": "cast",
        "location": "locations",
        "prop": "props",
    }.get(job.contract.scope)
    if not registry_name:
        return None
    registry = getattr(graph, registry_name, None) or {}
    return registry.get(job.node_id)


def _read_field(graph: Any, job: EnrichmentJob) -> str:
    node = _resolve_node(graph, job)
    if node is None:
        return ""
    attr = job.contract.graph_attr or job.contract.field_name
    return str(getattr(node, attr, None) or "").strip()


def _write_field(graph: Any, job: EnrichmentJob, value: str) -> None:
    node = _resolve_node(graph, job)
    if node is None:
        return
    attr = job.contract.graph_attr or job.contract.field_name
    if hasattr(node, attr):
        try:
            setattr(node, attr, value)
        except Exception as exc:  # noqa: BLE001
            logger.warning("failed to set %s on %s: %s", attr, job.sort_key, exc)


def _update_ledger(graph: Any, key: str, status: str) -> None:
    ledger = getattr(graph, "enrichment_ledger", None)
    if ledger is None:
        graph.enrichment_ledger = {}
        ledger = graph.enrichment_ledger
    ledger[key] = status
    # Mirror claim_builder appearance keys for cast summary fills
    if status == "filled" and key.endswith(".summary") and key.startswith("cast."):
        appearance_key = key.replace(".summary", ".appearance")
        if appearance_key in ledger or True:
            ledger[appearance_key] = "filled"


def mock_field_completer(prompt: str, *, field_key: str, job: EnrichmentJob) -> str:
    """Deterministic completer for tests — no network."""
    scope = job.contract.scope
    name = job.node_id or "world"
    return (
        f"Enriched {scope} {name} {job.contract.field_name}: "
        f"period-true detail grounded in packet for {field_key}."
    )


def run_field_enrichment(
    graph: Any,
    *,
    completer: Optional[SupportsComplete] = None,
    census_evidence: Optional[Mapping[str, Sequence[str]]] = None,
    only_statuses: Sequence[str] = ("pending", "dirty", "failed"),
    max_retries: int = 1,
    dry_run_order_only: bool = False,
) -> dict[str, Any]:
    """Run enrichment waves on graph. Mutates graph in place.

    Returns metrics + job order. Completer defaults to mock (safe for unit tests).
    Production should pass a DeepSeek plain-completion wrapper.
    """
    completer = completer or mock_field_completer
    jobs = plan_enrichment_jobs(
        graph,
        only_ledger_statuses=only_statuses,
        include_all_contracts=True,
    )
    # Filter to statuses we actually want to fill (exact match only)
    allowed = set(only_statuses)
    jobs = [j for j in jobs if j.status in allowed]
    jobs = toposort_jobs(jobs)
    metrics = EnrichmentMetrics()

    if not world_jobs_before_entity_jobs(jobs):
        metrics.notes.append("WARNING: world-first order violated after toposort")
    else:
        metrics.notes.append("world_first_ok")

    if dry_run_order_only:
        metrics.order = [j.sort_key for j in jobs]
        return {"metrics": metrics.to_dict(), "jobs": [j.sort_key for j in jobs]}

    for job in jobs:
        metrics.order.append(job.sort_key)
        # Skip if already filled and not dirty
        current = (getattr(graph, "enrichment_ledger", None) or {}).get(job.ledger_key)
        if current == "filled" and job.status not in ("dirty", "failed"):
            # still allow if value empty
            if _read_field(graph, job):
                metrics.skipped += 1
                continue

        metrics.attempted += 1
        packet = build_field_packet(graph, job, census_evidence=census_evidence)
        value = ""
        last_errors: list[str] = []
        for attempt in range(max_retries + 1):
            try:
                prompt = packet
                if last_errors:
                    prompt = (
                        packet
                        + "\n\nCORRECTION: previous value failed validation: "
                        + "; ".join(last_errors)
                        + ". Output only a valid plain field string."
                    )
                    metrics.retries += 1
                raw = completer(prompt, field_key=job.sort_key, job=job)
                value = clamp_words(
                    str(raw or "").strip(),
                    max_words=job.contract.max_words,
                    max_chars=job.contract.max_chars,
                )
                errors = validate_field_value(value, job.contract)
                if not errors:
                    break
                last_errors = errors
                value = ""
            except Exception as exc:  # noqa: BLE001
                last_errors = [str(exc)[:200]]
                value = ""
                logger.warning("enrich %s failed: %s", job.sort_key, exc)

        if value:
            _write_field(graph, job, value)
            _update_ledger(graph, job.ledger_key, "filled")
            metrics.filled += 1
        else:
            _update_ledger(graph, job.ledger_key, "failed")
            metrics.failed += 1
            metrics.notes.append(f"failed:{job.sort_key}:{';'.join(last_errors)[:120]}")

    if metrics.attempted:
        metrics.fallback_rate = round(metrics.failed / metrics.attempted, 4)
    else:
        metrics.fallback_rate = 0.0

    # Store metrics on claim_meta
    meta = getattr(graph, "claim_meta", None)
    if isinstance(meta, dict):
        meta["enrichment"] = metrics.to_dict()
    elif meta is None:
        try:
            graph.claim_meta = {"enrichment": metrics.to_dict()}
        except Exception:  # noqa: BLE001
            pass

    if hasattr(graph, "build_log") and isinstance(graph.build_log, list):
        graph.build_log.append(
            f"field_enrichment: filled={metrics.filled} failed={metrics.failed} "
            f"fallback={metrics.fallback_rate}"
        )

    return {"metrics": metrics.to_dict(), "jobs": list(metrics.order)}


def mark_fields_dirty(graph: Any, ledger_keys: Sequence[str]) -> None:
    """Mark ledger keys dirty for targeted re-enrich (S5 footprint)."""
    ledger = getattr(graph, "enrichment_ledger", None)
    if ledger is None:
        graph.enrichment_ledger = {}
        ledger = graph.enrichment_ledger
    for key in ledger_keys:
        ledger[str(key)] = "dirty"


def reenrich_dirty(
    graph: Any,
    *,
    completer: Optional[SupportsComplete] = None,
    census_evidence: Optional[Mapping[str, Sequence[str]]] = None,
    include_pending: bool = False,
) -> dict[str, Any]:
    """Re-run enrichment for dirty/failed ledger entries.

    Set ``include_pending=True`` to also fill still-pending holes (full gate
    approve). Default is dirty/failed only so S5 footprints stay tight.
    """
    statuses: tuple[str, ...] = (
        ("dirty", "failed", "pending") if include_pending else ("dirty", "failed")
    )
    return run_field_enrichment(
        graph,
        completer=completer,
        census_evidence=census_evidence,
        only_statuses=statuses,
    )


__all__ = [
    "EnrichmentMetrics",
    "build_field_packet",
    "mark_fields_dirty",
    "mock_field_completer",
    "reenrich_dirty",
    "run_field_enrichment",
]
