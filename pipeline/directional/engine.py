"""Python adapter for the deterministic directional engine.

The geometry + renderer live in Node (`pipeline/directional/js/`); this module
is the pipeline-facing client. It speaks JSON to `provider.js` either one-shot
(a fresh `node` subprocess per request — simple, used in tests) or through a
persistent sidecar (`DirectionalSidecar` — amortizes Node startup over a
per-frame solve loop).

Engine output already uses the pipeline's controlled vocabularies
(SCREEN_POS_VOCAB / FACING_VOCAB / EYE_DIR_VOCAB / CAM_DIRECTION_VOCAB), so the
only mapping this layer does is project a solved entity onto the active
`FrameCastVisible` field names — see `to_frame_cast_fields`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any, Optional

_JS_DIR = Path(__file__).resolve().parent / "js"
_PROVIDER = _JS_DIR / "provider.js"


class DirectionalEngineError(RuntimeError):
    """Raised when the Node provider fails or is unavailable."""


def _node_bin() -> str:
    node = os.environ.get("MORPHWIRE_NODE_BIN") or shutil.which("node")
    if not node:
        raise DirectionalEngineError(
            "node executable not found on PATH (set MORPHWIRE_NODE_BIN to override)."
        )
    return node


# ---------------------------------------------------------------------------
# One-shot provider.
# ---------------------------------------------------------------------------
class DirectionalProvider:
    """Thin client that runs `provider.js` once per request."""

    def __init__(self, node_bin: Optional[str] = None, timeout: float = 60.0) -> None:
        self._node = node_bin or _node_bin()
        self._timeout = timeout
        if not _PROVIDER.exists():
            raise DirectionalEngineError(f"directional provider not found: {_PROVIDER}")

    def _call(self, request: dict[str, Any]) -> dict[str, Any]:
        try:
            proc = subprocess.run(
                [self._node, str(_PROVIDER)],
                input=json.dumps(request),
                capture_output=True,
                text=True,
                timeout=self._timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise DirectionalEngineError(f"directional provider timed out: {exc}") from exc
        if not proc.stdout.strip():
            raise DirectionalEngineError(
                f"directional provider produced no output (exit {proc.returncode}): "
                f"{proc.stderr.strip()[:500]}"
            )
        try:
            payload = json.loads(proc.stdout.strip().splitlines()[-1])
        except json.JSONDecodeError as exc:
            raise DirectionalEngineError(
                f"directional provider returned invalid JSON: {exc}; raw={proc.stdout[:500]!r}"
            ) from exc
        if not payload.get("ok"):
            raise DirectionalEngineError(
                f"directional provider error: {payload.get('error')} "
                f"(code={payload.get('code')})"
            )
        return payload["result"]

    # -- public ops --------------------------------------------------------
    def solve_frame(
        self, env: dict[str, Any], entities: list[dict[str, Any]], camera: dict[str, Any]
    ) -> dict[str, Any]:
        return self._call({"op": "solve_frame", "env": env, "entities": entities, "camera": camera})

    def build_location(self, env: dict[str, Any]) -> dict[str, Any]:
        return self._call({"op": "build_location", "env": env})

    def render_svg(
        self,
        env: dict[str, Any],
        entities: list[dict[str, Any]],
        camera: dict[str, Any],
        solve: Optional[dict[str, Any]] = None,
        opts: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        req: dict[str, Any] = {"op": "render_svg", "env": env, "entities": entities, "camera": camera}
        if solve is not None:
            req["solve"] = solve
        if opts:
            req["opts"] = opts
        return self._call(req)

    def render_capture(
        self,
        env: dict[str, Any],
        entities: list[dict[str, Any]],
        camera: dict[str, Any],
        out_path: str | os.PathLike[str],
        solve: Optional[dict[str, Any]] = None,
        opts: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        req: dict[str, Any] = {
            "op": "render_capture", "env": env, "entities": entities,
            "camera": camera, "out_path": str(out_path),
        }
        if solve is not None:
            req["solve"] = solve
        if opts:
            req["opts"] = opts
        return self._call(req)

    def ping(self) -> dict[str, Any]:
        return self._call({"op": "ping"})


# ---------------------------------------------------------------------------
# Persistent sidecar — one long-lived `node provider.js --serve` process.
# ---------------------------------------------------------------------------
class DirectionalSidecar:
    """Long-lived provider for the per-frame solve loop.

    Requests/responses are newline-delimited JSON. A lock serializes access so
    the sidecar can be shared across threads.
    """

    def __init__(self, node_bin: Optional[str] = None, timeout: float = 60.0) -> None:
        self._node = node_bin or _node_bin()
        self._timeout = timeout
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen[str]] = None
        self._seq = 0

    def start(self) -> "DirectionalSidecar":
        if self._proc is not None and self._proc.poll() is None:
            return self
        if not _PROVIDER.exists():
            raise DirectionalEngineError(f"directional provider not found: {_PROVIDER}")
        self._proc = subprocess.Popen(
            [self._node, str(_PROVIDER), "--serve"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        return self

    def _ensure(self) -> subprocess.Popen[str]:
        if self._proc is None or self._proc.poll() is not None:
            self.start()
        assert self._proc is not None
        return self._proc

    def _call(self, request: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            proc = self._ensure()
            self._seq += 1
            request = {**request, "id": self._seq}
            assert proc.stdin is not None and proc.stdout is not None
            try:
                proc.stdin.write(json.dumps(request) + "\n")
                proc.stdin.flush()
                line = proc.stdout.readline()
            except (BrokenPipeError, ValueError) as exc:
                raise DirectionalEngineError(f"directional sidecar pipe broke: {exc}") from exc
            if not line.strip():
                err = proc.stderr.read() if proc.stderr else ""
                raise DirectionalEngineError(f"directional sidecar closed unexpectedly: {err[:500]}")
            payload = json.loads(line)
            if not payload.get("ok"):
                raise DirectionalEngineError(
                    f"directional sidecar error: {payload.get('error')} (code={payload.get('code')})"
                )
            return payload["result"]

    def solve_frame(
        self, env: dict[str, Any], entities: list[dict[str, Any]], camera: dict[str, Any]
    ) -> dict[str, Any]:
        return self._call({"op": "solve_frame", "env": env, "entities": entities, "camera": camera})

    def build_location(self, env: dict[str, Any]) -> dict[str, Any]:
        return self._call({"op": "build_location", "env": env})

    def render_svg(
        self, env: dict[str, Any], entities: list[dict[str, Any]], camera: dict[str, Any],
        solve: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        req: dict[str, Any] = {"op": "render_svg", "env": env, "entities": entities, "camera": camera}
        if solve is not None:
            req["solve"] = solve
        return self._call(req)

    def stop(self) -> None:
        with self._lock:
            if self._proc is not None:
                try:
                    if self._proc.stdin:
                        self._proc.stdin.close()
                    self._proc.wait(timeout=5)
                except Exception:
                    self._proc.kill()
                finally:
                    self._proc = None

    def __enter__(self) -> "DirectionalSidecar":
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.stop()


# ---------------------------------------------------------------------------
# Vocab projection: solved entity -> active FrameCastVisible field names.
# ---------------------------------------------------------------------------
def to_frame_cast_fields(solved_entity: dict[str, Any]) -> dict[str, Any]:
    """Map one engine-solved entity onto the FrameCastVisible active fields.

    Active blocking fields (see schema_support.FrameCastVisible):
      position, depth, head_facing, body_facing, eye_direction.
    """
    return {
        "position": solved_entity.get("screen_position", ""),
        "depth": solved_entity.get("depth", ""),
        "head_facing": solved_entity.get("head_facing", ""),
        "body_facing": solved_entity.get("body_facing", ""),
        "eye_direction": solved_entity.get("eye_direction", ""),
    }


_DEFAULT: Optional[DirectionalProvider] = None


def get_provider() -> DirectionalProvider:
    """Process-wide one-shot provider (lazy)."""
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = DirectionalProvider()
    return _DEFAULT
