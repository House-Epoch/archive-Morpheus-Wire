"""Exercise the real local CLI in fresh, network-disabled Python processes."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


REPO_ROOT = Path(__file__).resolve().parents[1]
CHILD = r"""
import contextlib, io, json, os, sys
from pathlib import Path
repo, folder = sys.argv[1:3]
sys.path.insert(0, repo)
attempts = []
def audit(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "subprocess.Popen", "os.system"}:
        attempts.append(event)
        raise RuntimeError("Local recall attempted external execution")
sys.addaudithook(audit)
import dotenv
def no_credentials(*args, **kwargs):
    attempts.append("dotenv.load_dotenv")
    raise RuntimeError("Local recall attempted credential loading")
dotenv.load_dotenv = no_credentials
from cli.morpheus_cli import main
out = io.StringIO()
with contextlib.redirect_stdout(out):
    code = main(["workspace", folder])
assert code == 0, code
snapshot = json.loads(out.getvalue())
assert snapshot["project"]["id"] == "retained-project", snapshot["project"]
assert not snapshot.get("_incomplete"), "Workspace assembly failed"
assert snapshot["studio"]["brief"]["name"] == "Saved story", snapshot["studio"]["brief"]
assert "pipeline.local_runner" not in sys.modules
assert not attempts, attempts
print(json.dumps({"pid": os.getpid(), "project": snapshot["project"],
                  "studio": snapshot["studio"], "external_attempts": attempts}))
"""

def fingerprint(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None
            for p in root.rglob("*")}

def test_actual_workspace_reopens_without_network_credentials_or_file_changes(tmp_path):
    root = tmp_path / "folder-name-is-not-the-id"
    root.mkdir()
    (root / "project.json").write_text(json.dumps({"id": "retained-project", "name": "Saved story"}), encoding="utf-8")
    (root / "creative_output").mkdir()
    (root / "creative_output" / "creative_output.md").write_bytes(b"Preserved original prose.\r\n")
    (root / "recovery").mkdir()
    (root / "recovery" / "retained-source-checkpoint.bin").write_bytes(bytes(range(256)) * 8)
    before = fingerprint(root)
    allowed = {"SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "TEMP", "TMP", "COMSPEC", "APPDATA", "LOCALAPPDATA"}
    env = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    env.update(PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1", MORPHEUS_DOTENV_LOADED="1",
               # A home folder, but an empty one: nothing saved there can reach the child.
               USERPROFILE=str(tmp_path / "home"), HOME=str(tmp_path / "home"))
    reports = []
    for _ in range(2):
        result = subprocess.run([sys.executable, "-B", "-c", CHILD, str(REPO_ROOT), str(root)],
                                cwd=REPO_ROOT, env=env, capture_output=True, text=True,
                                encoding="utf-8", timeout=45)
        assert result.returncode == 0, result.stderr
        reports.append(json.loads(result.stdout))
        assert fingerprint(root) == before
    assert reports[0]["pid"] != reports[1]["pid"]
    assert reports[0]["project"]["id"] == reports[1]["project"]["id"] == "retained-project"
    assert reports[0]["studio"] == reports[1]["studio"]
    assert reports[0]["external_attempts"] == reports[1]["external_attempts"] == []
