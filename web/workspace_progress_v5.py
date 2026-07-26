"""Progress + progression for v0.2.1 ensemble projects, derived from graph-v5.

The legacy percent/label engine reads REP checkpoints, ``manifest.md`` and the
v3/v4 graph — none of which exist for direct ensemble projects. This module
derives workspace status, progress, and the next pipeline operation purely
from the graph-v5 gate ladder (``outline → entity → references → script →
timeline → video``). The ``entity`` rung is the reference-upload park: after
the spatial build the pipeline waits at ``entity_review`` so the operator can
drop their own cast/prop/location reference images (base or per-state) before
continuing — the reference render then generates only whatever is still
missing (media_runtime skips artifacts already on disk or stamped).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.ensemble.spec import GATE_APPROVAL_KEYS, continue_contract_for_status
from pipeline.project_runtime_config import read_onboarding_config
from web.workspace_graph_v5 import is_direct_graph, load_graph_v5

# Established checkpoint parks — kept so the Studio percent bands are stable.
STATUS_PROGRESS = {
    "onboarding": 2,
    "skeleton_review": 20,
    "generating_assets": 30,
    "entity_review": 42,
    "generating_references": 50,
    "reference_review": 58,
    "generating_script": 62,
    "script_review": 66,
    "generating_frames": 70,
    "timeline_review": 75,
    "generating_video": 85,
    "video_review": 92,
    "generating_export": 96,
    "complete": 100,
}

STATUS_MESSAGES = {
    "onboarding": "Setting up your project...",
    "skeleton_review": "Story outline ready for review.",
    "generating_assets": "Building spatial world and preparing references...",
    "entity_review": "Upload your own reference images, or continue to auto-generate the missing ones.",
    "generating_references": "Rendering cast, prop, and location references...",
    "reference_review": "References ready for review.",
    "generating_script": "Authoring scene beats...",
    "script_review": "Script ready for review.",
    "generating_frames": "Rendering Story Atom frame images...",
    "timeline_review": "Frame images ready for review.",
    "generating_video": "Rendering video clips...",
    "video_review": "Video ready for review.",
    "generating_export": "Assembling final deliverables...",
    "complete": "Production complete.",
}

# Worker/runtime phase bands per status (drives job active_phase display).
STATUS_ACTIVE_PHASE = {
    "onboarding": 0,
    "skeleton_review": 1,
    "generating_assets": 2,
    "entity_review": 3,
    "generating_references": 4,
    "reference_review": 4,
    "generating_script": 5,
    "script_review": 5,
    "generating_frames": 5,
    "timeline_review": 5,
    "generating_video": 6,
    "video_review": 6,
    "generating_export": 7,
    "complete": 7,
}


def _gate_approved(graph: dict[str, Any], approvals: dict[str, Any], gate: str) -> bool:
    """A gate counts approved via the graph ledger OR the Studio approval
    ladder. Higher approvals imply lower ones on BOTH sources (monotone
    cascade): a graph whose references gate is approved must never re-park at
    the entity rung that was added below it."""
    gates = {
        str(item.get("name") or ""): str(item.get("status") or "")
        for item in (graph.get("project") or {}).get("gates") or []
    }
    ordered = [name for name, _ in GATE_APPROVAL_KEYS]
    keys = dict(GATE_APPROVAL_KEYS)
    for name in ordered[ordered.index(gate):]:
        if gates.get(name) == "approved":
            return True
        if str(approvals.get(keys[name]) or "").strip():
            return True
    return False


def spatial_bypassed() -> bool:
    """True when the SpatialLang world path is switched off for this deployment.

    Imported lazily and fail-safe: a missing/broken spatial package must not
    make the whole progress ladder unreadable. Defaults to bypassed, matching
    pipeline.spatial.preferred_path (spatial is opt-in via
    MORPHEUSWIRE_PREFERRED_SPATIAL=1).
    """
    try:
        from pipeline.spatial.preferred_path import preferred_spatial_enabled

        return not preferred_spatial_enabled()
    except Exception:  # noqa: BLE001 - readiness must never depend on the import
        return True


def _graph_facts(graph: dict[str, Any]) -> dict[str, bool]:
    scenes = graph.get("scenes") or []
    beats = graph.get("beats") or []
    cast = graph.get("cast") or []
    locations = graph.get("locations") or []
    frames = {
        str(item.get("frame_id") or ""): item for item in graph.get("frames") or []
    }

    spatial_status = str((graph.get("spatial_world") or {}).get("status") or "")
    spatial_built = spatial_status == "built"
    # Spatial is optional and bypassed by default (northstar; see
    # pipeline.spatial.preferred_path.preferred_spatial_enabled). When it is
    # off, a graph legitimately carries the constructed default
    # SpatialWorldNode -- status "pending", empty hashes -- because nothing
    # ever builds a world to stamp.
    #
    # Requiring built|failed regardless meant spatial_ready could never become
    # true on a bypassed deployment, so ensemble_phase_status pinned every
    # project at generating_assets/30% permanently: no job, no gate, no error,
    # while graph.project.current_gate already read "references" and the
    # reference art was rendered. Observed live on verify_comic_v2 and
    # verify_trailer_v2, both wedged with reports/spatial_degraded.json
    # present. A bypassed subsystem must not be a readiness gate.
    spatial_ready = spatial_status in {"built", "failed"} or spatial_bypassed()

    beats_compiled = bool(beats) and all(
        str((item.get("act") or {}).get("status") or "") == "compiled"
        or (
            spatial_status == "failed"
            and str((item.get("act") or {}).get("status") or "") == "failed"
        )
        for item in beats
    )

    cast_refs = bool(cast) and all(
        (item.get("states") or [{}])[0].get("reference_artifact_ids")
        for item in cast
    )

    def _location_has_reference(item: dict[str, Any]) -> bool:
        """True when location identity media is present for gate readiness.

        A MAIN location's deliverable is its single base plate
        (locations/primary/{id}.png, stamped as uploaded_base_identity) -- per
        the northstar location_reference_handler, the 2x3 tour grids belong to
        its sublocations. Checking only camera_views / grid_artifact_ids would
        pin every project at generating_references once roots stopped rendering
        a redundant grid of their own.

        The camera_views and grid_artifact_ids paths remain for sublocations
        and for legacy graphs whose roots still carry a grid (and cover healed
        / degraded spatial graphs where cell paths were lost after a
        successful render).
        """
        if str(item.get("uploaded_base_identity") or "").strip():
            return True
        views = item.get("camera_views") or []
        if views and all(str(view.get("asset_path") or "").strip() for view in views):
            return True
        spatial = item.get("spatial") if isinstance(item.get("spatial"), dict) else {}
        grids = spatial.get("grid_artifact_ids") or []
        return any(str(path or "").strip() for path in grids)

    location_refs = bool(locations) and all(
        _location_has_reference(item) for item in locations if isinstance(item, dict)
    )
    # Sublocations carry the 2x3 tour grids, which are the actual location
    # reference imagery. Roots now satisfy the check with their base plate
    # alone, so without this the references gate would open on establishing
    # stills while every tour was still missing; empty sublocation lists
    # pass vacuously.
    sublocations = [item for item in (graph.get("sublocations") or []) if isinstance(item, dict)]
    sublocation_refs = all(
        _location_has_reference(item) for item in sublocations
    )
    # MediaRuntime.render_references() renders prop references too and
    # back-fills states[0].reference_artifact_ids (media_runtime.py), so the
    # gate must not open while a prop reference is missing. Props without
    # states can never carry refs (the runtime skips the back-fill), so they
    # don't gate; projects with no props pass vacuously.
    props = graph.get("props") or []
    prop_refs = all(
        (item.get("states") or [{}])[0].get("reference_artifact_ids")
        for item in props
        if item.get("states")
    )
    references_rendered = cast_refs and location_refs and sublocation_refs and prop_refs

    # Frame readiness is per authored Story Atom frame. Timeline/hero
    # selection is a downstream editorial choice and must not hide missing
    # frame images or imply a fixed count per beat.
    frames_rendered = bool(frames) and all(
        str(item.get("image_artifact_id") or "").strip()
        for item in frames.values()
        if isinstance(item, dict)
    )

    clips_done = bool(beats) and all(
        str((beat.get("clip") or {}).get("status") or "") == "complete" for beat in beats
    )

    # Comic deliverable signal: the phase-5 scope-authoring pass lands
    # PageNodes on the graph and the phase-6 pages render stamps each one
    # complete (media_runtime.render_pages). Mirroring clips_done, the lane
    # only closes when every panel-bearing page (non-empty beat_ids/frame_ids
    # — comic_page_render_set excludes zero-panel pages) carries a rendered
    # artifact; authored-but-unrendered pages keep the video stage open.
    content_pages = [
        item
        for item in graph.get("pages") or []
        if item.get("beat_ids") or item.get("frame_ids")
    ]
    pages_done = bool(content_pages) and all(
        str(item.get("render_status") or "") == "complete"
        and str(item.get("media_artifact_id") or "").strip()
        for item in content_pages
    )

    # Stage 6 evidence: an ExportNode only carries an artifact_id once the
    # deliverable actually exists. Without this, approving video reported
    # "complete" the instant the gate was signed while the export job was
    # still queued -- 100% with no film to download.
    exports = [item for item in (graph.get("exports") or []) if isinstance(item, dict)]
    # A failed export still writes an ExportNode -- status="failed" with an
    # empty artifact_id -- so completion has to require BOTH the terminal
    # status and a real artifact, not merely the node's presence.
    exports_done = bool(exports) and all(
        str(item.get("status") or "") == "complete"
        and str(item.get("artifact_id") or "").strip()
        for item in exports
    )

    return {
        "has_scenes": bool(scenes),
        "spatial_built": spatial_built,
        "spatial_ready": spatial_ready,
        "spatial_degraded": spatial_status == "failed",
        "beats_compiled": beats_compiled,
        "references_rendered": references_rendered,
        "frames_rendered": frames_rendered,
        "clips_done": clips_done,
        "pages_done": pages_done,
        "exports_done": exports_done,
    }


# Where each in-flight lane finishes. Progress inside a lane interpolates from
# the lane's own band up to (but never reaching) the review band it completes
# into, so the bar moves continuously while a stage renders instead of jumping
# once per gate.
_LANE_CEILING = {
    "generating_references": STATUS_PROGRESS["reference_review"],
    "generating_script": STATUS_PROGRESS["script_review"],
    "generating_frames": STATUS_PROGRESS["timeline_review"],
    "generating_video": STATUS_PROGRESS["video_review"],
}


def _lane_counts(graph: dict[str, Any], status: str) -> tuple[str, int, int] | None:
    """(kind, done, expected) of real work for the lane `status` is in.

    Counts come from the same graph fields the gate facts read, so the bar and
    the gate can never tell different stories. Returns None for lanes with no
    countable unit (spatial build), which keeps the flat band for those.
    """
    if status == "generating_references":
        cast = graph.get("cast") or []
        locations = [item for item in (graph.get("locations") or []) if isinstance(item, dict)]
        sublocations = [
            item for item in (graph.get("sublocations") or []) if isinstance(item, dict)
        ]
        props = [item for item in (graph.get("props") or []) if item.get("states")]
        expected = len(cast) + len(locations) + len(sublocations) + len(props)
        if not expected:
            return None

        def _location_done(item: dict[str, Any]) -> bool:
            # Mirrors _location_has_reference: a root is done on its base plate,
            # a sublocation on its tour grid / stamped cells.
            if str(item.get("uploaded_base_identity") or "").strip():
                return True
            views = item.get("camera_views") or []
            if views and all(str(view.get("asset_path") or "").strip() for view in views):
                return True
            spatial = item.get("spatial") if isinstance(item.get("spatial"), dict) else {}
            return any(str(path or "").strip() for path in (spatial.get("grid_artifact_ids") or []))

        done = 0
        for item in cast:
            if (item.get("states") or [{}])[0].get("reference_artifact_ids"):
                done += 1
        done += sum(1 for item in locations if _location_done(item))
        done += sum(1 for item in sublocations if _location_done(item))
        for item in props:
            if (item.get("states") or [{}])[0].get("reference_artifact_ids"):
                done += 1
        return "references", done, expected

    if status == "generating_script":
        beats = graph.get("beats") or []
        if not beats:
            return None
        done = sum(
            1
            for item in beats
            if str((item.get("act") or {}).get("status") or "") in {"compiled", "failed"}
        )
        return "beats", done, len(beats)

    if status == "generating_frames":
        frames = [item for item in (graph.get("frames") or []) if isinstance(item, dict)]
        if not frames:
            return None
        done = sum(1 for item in frames if str(item.get("image_artifact_id") or "").strip())
        return "frames", done, len(frames)

    if status == "generating_video":
        beats = graph.get("beats") or []
        if beats:
            done = sum(
                1
                for beat in beats
                if str((beat.get("clip") or {}).get("status") or "") == "complete"
            )
            return "clips", done, len(beats)
        pages = [
            item
            for item in (graph.get("pages") or [])
            if item.get("beat_ids") or item.get("frame_ids")
        ]
        if not pages:
            return None
        done = sum(
            1
            for item in pages
            if str(item.get("render_status") or "") == "complete"
            and str(item.get("media_artifact_id") or "").strip()
        )
        return "pages", done, len(pages)

    return None


def ensemble_stage_progress(
    graph: dict[str, Any], status: str
) -> tuple[int, dict[str, Any] | None]:
    """(progress, subProgress) for `status`, interpolated by real work done.

    STATUS_PROGRESS alone is a 12-step staircase that never moves inside a
    phase -- a legacy of the REP retirement, which removed the checkpoint feed
    the old percent engine read without replacing it. The counts here come
    straight off graph-v5, so no new instrumentation is needed.
    """
    base = STATUS_PROGRESS[status]
    detail = _lane_counts(graph, status)
    if detail is None:
        return base, None
    kind, done, expected = detail
    sub = {"kind": kind, "done": done, "expected": expected}
    ceiling = _LANE_CEILING.get(status)
    if not ceiling or expected <= 0:
        return base, sub
    span = ceiling - base
    progress = base + int(round(span * (min(done, expected) / expected)))
    # Never let a rendering lane read as its own review band: the gate has not
    # opened yet, and hitting the ceiling early is what made "70%" look stuck.
    return max(base, min(progress, ceiling - 1)), sub


def ensemble_references_rendered(graph: dict[str, Any]) -> bool:
    """Readiness signal for the references gate on direct projects: every
    cast base state carries a reference artifact and every location camera
    view carries a rendered cell."""
    if not is_direct_graph(graph):
        return False
    return _graph_facts(graph)["references_rendered"]


def ensemble_renders_video(graph: dict[str, Any], config: dict[str, Any]) -> bool:
    """Whether the active scope mix renders video clips (film/trailer/etc).

    The strict graph keeps only the scalar primary scope; extra passes live
    in the onboarding ``projectScopes`` list (``active_project_scopes``). A
    missing scope defaults to film, so legacy-shaped graphs keep rendering.
    """
    from pipeline.ensemble.media_plan import VIDEO_RENDER_SCOPES
    from pipeline.project_runtime_config import active_project_scopes

    project = graph.get("project") if isinstance(graph.get("project"), dict) else {}
    scopes = active_project_scopes(config, str(project.get("scope") or ""))
    return bool(VIDEO_RENDER_SCOPES & set(scopes))


def ensemble_phase_status(
    graph: dict[str, Any],
    approvals: dict[str, Any],
    *,
    concept_submitted: bool = False,
    renders_video: bool = True,
) -> tuple[str, int] | None:
    """Return (status, progress) for a direct graph-v5 project, else None."""
    if not is_direct_graph(graph):
        return None
    facts = _graph_facts(graph)

    def approved(gate: str) -> bool:
        return _gate_approved(graph, approvals, gate)

    if not facts["has_scenes"]:
        # Once the concept is submitted the project sits in the phase-1
        # authoring window even though no scenes have landed on the graph
        # yet; reporting "onboarding" here would reopen the wizard.
        status = "generating_assets" if concept_submitted else "onboarding"
    elif not approved("outline"):
        status = "skeleton_review"
    elif not facts["spatial_ready"]:
        # Stage 2 in flight: spatial world (or degrade) not yet stamped.
        status = "generating_assets"
    elif not approved("entity"):
        # Reference-upload park: spatial is ready, the entity gate has not
        # been signed off. The operator can drop their own reference images
        # onto entity/state cards here; approving the entity gate renders
        # whatever is still missing. The park deliberately does NOT open
        # early when references_rendered flips true: base-only uploads can
        # satisfy that fact while cast ages/state variants and prop variants
        # still need generating, and skipping to reference_review would let
        # the references approval imply the entity gate and start
        # script_generation without ever running reference_build. Projects
        # genuinely past this point (in-flight before the park existed)
        # carry a references-or-higher approval, which implies the entity
        # gate; freshly-rendered-but-unapproved projects get one extra
        # approve click that spawns a cheap all-skipped reference_build.
        status = "entity_review"
    elif not approved("references") and not facts["references_rendered"]:
        status = "generating_references"
    elif not approved("references"):
        status = "reference_review"
    elif not facts["beats_compiled"]:
        status = "generating_script"
    elif not approved("script"):
        status = "script_review"
    elif not facts["frames_rendered"]:
        status = "generating_frames"
    elif not approved("timeline"):
        status = "timeline_review"
    elif not (facts["clips_done"] if renders_video else facts["pages_done"]):
        status = "generating_video"
    elif not approved("video"):
        # Fifth and final human rung. spec.py has always declared this contract
        # (stop_status="video_review", continue_operation="export"), but the
        # ladder jumped straight to complete, so export shipped without the
        # approval the northstar requires -- and the Studio already renders a
        # status the backend could not emit.
        status = "video_review"
    elif not facts["exports_done"]:
        # Video approved, export queued or running. Reporting complete here
        # showed "Production complete" with no deliverable on disk.
        status = "generating_export"
    else:
        status = "complete"
    return status, ensemble_stage_progress(graph, status)[0]


def ensemble_runtime_progress(
    project_dir: Path,
    approvals: dict[str, Any],
) -> dict[str, Any] | None:
    """Runtime-progress payload for ensemble projects (worker + snapshot)."""
    graph = load_graph_v5(project_dir)
    config = read_onboarding_config(project_dir)
    resolved = ensemble_phase_status(
        graph,
        approvals,
        concept_submitted=bool(str(config.get("conceptSubmittedAt") or "").strip()),
        renders_video=ensemble_renders_video(graph, config),
    )
    if resolved is None:
        return None
    status, progress = resolved
    _, sub_progress = ensemble_stage_progress(graph, status)
    spatial_degraded = str((graph.get("spatial_world") or {}).get("status") or "") == "failed"
    return {
        "activePhase": STATUS_ACTIVE_PHASE[status],
        "progress": progress,
        "message": STATUS_MESSAGES[status],
        "subProgress": sub_progress,
        "status": status,
        "spatialDegraded": spatial_degraded,
        "continueContract": continue_contract_for_status(status),
    }


def ensemble_next_operation(
    graph: dict[str, Any],
    approvals: dict[str, Any],
    *,
    renders_video: bool = True,
) -> tuple[str, int] | None:
    """Progression check: the next pipeline operation per the gate ladder.

    Returns (operation, ui_target_phase) or None when the project is either
    complete or parked at a review gate awaiting the user.
    """
    if not is_direct_graph(graph):
        return None
    facts = _graph_facts(graph)

    def approved(gate: str) -> bool:
        return _gate_approved(graph, approvals, gate)

    if not facts["has_scenes"]:
        return ("atom_outline", 1)
    if approved("outline") and not facts["spatial_ready"]:
        return ("preproduction_build", 3)
    # Reference renders wait for the entity gate (the reference-upload park):
    # the operator may drop their own reference images first, and approving
    # the gate is what authorizes the render of whatever is still missing.
    if (
        approved("outline")
        and approved("entity")
        and facts["spatial_ready"]
        and not approved("references")
        and not facts["references_rendered"]
    ):
        return ("reference_build", 4)
    if approved("references") and not facts["beats_compiled"]:
        return ("script_generation", 5)
    if approved("script") and not facts["frames_rendered"]:
        return ("frame_generation", 5)
    if approved("timeline") and not (
        facts["clips_done"] if renders_video else facts["pages_done"]
    ):
        return ("video_generation", 6)
    if approved("video") and not facts["exports_done"]:
        return ("export", 7)
    return None


__all__ = [
    "GATE_APPROVAL_KEYS",
    "STATUS_ACTIVE_PHASE",
    "STATUS_MESSAGES",
    "STATUS_PROGRESS",
    "ensemble_next_operation",
    "ensemble_phase_status",
    "ensemble_references_rendered",
    "ensemble_renders_video",
    "ensemble_runtime_progress",
]
