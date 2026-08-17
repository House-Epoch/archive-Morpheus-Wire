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
from pipeline.storyatom.graph_handle import PictureUnit, StoryAtomGraph, open_story_atom_graph
from pipeline.storyatom.production_state import get_artifact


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
    def ready(self) -> bool:
        return bool(self.expected_ids) and not self.unresolved_ids and self.complete == self.expected

    @property
    def recoverable(self) -> bool:
        return bool(self.unresolved_ids) and not self.blocked_ids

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
            "retryTargets": list(self.unresolved_ids if self.recoverable else ()),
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
        from pipeline.storyatom.packages import PackageRegistry, packages_available
        from pipeline.storyatom.packages.clip_runtime import clip_runtime_spec
    except Exception:
        return None
    try:
        if not packages_available(sa.project_dir):
            return None
        # Story Atom's declared order, not manifest array order -- a cut IS an
        # ordering, and the lane's expected_ids are what Studio renders the
        # timeline from.
        records = PackageRegistry.load(sa.project_dir).clips_in_order()
    except Exception:
        return None
    if not records:
        return None
    complete: list[str] = []
    missing: list[str] = []
    failed: list[str] = []
    stale: list[str] = []
    expected: list[str] = []
    for record in records:
        try:
            spec = clip_runtime_spec(record.package)
        except Exception:
            spec = None
        clip_id = _text(record.identity)
        if spec is not None:
            clip_id = spec.clip_id
        expected.append(clip_id)
        lookup_keys = [clip_id, f"video_{clip_id}", f"clip_{clip_id}"]
        if spec is not None:
            for frame_id in spec.frame_ids:
                lookup_keys.extend((f"video_{frame_id}", frame_id, f"clip_{frame_id}"))
        status = _clip_record_status(sa, *lookup_keys)
        available = any(sa.video_available(key) for key in lookup_keys)
        if not available:
            available = any(sa._artifact_available(key, "video_artifact_id") for key in lookup_keys)
        if status in {"failed", "error", *_DIALOGUE_FAIL_STATUSES} and (
            not available or status in _DIALOGUE_FAIL_STATUSES
        ):
            failed.append(clip_id)
        elif available:
            complete.append(clip_id)
        else:
            missing.append(clip_id)
    return ProductionSetStatus(
        lane="clips",
        expected_ids=tuple(expected),
        complete_ids=tuple(complete),
        missing_ids=tuple(missing),
        failed_ids=tuple(failed),
        stale_ids=tuple(stale),
        details={"source": "generation_packages"},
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


def _load_approvals(project_dir: Path | str) -> dict[str, Any]:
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
        if not isinstance(payload, dict):
            continue
        approvals = payload.get("approvals")
        if isinstance(approvals, dict):
            return dict(approvals)
    return {}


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
    return _classify_simple(sa, "exports", ids, field="artifact_id")


def reconcile_storyatom_production(
    project_dir: Path | str,
    *,
    graph: StoryAtomGraph | None = None,
    approvals: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Return recovery/readiness for every deterministic production set."""
    sa = graph or open_story_atom_graph(project_dir)
    if not sa.ready:
        return {}
    sets = {
        "script": _script(sa),
        "references": _classify_simple(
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
    """Workspace-sized recovery facts: counts, retry targets, fulfilled gates."""
    compact: dict[str, dict[str, Any]] = {}
    for lane, row in recovery.items():
        if not isinstance(row, dict):
            continue
        compact[lane] = {
            "expected": row.get("expected") or 0,
            "complete": row.get("complete") or 0,
            "ready": bool(row.get("ready")),
            "recoverable": bool(row.get("recoverable")),
            "retryTargets": list(row.get("retryTargets") or []),
            "missing": list(row.get("missing") or []),
            "failed": list(row.get("failed") or []),
        }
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
