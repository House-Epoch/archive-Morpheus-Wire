"""The pipeline ladder is one declaration, and it is contiguous.

The schedule used to live in four hand-kept copies that disagreed:
``pipeline.orchestrator.PHASE_NAMES``, ``web.sidecar_chat_context.PHASE_NAMES``,
``web.workspace_phase_status._PIPELINE_BLOCKED_PHASE_LABELS`` and the status ->
(job, phase) map in ``web.sidecar_pipeline_gates``. Two defects followed:

* rung 2 was scheduled by nothing, because Story Atom absorbed the v5 writer
  stage -- a hole that reads to a user as a skipped phase;
* rung 5 was double-booked by script_generation and frame_generation, so any
  label derived from the number described the wrong stage while Script Authoring
  ran (live `Brandon`, 2026-08-17).

These tests assert the shape those copies could not: contiguous rungs, one job
per number, gates in order, and a compat map that covers exactly the jobs the
renumber migration moves.
"""

from __future__ import annotations

import pytest

from pipeline.phase_schedule import (
    COMIC_LADDER,
    FILM_LADDER,
    PRE_RENUMBER_PHASE,
    V5_ENTRY_JOB,
    V5_LADDER_PHASE_NAMES,
    gate_order,
    is_v5_era_phase,
    iter_ladders,
    job_and_phase_for_status,
    jobs_for_phase,
    ladder_for,
    phase_names,
    resolve_rung,
    scheduled_phases,
)


@pytest.mark.parametrize("scope", ["film", "short_story", "comic", "trailer"])
def test_every_scheduled_phase_is_contiguous(scope: str) -> None:
    """No holes. A gap is exactly what a user reads as a skipped phase."""
    phases = sorted(scheduled_phases(scope))
    assert phases, f"{scope} schedules nothing"
    assert phases == list(range(phases[0], phases[-1] + 1)), (
        f"{scope} ladder has a hole: {phases}"
    )


@pytest.mark.parametrize("scope", ["film", "short_story", "comic", "trailer"])
def test_no_phase_number_carries_two_jobs(scope: str) -> None:
    """The rung-5 collision: script and frames shared a number and a label."""
    for phase in scheduled_phases(scope):
        jobs = jobs_for_phase(phase, scope)
        assert len(jobs) == 1, f"{scope} phase {phase} is shared by {jobs}"


@pytest.mark.parametrize("name,ladder", list(iter_ladders()))
def test_each_rung_has_a_distinct_key_and_number(name: str, ladder) -> None:
    jobbed = [rung for rung in ladder if rung.job]
    assert len({rung.key for rung in jobbed}) == len(jobbed), f"{name}: duplicate keys"
    assert len({rung.phase for rung in jobbed}) == len(jobbed), f"{name}: duplicate phases"


@pytest.mark.parametrize("scope", ["film", "comic"])
def test_gates_appear_once_each_in_ladder_order(scope: str) -> None:
    gates = gate_order(scope)
    assert gates == ("outline", "entity", "references", "script", "timeline", "video")
    assert len(set(gates)) == len(gates)


def test_script_authoring_has_its_own_rung_and_label() -> None:
    """The Brandon symptom: Script Authoring ran under the frames label."""
    names = phase_names("film")
    assert names[4] == "Script Authoring"
    assert names[5] == "Story Atom Frame Images"
    assert jobs_for_phase(4, "film") == ("script_generation",)
    assert jobs_for_phase(5, "film") == ("frame_generation",)


def test_comic_advertises_its_own_stages() -> None:
    """A comic renders no film; it must not advertise 'Film Render'."""
    names = phase_names("comic")
    assert names[5] == "Panel Authoring"
    assert names[6] == "Page Assembly"
    assert phase_names("film")[6] == "Film Render"


def test_status_to_job_and_phase_matches_the_ladder() -> None:
    """Replaces the hand-kept map in web/sidecar_pipeline_gates."""
    assert job_and_phase_for_status("generating_references", "film") == ("reference_build", 3)
    assert job_and_phase_for_status("generating_script", "film") == ("script_generation", 4)
    assert job_and_phase_for_status("generating_frames", "film") == ("frame_generation", 5)
    assert job_and_phase_for_status("generating_video", "film") == ("video_generation", 6)
    assert job_and_phase_for_status("generating_export", "film") == ("export", 7)
    assert job_and_phase_for_status("not_a_status", "film") is None


# ── migration compatibility ────────────────────────────────────────────────


def test_compat_map_covers_exactly_the_jobs_that_move() -> None:
    """Drift here means a deploy strands in-flight rows on one side or the other."""
    moved = {
        rung.job: rung.phase
        for rung in FILM_LADDER
        if rung.job and PRE_RENUMBER_PHASE.get(rung.job) is not None
    }
    assert set(moved) == set(PRE_RENUMBER_PHASE)
    for job, new_phase in moved.items():
        assert PRE_RENUMBER_PHASE[job] != new_phase, f"{job} is listed but did not move"
    # frame_generation kept its number, so listing it would be a lie.
    assert "frame_generation" not in PRE_RENUMBER_PHASE


@pytest.mark.parametrize(
    "job,old,new",
    [("preproduction_build", 3, 2), ("reference_build", 4, 3), ("script_generation", 5, 4)],
)
def test_rows_resolve_before_and_after_the_migration(job: str, old: int, new: int) -> None:
    """The deploy precedes the data migration, so both numbers must route."""
    before = resolve_rung(job, old)
    after = resolve_rung(job, new)
    assert before is not None and after is not None
    assert before.key == after.key


def test_v5_rows_are_not_claimed_by_the_story_atom_ladder() -> None:
    """72 dormant v5 projects keep their own numbering until that code is deleted."""
    assert is_v5_era_phase(V5_ENTRY_JOB, 1) is True
    assert V5_LADDER_PHASE_NAMES[2] == "Spatial Scene Plan"
    assert V5_LADDER_PHASE_NAMES[3] == "Spatial Scene Graph"
    # The v5 ladder named 5 for frames and had a real writer stage at 2; the
    # Story Atom ladder puts script at 4. They are different ladders.
    assert V5_LADDER_PHASE_NAMES[5] == "Story Atom Frame Images"
    assert phase_names("film")[4] == "Script Authoring"


def test_unknown_job_resolves_to_nothing() -> None:
    assert resolve_rung("no_such_job", 3) is None
    assert ladder_for("film") is FILM_LADDER
    assert ladder_for("comic") is COMIC_LADDER
