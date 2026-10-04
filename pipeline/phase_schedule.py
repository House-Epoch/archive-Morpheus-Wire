"""One declaration of the pipeline ladder: rungs, jobs, gates, labels.

The schedule existed in at least four places, and they disagreed:

* ``pipeline.orchestrator.PHASE_NAMES`` and ``web.sidecar_chat_context.PHASE_NAMES``
  are byte-identical copies naming rung 2 "Spatial Scene Plan" -- a rung nothing
  ever schedules -- while ``preproduction_build`` actually runs at rung 3 and is
  *displayed* as "Spatial Scene Plan". Rung 2 is a permanent hole, which is what
  reads to a user as a skipped phase.
* Rung 5 is double-booked: ``script_generation`` and ``frame_generation`` both
  target it, and the shared name describes only the second. While Script
  Authoring runs, any label derived from the ladder says "Story Atom Frame
  Images" -- the wrong stage, on the stage that stalls most (`Brandon`,
  2026-08-17).
* ``web.sidecar_pipeline_gates`` keeps its own status -> (job, phase) map
  carrying the same rung-5 collision.

Meanwhile ``web.workspace_progress_storyatom.derive_storyatom_status`` already
holds the *correct* ordered ladder, and is already scope-aware. This module makes
that ladder the single declaration and lets the phase numbers derive from it,
rather than being a second hand-maintained copy that drifts.

``Rung.key`` is the durable identity. ``Rung.phase`` is only the integer that
happens to be persisted in ``pipeline_jobs.target_phase``.

STATUS -- READ BEFORE USING ``Rung.phase``
==========================================

The ``phase=`` integers below are the **target** ladder, not what production
writes today. The flip has NOT happened:

* jobs are still spawned with the old numbers (``web/sidecar_app.py``),
* 63 numeric branches across 8 files still test the old numbers -- 23 of them in
  ``workers/supabase_pipeline_worker.py``, including ``_artifact_progress`` and
  ``_required_gate_fact``, which decide which package kinds render and bill,
* ``supabase/migrations/20260817100814_renumber_pipeline_phase_ladder.sql`` is
  written but deliberately NOT applied.

``target_phase == 4`` means Entity References in production and Script Authoring
here. Moving those branches non-atomically would mis-render and mis-bill live
jobs, so the flip is its own change. Until then use ``Rung.key`` for identity and
``resolve_rung`` for persisted rows -- it accepts both numbering schemes, and is
the phase-only fallback already used by ``pipeline/ensemble/worker_bridge.py``.
(Note: phase 5 is shared by script and frames, so a phase-only lookup can return
``ambiguous_ui_target_phase``.)

Use ``phase_names``/``ladder_for`` freely for LABELS; they are keyed by rung, not
by the persisted integer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


# Gate approval keys, in ladder order. The gate at rung N authorizes the job at
# rung N+1 -- e.g. approving `outline` spawns preproduction_build.
GATE_OUTLINE = "outline"
GATE_ENTITY = "entity"
GATE_REFERENCES = "references"
GATE_SCRIPT = "script"
GATE_TIMELINE = "timeline"
GATE_VIDEO = "video"


@dataclass(frozen=True)
class Rung:
    """One step of the ladder a project actually climbs."""

    key: str
    """Durable identity. Never renumbered, safe to persist and compare."""

    phase: int
    """The integer written to ``pipeline_jobs.target_phase``.

    NOT the rung's position: rung ``script`` and rung ``frames`` both carry 5
    today. See the module docstring; the renumber corrects this.
    """

    label: str
    job: str
    """Queue job that runs this rung. Empty for rungs with no job (setup)."""

    opens_after: str
    """Gate approval that starts this rung. Empty means it starts the pipeline."""

    running_status: str
    """``derive_storyatom_status`` value while this rung is in flight."""

    review_status: str = ""
    """Status once the rung's output is ready and its gate is open."""


# ── the retiring v5 ladder ─────────────────────────────────────────────────
#
# NarrativeGraphV5 is retired (ADR-001 Story Atom is the only story model; see
# docs/04-decisions/README.md, PR
# #450). Its orchestrator ladder is recorded here because 72 dormant projects
# still carry its `target_phase` values, and those numbers stay correct FOR
# THOSE ROWS until the v5 code and data are deleted. Nothing new should be
# scheduled against it.
#
# Live census 2026-08-17: v5 projects last touched 2026-05-21..2026-07-14;
# Story Atom projects 2026-07-24..2026-08-17. A clean cutover, zero overlap.
V5_LADDER_PHASE_NAMES: dict[int, str] = {
    0: "Project Setup",
    1: "Outline",          # skeleton_generation
    2: "Spatial Scene Plan",   # phase_2_writer -- the stage Story Atom absorbed
    3: "Spatial Scene Graph",  # phase_3_graph
    4: "Entity References",    # phase_4_references
    5: "Story Atom Frame Images",  # phase_5_frames
    6: "Film Render",
    7: "Film Export",
}

V5_ENTRY_JOB = "skeleton_generation"
"""The v5 entry job. Its presence on a project identifies a v5-era project."""


# ── the Story Atom ladder ──────────────────────────────────────────────────
#
# The true ladder. Story Atom folded the v5 writer stage into its own script
# authoring, so script takes the rung v5 used for the writer and everything
# between shifts down one -- closing the hole at 2 and the collision at 5.
#
# These integers are what the migration writes to `target_phase` for Story Atom
# projects (supabase/migrations/20260817100814_renumber_pipeline_phase_ladder.sql).
# Rows written before that migration are resolved through `PRE_RENUMBER_PHASE`.

_SETUP = Rung(
    key="setup",
    phase=0,
    label="Project Setup",
    job="",
    opens_after="",
    running_status="onboarding",
)
_OUTLINE = Rung(
    key="outline",
    phase=1,
    label="Outline",
    job="atom_outline",
    opens_after="",
    running_status="onboarding",
    review_status="skeleton_review",
)
_SCENE_GRAPH = Rung(
    key="scene_graph",
    phase=2,
    label="Spatial Scene Plan",
    job="preproduction_build",
    opens_after=GATE_OUTLINE,
    running_status="generating_assets",
    review_status="entity_review",
)
_REFERENCES = Rung(
    key="references",
    phase=3,
    label="Entity References",
    job="reference_build",
    opens_after=GATE_ENTITY,
    running_status="generating_references",
    review_status="reference_review",
)
_SCRIPT = Rung(
    key="script",
    phase=4,
    label="Script Authoring",
    job="script_generation",
    opens_after=GATE_REFERENCES,
    running_status="generating_script",
    review_status="script_review",
)
_FRAMES = Rung(
    key="frames",
    phase=5,
    label="Story Atom Frame Images",
    job="frame_generation",
    opens_after=GATE_SCRIPT,
    running_status="generating_frames",
    review_status="timeline_review",
)
_PANELS = Rung(
    key="frames",
    phase=5,
    # A comic's frame_generation authors panels and renders nothing; the page is
    # its render unit. Same rung, same job, honest label.
    label="Panel Authoring",
    job="frame_generation",
    opens_after=GATE_SCRIPT,
    running_status="generating_frames",
    review_status="timeline_review",
)
_RENDER = Rung(
    key="render",
    phase=6,
    label="Film Render",
    job="video_generation",
    opens_after=GATE_TIMELINE,
    running_status="generating_video",
    review_status="video_review",
)
_PAGE_ASSEMBLY = Rung(
    key="render",
    phase=6,
    label="Page Assembly",
    job="video_generation",
    opens_after=GATE_TIMELINE,
    running_status="generating_video",
    review_status="video_review",
)
_EXPORT = Rung(
    key="export",
    phase=7,
    label="Film Export",
    job="export",
    opens_after=GATE_VIDEO,
    running_status="generating_export",
    review_status="complete",
)


FILM_LADDER: tuple[Rung, ...] = (
    _SETUP,
    _OUTLINE,
    _SCENE_GRAPH,
    _REFERENCES,
    _SCRIPT,
    _FRAMES,
    _RENDER,
    _EXPORT,
)

COMIC_LADDER: tuple[Rung, ...] = (
    _SETUP,
    _OUTLINE,
    _SCENE_GRAPH,
    _REFERENCES,
    _SCRIPT,
    _PANELS,
    _PAGE_ASSEMBLY,
    _EXPORT,
)


# Story Atom `target_phase` values as written BEFORE the renumber migration,
# keyed by job. A row is unmigrated if its number matches the old value for its
# job; `resolve_rung` accepts both so a deploy can precede the data migration
# and in-flight jobs stay routable either way.
#
# `frame_generation` is deliberately absent: it did not move, and 5 is its value
# in both schemes.
PRE_RENUMBER_PHASE: dict[str, int] = {
    "preproduction_build": 3,
    "reference_build": 4,
    "script_generation": 5,
}


def resolve_rung(job: str, phase: int | None = None, wire_scope: str = "") -> Rung | None:
    """The rung for a persisted job row, tolerating pre-migration numbers.

    Match on job first -- the job name is durable and the integer is not. The
    ``phase`` argument is only used to confirm the row is one we recognise, so a
    row carrying either the old or the new number resolves to the same rung.
    """
    rung = rung_by_job(job, wire_scope)
    if rung is None:
        return None
    if phase is None:
        return rung
    if phase == rung.phase or phase == PRE_RENUMBER_PHASE.get(rung.job):
        return rung
    # An unrecognised number is not this rung -- most likely a v5-era row, whose
    # numbers mean the stages in V5_LADDER_PHASE_NAMES.
    return None


def is_v5_era_phase(job: str, phase: int | None) -> bool:
    """Whether a row's number can only be read on the retiring v5 ladder."""
    if job == V5_ENTRY_JOB:
        return True
    return resolve_rung(job, phase) is None and phase is not None


def ladder_for(wire_scope: str) -> tuple[Rung, ...]:
    """The rungs one project will actually climb, for its scope.

    Scope differences are read from the Story Atom stage plan rather than
    restated here, so this cannot drift from what the vendor really runs.
    """
    scope = str(wire_scope or "").strip().lower()
    try:
        from pipeline.storyatom.adapter import scope_authors_pages

        if scope_authors_pages(scope):
            return COMIC_LADDER
    except Exception:  # noqa: BLE001 - an unreadable scope falls back to film
        pass
    return FILM_LADDER


def phase_names(wire_scope: str = "") -> dict[int, str]:
    """``{phase_number: label}`` for reporting, derived from the ladder.

    Where two rungs share a number today, the EARLIER rung wins, because that
    is the one a project is on first and the one whose label was wrong. Once the
    renumber lands no number is shared and this collapses to a plain mapping.
    """
    names: dict[int, str] = {}
    for rung in ladder_for(wire_scope):
        names.setdefault(rung.phase, rung.label)
    return names


def rung_by_key(key: str, wire_scope: str = "") -> Rung | None:
    for rung in ladder_for(wire_scope):
        if rung.key == key:
            return rung
    return None


def rung_by_job(job: str, wire_scope: str = "") -> Rung | None:
    wanted = str(job or "").strip()
    for rung in ladder_for(wire_scope):
        if rung.job and rung.job == wanted:
            return rung
    return None


def rung_for_running_status(status: str, wire_scope: str = "") -> Rung | None:
    """The rung whose job is in flight for a ``derive_storyatom_status`` value."""
    wanted = str(status or "").strip()
    for rung in ladder_for(wire_scope):
        if rung.job and rung.running_status == wanted:
            return rung
    return None


def job_and_phase_for_status(status: str, wire_scope: str = "") -> tuple[str, int] | None:
    """``(job, target_phase)`` for a running status, or ``None``.

    Replaces the hand-kept copy in ``web.sidecar_pipeline_gates``.
    """
    rung = rung_for_running_status(status, wire_scope)
    return (rung.job, rung.phase) if rung is not None else None


def jobs_for_phase(phase: int, wire_scope: str = "") -> tuple[str, ...]:
    """Every job targeting one phase number -- more than one while 5 is shared."""
    return tuple(
        rung.job for rung in ladder_for(wire_scope) if rung.job and rung.phase == phase
    )


def scheduled_phases(wire_scope: str = "") -> tuple[int, ...]:
    """Phase numbers this scope actually schedules, in ladder order.

    Deliberately NOT ``range(8)``: rung 2 is scheduled by nothing today, and
    advertising it is what makes a healthy project look like it skipped a step.
    """
    seen: list[int] = []
    for rung in ladder_for(wire_scope):
        if rung.job and rung.phase not in seen:
            seen.append(rung.phase)
    return tuple(seen)


def gate_order(wire_scope: str = "") -> tuple[str, ...]:
    """Gate approval keys in the order this scope reaches them."""
    gates: list[str] = []
    for rung in ladder_for(wire_scope):
        if rung.opens_after and rung.opens_after not in gates:
            gates.append(rung.opens_after)
    return tuple(gates)


def iter_ladders() -> Iterable[tuple[str, tuple[Rung, ...]]]:
    """Every declared ladder, for contract tests."""
    yield "film", FILM_LADDER
    yield "comic", COMIC_LADDER


__all__ = [
    "COMIC_LADDER",
    "FILM_LADDER",
    "PRE_RENUMBER_PHASE",
    "V5_ENTRY_JOB",
    "V5_LADDER_PHASE_NAMES",
    "is_v5_era_phase",
    "resolve_rung",
    "GATE_ENTITY",
    "GATE_OUTLINE",
    "GATE_REFERENCES",
    "GATE_SCRIPT",
    "GATE_TIMELINE",
    "GATE_VIDEO",
    "Rung",
    "gate_order",
    "iter_ladders",
    "job_and_phase_for_status",
    "jobs_for_phase",
    "ladder_for",
    "phase_names",
    "rung_by_job",
    "rung_by_key",
    "rung_for_running_status",
    "scheduled_phases",
]
