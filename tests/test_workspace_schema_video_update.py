from __future__ import annotations

from pathlib import Path


def test_video_update_banner_keeps_workspace_fields_authoritative(monkeypatch, tmp_path: Path) -> None:
    import pipeline.storyatom.video_plan_migration as migration
    from web.workspace_schema import detect_schema_staleness

    monkeypatch.setattr(
        migration,
        "video_plan_update_status",
        lambda _root: {
            "available": True,
            "inProgress": False,
            "stale": False,
            "kind": "producer_kind",
            "summary": "",
            "rebill": False,
            "existingVideoCount": 3,
        },
    )

    status = detect_schema_staleness(tmp_path)

    assert status["stale"] is True
    assert status["kind"] == "video_plan_update"
    assert status["rebill"] is True
    assert status["destructiveMediaRegeneration"] is True
    assert "regenerate every existing clip" in status["summary"]


def test_armed_video_update_preserves_server_retry_signal_without_banner(monkeypatch, tmp_path: Path) -> None:
    import pipeline.storyatom.video_plan_migration as migration
    from web.workspace_schema import detect_schema_staleness

    monkeypatch.setattr(
        migration,
        "video_plan_update_status",
        lambda _root: {
            "available": False,
            "inProgress": True,
            "contract": "clip-local-v2",
            "existingVideoCount": 4,
        },
    )

    status = detect_schema_staleness(tmp_path)

    assert status["stale"] is False
    assert status["kind"] == "video_plan_update"
    assert status["inProgress"] is True
    assert status["existingVideoCount"] == 4
