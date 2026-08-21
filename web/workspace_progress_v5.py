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

import json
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

# Statuses whose default copy describes work only a frame-rendering scope does.
# A comic's phase 5 lays out pages and draws nothing, and its phase 6 renders
# pages rather than clips, so the shared strings named a pass the scope never
# runs ("Rendering Story Atom frame images..." while it was laying out an
# issue). Only the statuses that actually differ are overridden.
COMIC_STATUS_MESSAGES = {
    "generating_script": "Laying out the issue...",
    "generating_frames": "Composing pages and panels...",
    "timeline_review": "Page layout ready for review.",
    "generating_video": "Drawing comic pages...",
    "video_review": "Pages ready for review.",
}


def status_message(status: str, *, renders_comic: bool = False, renders_video: bool = True) -> str:
    """The lane message for one status, in the vocabulary of the active scope.

    Comic-only mixes take COMIC_STATUS_MESSAGES; a mix that also ships film or
    a trailer keeps the shared copy, because those passes really do run.
    """
    if renders_comic and not renders_video:
        return COMIC_STATUS_MESSAGES.get(status, STATUS_MESSAGES[status])
    return STATUS_MESSAGES[status]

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


def _renders_frame_images(
    graph: dict[str, Any],
    project_dir: Path | None,
) -> bool:
    """Whether the active scope mix renders frame images, or only authors them.

    Phase 5 has two jobs, and only one of them is universal. Every scope
    *authors* frames -- the panel/shot records Story Atom writes to
    ``graph/frames.json``. Only a frame-rendering scope then draws each one as
    an image: ``MediaRuntime.render_frames`` returns early for a comic-only mix
    ("scopes draw pages whole; no frame images to render") because a comic's
    render unit is the page, composed from the panel prose rather than from
    separately rendered panels.

    Same shape as :func:`ensemble_renders_video` / :func:`ensemble_renders_comic`
    -- and, like them, it answers from the resolved scope set rather than from
    the graph alone.

    This used to short-circuit on the graph's scalar primary scope, returning
    True the moment it read a frame-rendering one so that "only a comic-primary
    project reaches the config read". That shortcut was sound only while the
    graph scalar led the scope resolution. It no longer does
    (:func:`active_project_scopes`), and the scalar is stale by construction
    between a scope change and the phase-0 re-stamp that copies it -- so a
    comic whose graph still said ``film`` was answered "yes, render frames"
    without the selection ever being read. The config read is one small JSON
    load on a path that already performs it (``_clip_selection_beat_ids``).
    """
    from pipeline.ensemble.media_plan import FRAME_RENDER_SCOPES
    from pipeline.project_runtime_config import active_project_scopes, read_onboarding_config

    project = graph.get("project") if isinstance(graph.get("project"), dict) else {}
    primary = str(project.get("scope") or "").strip().lower()
    config = read_onboarding_config(Path(project_dir)) if project_dir is not None else {}
    return bool(FRAME_RENDER_SCOPES & set(active_project_scopes(config, primary)))


def _page_panel_ids(page: dict[str, Any], beats: list[dict[str, Any]]) -> tuple[str, ...]:
    """The panels one comic page draws: authored ``frame_ids``, else its beats'.

    Dict mirror of ``pipeline.ensemble.media_plan.page_panel_frame_ids``, which
    is the single definition of what a page renders and what the pages spend
    plan prices. Reimplemented rather than imported for the same reason
    ``_clip_selection_beat_ids`` mirrors ``scoped_render_plan``: _graph_facts
    runs on every status poll and works on raw dicts, never the graph model.
    Both fall back the same way and must keep doing so -- a page the gate calls
    drawable but ``comic_page_render_set`` drops is a silently shorter issue.
    """
    authored = [str(value) for value in (page.get("frame_ids") or []) if str(value or "").strip()]
    if authored:
        return tuple(dict.fromkeys(authored))
    by_id = {str(beat.get("beat_id") or ""): beat for beat in beats}
    return tuple(
        dict.fromkeys(
            frame_id
            for beat_id in (page.get("beat_ids") or [])
            if str(beat_id or "") in by_id
            for frame_id in _timeline_selected_frame_ids(by_id[str(beat_id)])
        )
    )


def _timeline_selected_frame_ids(beat: dict[str, Any]) -> tuple[str, ...]:
    """Dict mirror of ``media_plan.timeline_selected_frame_ids``.

    Falls back, never unions: a curated ``frames`` selection wins, and the
    authored ``frame_ids`` pool is only consulted when nothing was curated.
    """
    slot = beat.get("timeline_slot") if isinstance(beat.get("timeline_slot"), dict) else {}
    curated = [
        str(item.get("frame_id") or "")
        for item in (slot.get("frames") or [])
        if isinstance(item, dict) and str(item.get("frame_id") or "").strip()
    ]
    if curated:
        return tuple(dict.fromkeys(curated))
    return tuple(
        dict.fromkeys(
            str(value) for value in (slot.get("frame_ids") or []) if str(value or "").strip()
        )
    )


def _clip_selection_beat_ids(
    graph: dict[str, Any],
    project_dir: Path | None,
) -> set[str] | None:
    """Beat ids the deliverable renders clips for, or None when unnarrowed.

    Mirrors the trailer branch of ``pipeline.ensemble.media_plan.scoped_render_plan``
    without importing the graph model: phase 5 records the trailer_cut selection
    as ``reports/scope_authoring.json`` slots, and the render plan *replaces*
    ``clips`` with exactly those beats -- but only when film is not also active
    (media_plan.py: ``if "film" not in active``). For a film+trailer mix the cut
    is an extra pass (``trailer_clips``) on top of the full film superset, so
    that gate must stay on every beat. The condition here is deliberately the
    same shape, film included, so the two cannot drift.

    Returning None means "no narrowing applies", so callers gate on every
    authored beat -- the film behaviour.

    Deliberately tolerant: a missing or malformed file yields None rather than
    an empty set, because gating on nothing would report a project finished
    that has rendered no clips at all.
    """
    if project_dir is None:
        return None
    root = Path(project_dir)
    # Cheapest discriminator first. This runs on every _graph_facts call, which
    # is every status poll, and only a trailer project past phase 5 has a
    # selection file at all -- so film, comic and every pre-phase-5 project skip
    # the scope lookup below entirely instead of re-parsing onboarding_config on
    # each poll (the callers have already read it once to derive their lane
    # flags).
    selection_path = root / "reports" / "scope_authoring.json"
    if not selection_path.is_file():
        return None
    from pipeline.project_runtime_config import active_project_scopes, read_onboarding_config

    project = graph.get("project") if isinstance(graph.get("project"), dict) else {}
    scopes = set(
        active_project_scopes(read_onboarding_config(root), str(project.get("scope") or ""))
    )
    if "trailer" not in scopes or "film" in scopes:
        return None
    try:
        authoring = json.loads(selection_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(authoring, dict):
        return None
    # Multi-scope runs nest under "trailer"; single-scope legacy files keep
    # the slots at the top level.
    nested = authoring.get("trailer")
    trailer = nested if isinstance(nested, dict) else authoring
    selected = {
        str(slot.get("beat") or "").strip()
        for slot in (trailer.get("slots") or [])
        if isinstance(slot, dict) and str(slot.get("beat") or "").strip()
    }
    return selected or None


def cast_reference_probe(
    item: dict[str, Any],
    *,
    ages_by_cast: dict[str, list[dict[str, Any]]],
) -> bool:
    """True when this cast member's identity media is present.

    Asks every place a rendered plate is legitimately stamped, tier-neutral
    record first — that one is the only answer a crowd can give, and gating on
    the others alone is what made a crowd unanswerable (see the note at the
    call site).
    """
    if str(item.get("base_reference_artifact_id") or "").strip():
        return True
    states = item.get("states") or []
    if states and (states[0] or {}).get("reference_artifact_ids"):
        return True
    if str(item.get("uploaded_base_identity") or "").strip():
        return True
    return any(
        age.get("reference_artifact_ids")
        for age in ages_by_cast.get(str(item.get("cast_id") or ""), [])
    )


def _storyatom_containers_ready(
    project_dir: Path | None,
    *,
    expects_scenes: bool,
) -> bool | None:
    """Did Story Atom author the containers stage 1 owes this scope?

    Returns ``None`` when there is no readable Story Atom graph, so the caller
    can fall back to the translated copy rather than treat "cannot tell" as
    "not authored" -- the whole failure this replaces was a false negative
    reported as fact.

    The question per scope is the same one the v5 branch asked; only the source
    changes. Film wants scenes. Comic and trailer owe a world at stage 1 --
    cast and locations -- and count scenes or pages once a later stage has
    authored them.
    """
    if project_dir is None:
        return None
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        sa = open_story_atom_graph(project_dir)
        if not sa.ready:
            return None
        counts = sa.counts()
        sa_pages = sa.pages()
    except Exception:  # noqa: BLE001 - readiness must never crash a summary
        return None

    if expects_scenes:
        return bool(counts.get("scenes"))
    return (
        bool(counts.get("cast") and counts.get("locations"))
        or bool(counts.get("scenes"))
        or bool(sa_pages)
    )


def _graph_facts(
    graph: dict[str, Any],
    *,
    project_dir: Path | None = None,
) -> dict[str, bool]:
    clip_beat_ids = _clip_selection_beat_ids(graph, project_dir)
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

    # Cast identity media, in whichever shape the graph carries it.
    #
    # ``cast[].states`` is a denormalized mirror of ``ages[].states`` that the
    # v5 model documents as optional ("Prefer graph.ages"), and Story Atom v1.5
    # stopped filling it: its age nodes carry build/face/hair directly and
    # declare no state list, so translate projects ``states: []`` for every
    # character. Reading only the mirror therefore made references_rendered
    # unreachable on every v1.5 project -- reference_build rendered all the art,
    # stamped it onto graph.ages, and still failed its own phase-4 gate.
    #
    # Ask each of the places a rendered identity plate is legitimately stamped:
    # the mirror, a user-supplied base identity, or the cast's age nodes (where
    # MediaRuntime._heal_cast_reference_stamps writes on the v1.5 shape).
    ages_by_cast: dict[str, list[dict[str, Any]]] = {}
    for age in graph.get("ages") or []:
        if isinstance(age, dict):
            ages_by_cast.setdefault(str(age.get("cast_id") or ""), []).append(age)

    def _cast_has_reference(item: dict[str, Any]) -> bool:
        return cast_reference_probe(item, ages_by_cast=ages_by_cast)

    # A crowd is a group plate by contract -- CastNode documents the tier as
    # "group plate only (single 1:1 image of the group, no per-member ages)" --
    # so it carries neither ages nor states. Crowds pass vacuously, the same way
    # the prop check skips stateless props.
    #
    # The plate itself is no longer unrecorded: it is stamped on
    # CastNode.base_reference_artifact_id (render-inert, so nothing synthesizes
    # an age shell or a variant from it the way a mirror state would through
    # _ages_for_cast, which would bill a fresh age + variant render per crowd),
    # and `cast_reference_probe` reads it. So a crowd CAN answer this question
    # now -- and is still not asked, deliberately.
    #
    # Asking would regress every project rendered before that field existed:
    # their crowd plates are on disk and in Storage but stamped nowhere, so a
    # gate that demanded the stamp would flip references_rendered false under a
    # finished project and walk its status backwards to generating_references.
    # The stamp is written going forward and healed opportunistically
    # (MediaRuntime._heal_cast_reference_stamps); when no unstamped crowd is
    # left in the wild this exclusion can go.
    cast_refs = bool(cast) and all(
        _cast_has_reference(item)
        for item in cast
        if isinstance(item, dict) and str(item.get("tier") or "") != "crowd"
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

    # Phase-5 readiness, in the unit the scope's own graph is shaped in.
    #
    # A comic's graph is not a film's with a different label on it. Story Atom's
    # `pages` phase replaces beats AND frames for the scope, so the issue is
    # scenes -> pages -> panels, and the panels live in `graph.frames` only
    # because that is the file contract translate.py reads. Phase 5 for a comic
    # *authors* those panels and wires them onto pages; it renders no images at
    # all (render_frames returns early for the scope). So the frame-shaped
    # question -- "does every frame carry an image_artifact_id?" -- has no
    # answer a comic can ever give, and asking it made frames_rendered
    # unreachable: the frame_generation job failed its own gate contract
    # ("frames_rendered is still false after frame_generation"),
    # ensemble_next_operation re-queued the same job forever, and the ladder
    # could never reach the timeline gate. Live on `Interknotted ep 1`,
    # 2026-08-04.
    #
    # The page-shaped question is the one that means something, and it is
    # deliberately the set the deliverable actually prices and draws
    # (media_plan.comic_page_render_set): a page that resolves to no panel is
    # dropped from the render, so a lane that closed with one would silently
    # ship a shorter issue -- or 409 the pages plan outright, which is how the
    # same wedge reappeared one rung later. Requiring EVERY authored page to
    # carry panels fails before any spend, and names the reason (see
    # _GATE_FACT_FAILURE_TEXT), rather than paying for a partial issue.
    if _renders_frame_images(graph, project_dir):
        # Per authored Story Atom frame. Timeline/hero selection is a
        # downstream editorial choice and must not hide missing frame images
        # or imply a fixed count per beat.
        frames_rendered = bool(frames) and all(
            str(item.get("image_artifact_id") or "").strip()
            for item in frames.values()
            if isinstance(item, dict)
        )
    else:
        authored_pages = [item for item in (graph.get("pages") or []) if isinstance(item, dict)]
        frames_rendered = bool(authored_pages) and all(
            _page_panel_ids(page, beats) for page in authored_pages
        )

    # Clip readiness is per beat the deliverable actually renders, not per
    # authored beat. A trailer's render plan is a *selection*: phase 5 writes
    # the chosen beats to reports/scope_authoring.json and
    # media_plan.scoped_render_plan narrows `clips` to them, so unselected beats
    # keep BeatNode.clip.status at its "pending" default forever. Requiring all
    # of them made clips_done unsatisfiable for every trailer -- observed live
    # on verify_trailer_v2 (2026-07-26): 40 authored beats, 3 selected, all 3
    # rendered, 37 permanently "pending", project pinned at generating_video.
    #
    # `clip_beat_ids` is the selection when one is known and every beat
    # otherwise, so film (which renders the full superset) is unchanged.
    clip_beats = [
        beat
        for beat in beats
        if clip_beat_ids is None
        or str(beat.get("beat_id") or "") in clip_beat_ids
    ]
    clips_done = bool(clip_beats) and all(
        str((beat.get("clip") or {}).get("status") or "") == "complete"
        for beat in clip_beats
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

    # "Stage 1 has landed its containers" is NOT the same question as "are
    # there scenes". No scope's outline cuts containers any more — the cut runs
    # in stage 3, after the reference images — so gating the ladder on scenes
    # would pin every project at generating_assets forever and make
    # _next_operation re-run atom_outline on a project that had already finished
    # it. That was the trailer's bug first, when only its plan stopped early;
    # every scope inherits the fix now. The world/story/enrich pass is what the
    # outline owes: cast and locations on the graph.
    try:
        from pipeline.storyatom.adapter import stage1_authors_scenes

        expects_scenes = stage1_authors_scenes(
            str((graph.get("project") or {}).get("scope") or "film")
        )
    except Exception:  # noqa: BLE001 - readiness must never crash a summary
        expects_scenes = True
    pages = [
        item
        for item in (graph.get("pages") or [])
        if isinstance(item, dict) and str(item.get("page_id") or "").strip()
    ]
    # Measure the containers on the Story Atom graph, which is the thing that
    # authored them. The translated copy is only consulted when there is no
    # Story Atom graph to read.
    #
    # Story Atom authors this consistently; the translate does not. On
    # `Story-Atom-Graph-Comic` (2026-08-11) Story Atom wrote cast 2,
    # locations 5, props 3 across 48 nodes and the v5 copy came out entirely
    # empty -- so this fact was false, `ensemble_next_operation` kept naming
    # `atom_outline`, the queue row said complete, and catch-up flipped the
    # job to error: "reported complete but the gate it owes is still closed."
    # The comic could not leave phase 1 while its whole world sat in the graph
    # beside it. The film project translated fine and passed, which is what
    # made a structural fault look intermittent.
    sa_containers = _storyatom_containers_ready(project_dir, expects_scenes=expects_scenes)
    if sa_containers is not None:
        containers_ready = sa_containers
    elif expects_scenes:
        containers_ready = bool(scenes)
    else:
        # The outline owes a world (cast+locations), not scenes. Once stage 3
        # has authored cuts/pages/scenes, those count as containers so the
        # ladder can leave generating_assets for projects already past outline
        # (comic pages without a re-authored world).
        containers_ready = bool(cast and locations) or bool(scenes) or bool(pages)

    facts = {
        "has_scenes": bool(scenes),
        "containers_ready": containers_ready,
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
    _overlay_storyatom_facts(facts, project_dir)
    return facts


#: Story facts Story Atom answers when it is ready. Production facts
#: (frames/pages/clips/references) still OR-merge so rendered history on
#: production_state cannot regress. ``beats_compiled`` is assigned from SA
#: so an empty v5 copy cannot keep a finished script gate closed.
_SA_STORY_FACTS = ("beats_compiled",)
_SA_PRODUCTION_FACTS = (
    ("frames_rendered", "frames_rendered"),
    ("pages_done", "pages_rendered"),
    ("clips_done", "clips_done"),
    ("references_rendered", "references_complete"),
)


def _overlay_storyatom_facts(facts: dict[str, Any], project_dir: Path | None) -> None:
    """Let the graph that authored the work answer for it.

    Measured on 2026-08-11: after `script_generation`, Story Atom had written
    the comic's **12 panels and 3 pages** while its v5 copy carried 0 beats, 0
    frames and 0 pages. `beats_compiled` read the copy, so the phase-5 contract
    failed with "beats_compiled is still false after script_generation" and the
    job errored — on a project that had just authored everything it owed. The
    film was one step behind the same wall with 12 movements and 0 v5 beats.

    A sealed ``legacy_v5`` project keeps the v5 facts and is not overlaid.
    An SA-ready project takes Story Atom as the story authority.
    """
    if project_dir is None:
        return
    try:
        from pipeline.storyatom.legacy_v5 import SOURCE_LEGACY_V5, classify_story_source

        if classify_story_source(project_dir) == SOURCE_LEGACY_V5:
            return
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        sa = open_story_atom_graph(project_dir)
        if not sa.ready:
            return
        sa_facts = sa.gate_facts()
    except Exception:  # noqa: BLE001 - readiness must never crash a summary
        return
    for key in _SA_STORY_FACTS:
        facts[key] = bool(sa_facts.get(key))
    for dest, src in _SA_PRODUCTION_FACTS:
        if bool(sa_facts.get(src)):
            facts[dest] = True

    # A comic's phase 5 lays out pages; it renders no frame images at all, so
    # `frames_rendered` means "every authored page resolves to panels" (see the
    # page-shaped branch above). That question was asked of the v5 copy, which
    # carried 0 pages while Story Atom had authored 3 pages and 12 panels — so
    # `frame_generation` failed its own contract with "one or more authored
    # pages resolve to no panel" on a comic whose pages were all panelled.
    #
    # Applied only to the page-shaped project (pages authored, no frames): a
    # film has no pages and never reaches this.
    try:
        sa_pages = [str(row.get("cid") or "").strip() for row in sa.pages()]
        sa_pages = [cid for cid in sa_pages if cid]
        if sa_pages and not sa.frames():
            panel_cids = [unit.cid for unit in sa.panels()]
            facts["frames_rendered"] = facts.get("frames_rendered") or all(
                any(page_cid in panel_cid for panel_cid in panel_cids)
                for page_cid in sa_pages
            )
    except Exception:  # noqa: BLE001 - readiness must never crash a summary
        return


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


def _lane_counts(
    graph: dict[str, Any],
    status: str,
    *,
    clip_beat_ids: set[str] | None = None,
    renders_video: bool = True,
    renders_comic: bool = False,
) -> tuple[str, int, int] | None:
    """(kind, done, expected) of real work for the lane `status` is in.

    Counts come from the same graph fields the gate facts read, so the bar and
    the gate can never tell different stories. Returns None for lanes with no
    countable unit (spatial build), which keeps the flat band for those.

    The scope arguments keep that promise for the video lane: they select the
    same clip set and deliverable lanes as ``_graph_facts``. Without them a
    trailer reported "3 of 40 clips" and a bar that crawled while its
    three-clip cut rendered, and a comic-only project counted clips that
    nothing ever renders.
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
        # Same split as the gate fact: a comic's phase 5 authors pages, so
        # counting frame images reported "0 of 100" forever for a lane that
        # renders nothing and was in fact finished. Count the unit the scope
        # is shaped in -- pages that have their panels wired.
        if renders_comic and not renders_video:
            pages = [item for item in (graph.get("pages") or []) if isinstance(item, dict)]
            if not pages:
                return None
            beats = [item for item in (graph.get("beats") or []) if isinstance(item, dict)]
            done = sum(1 for page in pages if _page_panel_ids(page, beats))
            return "pages", done, len(pages)
        frames = [item for item in (graph.get("frames") or []) if isinstance(item, dict)]
        if not frames:
            return None
        done = sum(1 for item in frames if str(item.get("image_artifact_id") or "").strip())
        return "frames", done, len(frames)

    if status == "generating_video":
        beats = [
            beat
            for beat in (graph.get("beats") or [])
            if clip_beat_ids is None or str(beat.get("beat_id") or "") in clip_beat_ids
        ]
        pages = [
            item
            for item in (graph.get("pages") or [])
            if item.get("beat_ids") or item.get("frame_ids")
        ]

        def _clips() -> tuple[str, int, int] | None:
            if not beats:
                return None
            done = sum(
                1
                for beat in beats
                if str((beat.get("clip") or {}).get("status") or "") == "complete"
            )
            return "clips", done, len(beats)

        def _pages() -> tuple[str, int, int] | None:
            if not pages:
                return None
            done = sum(
                1
                for item in pages
                if str(item.get("render_status") or "") == "complete"
                and str(item.get("media_artifact_id") or "").strip()
            )
            return "pages", done, len(pages)

        candidates: list[tuple[str, int, int] | None] = []
        if renders_video:
            candidates.append(_clips())
        if renders_comic or not renders_video:
            candidates.append(_pages())
        # A caller that has not been taught about scopes still gets a count
        # rather than a flat band: fall through to the other lane when the
        # chosen one has no countable unit yet.
        if not any(candidate is not None for candidate in candidates):
            candidates = [_clips(), _pages()]
        # Report whichever shipped lane still owes work, so the bar tracks what
        # the gate is actually waiting on rather than a lane already finished.
        for detail in candidates:
            if detail is not None and detail[1] < detail[2]:
                return detail
        return next((detail for detail in candidates if detail is not None), None)

    return None


def ensemble_stage_progress(
    graph: dict[str, Any],
    status: str,
    *,
    project_dir: Path | None = None,
    renders_video: bool = True,
    renders_comic: bool = False,
) -> tuple[int, dict[str, Any] | None]:
    """(progress, subProgress) for `status`, interpolated by real work done.

    STATUS_PROGRESS alone is a 12-step staircase that never moves inside a
    phase -- a legacy of the REP retirement, which removed the checkpoint feed
    the old percent engine read without replacing it. The counts here come
    straight off graph-v5, so no new instrumentation is needed.

    The scope arguments are forwarded to _lane_counts so the video lane counts
    the same work the gate waits on; omitting them counts every authored beat.
    """
    base = STATUS_PROGRESS[status]
    detail = _lane_counts(
        graph,
        status,
        clip_beat_ids=(
            _clip_selection_beat_ids(graph, project_dir)
            if status == "generating_video"
            else None
        ),
        renders_video=renders_video,
        renders_comic=renders_comic,
    )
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


def ensemble_deliverable_rendered(graph: dict[str, Any], config: dict[str, Any]) -> bool:
    """Readiness signal for the VIDEO gate on direct projects.

    Counterpart to :func:`ensemble_references_rendered`. Direct v0.2.1 projects
    never write legacy manifest phase rows, so the video approval gate could
    not use ``manifest_phase_complete(manifest, 6)`` -- it is false forever on
    a direct project, which made the fifth human rung unapprovable and stranded
    finished runs at ``video_review`` with no route to export.

    Uses the same ``_deliverable_done`` predicate the status ladder uses to
    decide the project has left ``generating_video``, so the gate that opens
    and the status that reports it can never disagree.
    """
    if not is_direct_graph(graph):
        return False
    return _deliverable_done(
        _graph_facts(graph),
        renders_video=ensemble_renders_video(graph, config),
        renders_comic=ensemble_renders_comic(graph, config),
    )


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


def ensemble_renders_comic(graph: dict[str, Any], config: dict[str, Any]) -> bool:
    """Whether the active scope mix ships comic pages.

    Counterpart to :func:`ensemble_renders_video`. Both can be true at once
    (a comic+trailer mix), which is why the deliverable gate takes them as two
    independent flags rather than one either/or.
    """
    from pipeline.project_runtime_config import active_project_scopes

    project = graph.get("project") if isinstance(graph.get("project"), dict) else {}
    return "comic" in set(active_project_scopes(config, str(project.get("scope") or "")))


def _deliverable_done(
    facts: dict[str, bool],
    *,
    renders_video: bool,
    renders_comic: bool,
) -> bool:
    """Whether every deliverable lane the active scopes ship has closed.

    The ladder used to read ``clips_done if renders_video else pages_done``,
    which treats the two as mutually exclusive. They are not: a comic+trailer
    project renders both, and ``renders_video`` is true for it (trailer is in
    VIDEO_RENDER_SCOPES), so the page set was never checked -- an unrendered
    comic reported as a finished project. Each lane is now gated only when it
    is actually shipped, and the old either/or remains the behaviour whenever
    exactly one lane is active.
    """
    if not renders_video and not renders_comic:
        # Neither flag set: keep the historical default of gating on pages so
        # a caller that has not been taught about scopes cannot skip the gate
        # entirely and jump a still-rendering project to video_review.
        return facts["pages_done"]
    return (not renders_video or facts["clips_done"]) and (
        not renders_comic or facts["pages_done"]
    )


def ensemble_phase_status(
    graph: dict[str, Any],
    approvals: dict[str, Any],
    *,
    concept_submitted: bool = False,
    renders_video: bool = True,
    renders_comic: bool = False,
    project_dir: Path | None = None,
) -> tuple[str, int] | None:
    """Return (status, progress) for a direct graph-v5 project, else None.

    ``project_dir`` is optional so pure-graph unit tests and any caller
    without a workspace on disk keep working; supplying it lets clips_done
    honour the scoped render plan (see _clip_selection_beat_ids).
    """
    if not is_direct_graph(graph):
        return None
    facts = _graph_facts(graph, project_dir=project_dir)

    def approved(gate: str) -> bool:
        return _gate_approved(graph, approvals, gate)

    if not facts["containers_ready"]:
        # Once the concept is submitted the project sits in the phase-1
        # authoring window even though stage 1 has not landed its containers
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
    elif not _deliverable_done(
        facts, renders_video=renders_video, renders_comic=renders_comic
    ):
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
    return (
        status,
        ensemble_stage_progress(
            graph,
            status,
            project_dir=project_dir,
            renders_video=renders_video,
            renders_comic=renders_comic,
        )[0],
    )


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
        renders_comic=ensemble_renders_comic(graph, config),
        project_dir=project_dir,
    )
    if resolved is None:
        return None
    status, progress = resolved
    _, sub_progress = ensemble_stage_progress(
        graph,
        status,
        project_dir=project_dir,
        renders_video=ensemble_renders_video(graph, config),
        renders_comic=ensemble_renders_comic(graph, config),
    )
    spatial_degraded = str((graph.get("spatial_world") or {}).get("status") or "") == "failed"
    return {
        "activePhase": STATUS_ACTIVE_PHASE[status],
        "progress": progress,
        "message": status_message(
            status,
            renders_comic=ensemble_renders_comic(graph, config),
            renders_video=ensemble_renders_video(graph, config),
        ),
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
    renders_comic: bool = False,
    project_dir: Path | None = None,
) -> tuple[str, int] | None:
    """Progression check: the next pipeline operation per the gate ladder.

    Returns (operation, ui_target_phase) or None when the project is either
    complete or parked at a review gate awaiting the user.

    ``project_dir`` is optional for the same reason as in
    ensemble_phase_status: without it clips_done gates on every authored
    beat, which is correct for film and too strict for a trailer.
    """
    if not is_direct_graph(graph):
        return None
    facts = _graph_facts(graph, project_dir=project_dir)

    def approved(gate: str) -> bool:
        return _gate_approved(graph, approvals, gate)

    if not facts["containers_ready"]:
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
    if approved("timeline") and not _deliverable_done(
        facts, renders_video=renders_video, renders_comic=renders_comic
    ):
        return ("video_generation", 6)
    if approved("video") and not facts["exports_done"]:
        return ("export", 7)
    return None


__all__ = [
    "COMIC_STATUS_MESSAGES",
    "GATE_APPROVAL_KEYS",
    "STATUS_ACTIVE_PHASE",
    "STATUS_MESSAGES",
    "STATUS_PROGRESS",
    "ensemble_next_operation",
    "ensemble_phase_status",
    "ensemble_references_rendered",
    "ensemble_renders_comic",
    "ensemble_renders_video",
    "ensemble_runtime_progress",
    "status_message",
]
