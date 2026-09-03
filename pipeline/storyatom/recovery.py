"""Expected-vs-durable recovery facts for Story Atom production lanes.

A queue job is one attempt.  It is not the truth of whether a production lane
is complete.  The canonical Story Atom graph says what should exist and
``production_state.json`` says what Morpheus actually has.  This module joins
those two sources and reports the exact unresolved ids so callers can heal or
retry only missing/stale work instead of restarting an entire paid stage.

The reconciler is intentionally read-only.  It discovers and classifies; the
existing media workflows remain responsible for rendering, storage and stamps.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from pipeline.project_runtime_config import project_scopes_from_config, read_onboarding_config
from pipeline.storyatom.graph_handle import (
    PictureUnit,
    StoryAtomGraph,
    export_record_is_ready,
    open_story_atom_graph,
)
from pipeline.storyatom.production_state import get_artifact
from pipeline.handlers.models import video_model_for_media_style


_BAD_STATUSES = {
    "failed",
    "error",
    "stale",
    "dirty",
    "invalidated",
    "pending",
    "dialogue_incomplete",
    "dialogue_unverified",
    "dialogue_check_failed",
}


_READINESS_REASON_CODES = {
    "waiting_for_story_atom": "package_not_provider_ready",
    "waiting_for_reference": "required_reference_missing",
    "waiting_for_parent": "parent_artifact_missing",
    "ready_for_generation": "artifact_missing",
    "awaiting_user_gate": "gate_authorization_required",
    "queued": "already_queued",
    "generating": "already_generating",
    "complete": "fingerprints_match",
    "failed": "execution_failed",
    "stale": "artifact_fingerprint_changed",
}


def _readiness_reason_code(readiness: str, reason: str = "") -> str:
    """Reason code from the planner's exact reason, not readiness alone.

    ``waiting_for_story_atom`` covers two very different situations: a package
    that has not been authored yet (wait), and a package whose authored payload
    mechanically violates the renderer contract (waiting will never fix it).
    Flattening both to ``package_not_provider_ready`` hid a live phase-6 wedge:
    seven clips authored with duration_s 12-14 against the 2..10 window showed
    as "Waiting for the current story package." forever (2026-08-19).
    """
    if (
        readiness == "waiting_for_story_atom"
        and "_authored_" in reason
        and "invalid" in reason
    ):
        return "authored_package_contract_invalid"
    return _READINESS_REASON_CODES.get(readiness, "artifact_missing")


def _clip_model_mismatch(production: dict[str, Any], expected_model: str) -> bool:
    """Invalidate a durable clip rendered by the wrong style/provider route."""
    provider_result = production.get("provider_result")
    if not isinstance(provider_result, dict):
        provider_result = {}
    actual_model = _text(
        provider_result.get("model_used")
        or provider_result.get("model")
        or production.get("model")
    )
    return bool(actual_model and expected_model and actual_model != expected_model)


def _safe_execution_contract(
    *,
    lane: str,
    readiness: str,
    reason_code: str,
    retryable: bool = False,
) -> dict[str, Any]:
    """Return the small, stable state vocabulary consumed by web clients.

    Recovery rows intentionally keep package readiness separate from queue
    transport. A stale package is not a provider failure, and a gate is not a
    queue error; flattening those cases into one status string is what made
    Studio depend on backend exception prose.
    """
    if readiness == "awaiting_user_gate":
        state, action, message = (
            "awaiting_user_gate",
            "review_gate",
            "Review and approve this step to continue.",
        )
    elif readiness == "stale":
        state, action, message = (
            "replanning",
            "replan",
            "Story changes were detected. The generation plan is being refreshed.",
        )
    elif readiness == "failed":
        state, action, message = (
            "failed",
            "retry" if retryable else "wait",
            "This step stopped before it finished.",
        )
    elif readiness in {"waiting_for_story_atom", "waiting_for_reference", "waiting_for_parent"}:
        state, action, message = (
            "blocked",
            "wait",
            {
                "waiting_for_story_atom": "Waiting for the current story package.",
                "waiting_for_reference": "Waiting for required reference media.",
                "waiting_for_parent": "Waiting for an earlier generated item.",
            }[readiness],
        )
        if reason_code == "authored_package_contract_invalid":
            # Not a wait: the authored payload itself violates the renderer
            # contract and only re-authoring in Story Atom can change it.
            message = (
                "The authored package violates the renderer contract; "
                "re-author this item in Story Atom."
            )
    elif readiness == "queued":
        state, action, message = "queued", "wait", "Waiting in the generation queue."
    elif readiness == "generating":
        state, action, message = "generating", "wait", "Generation is in progress."
    elif readiness == "complete":
        state, action, message = "complete", "none", "This output is current."
    elif readiness == "deferred":
        state, action, message = (
            "deferred",
            "none",
            "Story Atom authored no renderable instruction for this variant; "
            "frames use its parent identity.",
        )
    else:
        state, action, message = (
            "idle",
            "none",
            "This output is ready to generate.",
        )
    return {
        "state": state,
        "readiness": readiness,
        "reasonCode": reason_code,
        "displayMessage": message,
        "action": action,
        "retryable": bool(retryable),
        "lane": lane,
    }


def _text(value: Any) -> str:
    return str(value or "").strip()


@dataclass(frozen=True, slots=True)
class ProductionSetStatus:
    lane: str
    expected_ids: tuple[str, ...] = ()
    complete_ids: tuple[str, ...] = ()
    missing_ids: tuple[str, ...] = ()
    failed_ids: tuple[str, ...] = ()
    stale_ids: tuple[str, ...] = ()
    blocked_ids: tuple[str, ...] = ()
    in_flight_ids: tuple[str, ...] = ()
    source: str = "storyatom"
    text: str = ""
    content_hash: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def expected(self) -> int:
        return len(self.expected_ids)

    @property
    def complete(self) -> int:
        return len(self.complete_ids)

    @property
    def unresolved_ids(self) -> tuple[str, ...]:
        return tuple(
            dict.fromkeys(
                [
                    *self.missing_ids,
                    *self.failed_ids,
                    *self.stale_ids,
                    *self.blocked_ids,
                ]
            )
        )

    @property
    def retryable_ids(self) -> tuple[str, ...]:
        """Units that can run now, excluding dependency-blocked siblings."""
        return tuple(
            dict.fromkeys([*self.missing_ids, *self.failed_ids, *self.stale_ids])
        )

    @property
    def ready(self) -> bool:
        return bool(self.expected_ids) and not self.unresolved_ids and self.complete == self.expected

    @property
    def recoverable(self) -> bool:
        return bool(self.retryable_ids)

    def as_dict(self) -> dict[str, Any]:
        return {
            "lane": self.lane,
            "expected": self.expected,
            "complete": self.complete,
            "expectedIds": list(self.expected_ids),
            "completeIds": list(self.complete_ids),
            "missing": list(self.missing_ids),
            "failed": list(self.failed_ids),
            "stale": list(self.stale_ids),
            "blocked": list(self.blocked_ids),
            "inFlight": list(self.in_flight_ids),
            "ready": self.ready,
            "recoverable": self.recoverable,
            "retryTargets": list(self.retryable_ids),
            "source": self.source,
            "contentHash": self.content_hash,
            "details": dict(self.details),
            **({"text": self.text} if self.text else {}),
        }


def _record_status(sa: StoryAtomGraph, cid: str) -> str:
    return _text(get_artifact(sa.production, cid).get("status")).lower()


def _classify_simple(
    sa: StoryAtomGraph,
    lane: str,
    expected_ids: Iterable[str],
    *,
    field: str,
) -> ProductionSetStatus:
    expected = tuple(dict.fromkeys(_text(cid) for cid in expected_ids if _text(cid)))
    complete: list[str] = []
    missing: list[str] = []
    failed: list[str] = []
    stale: list[str] = []
    for cid in expected:
        status = _record_status(sa, cid)
        available = sa._artifact_available(cid, field)  # canonical local-or-storage evidence
        if status in {"failed", "error"} and not available:
            failed.append(cid)
        elif status in _BAD_STATUSES and status not in {"failed", "error"}:
            stale.append(cid)
        elif available:
            complete.append(cid)
        else:
            missing.append(cid)
    return ProductionSetStatus(
        lane=lane,
        expected_ids=expected,
        complete_ids=tuple(complete),
        missing_ids=tuple(missing),
        failed_ids=tuple(failed),
        stale_ids=tuple(stale),
    )


def _frames(sa: StoryAtomGraph) -> ProductionSetStatus:
    units = [picture for picture in sa.pictures() if picture.kind == "frame"]
    complete: list[str] = []
    missing: list[str] = []
    failed: list[str] = []
    stale: list[str] = []
    for picture in units:
        status = _record_status(sa, picture.cid)
        available = sa.image_available(picture.cid)
        if status in {"failed", "error"} and not available:
            failed.append(picture.cid)
        elif available and not sa.unit_is_current(picture):
            if _export_sealed(sa):
                complete.append(picture.cid)
            else:
                stale.append(picture.cid)
        elif available:
            complete.append(picture.cid)
        else:
            missing.append(picture.cid)
    return ProductionSetStatus(
        lane="frames",
        expected_ids=tuple(p.cid for p in units),
        complete_ids=tuple(complete),
        missing_ids=tuple(missing),
        failed_ids=tuple(failed),
        stale_ids=tuple(stale),
    )


def _pages(sa: StoryAtomGraph) -> ProductionSetStatus:
    page_ids = tuple(_text(page.get("cid")) for page in sa.pages() if _text(page.get("cid")))
    if not page_ids:
        panel_ids = [p.cid for p in sa.pictures() if p.kind == "panel"]
        return _classify_simple(sa, "pages", panel_ids, field="image_artifact_id")
    complete: list[str] = []
    missing: list[str] = []
    failed: list[str] = []
    stale: list[str] = []
    for cid in page_ids:
        status = _record_status(sa, cid)
        available = sa.page_available(cid)
        if status in {"failed", "error"} and not available:
            failed.append(cid)
        elif available and not sa.page_is_current(cid):
            stale.append(cid)
        elif available:
            complete.append(cid)
        else:
            missing.append(cid)
    return ProductionSetStatus(
        lane="pages",
        expected_ids=page_ids,
        complete_ids=tuple(complete),
        missing_ids=tuple(missing),
        failed_ids=tuple(failed),
        stale_ids=tuple(stale),
    )


_DIALOGUE_FAIL_STATUSES = {
    "dialogue_incomplete",
    "dialogue_unverified",
    "dialogue_check_failed",
}


def _clip_record_status(sa: StoryAtomGraph, *keys: str) -> str:
    for key in keys:
        candidate = _record_status(sa, key)
        if candidate:
            return candidate
    return ""


def _clips_from_packages(sa: StoryAtomGraph) -> ProductionSetStatus | None:
    """Expected clip set is the video package handoff when it exists."""
    try:
        from pipeline.storyatom.packages import (
            PackageRegistry,
            packages_available,
            plan_packages,
        )
        from pipeline.storyatom.packages.clip_runtime import clip_runtime_spec
    except Exception:
        return None
    try:
        if not packages_available(sa.project_dir):
            return None
        # Story Atom's declared order, not manifest array order -- a cut IS an
        # ordering, and the lane's expected_ids are what Studio renders the
        # timeline from.
        registry = PackageRegistry.load(sa.project_dir)
        manifest_revision = _text(getattr(registry.manifest, "authoring_revision", ""))
        if manifest_revision and not registry.is_current:
            # Recovery is a read model, not an execution fence. The selected
            # handoff is its package boundary; worker claims independently
            # verify that revision against Story Atom Store before spending.
            # Marking the registry current to its own manifest lets the shared
            # planner compare production fingerprints/revisions instead of
            # flattening every revisioned package into "unverified".
            registry = PackageRegistry.from_manifest(
                registry.manifest,
                current_authoring_revision=manifest_revision,
            )
        records = registry.clips_in_order()
        planned_by_identity = {
            item.identity: item
            for item in plan_packages(
                sa.project_dir,
                registry,
                kinds={"clip"},
                state=sa.production,
            )
        }
    except Exception:
        return None
    if not records:
        return None
    config = read_onboarding_config(sa.project_dir)
    expected_model = video_model_for_media_style(
        str(config.get("media_style") or config.get("mediaStyle") or "")
    )
    complete: list[str] = []
    missing: list[str] = []
    failed: list[str] = []
    stale: list[str] = []
    blocked: list[str] = []
    in_flight: list[str] = []
    deferred: list[str] = []
    decisions: list[dict[str, Any]] = []
    expected: list[str] = []
    for record in records:
        try:
            spec = clip_runtime_spec(
                record.package,
                allow_legacy_aliases=not bool(
                    getattr(registry.manifest, "authoring_revision", "")
                ),
            )
        except Exception:
            spec = None
        clip_id = _text(record.identity)
        if spec is not None:
            clip_id = spec.clip_id
        lookup_keys = [clip_id, f"video_{clip_id}", f"clip_{clip_id}"]
        if spec is not None:
            for frame_id in spec.frame_ids:
                lookup_keys.extend((f"video_{frame_id}", frame_id, f"clip_{frame_id}"))
        status = _clip_record_status(sa, *lookup_keys)
        item = planned_by_identity.get(record.identity)
        if item is not None and item.is_leftover_video_v2_wait():
            deferred.append(clip_id)
            decisions.append(
                {
                    "packageId": record.identity,
                    "itemId": clip_id,
                    "detail": _text(getattr(item, "reason", ""))
                    or f"{clip_id}: leftover Video v2 gap; ready siblings still render",
                    **_safe_execution_contract(
                        lane="clips",
                        readiness="deferred",
                        reason_code="leftover_video_v2_gap",
                        retryable=False,
                    ),
                }
            )
            continue
        expected.append(clip_id)
        readiness = str(
            getattr(item, "readiness", "ready_for_generation")
            or "ready_for_generation"
        )
        production = dict(getattr(item, "production", {}) or {})
        alias_of = _text(production.get("artifact_alias_of"))
        model_mismatch = _clip_model_mismatch(production, expected_model)
        durable_video = any(
            sa._artifact_available(key, "video_artifact_id") for key in lookup_keys
        )
        if (
            durable_video
            and not model_mismatch
            and readiness
            in {
                "waiting_for_story_atom",
                "waiting_for_reference",
                "waiting_for_parent",
                "awaiting_user_gate",
            }
        ):
            complete.append(clip_id)
            decisions.append(
                {
                    "packageId": record.identity,
                    "itemId": clip_id,
                    "detail": f"{clip_id}: durable clip already present",
                    **_safe_execution_contract(
                        lane="clips",
                        readiness="complete",
                        reason_code="fingerprints_match",
                        retryable=False,
                    ),
                }
            )
            continue
        # Aliases remain useful failure evidence (dialogue audits historically
        # stamped frame aliases), but existence is never completion evidence.
        # Only the shared planner may say COMPLETE after comparing the current
        # package and reference fingerprints.
        if status in {"failed", "error", *_DIALOGUE_FAIL_STATUSES}:
            failed.append(clip_id)
            readiness = "failed"
        elif model_mismatch:
            stale.append(clip_id)
            readiness = "stale"
        elif alias_of and readiness == "complete":
            # ``artifact_alias_of`` rows exist for lookup compatibility only.
            # They can never certify the logical package complete, even when
            # the aliased media pointer resolves successfully.
            stale.append(clip_id)
            readiness = "stale"
        elif readiness == "complete":
            complete.append(clip_id)
        elif readiness == "stale":
            stale.append(clip_id)
        elif readiness in {"queued", "generating"}:
            in_flight.append(clip_id)
        elif readiness in {
            "waiting_for_story_atom",
            "waiting_for_reference",
            "waiting_for_parent",
            "awaiting_user_gate",
        }:
            blocked.append(clip_id)
        else:
            missing.append(clip_id)
        prior_package_hash = _text(production.get("input_package_hash"))
        prior_reference_hash = _text(production.get("reference_binding_hash"))
        package_digest = _text(getattr(item, "package_hash", ""))
        binding_digest = _text(getattr(getattr(item, "bindings", None), "digest", ""))
        package_revision = _text(getattr(item, "authoring_revision", "")) or _text(
            getattr(registry.manifest, "authoring_revision", "")
        )
        current_revision = _text(production.get("current_authoring_revision")) or _text(
            getattr(item, "current_authoring_revision", "")
        ) or _text(getattr(registry, "current_authoring_revision", ""))
        input_revision = _text(production.get("input_authoring_revision"))
        expected_revision = _text(production.get("expected_authoring_revision"))
        item_reason = _text(getattr(item, "reason", ""))
        reason_code = _readiness_reason_code(readiness, item_reason)
        if (
            readiness == "stale"
            and input_revision
            and package_revision
            and input_revision != package_revision
        ):
            reason_code = "authoring_revision_mismatch"
        elif model_mismatch and readiness == "stale":
            reason_code = "provider_model_changed"
        elif alias_of and readiness == "stale":
            reason_code = "artifact_alias_not_authoritative"
        elif readiness == "stale":
            if prior_package_hash and package_digest and prior_package_hash != package_digest:
                reason_code = "package_hash_changed"
            elif prior_reference_hash and binding_digest and prior_reference_hash != binding_digest:
                reason_code = "reference_binding_hash_changed"
        comparison_revision = expected_revision or input_revision or package_revision
        decisions.append(
            {
                "packageId": record.identity,
                "itemId": clip_id,
                "detail": item_reason,
                **_safe_execution_contract(
                    lane="clips",
                    readiness=readiness,
                    reason_code=reason_code,
                    retryable=readiness in {"failed", "stale"},
                ),
                "artifactAliasOf": alias_of or None,
                "authoritative": not bool(alias_of),
                "revisions": {
                    "current": current_revision or None,
                    "package": package_revision or None,
                    "input": input_revision or None,
                    "expected": expected_revision or None,
                    "match": (
                        current_revision == comparison_revision
                        and (not package_revision or package_revision == comparison_revision)
                        if current_revision and comparison_revision
                        else None
                    ),
                },
            }
        )
    return ProductionSetStatus(
        lane="clips",
        expected_ids=tuple(expected),
        complete_ids=tuple(complete),
        missing_ids=tuple(missing),
        failed_ids=tuple(failed),
        stale_ids=tuple(stale),
        blocked_ids=tuple(blocked),
        in_flight_ids=tuple(in_flight),
        details={
            "source": "generation_packages",
            "packageAuthoringRevision": _text(
                getattr(registry.manifest, "authoring_revision", "")
            )
            or None,
            "deferredIds": list(deferred),
            "decisions": decisions,
        },
    )


def _clips(sa: StoryAtomGraph) -> ProductionSetStatus:
    packaged = _clips_from_packages(sa)
    if packaged is not None:
        return packaged

    # A handoff exists but carries no clip packages: this is a packaged project
    # whose waves 9-11 have not shaped the cut, so the clip set is genuinely
    # unknown. It used to be invented here -- one lane entry per prompted frame,
    # keyed by the FRAME cid -- which is why live `Brandon` reported
    # "clips 0/30" listing `frame_scene_0001_0001`. A packaged clip may consume
    # several frames, so the frame count is not the clip count, and that number
    # sized an 823-credit hold on a job that settled at 14.
    #
    # `ready` requires a non-empty expected set so an empty lane cannot read as
    # finished, and `recoverable` stays False because there is nothing to retry:
    # the answer is to run waves 9-11, not to re-attempt clips never authored.
    if _has_generation_handoff(sa):
        return ProductionSetStatus(
            lane="clips",
            source="storyatom.packages",
            details={
                "reason": "no clip packages authored; waves 9-11 have not shaped the cut",
                "clipSetKnown": False,
            },
        )

    # No handoff at all -- a canonical project. Here a prompted frame IS a clip:
    # that is the authored v1.5 model, not a ratio Morpheus invented, and
    # `gate_facts()["expected_clip_count"]` counts it the same way. Only a
    # PACKAGED cut may override it.
    units: list[PictureUnit] = [
        picture for picture in sa.pictures() if picture.kind == "frame" and picture.video_prompt
    ]
    complete: list[str] = []
    missing: list[str] = []
    failed: list[str] = []
    stale: list[str] = []
    for picture in units:
        cid = picture.cid
        status = _clip_record_status(sa, f"video_{cid}", cid, f"clip_{cid}")
        available = sa.video_available(cid)
        if status in {"failed", "error", *_DIALOGUE_FAIL_STATUSES} and (
            not available or status in _DIALOGUE_FAIL_STATUSES
        ):
            failed.append(cid)
        elif available and not sa.unit_is_current(picture, video=True):
            stale.append(cid)
        elif available:
            complete.append(cid)
        else:
            missing.append(cid)
    return ProductionSetStatus(
        lane="clips",
        expected_ids=tuple(p.cid for p in units),
        complete_ids=tuple(complete),
        missing_ids=tuple(missing),
        failed_ids=tuple(failed),
        stale_ids=tuple(stale),
        source="storyatom.canonical",
    )


def _has_generation_handoff(sa: StoryAtomGraph) -> bool:
    """Whether Story Atom has written a generation handoff for this project."""
    try:
        from pipeline.storyatom.packages import packages_available

        return bool(packages_available(sa.project_dir))
    except Exception:  # noqa: BLE001 - unreadable means treat as canonical
        return False


_GATE_APPROVAL_KEYS = {
    "outline": "skeletonApprovedAt",
    "entity": "preAssetsApprovedAt",
    "references": "referencesApprovedAt",
    "script": "scriptApprovedAt",
    "timeline": "timelineApprovedAt",
    "video": "videoApprovedAt",
}


def _workspace_payload(project_dir: Path | str) -> dict[str, Any]:
    import json

    root = Path(project_dir)
    candidates = (
        root / "logs" / "ui_workspace_state.json",
        root / "workspace_state.json",
        root / "graph" / "workspace_state.json",
    )
    for path in candidates:
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError):
            continue
        if isinstance(payload, dict):
            return payload
    return {}


def _load_approvals(project_dir: Path | str) -> dict[str, Any]:
    payload = _workspace_payload(project_dir)
    approvals = payload.get("approvals")
    return dict(approvals) if isinstance(approvals, dict) else {}


def _gates(project_dir: Path | str, approvals: dict[str, Any] | None = None) -> ProductionSetStatus:
    """Which human gates already have a durable approval stamp."""
    stamps = approvals if approvals is not None else _load_approvals(project_dir)
    expected = tuple(_GATE_APPROVAL_KEYS)
    complete: list[str] = []
    missing: list[str] = []
    details: dict[str, Any] = {}
    for gate, key in _GATE_APPROVAL_KEYS.items():
        at = _text(stamps.get(key))
        details[gate] = {"approvalKey": key, "at": at, "fulfilled": bool(at)}
        if at:
            complete.append(gate)
        else:
            missing.append(gate)
    return ProductionSetStatus(
        lane="gates",
        expected_ids=expected,
        complete_ids=tuple(complete),
        missing_ids=tuple(missing),
        source="workspace.approvals",
        details=details,
    )


def _reference_ids(sa: StoryAtomGraph) -> tuple[str, ...]:
    """Every canonical identity/reference unit the reference workflow can render."""
    from media.paths import age_plate_is_base_alias

    ids: list[str] = []
    for prefix in ("cast_", "xtr_", "crd_", "state_", "prop_", "mode_", "loc_", "subloc_"):
        ids.extend(_text(row.get("cid")) for row in sa.nodes(prefix))

    seen_ages: set[str] = set()
    for cast in sa.cast():
        cast_id = _text(cast.get("cid"))
        siblings = sa.ages_for_cast(cast_id)
        for age in siblings:
            age_id = _text(age.get("cid"))
            if not age_id:
                continue
            seen_ages.add(age_id)
            if not age_plate_is_base_alias(cast_id, age_id, ages=siblings):
                ids.append(age_id)
    for age in sa.nodes("age_"):
        age_id = _text(age.get("cid"))
        if age_id and age_id not in seen_ages:
            ids.append(age_id)
    return tuple(dict.fromkeys(cid for cid in ids if cid))


def reference_package_status(sa: StoryAtomGraph) -> ProductionSetStatus | None:
    """Canonical reference readiness from an explicit package handoff.

    A revisioned handoff owns the complete reference set, including age/state
    derivatives, prop modes, and authored location views that have no separate
    graph-facing gate CID.  Recovery and gate progression must therefore read
    the shared package planner rather than declaring completion from base
    entity stamps alone.
    """
    try:
        from pipeline.storyatom.packages import (
            PackageRegistry,
            packages_available,
            plan_packages,
        )
    except Exception:
        return None
    if not packages_available(sa.project_dir):
        return None
    try:
        registry = PackageRegistry.load(sa.project_dir)
        manifest_revision = _text(getattr(registry.manifest, "authoring_revision", ""))
        if manifest_revision and not registry.is_current:
            registry = PackageRegistry.from_manifest(
                registry.manifest,
                current_authoring_revision=manifest_revision,
            )
        kinds = {
            "cast_base",
            "cast_variant",
            "prop_base",
            "prop_variant",
            "location_base",
            "location_variant",
        }
        records = registry.of_kind(*kinds)
        planned = plan_packages(
            sa.project_dir,
            registry,
            kinds=kinds,
            state=sa.production,
        )
    except Exception as exc:
        # A declared package handoff is the new authority boundary.  Once it
        # exists, malformed or unreadable package data must never be silently
        # reinterpreted through the legacy graph-field compatibility path.
        return ProductionSetStatus(
            lane="references",
            expected_ids=("reference_packages",),
            blocked_ids=("reference_packages",),
            source="storyatom.packages",
            details={
                "source": "generation_packages",
                "reason": "reference package handoff could not be consumed",
                "errorType": type(exc).__name__,
            },
        )
    if not records:
        return ProductionSetStatus(
            lane="references",
            expected_ids=("reference_packages",),
            missing_ids=("reference_packages",),
            source="storyatom.packages",
            details={
                "source": "generation_packages",
                "packageAuthoringRevision": manifest_revision or None,
                "reason": "no reference packages authored",
            },
        )

    complete: list[str] = []
    missing: list[str] = []
    failed: list[str] = []
    stale: list[str] = []
    blocked: list[str] = []
    in_flight: list[str] = []
    decisions: list[dict[str, Any]] = []
    package_ids = {record.identity for record in records}
    from pipeline.storyatom.packages.planner import (
        deferrable_variant_placeholder,
        recoverable_sublocation_placeholder,
        sublocation_placeholder_entity_id,
    )

    deferred: list[str] = []
    for item in planned:
        readiness = _text(item.readiness) or "ready_for_generation"
        identity = item.identity
        if recoverable_sublocation_placeholder(item):
            # A named-room placeholder is never provider_ready, so its planner
            # readiness stays "waiting_for_story_atom" forever. Counting it as
            # blocked wedged phase 4 permanently: the graph lane renders it as
            # an exact parent-image edit stamped on the authored ``subloc_*``
            # CID (live 2026-08-19, Brandon Test, 48/50 rendered and the gate
            # could never open). Grade it by that durable artifact instead.
            entity_id = sublocation_placeholder_entity_id(item)
            rendered = bool(
                (entity_id and sa._artifact_available(entity_id, "image_artifact_id"))
                or sa._artifact_available(identity, "image_artifact_id")
            )
            if rendered:
                complete.append(identity)
            else:
                missing.append(identity)
            decisions.append(
                {
                    "packageId": identity,
                    "detail": (
                        f"{identity}: rendered as an exact parent-image sublocation edit"
                        if rendered
                        else f"{identity}: renders as an exact parent-image sublocation edit"
                    ),
                    **_safe_execution_contract(
                        lane="references",
                        readiness="complete" if rendered else "ready_for_generation",
                        reason_code=(
                            "fingerprints_match" if rendered else "artifact_missing"
                        ),
                        retryable=not rendered,
                    ),
                }
            )
            continue
        rendered = bool(
            sa._artifact_available(identity, "image_artifact_id")
            or sa._artifact_available(identity, "video_artifact_id")
        )
        if not rendered and deferrable_variant_placeholder(item):
            # Story Atom declared this variant (cast state/age, prop mode,
            # location variant) with no renderable instruction. Its parent
            # identity renders and frames fall back to that still, so the
            # gate defers it instead of blocking on it
            # (docs/01-architecture/Reliability Contract.md rule 6). Live 0825
            # The Orchid's Gambit wedged at 122/134 on twelve of these.
            deferred.append(identity)
            decisions.append(
                {
                    "packageId": identity,
                    "detail": f"{identity}: deferred, not provider_ready; frames use the parent still",
                    **_safe_execution_contract(
                        lane="references",
                        readiness="deferred",
                        reason_code="package_not_provider_ready",
                        retryable=False,
                    ),
                }
            )
            continue
        if (
            rendered
            and readiness
            in {
                "waiting_for_story_atom",
                "waiting_for_reference",
                "waiting_for_parent",
                "awaiting_user_gate",
            }
        ):
            # Live 0824: prop modes existed as pkg_prop_*_mode_* while the
            # planner still called the frame waiting_for_reference. A durable
            # still must not keep the references lane incomplete after export.
            complete.append(identity)
            decisions.append(
                {
                    "packageId": identity,
                    "detail": f"{identity}: durable artifact already present",
                    **_safe_execution_contract(
                        lane="references",
                        readiness="complete",
                        reason_code="fingerprints_match",
                        retryable=False,
                    ),
                }
            )
            continue
        if readiness == "complete":
            complete.append(identity)
        elif readiness == "failed":
            failed.append(identity)
        elif readiness == "stale":
            if rendered and (
                _export_sealed(sa)
                or _text(getattr(item, "reason", ""))
                == "authoring_revision_changed"
            ):
                # Live 0824: the exported film's refs went stale on a later
                # authoring_revision fence. Live 0826: video packaging
                # restamped the whole-handoff fingerprint. Durable stills
                # stay complete either way.
                complete.append(identity)
                decisions.append(
                    {
                        "packageId": identity,
                        "detail": f"{identity}: export-sealed durable artifact",
                        **_safe_execution_contract(
                            lane="references",
                            readiness="complete",
                            reason_code="export_sealed_durable_artifact",
                            retryable=False,
                        ),
                    }
                )
                continue
            stale.append(identity)
        elif readiness in {"queued", "generating"}:
            in_flight.append(identity)
        elif (
            readiness == "waiting_for_parent"
            and _text(item.package.get("parent_package_id")) in package_ids
        ):
            # Internally blocked is still recoverable: the retry executor
            # expands the exact parent chain and replans this child after the
            # parent lands. Put it in retryTargets so the whole declared DAG is
            # retained rather than stopping at the first currently-ready tier.
            missing.append(identity)
        elif readiness in {
            "waiting_for_story_atom",
            "waiting_for_reference",
            "waiting_for_parent",
            "awaiting_user_gate",
        }:
            blocked.append(identity)
        else:
            missing.append(identity)
        decisions.append(
            {
                "packageId": identity,
                "detail": item.why(),
                **_safe_execution_contract(
                    lane="references",
                    readiness=readiness,
                    reason_code=_readiness_reason_code(
                        readiness, _text(getattr(item, "reason", ""))
                    ),
                    retryable=readiness in {"failed", "stale", "ready_for_generation"},
                ),
            }
        )
    deferred_ids = set(deferred)
    expected = tuple(
        record.identity for record in records if record.identity not in deferred_ids
    )
    return ProductionSetStatus(
        lane="references",
        expected_ids=expected,
        complete_ids=tuple(complete),
        missing_ids=tuple(missing),
        failed_ids=tuple(failed),
        stale_ids=tuple(stale),
        blocked_ids=tuple(blocked),
        in_flight_ids=tuple(in_flight),
        source="storyatom.packages",
        details={
            "source": "generation_packages",
            "packageAuthoringRevision": manifest_revision or None,
            "deferredIds": list(deferred),
            "decisions": decisions,
        },
    )


def _script(sa: StoryAtomGraph) -> ProductionSetStatus:
    """One canonical Script surface used by both the gate and workspace UI."""
    text = sa.script_markdown()
    normalized = "\n".join(
        line.strip()
        for line in text.splitlines()
        if line.strip() and line.strip().lower() not in {"# script", "script"}
    ).strip()
    try:
        scopes = set(project_scopes_from_config(read_onboarding_config(sa.project_dir)))
    except Exception:
        scopes = set()

    comic = "comic" in scopes
    trailer = "trailer" in scopes
    if comic:
        structural = bool(sa.pages() and sa.panels())
        expected_ids = tuple(
            [*[_text(row.get("cid")) for row in sa.pages()], *[p.cid for p in sa.panels()]]
        )
    elif trailer:
        # Trailer script/cut surface must have the authored cut containers and
        # their beats, not merely outline chronicle rows.
        structural = bool(sa.scenes() and sa.beats())
        expected_ids = tuple(
            [*[_text(row.get("cid")) for row in sa.scenes()], *[_text(row.get("cid")) for row in sa.beats()]]
        )
    else:
        structural = bool(sa.scenes() and sa.beats())
        expected_ids = tuple(
            [*[_text(row.get("cid")) for row in sa.scenes()], *[_text(row.get("cid")) for row in sa.beats()]]
        )

    authored = bool(sa.stage3_authored()) and structural and bool(normalized)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest() if text else ""
    missing = () if authored else ("script_surface",)
    return ProductionSetStatus(
        lane="script",
        expected_ids=tuple(cid for cid in expected_ids if cid) or (("script_surface",) if authored else ("script_surface",)),
        complete_ids=tuple(cid for cid in expected_ids if cid) if authored else (),
        missing_ids=missing,
        source="storyatom.graph",
        text=text if authored else "",
        content_hash=digest if authored else "",
        details={
            "stage3Authored": bool(sa.stage3_authored()),
            "structuralReady": structural,
            "substantive": bool(normalized),
            "scope": "comic" if comic else "trailer" if trailer else "script",
        },
    )


def _export_sealed(sa: StoryAtomGraph) -> bool:
    """True after a durable export exists. Do not regenerate sealed stills."""
    try:
        if _exports(sa).ready:
            return True
    except Exception:
        pass
    workspace = _workspace_payload(sa.project_dir)
    machine = _text(
        workspace.get("machineState")
        or workspace.get("machine_state")
        or workspace.get("workspaceStatus")
    ).upper()
    return machine in {"EXPORTED", "COMPLETE"}


def _exports(sa: StoryAtomGraph) -> ProductionSetStatus:
    try:
        scopes = [
            scope
            for scope in project_scopes_from_config(read_onboarding_config(sa.project_dir))
            if scope in {"film", "short_story", "trailer", "comic"}
        ]
    except Exception:
        scopes = []
    ids = tuple(f"export_{scope}" for scope in scopes)
    complete: list[str] = []
    missing: list[str] = []
    failed: list[str] = []
    stale: list[str] = []
    for scope, cid in zip(scopes, ids):
        record = get_artifact(sa.production, cid)
        status = _record_status(sa, cid)
        if export_record_is_ready(record, scope):
            complete.append(cid)
        elif status in {"failed", "error"}:
            failed.append(cid)
        elif status in _BAD_STATUSES:
            stale.append(cid)
        else:
            missing.append(cid)
    return ProductionSetStatus(
        lane="exports",
        expected_ids=ids,
        complete_ids=tuple(complete),
        missing_ids=tuple(missing),
        failed_ids=tuple(failed),
        stale_ids=tuple(stale),
    )


def reconcile_storyatom_production(
    project_dir: Path | str,
    *,
    graph: StoryAtomGraph | None = None,
    approvals: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Return recovery/readiness for every deterministic production set."""
    # Every lane below walks the same packaged graph through a different
    # projection, so this is one composite read even when a caller (the gateway
    # worker-recovery overlay) reaches it outside a snapshot build.
    from pipeline.storyatom.v15_graph import story_atom_graph_read_scope

    with story_atom_graph_read_scope():
        sa = graph or open_story_atom_graph(project_dir)
        if not sa.ready:
            return {}
        packaged_references = reference_package_status(sa)
        sets = {
            "script": _script(sa),
            "references": packaged_references
            or _classify_simple(
                sa, "references", _reference_ids(sa), field="image_artifact_id"
            ),
            "frames": _frames(sa),
            "pages": _pages(sa),
            "clips": _clips(sa),
            "exports": _exports(sa),
            "gates": _gates(sa.project_dir, approvals),
        }
        return {name: status.as_dict() for name, status in sets.items()}


def compact_recovery(recovery: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Workspace-sized, lossless recovery facts for Studio state conversion."""
    compact: dict[str, dict[str, Any]] = {}
    for lane, row in recovery.items():
        if not isinstance(row, dict):
            continue
        missing = list(row.get("missing") or [])
        failed = list(row.get("failed") or [])
        stale = list(row.get("stale") or [])
        blocked = list(row.get("blocked") or [])
        in_flight = list(row.get("inFlight") or [])
        ready = bool(row.get("ready"))
        details = row.get("details")
        decisions = (
            [item for item in details.get("decisions", []) if isinstance(item, dict)]
            if isinstance(details, dict) and isinstance(details.get("decisions"), list)
            else []
        )

        def decision_reason(*readiness_values: str) -> str | None:
            wanted = set(readiness_values)
            return next(
                (
                    _text(item.get("reasonCode"))
                    for item in decisions
                    if _text(item.get("readiness")) in wanted
                    and _text(item.get("reasonCode"))
                ),
                None,
            )

        if lane == "gates" and missing:
            readiness, reason_code = "awaiting_user_gate", "gate_authorization_required"
        elif stale:
            readiness, reason_code = (
                "stale",
                decision_reason("stale") or "artifact_fingerprint_changed",
            )
        elif failed:
            readiness, reason_code = (
                "failed",
                decision_reason("failed") or "execution_failed",
            )
        elif blocked:
            readiness = next(
                (
                    candidate
                    for candidate in (
                        "awaiting_user_gate",
                        "waiting_for_reference",
                        "waiting_for_parent",
                        "waiting_for_story_atom",
                    )
                    if any(_text(item.get("readiness")) == candidate for item in decisions)
                ),
                "waiting_for_parent",
            )
            reason_code = decision_reason(readiness) or _READINESS_REASON_CODES.get(
                readiness, "dependency_missing"
            )
        elif in_flight:
            readiness = (
                "generating"
                if any(_text(item.get("readiness")) == "generating" for item in decisions)
                else "queued"
            )
            reason_code = decision_reason(readiness) or _READINESS_REASON_CODES[readiness]
        elif ready:
            readiness, reason_code = "complete", "fingerprints_match"
        elif missing:
            readiness, reason_code = "ready_for_generation", "artifact_missing"
        else:
            readiness, reason_code = "waiting_for_story_atom", "package_missing"
        contract = _safe_execution_contract(
            lane=lane,
            readiness=readiness,
            reason_code=reason_code,
            retryable=bool(failed or stale),
        )
        compact[lane] = {
            "expected": row.get("expected") or 0,
            "complete": row.get("complete") or 0,
            "ready": ready,
            "recoverable": bool(row.get("recoverable")),
            "retryTargets": list(row.get("retryTargets") or []),
            "missing": missing,
            "failed": failed,
            "stale": stale,
            "blocked": blocked,
            "inFlight": in_flight,
            **contract,
        }
        if isinstance(details, dict):
            safe_details = {
                key: value
                for key, value in details.items()
                if key
                in {
                    "source",
                    "clipSetKnown",
                    "packageAuthoringRevision",
                    "decisions",
                    "stage3Authored",
                    "structuralReady",
                    "substantive",
                    "scope",
                }
            }
            if safe_details:
                compact[lane]["details"] = safe_details
        if lane == "gates":
            compact[lane]["fulfilled"] = list(row.get("completeIds") or [])
            compact[lane]["pending"] = list(row.get("missing") or [])
            compact[lane]["details"] = dict(row.get("details") or {})
    return compact


def gate_status(
    project_dir: Path | str, approvals: dict[str, Any] | None = None
) -> ProductionSetStatus:
    """Gate fulfilment for one project, from ``approvals`` when supplied.

    Public because a caller holding the DURABLE approvals (the gateway reads
    them off the ``user_projects`` row) must be able to derive this lane without
    them, rather than inheriting ``_load_approvals``' on-disk-only view. A cold
    web pod has no workspace-state file, so that view reports every gate
    unfulfilled on a project that has passed several.
    """
    return _gates(project_dir, approvals)


__all__ = [
    "ProductionSetStatus",
    "compact_recovery",
    "gate_status",
    "reconcile_storyatom_production",
]
