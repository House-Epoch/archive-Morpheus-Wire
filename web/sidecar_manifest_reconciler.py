from __future__ import annotations

import asyncio
import json
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer


LogFn = Callable[[str, str], None]


def _noop_log(_module: str, _message: str) -> None:
    return None


class ManifestReconciler:
    """Single-writer pattern for project_manifest.json."""

    def __init__(self, project_dir: Path, *, log: LogFn | None = None) -> None:
        self.project_dir = project_dir
        self.manifest_path = project_dir / "project_manifest.json"
        self.queue_dir = project_dir / "dispatch" / "manifest_queue"
        self.dead_letters_dir = self.queue_dir / "dead_letters"
        self.queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.manifest: dict[str, Any] = {}
        self.observer: Observer | None = None
        self._writer_task: asyncio.Task | None = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self._log = log or _noop_log

    def load_manifest(self) -> None:
        if self.manifest_path.exists():
            self.manifest = json.loads(self.manifest_path.read_text())
            self._log("ManifestReconciler", f"Loaded manifest v{self.manifest.get('version', 0)}")
        else:
            self.manifest = {"version": 0, "frames": [], "cast": [], "locations": [], "props": [], "phases": {}}
            self._log("ManifestReconciler", "Initialized empty manifest")

    def start_watcher(self) -> None:
        self.queue_dir.mkdir(parents=True, exist_ok=True)
        self.dead_letters_dir.mkdir(parents=True, exist_ok=True)

        handler = _ManifestQueueHandler(self)
        self.observer = Observer()
        self.observer.schedule(handler, str(self.queue_dir), recursive=False)
        self.observer.daemon = True
        self.observer.start()
        self._log("ManifestReconciler", f"Watching {self.queue_dir}")

    async def start_writer(self) -> None:
        self.loop = asyncio.get_running_loop()
        self._writer_task = asyncio.create_task(self._writer_loop())

    async def stop(self) -> None:
        if self.observer:
            self.observer.stop()
            self.observer.join(timeout=3)
        if self._writer_task:
            self._writer_task.cancel()
            try:
                await self._writer_task
            except asyncio.CancelledError:
                pass

    def ingest_file(self, filepath: Path) -> None:
        if not filepath.suffix == ".json":
            return
        try:
            text = filepath.read_text()
            text = re.sub(r"^```\w*\n|\n```$", "", text.strip())
            data = json.loads(text)
        except (json.JSONDecodeError, Exception) as exc:
            self.dead_letters_dir.mkdir(parents=True, exist_ok=True)
            dest = self.dead_letters_dir / filepath.name
            filepath.rename(dest)
            self._log("ManifestReconciler", f"Bad file → dead_letters: {filepath.name} ({exc})")
            return

        try:
            if self.loop is not None:
                self.loop.call_soon_threadsafe(self.queue.put_nowait, data)
            else:
                self.queue.put_nowait(data)
        except asyncio.QueueFull:
            self._log("ManifestReconciler", f"Queue full, dropping {filepath.name}")
        filepath.unlink(missing_ok=True)
        self._log("ManifestReconciler", f"Queued update from {filepath.name}")

    async def _writer_loop(self) -> None:
        self._log("ManifestReconciler", "Writer loop started")
        while True:
            data = await self.queue.get()
            try:
                self._apply_updates(data)
                self.manifest["version"] = self.manifest.get("version", 0) + 1
                self._atomic_write()
                self._log("ManifestReconciler", f"Manifest updated to v{self.manifest['version']}")
            except Exception as exc:
                self._log("ManifestReconciler", f"Error applying update: {exc}")

    def _apply_updates(self, data: dict[str, Any]) -> None:
        for update in data.get("updates", []):
            target = update.get("target")
            set_dict = update.get("set", {})

            if target == "frame":
                self._merge_by_key("frames", "frameId", update.get("frameId"), set_dict)
            elif target == "cast":
                self._merge_by_key("cast", "castId", update.get("castId"), set_dict)
            elif target == "location":
                self._merge_by_key("locations", "locationId", update.get("locationId"), set_dict)
            elif target == "prop":
                self._merge_by_key("props", "propId", update.get("propId"), set_dict)
            elif target == "dialogue":
                self._update_dialogue(update.get("dialogueId"), set_dict)
            elif target == "phase":
                phases = self.manifest.setdefault("phases", {})
                phase_id = update.get("phaseId")
                phases.setdefault(phase_id, {}).update(set_dict)
            elif target == "project":
                self.manifest.update(set_dict)
            else:
                self._log("ManifestReconciler", f"Unknown target: {target}")

    def _merge_by_key(self, collection: str, key_field: str, key_value: str, set_dict: dict[str, Any]) -> None:
        items = self.manifest.setdefault(collection, [])
        for item in items:
            if item.get(key_field) == key_value:
                item.update(set_dict)
                return
        new_item = {key_field: key_value}
        new_item.update(set_dict)
        items.append(new_item)

    def _update_dialogue(self, dialogue_id: str, set_dict: dict[str, Any]) -> None:
        dialogue_path = self.project_dir / "dialogue.json"
        if dialogue_path.exists():
            dialogue_data = json.loads(dialogue_path.read_text())
        else:
            dialogue_data = {"dialogue": []}

        if isinstance(dialogue_data, dict):
            lines = dialogue_data.setdefault("dialogue", [])
        elif isinstance(dialogue_data, list):
            lines = dialogue_data
            dialogue_data = {"dialogue": lines}
        else:
            lines = []
            dialogue_data = {"dialogue": lines}

        for item in lines:
            if item.get("dialogueId") == dialogue_id:
                item.update(set_dict)
                break
        else:
            new_item = {"dialogueId": dialogue_id}
            new_item.update(set_dict)
            lines.append(new_item)

        tmp = dialogue_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(dialogue_data, indent=2))
        os.replace(tmp, dialogue_path)

    def _atomic_write(self) -> None:
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.manifest_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.manifest, indent=2))
        os.replace(tmp, self.manifest_path)


class _ManifestQueueHandler(FileSystemEventHandler):
    def __init__(self, reconciler: ManifestReconciler) -> None:
        self.reconciler = reconciler

    def on_created(self, event) -> None:  # type: ignore[override]
        if event.is_directory:
            return
        self.reconciler.ingest_file(Path(event.src_path))
