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


def _clips(sa: StoryAtomGraph) -> ProductionSetStatus:
    units: list[PictureUnit] = [
        picture for picture in sa.pictures() if picture.kind == "frame" and picture.video_prompt
    ]
    complete: list[str] = []
    missing: list[str] = []
    failed: list[str] = []
    stale: list[str] = []
    for picture in units:
        cid = picture.cid
        status = ""
        for key in (f"video_{cid}", cid, f"clip_{cid}"):
            candidate = _record_status(sa, key)
            if candidate:
                status = candidate
                break
        available = sa.video_available(cid)
        if status in {"failed", "error"} and not available:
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
    }
    return {name: status.as_dict() for name, status in sets.items()}


__all__ = ["ProductionSetStatus", "reconcile_storyatom_production"]
