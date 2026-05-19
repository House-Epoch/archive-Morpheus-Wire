"""Runtime sidecar FastAPI entrypoint.

The implementation currently lives in ``web.sidecar_app`` while route groups
are split into dedicated modules.
"""

from __future__ import annotations

from web.sidecar_app import app

__all__ = ["app"]
