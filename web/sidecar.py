"""Runtime sidecar FastAPI entrypoint.

The implementation currently lives in ``server.py`` while route groups are
split into dedicated modules.
"""

from __future__ import annotations

from server import app

__all__ = ["app"]
