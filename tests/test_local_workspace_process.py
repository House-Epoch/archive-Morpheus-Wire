"""Exercise the real local CLI in fresh, network-disabled Python processes."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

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
assert "Preserved original prose." in snapshot["scriptText"], snapshot["scriptText"]
assert "pipeline.local_runner" not in sys.modules
assert not attempts, attempts
print(json.dumps({"pid": os.getpid(), "project": snapshot["project"],
                  "scriptText": snapshot["scriptText"], "external_attempts": attempts}))
"""

def fingerprint(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None
            for p in root.rglob("*")}

@pytest.mark.parametrize("format_name", ["cloud", "local"])
def test_actual_workspace_reopens_without_network_credentials_or_file_changes(tmp_path, format_name):
    root = tmp_path / ("retained-project" if format_name == "cloud" else "folder-name-is-not-the-id")
    root.mkdir()
    if format_name == "cloud":
        (root / "project_manifest.json").write_text(
            json.dumps({"projectId": "sw_lg_retained-project", "name": "Saved story"}),
            encoding="utf-8")
    else:
        (root / "project.json").write_text(
            json.dumps({"id": "retained-project", "name": "Saved story"}),
            encoding="utf-8")
    (root / "creative_output").mkdir()
    (root / "creative_output" / "creative_output.md").write_bytes(b"Preserved original prose.\r\n")
    (root / "recovery").mkdir()
    (root / "recovery" / "retained-source-checkpoint.bin").write_bytes(bytes(range(256)) * 8)
    before = fingerprint(root)
    allowed = {"SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "TEMP", "TMP", "COMSPEC", "APPDATA", "LOCALAPPDATA"}
    env = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    env.update(PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1", MORPHEUS_DOTENV_LOADED="1")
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
    assert reports[0]["scriptText"] == reports[1]["scriptText"]
    assert reports[0]["external_attempts"] == reports[1]["external_attempts"] == []
