from __future__ import annotations


def test_sidecar_entrypoint_reexports_server_app() -> None:
    import web.sidecar_app as server
    from web import sidecar

    assert sidecar.app is server.app
    assert sidecar.__all__ == ["app"]
