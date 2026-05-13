from __future__ import annotations

import os

import uvicorn

from web_gateway import app


def main() -> None:
    uvicorn.run(
        "web.gateway:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
        proxy_headers=True,
        forwarded_allow_ips="*",
        access_log=False,
    )


if __name__ == "__main__":
    main()
