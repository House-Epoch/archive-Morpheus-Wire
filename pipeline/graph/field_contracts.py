"""S4 — Field-contract registry for Stage 1D enrichment.

One contract per enrichable plain-string field. Enrichment order is a
toposort over ``depends_on`` (sibling + cross-scope). World-first wave is
enforced by scope priority before local edges.

No multi-field JSON: each contract → one plain completion string.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Literal, Optional, Sequence

MergeStrategy = Literal["replace", "append", "temporal"]
FieldScope = Literal["world", "cast", "location", "prop", "beat", "frame"]

# Repo-relative field prompt templates
_FIELDS_DIR = Path(__file__).resolve().parents[2] / "agent_prompts" / "stage1" / "fields"


@dataclass(frozen=True)
class FieldContract:
    """Single enrichable field definition (lucid NarrativeFieldDefinition spirit)."""

    field_name: str
    scope: FieldScope
    category: str = "prose"
    value_type: str = "string"
    merge_strategy: MergeStrategy = "replace"
    # Sibling / cross-scope deps as fully-qualified keys: "world.visuals" or
    # relative "hair_color" resolved within same scope+node.
    depends_on: tuple[str, ...] = ()
    # Recipe flags for packet assembly
    include_world: bool = True
    include_spine: bool = False
    include_census_evidence: bool = True
    include_sibling_fields: bool = True
    prompt_template: str = ""  # relative under agent_prompts/stage1/fields/
    craft_includes: tuple[str, ...] = ()
    max_words: int = 80
    max_chars: int = 600
    # Ledger path pattern: scope uses {id} for entity nodes
    ledger_pattern: str = ""  # e.g. "cast.{id}.summary"
    graph_attr: str = ""  # attribute on node or world to write
    wave: int = 0  # 0=world, 1=entities, 2=polish — used if no deps

    def key_for(self, node_id: str = "") -> str:
        if self.scope == "world":
            return f"world.{self.field_name}"
        return f"{self.scope}.{node_id}.{self.field_name}"

    def ledger_key(self, node_id: str = "") -> str:
        if self.ledger_pattern:
            return self.ledger_pattern.format(id=node_id, field=self.field_name)
        return self.key_for(node_id)


# ── Seed registry (Stage 1 claim-mode enrichables) ───────────────────────────

FIELD_CONTRACTS: tuple[FieldContract, ...] = (
    # Wave 0 — world first
    FieldContract(
        field_name="world_description",
        scope="world",
        category="world_flavor",
        depends_on=(),
        include_world=False,
        include_census_evidence=False,
        prompt_template="world.world_description.md",
        craft_includes=("world_grounding",),
        max_words=100,
        max_chars=700,
        graph_attr="world_description",
        wave=0,
    ),
    FieldContract(
        field_name="visuals",
        scope="world",
        category="world_flavor",
        depends_on=("world.world_description",),
        include_world=True,
        include_census_evidence=False,
        prompt_template="world.visuals.md",
        craft_includes=("world_grounding",),
        max_words=80,
        max_chars=600,
        graph_attr="visuals",
        wave=0,
    ),
    # Wave 1 — entities (depend on world flavor when present)
    FieldContract(
        field_name="summary",
        scope="cast",
        category="appearance",
        depends_on=("world.world_description",),
        include_world=True,
        prompt_template="cast.summary.md",
        craft_includes=("physical_craft",),
        max_words=90,
        max_chars=650,
        ledger_pattern="cast.{id}.summary",
        graph_attr="summary",
        wave=1,
    ),
    FieldContract(
        field_name="description",
        scope="location",
        category="atmosphere",
        depends_on=("world.world_description",),
        include_world=True,
        prompt_template="location.description.md",
        craft_includes=("world_grounding",),
        max_words=90,
        max_chars=650,
        ledger_pattern="loc.{id}.description",
        graph_attr="description",
        wave=1,
    ),
    FieldContract(
        field_name="appearance",
        scope="location",
        category="atmosphere",
        depends_on=("location.description",),  # relative sibling
        include_world=True,
        prompt_template="location.appearance.md",
        max_words=70,
        max_chars=500,
        ledger_pattern="loc.{id}.appearance",
        graph_attr="appearance",
        wave=1,
    ),
    FieldContract(
        field_name="description",
        scope="prop",
        category="appearance",
        depends_on=("world.world_description",),
        include_world=True,
        prompt_template="prop.description.md",
        max_words=60,
        max_chars=450,
        ledger_pattern="prop.{id}.description",
        graph_attr="description",
        wave=1,
    ),
    FieldContract(
        field_name="appearance",
        scope="prop",
        category="appearance",
        depends_on=("prop.description",),
        include_world=True,
        prompt_template="prop.appearance.md",
        max_words=50,
        max_chars=400,
        ledger_pattern="prop.{id}.appearance",
        graph_attr="appearance",
        wave=1,
    ),
    FieldContract(
        field_name="use",
        scope="prop",
        category="function",
        depends_on=("prop.description",),
        include_world=False,
        prompt_template="prop.use.md",
        max_words=40,
        max_chars=300,
        ledger_pattern="prop.{id}.use",
        graph_attr="use",
        wave=1,
    ),
)


def contracts_by_scope(scope: FieldScope) -> list[FieldContract]:
    return [c for c in FIELD_CONTRACTS if c.scope == scope]


def get_contract(scope: FieldScope, field_name: str) -> Optional[FieldContract]:
    for c in FIELD_CONTRACTS:
        if c.scope == scope and c.field_name == field_name:
            return c
    return None


def resolve_prompt_path(contract: FieldContract) -> Path:
    rel = contract.prompt_template or f"{contract.scope}.{contract.field_name}.md"
    return _FIELDS_DIR / rel


def load_prompt_template(contract: FieldContract) -> str:
    path = resolve_prompt_path(contract)
    if path.is_file():
        return path.read_text(encoding="utf-8")
    # Minimal inline fallback so tests run without files
    return (
        f"# Role\nYou fill the {contract.scope}.{contract.field_name} field.\n\n"
        f"# Focus\n- One plain string for this field only\n\n"
        f"# Length band\nMax {contract.max_words} words / {contract.max_chars} chars\n\n"
        f"# Output ONLY\nThe field value. No labels. No JSON.\n"
    )


def clamp_words(text: str, *, max_words: int = 80, max_chars: int = 600) -> str:
    """Greenlight-style post clamp — truncate, do not re-call for length."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return ""
    words = cleaned.split(" ")
    if max_words > 0 and len(words) > max_words:
        cleaned = " ".join(words[:max_words]).rstrip(",;:") + "…"
    if max_chars > 0 and len(cleaned) > max_chars:
        cleaned = cleaned[: max(0, max_chars - 1)].rstrip() + "…"
    return cleaned


def validate_field_value(
    value: str,
    contract: FieldContract,
    *,
    forbid_json: bool = True,
) -> list[str]:
    """Return list of validation errors (empty = ok)."""
    errors: list[str] = []
    text = (value or "").strip()
    if not text:
        errors.append("empty value")
        return errors
    if forbid_json and (text.startswith("{") or text.startswith("[")):
        errors.append("value looks like JSON; plain string required")
    # Soft length — clamp handles hard cut; flag extreme for retry path
    words = text.split()
    if contract.max_words and len(words) > contract.max_words * 2:
        errors.append(f"exceeds 2× word band ({len(words)} > {contract.max_words * 2})")
    if re.search(r"^\s*(field|value|output)\s*:", text, re.I):
        errors.append("value includes label prefix")
    return errors


@dataclass
class EnrichmentJob:
    """One field slot to fill on a concrete node."""

    contract: FieldContract
    node_id: str = ""  # empty for world
    ledger_key: str = ""
    status: str = "pending"  # pending|filled|dirty|failed|skipped

    def __post_init__(self) -> None:
        if not self.ledger_key:
            self.ledger_key = self.contract.ledger_key(self.node_id)

    @property
    def sort_key(self) -> str:
        return self.contract.key_for(self.node_id)


def plan_enrichment_jobs(
    graph: Any,
    *,
    only_ledger_statuses: Sequence[str] = ("pending", "dirty", "failed"),
    include_all_contracts: bool = True,
) -> list[EnrichmentJob]:
    """Build jobs from graph registries + enrichment_ledger."""
    ledger: dict[str, str] = dict(getattr(graph, "enrichment_ledger", None) or {})
    jobs: list[EnrichmentJob] = []

    # World
    for contract in contracts_by_scope("world"):
        key = contract.ledger_key()
        status = ledger.get(key) or ledger.get(f"world.{contract.field_name}") or "pending"
        # Always plan world if include_all or ledger says so
        if include_all_contracts or status in only_ledger_statuses or key not in ledger:
            if status not in only_ledger_statuses and key in ledger and status == "filled":
                continue
            jobs.append(EnrichmentJob(contract=contract, node_id="", ledger_key=key, status=status if status in only_ledger_statuses else "pending"))

    # Cast / location / prop
    for scope, registry_name in (
        ("cast", "cast"),
        ("location", "locations"),
        ("prop", "props"),
    ):
        registry = getattr(graph, registry_name, None) or {}
        if not isinstance(registry, dict):
            continue
        for node_id in registry.keys():
            for contract in contracts_by_scope(scope):  # type: ignore[arg-type]
                key = contract.ledger_key(node_id)
                # Also accept claim_builder pending keys like cast.X.appearance
                status = ledger.get(key)
                if status is None:
                    # Map appearance → summary for cast if only appearance pending
                    alt = f"{scope if scope != 'location' else 'loc'}.{node_id}.{contract.field_name}"
                    status = ledger.get(alt)
                if status is None:
                    # claim_builder opens appearance/wardrobe pending — treat as summary for cast
                    if scope == "cast" and contract.field_name == "summary":
                        status = ledger.get(f"cast.{node_id}.appearance") or "pending"
                    else:
                        status = "pending" if include_all_contracts else "skipped"
                if status == "skipped":
                    continue
                if status == "filled" and status not in only_ledger_statuses:
                    continue
                if status not in only_ledger_statuses and status != "pending":
                    if not include_all_contracts:
                        continue
                jobs.append(
                    EnrichmentJob(
                        contract=contract,
                        node_id=str(node_id),
                        ledger_key=key,
                        status=status if status in ("pending", "dirty", "failed") else "pending",
                    )
                )

    return toposort_jobs(jobs)


def toposort_jobs(jobs: Sequence[EnrichmentJob]) -> list[EnrichmentJob]:
    """Order jobs: wave priority, then dependency edges, then key."""
    job_list = list(jobs)
    by_key = {j.sort_key: j for j in job_list}
    # Also index relative sibling deps: "location.description" → same node
    def _resolve_dep(job: EnrichmentJob, dep: str) -> Optional[str]:
        if "." in dep and not dep.startswith(("world.", "cast.", "location.", "prop.", "beat.", "frame.")):
            # relative: field name only or scope.field without id
            parts = dep.split(".")
            if len(parts) == 2 and parts[0] in {"world", "cast", "location", "prop"}:
                scope, fname = parts
                if scope == "world":
                    return f"world.{fname}"
                if job.node_id:
                    return f"{scope}.{job.node_id}.{fname}"
            if len(parts) == 1:
                return f"{job.contract.scope}.{job.node_id}.{parts[0]}" if job.node_id else f"world.{parts[0]}"
        if dep.startswith("world."):
            return dep
        # scope.field without id for same-node sibling
        parts = dep.split(".")
        if len(parts) == 2 and parts[0] == job.contract.scope and job.node_id:
            return f"{parts[0]}.{job.node_id}.{parts[1]}"
        return dep

    # Kahn with wave as primary rank
    remaining = {j.sort_key: j for j in job_list}
    ordered: list[EnrichmentJob] = []
    while remaining:
        ready = []
        for key, job in remaining.items():
            deps_ok = True
            for dep in job.contract.depends_on:
                dkey = _resolve_dep(job, dep)
                if dkey and dkey in remaining:
                    deps_ok = False
                    break
            if deps_ok:
                ready.append(job)
        if not ready:
            # cycle — flush by wave then key
            ready = sorted(
                remaining.values(),
                key=lambda j: (j.contract.wave, j.sort_key),
            )
            ordered.extend(ready)
            break
        ready.sort(key=lambda j: (j.contract.wave, j.sort_key))
        for job in ready:
            ordered.append(job)
            remaining.pop(job.sort_key, None)
    return ordered


def world_jobs_before_entity_jobs(ordered: Sequence[EnrichmentJob]) -> bool:
    """Confirm helper: no cast/loc/prop job appears before last world job."""
    seen_entity = False
    for job in ordered:
        if job.contract.scope == "world":
            if seen_entity:
                return False
        else:
            seen_entity = True
    # stronger: all world first
    world_idx = [i for i, j in enumerate(ordered) if j.contract.scope == "world"]
    entity_idx = [i for i, j in enumerate(ordered) if j.contract.scope != "world"]
    if not world_idx or not entity_idx:
        return True
    return max(world_idx) < min(entity_idx)


__all__ = [
    "FIELD_CONTRACTS",
    "EnrichmentJob",
    "FieldContract",
    "clamp_words",
    "contracts_by_scope",
    "get_contract",
    "load_prompt_template",
    "plan_enrichment_jobs",
    "resolve_prompt_path",
    "toposort_jobs",
    "validate_field_value",
    "world_jobs_before_entity_jobs",
]
