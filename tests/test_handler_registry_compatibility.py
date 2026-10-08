"""Public handler compatibility after making provider imports explicit."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
CHILD = r"""
import os, sys
sys.path.insert(0, sys.argv[1])
attempts = []
def audit(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "subprocess.Popen", "os.system"}:
        attempts.append(event)
        raise RuntimeError("Handler compatibility test attempted external execution")
sys.addaudithook(audit)
import dotenv
dotenv.load_dotenv = lambda *a, **k: False
import pipeline.handlers as handlers
from pipeline.handlers import BaseHandler, HANDLER_REGISTRY, get_handler
expected = {
    "cast_image": "CastImageHandler", "location_grid": "LocationGridHandler",
    "frame": "FrameHandler", "image_edit": "ImageEditHandler",
    "video_clip": "VideoClipHandler", "xai_image": "XAIImageHandler",
    "restyle_image": "RestyleImageHandler",
}
assert set(HANDLER_REGISTRY) == set(expected)
shared_client = object()
for key, export in expected.items():
    cls = getattr(handlers, export)
    assert HANDLER_REGISTRY[key] is cls
    assert issubclass(cls, BaseHandler)
    instance = get_handler(key, replicate_token="test-only", xai_key="test-only",
                           http_client=shared_client)
    assert type(instance) is cls
    assert instance.client is shared_client
# Existing executor tests and integrations may inject a handler into the public
# registry. The factory must continue to consult that same mutable object.
class Injected:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
HANDLER_REGISTRY["injected"] = Injected
assert isinstance(get_handler("injected", replicate_token="test-only"), Injected)
try:
    get_handler("missing", replicate_token="test-only")
except ValueError as error:
    assert "Unknown handler" in str(error)
else:
    raise AssertionError("Unknown handler accepted")
assert attempts == [], attempts
print("Public handler exports, factory, and mutable registry preserved.")
"""

def test_public_handler_registry_still_constructs_handlers_without_egress():
    allowed = {"SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "TEMP", "TMP", "COMSPEC", "APPDATA", "LOCALAPPDATA"}
    env = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    env.update(PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    result = subprocess.run(
        [sys.executable, "-B", "-c", CHILD, str(REPO_ROOT)], cwd=REPO_ROOT,
        env=env, capture_output=True, text=True, encoding="utf-8", timeout=45,
    )
    assert result.returncode == 0, result.stderr
    assert "Public handler exports" in result.stdout
