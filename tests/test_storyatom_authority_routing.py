from __future__ import annotations

from pathlib import Path

from web import sidecar_pipeline_gates as gates


def test_story_atom_next_operation_ignores_legacy_blocked_manifest(
    tmp_path: Path, monkeypatch
) -> None:
    """A stale legacy phase row cannot veto Story Atom authored progression."""
    from pipeline.storyatom import agent_edit, progression
    from web import workspace_progress_storyatom

    monkeypatch.setattr(gates, "submitted_outline_source_ready", lambda _project: False)
    monkeypatch.setattr(agent_edit, "is_story_atom_project", lambda _project: True)
    monkeypatch.setattr(
        progression,
        "next_pipeline_job",
        lambda _project, _approvals: ("script_generation", 5),
    )
    monkeypatch.setattr(
        workspace_progress_storyatom,
        "derive_storyatom_status",
        lambda _project, _approvals: ("generating_script", 62),
    )

    manifest = {"phases": {"phase_5": {"status": "blocked"}}}
    assert gates.next_pipeline_target(
        tmp_path,
        manifest,
        {},
        phase_complete=lambda _manifest, _phase: False,
    ) == ("script_generation", 5)


def test_non_story_atom_project_keeps_legacy_manifest_block(
    tmp_path: Path, monkeypatch
) -> None:
    """The cutover does not silently reinterpret a legacy project."""
    from pipeline.storyatom import agent_edit
    from web import workspace_progress_storyatom

    monkeypatch.setattr(gates, "submitted_outline_source_ready", lambda _project: False)
    monkeypatch.setattr(agent_edit, "is_story_atom_project", lambda _project: False)
    monkeypatch.setattr(
        workspace_progress_storyatom,
        "derive_storyatom_status",
        lambda _project, _approvals: None,
    )

    manifest = {"phases": {"phase_2": {"status": "blocked"}}}
    assert gates.next_pipeline_target(
        tmp_path,
        manifest,
        {},
        phase_complete=lambda _manifest, _phase: False,
    ) is None
