from __future__ import annotations

import web.gateway
import web_gateway


def test_web_gateway_entrypoint_reexports_fastapi_app() -> None:
    assert web.gateway.app is web_gateway.app
