"""Shared package execution planner.

Mechanical only: validate, hash, extract bindings, look up production_state,
and explain ready vs blocked. It never rewrites prompts or infers story.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from pipeline.storyatom.packages.hashes import package_hash
from pipeline.storyatom.packages.registry import PackageRecord, PackageRegistry
from pipeline.storyatom.packages.resolver import ResolvedBindings, resolve_bindings
from pipeline.storyatom.production_state import get_artifact, load_production_state

WAITING_FOR_STORY_ATOM = "waiting_for_story_atom"
WAITING_FOR_REFERENCE = "waiting_for_reference"
READY_FOR_GENERATION = "ready_for_generation"
AWAITING_USER_GATE = "awaiting_user_gate"
QUEUED = "queued"
GENERATING = "generating"
COMPLETE = "complete"
FAILED = "failed"
STALE = "stale"
WAITING_FOR_PARENT = "waiting_for_parent"

_ACTIVE_STATUSES = {QUEUED, GENERATING}


@dataclass
class PlannedItem:
    identity: str
    kind: str
    package: dict[str, Any]
    package_hash: str
    provider_ready: bool
    readiness: str
    reason: str
    bindings: ResolvedBindings
    production: dict[str, Any] = field(default_factory=dict)
    gaps: list[dict[str, Any]] = field(default_factory=list)

    def why(self) -> str:
        return f"{self.identity}: {self.readiness} ({self.reason})"


def _cast_order(records: Iterable[PackageRecord]) -> list[PackageRecord]:
    bases: list[PackageRecord] = []
    ages: list[PackageRecord] = []
    states: list[PackageRecord] = []
    other: list[PackageRecord] = []
    for record in records:
        if record.kind == "cast_base":
            bases.append(record)
        elif record.kind == "cast_variant" and record.package.get("variant_kind") == "age":
            ages.append(record)
        elif record.kind == "cast_variant":
            states.append(record)
        else:
            other.append(record)
    return [*bases, *ages, *states, *other]


def plan_packages(
    project_dir: Path | str,
    registry: PackageRegistry,
    *,
    kinds: Iterable[str] | None = None,
    only: Iterable[str] | None = None,
    state: dict[str, Any] | None = None,
    gate_required: bool = False,
    force: bool = False,
) -> list[PlannedItem]:
    root = Path(project_dir)
    production = state if state is not None else load_production_state(root)
    wanted = set(kinds) if kinds is not None else None
    records = list(registry.iter_records())
    if wanted is not None:
        records = [record for record in records if record.kind in wanted]
    scoped = None if only is None else {str(item).strip() for item in only if str(item).strip()}
    if scoped is not None:
        records = [
            record
            for record in records
            if scoped.intersection(package_scope_aliases(record))
        ]
    if any(record.kind.startswith("cast") for record in records):
        records = _cast_order(records)

    planned: list[PlannedItem] = []
    produced: dict[str, str] = {}
    for record in records:
        existing = get_artifact(production, record.identity)
        if not existing:
            # Frames/pages/clips are also keyed by their canonical cid.
            for alt in (
                record.package.get("frame_id"),
                record.package.get("page_id"),
                record.package.get("clip_id"),
                record.package.get("cast_id"),
            ):
                if alt:
                    existing = get_artifact(production, str(alt))
                    if existing:
                        break
        bindings = resolve_bindings(
            root,
            record.package,
            state=production,
            package_artifacts=produced,
        )
        item_gaps = [
            gap
            for gap in registry.gaps()
            if str(gap.get("where") or "")
            in {
                record.identity,
                str(record.package.get("frame_id") or ""),
                str(record.package.get("page_id") or ""),
                str(record.package.get("clip_id") or ""),
                str(record.package.get("cast_id") or ""),
            }
        ]
        readiness, reason = _readiness(
            record,
            bindings,
            existing,
            gate_required=gate_required,
            force=force,
        )
        planned.append(
            PlannedItem(
                identity=record.identity,
                kind=record.kind,
                package=record.package,
                package_hash=record.package_hash or package_hash(record.package),
                provider_ready=record.provider_ready,
                readiness=readiness,
                reason=reason,
                bindings=bindings,
                production=existing,
                gaps=item_gaps,
            )
        )
        rel = str(existing.get("image_artifact_id") or existing.get("video_artifact_id") or "")
        if rel:
            produced[record.identity] = rel
    return planned


def package_scope_aliases(record: PackageRecord) -> frozenset[str]:
    """Every durable execution id that may identify one package.

    Retry ledgers use the renderer's natural unit (a state CID, consumed frame
    CID, or panel CID), while the handoff registry uses package identities.
    Both select the same package; keeping their aliases in one place prevents
    spend planning and execution planning from silently disagreeing.
    """
    package = record.package
    aliases = {
        str(value).strip()
        for value in (
            record.identity,
            package.get("package_id"),
            package.get("frame_id"),
            package.get("page_id"),
            package.get("clip_id"),
            package.get("cast_id"),
            package.get("target_age_id"),
            package.get("target_state_id"),
        )
        if str(value or "").strip()
    }
    if record.identity:
        aliases.add(f"{record.kind}:{record.identity}")
    for alias_field in ("frames_consumed", "panel_ids"):
        values = package.get(alias_field)
        if isinstance(values, (list, tuple)):
            aliases.update(str(value).strip() for value in values if str(value or "").strip())
    return frozenset(aliases)


def _package_missing_binding_ids(
    project_dir: Path | str,
    *,
    kinds: Iterable[str],
    roles: set[str],
    only: Iterable[str] | None = None,
) -> tuple[str, ...]:
    registry = PackageRegistry.load(project_dir)
    planned = plan_packages(project_dir, registry, kinds=kinds, only=only)
    missing_ids: list[str] = []
    for item in planned:
        if item.readiness == COMPLETE:
            continue
        for missing in item.bindings.missing:
            role = str(missing.get("role") or "").strip()
            if role not in roles:
                continue
            keys = missing.get("keys") if isinstance(missing.get("keys"), dict) else {}
            # Cast variants are independent reference units. Props render as a
            # single all-states grid, so prop_id precedes mode_id.
            key_order = {
                "cast": ("state_id", "age_id", "cast_id"),
                "prop": ("prop_id", "mode_id"),
                "place": ("cid",),
                "frame": ("frame_id",),
            }.get(role, ())
            target = next(
                (
                    str(keys.get(key) or "").strip()
                    for key in key_order
                    if str(keys.get(key) or "").strip()
                ),
                "",
            )
            if target and target not in missing_ids:
                missing_ids.append(target)
    return tuple(missing_ids)


def package_missing_reference_ids(
    project_dir: Path | str,
    *,
    kinds: Iterable[str],
    only: Iterable[str] | None = None,
) -> tuple[str, ...]:
    """Exact missing cast/prop/place units blocking incomplete packages."""
    return _package_missing_binding_ids(
        project_dir,
        kinds=kinds,
        roles={"cast", "prop", "place"},
        only=only,
    )


def package_missing_frame_ids(
    project_dir: Path | str,
    *,
    kinds: Iterable[str],
    only: Iterable[str] | None = None,
) -> tuple[str, ...]:
    """Exact missing frame media blocking incomplete clip packages."""
    return _package_missing_binding_ids(
        project_dir,
        kinds=kinds,
        roles={"frame"},
        only=only,
    )


def _readiness(
    record: PackageRecord,
    bindings: ResolvedBindings,
    existing: dict[str, Any],
    *,
    gate_required: bool,
    force: bool,
) -> tuple[str, str]:
    status = str(existing.get("status") or "").strip().lower()
    prior_pkg = str(existing.get("input_package_hash") or "")
    prior_ref = str(existing.get("reference_binding_hash") or "")
    artifact = str(
        existing.get("image_artifact_id") or existing.get("video_artifact_id") or ""
    )
    # Projects rendered before the package cutover have durable artifacts but
    # no package/reference fingerprints.  Treating those records as blocked or
    # stale re-prices and re-renders every already-finished item on the first
    # retry after deploy.  This mirrors StoryAtomGraph.unit_is_current(): when
    # the historical artifact is complete but predates fingerprints, preserve
    # it rather than silently spending the operator's money again.
    if artifact and status in {COMPLETE, "succeeded", "success"} and not prior_pkg and not prior_ref:
        return COMPLETE, "complete artifact predates package fingerprints"
    if not record.provider_ready:
        return WAITING_FOR_STORY_ATOM, "package is not provider_ready"
    if record.parent_package_id and not any(
        item.get("role") == "parent" and item.get("exists") for item in bindings.items
    ):
        if bindings.missing:
            return WAITING_FOR_PARENT, "parent artifact is not available"
    if bindings.missing:
        missing = ", ".join(
            f"{row.get('role')}:{row.get('keys')}" for row in bindings.missing
        )
        return WAITING_FOR_REFERENCE, f"unresolved bindings: {missing}"
    if status in _ACTIVE_STATUSES and not force:
        return status, "already in flight"
    current = (
        bool(artifact)
        and status in {COMPLETE, "succeeded", "success"}
        and prior_pkg == record.package_hash
        and (not prior_ref or prior_ref == bindings.digest)
    )
    if current and not force:
        return COMPLETE, "package and reference hashes match a complete artifact"
    if artifact and not current and not force:
        return STALE, "package or reference binding hash changed"
    if gate_required:
        return AWAITING_USER_GATE, "spend/gate authorization required"
    return READY_FOR_GENERATION, "package valid, bindings resolved, no current artifact"
