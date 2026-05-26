from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path

EnsureRuntimeBackend = Callable[..., Awaitable[int]]

_ensure_runtime_backend: EnsureRuntimeBackend | None = None


def install_runtime_backend_resolver(resolver: EnsureRuntimeBackend) -> None:
    global _ensure_runtime_backend
    _ensure_runtime_backend = resolver


async def resolve_sidecar_url(project_id: str, project_dir: Path) -> str:
    if _ensure_runtime_backend is None:
        raise RuntimeError("runtime backend resolver unavailable")
    port = await _ensure_runtime_backend(project_id, project_dir)
    return f"http://127.0.0.1:{port}"
