from __future__ import annotations

import json
from pathlib import Path

from pipeline import project_cover as project_cover_module
from pipeline.project_cover import MIN_VALID_SIZE
from scripts import recover_project_covers as recovery


def _make_project(
    root: Path,
    name: str,
    *,
    cover_bytes: bytes | None = None,
    status: str | None = None,
) -> Path:
    project_dir = root / name
    (project_dir / "reports").mkdir(parents=True)
    (project_dir / "source_files").mkdir()
    (project_dir / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"projectName": name.replace("_", " ").title(), "mediaStyle": "live_clear"}),
        encoding="utf-8",
    )
    (project_dir / "project_manifest.json").write_text(
        json.dumps({"projectName": name.replace("_", " ").title(), "phases": {}}),
        encoding="utf-8",
    )
    if cover_bytes is not None:
        (project_dir / "reports" / "project_cover.png").write_bytes(cover_bytes)
    if status is not None:
        (project_dir / "reports" / "project_cover_meta.json").write_text(
            json.dumps({"generationStatus": status, "imagePath": "reports/project_cover.png"}),
            encoding="utf-8",
        )
    return project_dir


def test_classify_project_cover_states(tmp_path: Path) -> None:
    valid = b"x" * MIN_VALID_SIZE
    missing = _make_project(tmp_path, "missing_cover")
    tiny = _make_project(tmp_path, "tiny_cover", cover_bytes=b"x" * 10)
    generated = _make_project(tmp_path, "generated_cover", cover_bytes=valid, status="generated")
    fallback = _make_project(tmp_path, "fallback_cover", cover_bytes=valid, status="fallback")
    uploaded = _make_project(tmp_path, "uploaded_cover", cover_bytes=valid, status="uploaded")
    uploaded_broken = _make_project(
        tmp_path, "uploaded_broken", cover_bytes=b"x" * 10, status="uploaded"
    )

    assert recovery.classify_project_cover(missing) == recovery.COVER_STATE_MISSING
    assert recovery.classify_project_cover(tiny) == recovery.COVER_STATE_MISSING
    assert recovery.classify_project_cover(generated) == recovery.COVER_STATE_VALID
    assert recovery.classify_project_cover(fallback) == recovery.COVER_STATE_REFRESHABLE
    assert recovery.classify_project_cover(uploaded) == recovery.COVER_STATE_UPLOADED
    assert recovery.classify_project_cover(uploaded_broken) == recovery.COVER_STATE_MISSING


def test_plan_recovery_selects_missing_and_optionally_fallbacks(tmp_path: Path) -> None:
    valid = b"x" * MIN_VALID_SIZE
    missing = _make_project(tmp_path, "missing_cover")
    _make_project(tmp_path, "generated_cover", cover_bytes=valid, status="generated")
    fallback = _make_project(tmp_path, "fallback_cover", cover_bytes=valid, status="healed_fallback")
    _make_project(tmp_path, "uploaded_cover", cover_bytes=valid, status="uploaded")
    (tmp_path / "_template").mkdir()

    dirs = recovery.iter_project_dirs(tmp_path)
    assert [path.name for path in dirs] == [
        "fallback_cover",
        "generated_cover",
        "missing_cover",
        "uploaded_cover",
    ]

    plan = recovery.plan_recovery(dirs, refresh_fallbacks=False)
    assert plan == [(missing, recovery.COVER_STATE_MISSING)]

    plan = recovery.plan_recovery(dirs, refresh_fallbacks=True)
    assert plan == [
        (fallback, recovery.COVER_STATE_REFRESHABLE),
        (missing, recovery.COVER_STATE_MISSING),
    ]


def test_main_fallback_only_spawns_cover_without_llm(tmp_path: Path, monkeypatch) -> None:
    constructed: list[bool] = []

    class _RecordingClient:
        def __init__(self, *args, **kwargs) -> None:
            constructed.append(True)

    monkeypatch.setattr(project_cover_module, "SyncXAIClient", _RecordingClient)
    monkeypatch.setenv("MORPHEUSWIRE_PROJECTS_ROOT", str(tmp_path))
    monkeypatch.setenv("MORPHEUSWIRE_DOTENV_LOADED", "1")

    stamped: list[list[str]] = []

    async def fake_stamp(recovered: list[Path]) -> None:
        stamped.append([path.name for path in recovered])

    monkeypatch.setattr(recovery, "stamp_dashboard_rows", fake_stamp)

    missing = _make_project(tmp_path, "missing_cover")
    untouched = _make_project(
        tmp_path, "generated_cover", cover_bytes=b"x" * MIN_VALID_SIZE, status="generated"
    )
    untouched_cover = untouched / "reports" / "project_cover.png"
    untouched_mtime = untouched_cover.stat().st_mtime_ns

    assert recovery.main(["--fallback-only"]) == 0

    cover_path = missing / "reports" / "project_cover.png"
    assert cover_path.exists()
    assert cover_path.stat().st_size >= MIN_VALID_SIZE
    meta = json.loads(
        (missing / "reports" / "project_cover_meta.json").read_text(encoding="utf-8")
    )
    assert meta["generationStatus"] == "fallback"
    assert (missing / "reports" / "project_cover_summary.md").exists()
    manifest = json.loads((missing / "project_manifest.json").read_text(encoding="utf-8"))
    assert manifest["project"]["cover"]["imagePath"] == "reports/project_cover.png"
    assert not constructed
    assert untouched_cover.stat().st_mtime_ns == untouched_mtime
    assert stamped == [["missing_cover"]]


def test_main_dry_run_writes_nothing(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_PROJECTS_ROOT", str(tmp_path))
    monkeypatch.setenv("MORPHEUSWIRE_DOTENV_LOADED", "1")
    missing = _make_project(tmp_path, "missing_cover")

    assert recovery.main(["--dry-run"]) == 0
    assert not (missing / "reports" / "project_cover.png").exists()
    assert not (missing / "reports" / "project_cover_meta.json").exists()


def test_main_project_filter_rejects_unknown_names(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_PROJECTS_ROOT", str(tmp_path))
    monkeypatch.setenv("MORPHEUSWIRE_DOTENV_LOADED", "1")
    _make_project(tmp_path, "missing_cover")

    assert recovery.main(["--project", "does_not_exist", "--dry-run"]) == 1


async def test_stamp_dashboard_rows_patches_user_project_rows(
    tmp_path: Path, monkeypatch
) -> None:
    project_dir = _make_project(
        tmp_path, "recovered_cover", cover_bytes=b"x" * MIN_VALID_SIZE, status="fallback"
    )

    calls: list[tuple[str, dict]] = []

    class _FakePersistence:
        async def update_user_project_listing_fields(self, project_id: str, fields: dict) -> None:
            calls.append((project_id, fields))

    import persistence as persistence_module

    monkeypatch.setattr(
        persistence_module, "get_assets_persistence", lambda *a, **k: _FakePersistence()
    )

    await recovery.stamp_dashboard_rows([project_dir])

    assert len(calls) == 1
    project_id, fields = calls[0]
    assert project_id == "recovered_cover"
    assert fields["cover_image_url"].startswith("/bridge/projects/recovered_cover/cover?v=")
