from __future__ import annotations

import asyncio
import importlib
import json
import socket
import sys
from pathlib import Path


def _load_worker(monkeypatch):
    sys.modules.pop("workers.supabase_pipeline_worker", None)
    import workers.supabase_pipeline_worker as worker

    return importlib.reload(worker)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return int(sock.getsockname()[1])


def test_worker_health_server_serves_json(monkeypatch) -> None:
    port = _free_port()
    monkeypatch.setenv("SCREENWIRE_WORKER_HEALTH_ENABLED", "1")
    monkeypatch.setenv("SCREENWIRE_WORKER_HEALTH_HOST", "127.0.0.1")
    monkeypatch.setenv("SCREENWIRE_WORKER_HEALTH_PORT", str(port))
    worker = _load_worker(monkeypatch)

    async def _exercise() -> str:
        server = await worker._start_worker_health_server()
        assert server is not None
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            writer.write(b"GET /health HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
            await writer.drain()
            response = await reader.read()
            writer.close()
            await writer.wait_closed()
        finally:
            server.close()
            await server.wait_closed()
        return response.decode("utf-8", errors="ignore")

    response = asyncio.run(_exercise())

    assert "200 OK" in response
    assert '"mode":"worker"' in response
    assert '"status":"ok"' in response


def test_project_manifest_progress_treats_missing_clips_as_incomplete_phase_five(monkeypatch, tmp_path: Path) -> None:
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Worker Progress",
                "phases": {f"phase_{idx}": {"status": "complete"} for idx in range(6)},
                "frames": [{"frameId": "f_001", "generatedImagePath": "frames/composed/f_001_gen.png"}],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    image_path = tmp_path / "frames" / "composed" / "f_001_gen.png"
    image_path.parent.mkdir(parents=True, exist_ok=True)
    image_path.write_bytes(b"png")

    worker = _load_worker(monkeypatch)

    active_phase, progress, message = worker._project_manifest_progress(tmp_path, 5)

    assert active_phase == 5
    assert progress == 80
    assert message == "Generating approved video clips (0/1 complete)..."
