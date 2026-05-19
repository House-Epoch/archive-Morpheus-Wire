from __future__ import annotations

import json
from pathlib import Path

from web.sidecar_manifest_reconciler import ManifestReconciler


def test_manifest_reconciler_ingests_json_updates_and_writes_manifest(tmp_path: Path) -> None:
    logs: list[tuple[str, str]] = []
    reconciler = ManifestReconciler(tmp_path, log=lambda module, message: logs.append((module, message)))
    reconciler.load_manifest()

    update_path = tmp_path / "dispatch" / "manifest_queue" / "update.json"
    update_path.parent.mkdir(parents=True)
    update_path.write_text(
        """```json
{"updates":[{"target":"frame","frameId":"f_001","set":{"prompt":"Frame prompt"}}]}
```""",
        encoding="utf-8",
    )

    reconciler.ingest_file(update_path)
    data = reconciler.queue.get_nowait()
    reconciler._apply_updates(data)
    reconciler.manifest["version"] = reconciler.manifest.get("version", 0) + 1
    reconciler._atomic_write()

    manifest = json.loads((tmp_path / "project_manifest.json").read_text(encoding="utf-8"))
    assert manifest["version"] == 1
    assert manifest["frames"] == [{"frameId": "f_001", "prompt": "Frame prompt"}]
    assert not update_path.exists()
    assert ("ManifestReconciler", "Queued update from update.json") in logs


def test_manifest_reconciler_moves_bad_json_to_dead_letters(tmp_path: Path) -> None:
    reconciler = ManifestReconciler(tmp_path)
    update_path = tmp_path / "dispatch" / "manifest_queue" / "bad.json"
    update_path.parent.mkdir(parents=True)
    update_path.write_text("{bad", encoding="utf-8")

    reconciler.ingest_file(update_path)

    assert not update_path.exists()
    assert (update_path.parent / "dead_letters" / "bad.json").read_text(encoding="utf-8") == "{bad"
