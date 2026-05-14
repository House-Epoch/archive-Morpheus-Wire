from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from web.sidecar_state_runtime import SidecarStateRuntime


class FakeGraphSnapshotsPersistence:
    def __init__(self) -> None:
        self.snapshots: list[tuple[Path, str]] = []

    async def upsert_graph_snapshot(self, project_dir: Path, *, reason: str) -> None:
        self.snapshots.append((project_dir, reason))


def _runtime(tmp_path: Path, synced: list[tuple[Path, str | Path]] | None = None) -> SidecarStateRuntime:
    async def sync_project_asset_if_needed(project_dir: Path, rel_path: str | Path) -> None:
        if synced is not None:
            synced.append((project_dir, rel_path))

    def load_json(path: Path, fallback: Any) -> Any:
        if not path.exists():
            return fallback
        import json

        return json.loads(path.read_text(encoding="utf-8"))

    persistence = FakeGraphSnapshotsPersistence()
    return SidecarStateRuntime(
        project_dir=lambda: tmp_path,
        load_json=load_json,
        sync_project_asset_if_needed=sync_project_asset_if_needed,
        get_graph_snapshots_persistence=lambda _client: persistence,
        get_http_client=lambda: None,
        log_exception=lambda *_args, **_kwargs: None,
    )


def test_state_runtime_delegates_chat_and_workspace_state(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)

    runtime.save_conversation_history("conv_1", [{"role": "user", "content": "hello"}])
    runtime.save_workspace_state_file({"approvals": {"timeline": True}})

    assert runtime.load_conversation_history("conv_1") == [{"role": "user", "content": "hello"}]
    assert runtime.conversation_preview([{"role": "user", "content": "hello world"}]) == "hello world"
    assert runtime.workspace_state()["approvals"] == {"timeline": True}
    assert runtime.chat_focus_path() == tmp_path / "logs" / "ui_chat_focus.json"


@pytest.mark.asyncio
async def test_state_runtime_syncs_changed_coordination_files(tmp_path: Path) -> None:
    synced: list[tuple[Path, str | Path]] = []
    runtime = _runtime(tmp_path, synced)
    state_path = tmp_path / "logs" / "ui_workspace_state.json"
    state_path.parent.mkdir(parents=True)

    before = runtime.coordination_file_signature(tmp_path)
    runtime.save_workspace_state_file({"pipelineInvalidations": {"phase_5": True}})
    await runtime.sync_changed_chat_coordination_files(tmp_path, before)

    assert synced == [(tmp_path, "logs/ui_workspace_state.json")]
