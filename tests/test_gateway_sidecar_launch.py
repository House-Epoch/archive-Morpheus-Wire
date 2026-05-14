from __future__ import annotations

import sys

import web.gateway_app as web_gateway


def test_sidecar_launch_command_uses_module_entrypoint(monkeypatch) -> None:
    monkeypatch.setattr(web_gateway, "SIDECAR_APP_MODULE", "web.sidecar:app")

    assert web_gateway.sidecar_launch_command(4567) == [
        sys.executable,
        "-m",
        "uvicorn",
        "web.sidecar:app",
        "--host",
        "127.0.0.1",
        "--port",
        "4567",
    ]
