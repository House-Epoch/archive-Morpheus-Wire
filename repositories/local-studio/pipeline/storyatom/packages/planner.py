"""Shared package execution planner.

Mechanical only: validate, hash, extract bindings, look up production_state,
and explain ready vs blocked. It never rewrites prompts or infers story.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from pipeline.storyatom.packages.hashes import package_hash
from pipeline.storyatom.packages.instruction import (
    cast_base_age_lineage,
    cast_age_should_alter,
    reference_provider_preset_hash,
)
from pipeline.storyatom.packages.authority import is_leftover_video_v2_gap
from pipeline.storyatom.packages.registry import PackageRecord, PackageRegistry
from pipeline.storyatom.packages.resolver import ResolvedBindings, resolve_bindings
from pipeline.storyatom.production_state import (
    durable_artifact_exists,
    get_artifact,
    load_production_state,
)

WAITING_FOR_STORY_ATOM = "waiting_for_story_atom"
WAITING_FOR_REFERENCE = "waiting_for_reference"
READY_FOR_GENERATION = "ready_for_generation"
AWAITING_USER_GATE = "awaiting_user_gate"
QUEUED = "queued"
GENERATING = "generating"
COMPLETE = "complete"
COMPLETE_WITH_DIALOGUE_VERIFICATION_WARNING = (
    "complete_with_dialogue_verification_warning"
)
FAILED = "failed"
STALE = "stale"
WAITING_FOR_PARENT = "waiting_for_parent"

# Clip-local / upstream waits. Ready siblings must still render; an all-waiting
# family is not a success (see media_runtime / workflow preflight).
SIBLING_SAFE_WAITING = frozenset(
    {
        WAITING_FOR_STORY_ATOM,
        WAITING_FOR_REFERENCE,
        AWAITING_USER_GATE,
    }
)

# Later video packaging restamps the whole-handoff fingerprint. Finished
# stills keep their package hash and bindings; that is not permission to
# regenerate them.
_DURABLE_STILL_KINDS = frozenset(
    {
        "cast_base",
        "cast_variant",
        "prop_base",
        "prop_variant",
        "location_base",
        "location_variant",
        "frame",
        "comic_page",
    }
)

_ACTIVE_STATUSES = {QUEUED, GENERATING}
_SUCCESS_STATUSES = {
    COMPLETE,
    "succeeded",
    "success",
    COMPLETE_WITH_DIALOGUE_VERIFICATION_WARNING,
}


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
    authoring_revision: str = ""
    current_authoring_revision: str = ""
    execution_lane: str = ""
    production: dict[str, Any] = field(default_factory=dict)
    gaps: list[dict[str, Any]] = field(default_factory=list)

    def why(self) -> str:
        return f"{self.identity}: {self.readiness} ({self.reason})"

    def is_leftover_video_v2_wait(self) -> bool:
        """True when Story Atom declared this clip unrenderable with a v2 gap."""
        return (
            self.kind == "clip"
            and self.readiness == WAITING_FOR_STORY_ATOM
            and str(self.reason or "").startswith("leftover_video_v2_gap:")
        )


def recoverable_sublocation_placeholder(item: Any) -> bool:
    """True only for Story Atom's non-executable named-room placeholder.

    These ``pkg_subloc_*`` rows deliberately carry no provider payload
    (``provider_ready`` false, empty description).  The graph reference lane
    renders the same authored sublocation as an edit of its exact parent
    still, so this one blocked state is recoverable.  All other blocked
    package states remain terminal.  Shared by execution
    (pipeline.media.reference_workflow) and gate/recovery accounting
    (pipeline.storyatom.recovery) so "can render" and "counts toward the
    gate" can never disagree.
    """
    return (
        str(getattr(item, "identity", "") or "").startswith("pkg_subloc_")
        and str(getattr(item, "readiness", "") or "") == WAITING_FOR_STORY_ATOM
        and "not provider_ready" in str(item.why())
    )


_DEFERRABLE_VARIANT_KINDS = frozenset({"cast_variant", "prop_variant", "location_variant"})


def leftover_video_v2_clip_ids(
    project_dir: Path | str,
    registry: PackageRegistry | None = None,
    planned: Iterable[PlannedItem] | None = None,
) -> set[str]:
    """Package and clip ids Story Atom marked leftover, not provider-ready.

    Ready siblings still render. These ids are warnings, not a video-gate
    debt (docs/01-architecture/Reliability Contract.md).
    """
    items = planned
    if items is None:
        loaded = registry
        if loaded is None:
            try:
                loaded = PackageRegistry.load(project_dir)
            except Exception:
                return set()
        items = plan_packages(project_dir, loaded, kinds=["clip"])
    ids: set[str] = set()
    for item in items:
        if not item.is_leftover_video_v2_wait():
            continue
        ids.add(item.identity)
        clip_id = str(item.package.get("clip_id") or "").strip()
        if clip_id:
            ids.add(clip_id)
    return ids


def deferrable_variant_placeholder(item: Any) -> bool:
    """True for a variant package Story Atom declared but did not make renderable.

    ``provider_ready: false`` on a cast state, cast age, prop mode or location
    variant means the vendor authored no renderer instruction for it. The
    parent identity still exists, so nothing downstream is lost by rendering
    without the variant: frames bind the parent still instead (see
    ``resolver._cast_artifact_pointer``). The references gate therefore grades
    it ``deferred`` rather than ``blocked``
    (docs/01-architecture/Reliability Contract.md rule 6). Live 0825 The Orchid's
    Gambit: twelve such packages held reference_build at 122/134 until the
    breaker quarantined it. Base identities are never deferrable.
    """
    if recoverable_sublocation_placeholder(item):
        return False
    package = getattr(item, "package", None) or {}
    if not isinstance(package, dict):
        return False
    return (
        str(package.get("package_kind") or "") in _DEFERRABLE_VARIANT_KINDS
        and bool(str(package.get("parent_package_id") or "").strip())
        and str(getattr(item, "readiness", "") or "") == WAITING_FOR_STORY_ATOM
        and "not provider_ready" in str(item.why())
    )


def sublocation_placeholder_entity_id(item: Any) -> str:
    """The authored ``subloc_*`` CID a recoverable placeholder renders as."""
    package = getattr(item, "package", None) or {}
    for key in ("location_id", "entity_id"):
        value = str(package.get(key) or "").strip()
        if value:
            return value
    return ""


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


def _reference_order(records: Iterable[PackageRecord]) -> list[PackageRecord]:
    return sorted(
        records,
        key=lambda record: (
            0 if record.kind.endswith("_base") and not record.parent_package_id else 1,
            2 if record.kind.endswith("_variant") else 0,
        ),
    )


def plan_packages(
    project_dir: Path | str,
    registry: PackageRegistry,
    *,
    kinds: Iterable[str] | None = None,
    only: Iterable[str] | None = None,
    state: dict[str, Any] | None = None,
    gate_required: bool = False,
    force: bool = False,
    include_parent_dependencies: bool = True,
) -> list[PlannedItem]:
    """Plan every package once, under one graph read scope.

    Binding resolution recovers clip requirements from the authored graph per
    package (``graph_recovery.authored_frame_facts``). Without a scope that
    reopened the Story Atom handle for each of ~40 clips on every plan, on
    the gateway, in every sidecar and on the worker (2026-09-04). The scope
    makes the plan one open; a caller already inside a scope is unaffected.
    """
    from pipeline.storyatom.v15_graph import story_atom_graph_read_scope

    with story_atom_graph_read_scope():
        return _plan_packages(
            project_dir,
            registry,
            kinds=kinds,
            only=only,
            state=state,
            gate_required=gate_required,
            force=force,
            include_parent_dependencies=include_parent_dependencies,
        )


def _plan_packages(
    project_dir: Path | str,
    registry: PackageRegistry,
    *,
    kinds: Iterable[str] | None = None,
    only: Iterable[str] | None = None,
    state: dict[str, Any] | None = None,
    gate_required: bool = False,
    force: bool = False,
    include_parent_dependencies: bool = True,
) -> list[PlannedItem]:
    root = Path(project_dir)
    # An incomplete authoring invocation is a whole-handoff blocker, not an
    # optional variant or a clip gap that graph recovery may override. Check it
    # before filters, existing-asset adoption, reference resolution or pricing.
    if any(gap.get("kind") == "authoring_incomplete" for gap in registry.gaps()):
        from pipeline.storyatom.packages.reader import PackageIncompleteError

        raise PackageIncompleteError(
            "authoring_incomplete: Story Atom must complete the unfinished "
            "authoring subjects and publish a new package before paid production"
        )
    production = state if state is not None else load_production_state(root)
    wanted = set(kinds) if kinds is not None else None
    all_records = list(registry.iter_records())
    records = list(all_records)
    if wanted is not None:
        records = [record for record in records if record.kind in wanted]
    scoped = (
        None
        if only is None
        else {str(item).strip() for item in only if str(item).strip()}
    )
    if scoped is not None:
        selected = [
            record
            for record in records
            if scoped.intersection(package_scope_aliases(record))
        ]
        if include_parent_dependencies and selected:
            # A targeted retry names the failed production unit (commonly a
            # state or mode CID), while reference execution is a declared DAG.
            # Include the exact parent_package_id chain mechanically so a
            # child is never scheduled without the package that materializes
            # its required parent artifact.  This adds no semantic inference:
            # every edge comes directly from Story Atom's package contract.
            by_identity = {record.identity: record for record in all_records}
            included = {record.identity: record for record in selected}
            frontier = list(selected)
            while frontier:
                child = frontier.pop()
                parent_id = str(child.parent_package_id or "").strip()
                if not parent_id or parent_id in included:
                    continue
                parent = by_identity.get(parent_id)
                if parent is None or (wanted is not None and parent.kind not in wanted):
                    continue
                included[parent.identity] = parent
                frontier.append(parent)
            records = list(included.values())
        else:
            records = selected
    if any(record.kind.endswith(("_base", "_variant")) for record in records):
        records = _reference_order(_cast_order(records))
    elif records and all(record.kind in {"frame", "clip", "comic_page"} for record in records):
        manifest_position = {
            identity: index for index, identity in enumerate(registry.order)
        }
        kind_position = {"frame": 0, "comic_page": 1, "clip": 2}
        # Manifest list order is the authored/package authority within a
        # family. In particular, clip ``sequence`` is container-local and may
        # restart; globally sorting it would invent a different cut. The kind
        # rank is only an execution dependency (frames/pages before clips).
        records.sort(
            key=lambda record: (
                kind_position.get(record.kind, 99),
                manifest_position.get(record.identity, 0),
            )
        )

    planned: list[PlannedItem] = []
    produced: dict[str, str] = {}
    for record in records:
        existing = get_artifact(production, record.identity)
        if _is_unmaterialized_operator_input(existing):
            # A user upload is an input binding for the supplied-reference
            # branch until a package operation has materialized/stamped the
            # canonical base.  It is not itself proof that this package already
            # completed under the current authoring revision.
            existing = {}
        if existing.get("artifact_alias_of"):
            existing = {}
        if not existing:
            # Frames/pages/clips are also keyed by their canonical cid.
            for alt in (
                record.package.get("frame_id"),
                record.package.get("page_id"),
                record.package.get("clip_id"),
                record.package.get("cast_id"),
                record.package.get("prop_id"),
                record.package.get("location_id"),
            ):
                if alt:
                    candidate = get_artifact(production, str(alt))
                    # Frame aliases are UI lookup conveniences. They can point
                    # at a clip, but cannot prove the logical package current.
                    if candidate.get("artifact_alias_of"):
                        continue
                    if _is_unmaterialized_operator_input(candidate):
                        # Resolver still sees this row in ``production`` and
                        # binds it as ``supplied_root``.  Planner deliberately
                        # does not reinterpret the same row as package output.
                        continue
                    if (
                        registry.authoring_revision
                        and candidate
                        and str(candidate.get("package_id") or "")
                        not in {"", record.identity}
                    ):
                        continue
                    existing = candidate
                    if candidate:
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
        leftover_gap_kinds = tuple(
            str(gap.get("kind") or "").strip()
            for gap in item_gaps
            if is_leftover_video_v2_gap(gap.get("kind"))
        )
        readiness, reason = _readiness(
            record,
            bindings,
            existing,
            root=root,
            registry=registry,
            gate_required=gate_required,
            leftover_gap_kinds=leftover_gap_kinds,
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
                authoring_revision=registry.authoring_revision,
                current_authoring_revision=registry.current_authoring_revision,
                execution_lane=registry.execution_lane,
                production=existing,
                gaps=item_gaps,
            )
        )
        rel = str(existing.get("image_artifact_id") or existing.get("video_artifact_id") or "")
        if rel and readiness == COMPLETE:
            produced[record.identity] = rel
    return planned


def _is_unmaterialized_operator_input(artifact: dict[str, Any]) -> bool:
    """True when a durable row is a supplied input, not package output.

    Upload routes predate package fingerprints and store the source image under
    the entity CID.  Treating that row as a completed package makes a current
    package look stale (and previously did so only for cast because the alias
    lookup omitted prop/location).  Once canonical materialization records any
    package fingerprint/package id, the row is ordinary production output.
    """
    if not artifact:
        return False
    supplied = bool(artifact.get("user_uploaded")) or str(
        artifact.get("modified_by") or artifact.get("source") or ""
    ).strip().lower() in {"ui_upload", "user_uploaded", "uploaded"}
    if not supplied:
        return False
    return not any(
        str(artifact.get(key) or "").strip()
        for key in (
            "package_id",
            "input_package_hash",
            "reference_binding_hash",
            "input_authoring_revision",
        )
    )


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
            package.get("variant_id"),
            package.get("prop_id"),
            package.get("location_id"),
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
    from pipeline.storyatom.packages.authority import resolve_package_authority

    authority = resolve_package_authority(project_dir)
    registry = authority.registry
    if registry is None:
        return ()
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
            if role == "prop":
                # Frame bindings name mode_id. Composite grids stamp
                # pkg_prop_*_mode_*. Recovery used to ask render_references
                # for the bare mode cid, which is not a package identity, so
                # the still already on disk never regenerated an alias and
                # frames stayed waiting_for_reference (live 0824 Sinatra).
                prop_id = str(keys.get("prop_id") or keys.get("cid") or "").strip()
                mode_id = str(keys.get("mode_id") or keys.get("reference_id") or "").strip()
                package_id = f"pkg_{prop_id}_{mode_id}" if prop_id and mode_id else ""
                known = {
                    record.identity
                    for record in registry.of_kind("prop_variant", "prop_base")
                }
                target = next(
                    (
                        candidate
                        for candidate in (package_id, mode_id, prop_id)
                        if candidate and candidate in known
                    ),
                    package_id or mode_id or prop_id,
                )
            else:
                key_order = {
                    "cast": ("reference_id", "cid", "state_id", "age_id", "cast_id"),
                    "place": ("location_id", "cid", "reference_id"),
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
    root: Path,
    registry: PackageRegistry,
    gate_required: bool,
    leftover_gap_kinds: tuple[str, ...] = (),
) -> tuple[str, str]:
    status = str(existing.get("status") or "").strip().lower()
    prior_pkg = str(existing.get("input_package_hash") or "")
    prior_ref = str(existing.get("reference_binding_hash") or "")
    prior_revision = str(existing.get("input_authoring_revision") or "")
    prior_provider_preset = str(
        existing.get("provider_operation_preset_hash") or ""
    )
    artifact = str(
        existing.get("image_artifact_id") or existing.get("video_artifact_id") or ""
    )
    revisioned = bool(registry.manifest.authoring_revision)
    packages_by_id = {
        identity: rec.package for identity, rec in registry.records.items()
    }
    primary_age_id, age_variant_ids = cast_base_age_lineage(
        record.package, packages_by_id
    )
    expected_provider_preset = (
        reference_provider_preset_hash(
            record.package,
            primary_age_id=primary_age_id,
            age_variant_ids=age_variant_ids,
        )
        if revisioned
        else ""
    )
    if revisioned and not registry.is_current:
        return WAITING_FOR_STORY_ATOM, "package_authoring_revision_not_verified"
    durable = bool(artifact) and durable_artifact_exists(
        root, existing, rel=artifact
    )
    # Explicit legacy packages retain their historical pointer-based adoption
    # rule. Current revisioned packages never inherit it.
    if (
        not revisioned
        and artifact
        and status in _SUCCESS_STATUSES
        and not prior_pkg
        and not prior_ref
    ):
        return COMPLETE, "legacy_complete_artifact_predates_fingerprints"
    if not record.provider_ready:
        from pipeline.storyatom.packages.clip_runtime import is_video_v2

        recovered = record.kind == "clip" and is_video_v2(record.package) and _graph_recovered(
            bindings
        )
        if not recovered:
            leftover = next((kind for kind in leftover_gap_kinds if kind), "")
            if leftover:
                return WAITING_FOR_STORY_ATOM, f"leftover_video_v2_gap: {leftover}"
            return WAITING_FOR_STORY_ATOM, "package is not provider_ready"
    if revisioned:
        contract_error = _current_renderer_contract_error(
            record,
            primary_age_id=primary_age_id,
            age_variant_ids=age_variant_ids,
        )
        if contract_error:
            return WAITING_FOR_STORY_ATOM, contract_error
    if record.parent_package_id and not any(
        item.get("role") == "parent" and item.get("exists") for item in bindings.items
    ):
        if bindings.missing:
            if record.kind == "cast_variant":
                code = (
                    "state_reference_parent_missing"
                    if record.package.get("variant_kind") == "state"
                    else "age_reference_parent_missing"
                )
                return WAITING_FOR_PARENT, code
            return WAITING_FOR_PARENT, "reference_parent_missing"
    if bindings.missing:
        if (
            record.kind.endswith("_base")
            and str(record.package.get("source_mode") or "") == "supplied"
            and any(row.get("role") == "supplied_root" for row in bindings.missing)
        ):
            return WAITING_FOR_REFERENCE, "supplied_reference_asset_missing"
        if record.kind == "frame":
            cast_missing = next(
                (row for row in bindings.missing if row.get("role") == "cast"),
                None,
            )
            keys = cast_missing.get("keys") if isinstance(cast_missing, dict) else {}
            if isinstance(keys, dict) and keys.get("state_id"):
                expected = str(keys.get("state_id") or "")
                return WAITING_FOR_REFERENCE, (
                    "cast_state_reference_missing "
                    f"frame_id={record.package.get('frame_id', '')} "
                    f"cast_id={keys.get('cast_id', '')} age_id={keys.get('age_id', '')} "
                    f"state_id={keys.get('state_id', '')} expected_artifact={expected} "
                    f"package_id={record.identity} authoring_revision={registry.authoring_revision} "
                    "retryable=true upstream_operation=reference_generation"
                )
        missing = ", ".join(
            f"{row.get('role')}:{row.get('keys')}" for row in bindings.missing
        )
        return WAITING_FOR_REFERENCE, f"unresolved bindings: {missing}"
    if status in _ACTIVE_STATUSES:
        if revisioned:
            if prior_revision != registry.authoring_revision:
                return STALE, "in_flight_authoring_revision_changed"
            if prior_pkg != record.package_hash:
                return STALE, "in_flight_package_hash_changed"
            if prior_ref != bindings.digest:
                return STALE, "in_flight_reference_binding_hash_changed"
            if (
                expected_provider_preset
                and prior_provider_preset != expected_provider_preset
            ):
                return STALE, "in_flight_provider_operation_preset_changed"
        return status, "already in flight with exact production fingerprints"
    successful = status in _SUCCESS_STATUSES
    aggregate_revision_only = (
        revisioned
        and successful
        and durable
        and prior_pkg == record.package_hash
        and prior_ref == bindings.digest
        and prior_revision != registry.authoring_revision
        and record.kind in _DURABLE_STILL_KINDS
    )
    if revisioned and successful:
        if prior_revision != registry.authoring_revision and not aggregate_revision_only:
            return STALE, "authoring_revision_changed"
        if prior_pkg != record.package_hash:
            return STALE, "package_hash_changed"
        if prior_ref != bindings.digest:
            return STALE, "reference_binding_hash_changed"
        if (
            expected_provider_preset
            and prior_provider_preset != expected_provider_preset
        ):
            return STALE, "provider_operation_preset_changed"
        if not durable:
            return STALE, "artifact_missing"
    current = (
        (durable if revisioned else bool(artifact))
        and successful
        and prior_pkg == record.package_hash
        and prior_ref == bindings.digest
        and (
            not expected_provider_preset
            or prior_provider_preset == expected_provider_preset
        )
        and (
            not revisioned
            or prior_revision == registry.authoring_revision
            or aggregate_revision_only
        )
    )
    if current:
        if aggregate_revision_only:
            return COMPLETE, "durable_artifact_outranks_later_authoring_revision"
        return COMPLETE, "current_revision_package_bindings_and_artifact_match"
    if artifact:
        return STALE, "production_fingerprints_incomplete_or_changed"
    if gate_required:
        return AWAITING_USER_GATE, "spend/gate authorization required"
    return READY_FOR_GENERATION, "package valid, bindings resolved, no current artifact"


def _graph_recovered(bindings: ResolvedBindings) -> bool:
    """True when wave 1–3.5 already authored the missing plate identity."""
    rows = list(bindings.items) + list(bindings.missing)
    for row in rows:
        if str(row.get("recovered_from") or "") == "graph":
            return True
        keys = row.get("keys")
        if isinstance(keys, dict) and str(keys.get("recovered_from") or "") == "graph":
            return True
    return False


def _current_renderer_contract_error(
    record: PackageRecord,
    *,
    primary_age_id: str = "",
    age_variant_ids: Iterable[str] | None = None,
) -> str:
    """Mechanical validation for a current agent/package execution payload.

    This validates only that Story Atom emitted the exact fields the renderer
    consumes.  It never fills, aliases, rewrites, or judges their creative
    content.  Unversioned compatibility packages retain their isolated legacy
    adapters and never call this helper.
    """
    package = record.package
    id_fields: tuple[str, ...]
    if record.kind in {"cast_base", "prop_base", "location_base"}:
        id_fields = ("package_id", "cast_id")
        if record.kind != "cast_base":
            id_fields = ("package_id", f"{record.kind.removesuffix('_base')}_id")
    elif record.kind in {"cast_variant", "prop_variant", "location_variant"}:
        if record.kind != "cast_variant":
            id_fields = (
                "package_id", f"{record.kind.removesuffix('_variant')}_id",
                "parent_package_id", "variant_id",
            )
            for key in id_fields:
                value = package.get(key)
                if not isinstance(value, str) or not value.strip() or value != value.strip():
                    return f"{record.kind}_authored_{key}_missing_or_invalid"
            if not isinstance(package.get("description"), str) or not package["description"].strip():
                return f"{record.kind}_authored_description_missing_or_invalid"
            return ""
        id_fields = ("package_id", "cast_id", "parent_package_id", "target_age_id")
        variant_kind = package.get("variant_kind")
        if variant_kind == "state":
            id_fields += ("target_state_id",)
        elif variant_kind != "age":
            return "cast_variant_authored_variant_kind_invalid"
    elif record.kind == "frame":
        id_fields = ("frame_id",)
    elif record.kind == "comic_page":
        id_fields = ("page_id",)
    else:
        id_fields = ()
    for key in id_fields:
        value = package.get(key)
        if (
            not isinstance(value, str)
            or not value.strip()
            or value != value.strip()
        ):
            return f"{record.kind}_authored_{key}_missing_or_invalid"
    if (
        record.kind in {"cast_base", "prop_base", "location_base"}
        and str(package.get("source_mode") or "") == "supplied"
    ):
        return ""
    if (
        isinstance(package.get("reference_contract"), dict)
        and record.kind in {"cast_base", "prop_base", "location_base"}
        and (
        not isinstance(package.get("description"), str)
        or not package["description"].strip()
        )
    ):
        return f"{record.kind}_authored_description_missing_or_invalid"
    try:
        if record.kind == "clip":
            from pipeline.storyatom.packages.clip_runtime import clip_runtime_spec

            clip_runtime_spec(package, allow_legacy_aliases=False)
            return ""
        if (
            record.kind == "cast_variant"
            and str(package.get("variant_kind") or "").strip() == "age"
            and not cast_age_should_alter(
                package,
                primary_age_id=primary_age_id,
                age_variant_ids=age_variant_ids,
            )
        ):
            # A sole/primary age plate copies cast_base exactly, so an empty
            # provider instruction is the authored execution contract.
            return ""
        from pipeline.storyatom.packages.instruction import package_instruction

        # Age-branch instructions are conditional on the cast's complete
        # age lineage.  Calling the serializer without the lineage makes a
        # non-primary branch look like a single/primary-age passthrough and
        # incorrectly parks a valid package as ``waiting_for_story_atom``.
        # Keep the exact lineage that was already resolved for the provider
        # preset above; this is mechanical validation, not prompt synthesis.
        if not package_instruction(
            package,
            primary_age_id=primary_age_id,
            age_variant_ids=age_variant_ids,
        ).strip():
            return f"{record.kind}_authored_renderer_instruction_missing"
    except Exception as exc:
        return f"{record.kind}_authored_renderer_contract_invalid: {exc}"
    return ""
