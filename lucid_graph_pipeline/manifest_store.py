#!/usr/bin/env python3
"""Shared manifest read/write and queue reconciliation helpers."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Callable


LogFn = Callable[[str], None]


def _manifest_path(project_dir: Path) -> Path:
    return project_dir / "project_manifest.json"


def read_project_manifest(project_dir: Path) -> dict:
    return json.loads(_manifest_path(project_dir).read_text(encoding="utf-8"))


def write_project_manifest(project_dir: Path, manifest: dict) -> None:
    _manifest_path(project_dir).write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def _merge_by_key(
    manifest: dict,
    collection: str,
    key_field: str,
    key_value: str | None,
    set_dict: dict,
) -> None:
    items = manifest.setdefault(collection, [])
    for item in items:
        if item.get(key_field) == key_value:
            item.update(set_dict)
            return
    new_item = {key_field: key_value}
    new_item.update(set_dict)
    items.append(new_item)


def flush_manifest_queue(
    project_dir: Path,
    log_warn: LogFn | None = None,
    log_ok: LogFn | None = None,
) -> int:
    """Apply queued manifest micro-updates directly to project_manifest.json."""
    queue_dir = project_dir / "dispatch" / "manifest_queue"
    dead_dir = queue_dir / "dead_letters"
    dead_dir.mkdir(parents=True, exist_ok=True)

    queue_files = sorted(queue_dir.glob("*.json")) if queue_dir.exists() else []
    if not queue_files:
        return 0

    manifest = read_project_manifest(project_dir)
    total_updates = 0
    processed_files = 0

    for queue_file in queue_files:
        try:
            text = queue_file.read_text(encoding="utf-8")
            text = re.sub(r"^```\w*\n|\n```$", "", text.strip())
            data = json.loads(text)
        except (json.JSONDecodeError, OSError) as exc:
            if log_warn:
                log_warn(f"Bad queue file -> dead_letters: {queue_file.name} ({exc})")
            queue_file.replace(dead_dir / queue_file.name)
            continue

        updates = data.get("updates", [])
        if not updates:
            queue_file.replace(dead_dir / queue_file.name)
            continue

        processed_files += 1
        for update in updates:
            target = update.get("target")
            set_dict = update.get("set", {})

            if target == "frame":
                _merge_by_key(manifest, "frames", "frameId", update.get("frameId"), set_dict)
            elif target == "cast":
                _merge_by_key(manifest, "cast", "castId", update.get("castId"), set_dict)
            elif target == "location":
                _merge_by_key(manifest, "locations", "locationId", update.get("locationId"), set_dict)
            elif target == "prop":
                _merge_by_key(manifest, "props", "propId", update.get("propId"), set_dict)
            elif target == "project":
                manifest.update(set_dict)
            total_updates += 1

        queue_file.unlink(missing_ok=True)

    if total_updates > 0:
        manifest["version"] = manifest.get("version", 0) + 1
        write_project_manifest(project_dir, manifest)
        if log_ok:
            log_ok(
                f"Flushed manifest queue: {total_updates} updates from {processed_files} file(s)"
            )

    return total_updates
