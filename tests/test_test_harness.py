from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from tests.harness.project_factory import create_project_fixture


REPO_ROOT = Path(__file__).resolve().parents[1]


def test_project_factory_writes_current_manifest_shape(tmp_path: Path) -> None:
    fixture = create_project_fixture(
        tmp_path,
        project_id="harness_demo",
        phase_statuses={"phase_0": "complete", "phase_1": "complete", "phase_2": "ready"},
    )

    manifest = fixture.read_manifest()

    assert manifest["projectId"] == "harness_demo"
    assert manifest["version"] == 3
    assert manifest["phases"]["phase_2"]["status"] == "ready"
    assert fixture.onboarding_path.exists()
    assert fixture.graph_path.exists()


def test_test_harness_entrypoint_lists_lanes() -> None:
    result = subprocess.run(
        [sys.executable, "scripts/test_harness.py", "--help"],
        cwd=REPO_ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "deploy-parity" in result.stdout
    assert "--allow-live" in result.stdout
