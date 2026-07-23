"""Public in-process directional provider.

The geometry kernel is packaged under :mod:`pipeline.spatial.native3d` and is
called directly. This module deliberately contains no Node launcher, sidecar,
socket, or external checkout discovery path.
"""

from __future__ import annotations

import os
from typing import Any, Optional


class DirectionalEngineError(RuntimeError):
    """Raised when the packaged native geometry kernel cannot be loaded."""


class DirectionalProvider:
    """Compatibility facade over the authoritative native3d kernel.

    ``node_bin`` and ``timeout`` remain accepted only to keep older dependency
    injection call sites source-compatible; neither can launch a process.
    """

    backend = "native3d"

    def __init__(self, node_bin: Optional[str] = None, timeout: float = 60.0) -> None:
        del node_bin, timeout
        try:
            from pipeline.spatial.native3d import engine as native_engine
        except Exception as exc:  # noqa: BLE001
            raise DirectionalEngineError(
                f"native directional kernel unavailable: {type(exc).__name__}: {exc}"
            ) from exc
        self._engine = native_engine

    def solve_frame(
        self,
        env: dict[str, Any],
        entities: list[dict[str, Any]],
        camera: dict[str, Any],
    ) -> dict[str, Any]:
        return self._engine.solve_frame(env or {}, entities or [], camera or {})

    def build_location(self, env: dict[str, Any]) -> dict[str, Any]:
        return self._engine.build_location(env or {})

    def render_svg(
        self,
        env: dict[str, Any],
        entities: list[dict[str, Any]],
        camera: dict[str, Any],
        solve: Optional[dict[str, Any]] = None,
        opts: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        return self._engine.render_svg(
            env or {},
            entities or [],
            camera or {},
            solve=solve,
            opts=opts or {},
        )

    def render_capture(
        self,
        env: dict[str, Any],
        entities: list[dict[str, Any]],
        camera: dict[str, Any],
        out_path: str | os.PathLike[str],
        solve: Optional[dict[str, Any]] = None,
        opts: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        return self._engine.render_capture(
            env or {},
            entities or [],
            camera or {},
            out_path=str(out_path),
            solve=solve,
            opts=opts or {},
        )

    def ping(self) -> dict[str, Any]:
        result = dict(self._engine.ping())
        result.update(
            {
                "backend": self.backend,
                "in_process": True,
                "packaged": True,
            }
        )
        return result


class DirectionalSidecar(DirectionalProvider):
    """No-process context-manager alias retained for older callers."""

    def start(self) -> "DirectionalSidecar":
        return self

    def stop(self) -> None:
        return None

    def __enter__(self) -> "DirectionalSidecar":
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.stop()


def to_frame_cast_fields(solved_entity: dict[str, Any]) -> dict[str, Any]:
    """Project one native solve entity onto active ``FrameCastVisible`` fields."""
    return {
        "position": solved_entity.get("screen_position", ""),
        "depth": solved_entity.get("depth", ""),
        "head_facing": solved_entity.get("head_facing", ""),
        "body_facing": solved_entity.get("body_facing", ""),
        "eye_direction": solved_entity.get("eye_direction", ""),
    }


_DEFAULT: Optional[DirectionalProvider] = None


def get_provider() -> DirectionalProvider:
    """Return the process-wide packaged provider, initialized lazily."""
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = DirectionalProvider()
    return _DEFAULT


__all__ = [
    "DirectionalEngineError",
    "DirectionalProvider",
    "DirectionalSidecar",
    "get_provider",
    "to_frame_cast_fields",
]
