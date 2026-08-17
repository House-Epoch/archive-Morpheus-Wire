from __future__ import annotations

import os

import uvicorn

from core.service_ports import gateway_port
from web.gateway_app import app


def main() -> None:
    uvicorn.run(
        "web.gateway_app:app",
        host="0.0.0.0",
        port=gateway_port(),
        proxy_headers=True,
        forwarded_allow_ips="*",
        access_log=False,
    )


if __name__ == "__main__":
    main()
