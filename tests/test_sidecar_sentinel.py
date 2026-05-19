from __future__ import annotations

from pathlib import Path

from web.sidecar_sentinel import Sentinel, _SentinelHandler


def test_sentinel_declares_expected_watch_directories() -> None:
    assert "dispatch/flags" in Sentinel.WATCH_SUBDIRS
    assert Sentinel.TAG_SUBDIRS["assets/active/mood"] == "mood"


def test_sentinel_handler_logs_and_notifies_nonempty_files(tmp_path: Path) -> None:
    logs: list[tuple[str, str]] = []
    notified: list[Path] = []
    handler = _SentinelHandler(
        log=lambda module, message: logs.append((module, message)),
        notify_project_asset_event=notified.append,
    )
    target = tmp_path / "frames" / "composed" / "f_001.png"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"image")

    handler._handle_path(target)

    assert notified == [target]
    assert logs == [("Sentinel", f"New file: {target}")]


def test_sentinel_handler_ignores_empty_and_temp_files(tmp_path: Path) -> None:
    notified: list[Path] = []
    handler = _SentinelHandler(notify_project_asset_event=notified.append)
    empty = tmp_path / "empty.png"
    temp = tmp_path / "image.tmp"
    empty.write_bytes(b"")
    temp.write_bytes(b"image")

    handler._handle_path(empty)
    handler._handle_path(temp)

    assert notified == []
