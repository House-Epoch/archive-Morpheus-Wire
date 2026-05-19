from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from media.paths import (
    cast_composites_dir,
    frame_composed_dir,
    location_primary_dir,
    prop_generated_dir,
    video_clips_dir,
)


LogFn = Callable[[str, str], None]
NotifyFn = Callable[[Path], None]


def _noop_log(_module: str, _message: str) -> None:
    return None


def _noop_notify(_path: Path) -> None:
    return None


class Sentinel:
    """Watches key project directories and logs file creation events."""

    WATCH_SUBDIRS = [video_clips_dir(), frame_composed_dir(), "audio/dialogue", "dispatch/flags"]
    TAG_SUBDIRS = {
        cast_composites_dir(): "cast",
        location_primary_dir(): "location",
        prop_generated_dir(): "prop",
        "assets/active/mood": "mood",
    }

    def __init__(
        self,
        project_dir: Path,
        *,
        log: LogFn | None = None,
        notify_project_asset_event: NotifyFn | None = None,
    ) -> None:
        self.project_dir = project_dir
        self.observer: Observer | None = None
        self._log = log or _noop_log
        self._notify_project_asset_event = notify_project_asset_event or _noop_notify

    def start(self) -> None:
        handler = _SentinelHandler(
            log=self._log,
            notify_project_asset_event=self._notify_project_asset_event,
        )
        self.observer = Observer()
        for subdir in self.WATCH_SUBDIRS:
            watch_path = self.project_dir / subdir
            watch_path.mkdir(parents=True, exist_ok=True)
            self.observer.schedule(handler, str(watch_path), recursive=False)
            self._log("Sentinel", f"Watching {watch_path}")

        for subdir, entity_type in self.TAG_SUBDIRS.items():
            watch_path = self.project_dir / subdir
            watch_path.mkdir(parents=True, exist_ok=True)
            tag_handler = _ImageTagHandler(
                entity_type,
                self.project_dir,
                log=self._log,
                notify_project_asset_event=self._notify_project_asset_event,
            )
            self.observer.schedule(tag_handler, str(watch_path), recursive=False)
            self._log("Sentinel", f"Auto-tag watching: {watch_path}")

        self.observer.daemon = True
        self.observer.start()

    def stop(self) -> None:
        if self.observer:
            self.observer.stop()
            self.observer.join(timeout=3)


class _SentinelHandler(FileSystemEventHandler):
    def __init__(self, *, log: LogFn | None = None, notify_project_asset_event: NotifyFn | None = None) -> None:
        self._log = log or _noop_log
        self._notify_project_asset_event = notify_project_asset_event or _noop_notify

    def _handle_path(self, path: Path) -> None:
        if path.suffix == ".tmp":
            return
        try:
            if path.stat().st_size == 0:
                return
        except OSError:
            return
        self._log("Sentinel", f"New file: {path}")
        self._notify_project_asset_event(path)

    def on_created(self, event) -> None:  # type: ignore[override]
        if event.is_directory:
            return
        self._handle_path(Path(event.src_path))

    def on_moved(self, event) -> None:  # type: ignore[override]
        if event.is_directory:
            return
        self._handle_path(Path(event.dest_path))


class _ImageTagHandler(FileSystemEventHandler):
    """Auto-tags images with entity names when they appear in watched directories."""

    def __init__(
        self,
        entity_type: str,
        project_dir: Path,
        *,
        log: LogFn | None = None,
        notify_project_asset_event: NotifyFn | None = None,
    ) -> None:
        self.entity_type = entity_type
        self.project_dir = project_dir
        self._log = log or _noop_log
        self._notify_project_asset_event = notify_project_asset_event or _noop_notify

    def _handle_path(self, path: Path) -> None:
        if path.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            return
        if path.suffix == ".tmp":
            return
        time.sleep(0.5)
        try:
            if not path.exists() or path.stat().st_size == 0:
                return
        except OSError:
            return
        try:
            from media.image_tagger import resolve_label, tag_image

            label = resolve_label(path, self.entity_type, self.project_dir)
            tag_image(path, label, self.project_dir)
        except Exception as exc:
            self._log("ImageTagger", f"Failed to tag {path.name}: {exc}")
        self._notify_project_asset_event(path)

    def on_created(self, event) -> None:  # type: ignore[override]
        if event.is_directory:
            return
        self._handle_path(Path(event.src_path))

    def on_moved(self, event) -> None:  # type: ignore[override]
        if event.is_directory:
            return
        self._handle_path(Path(event.dest_path))
