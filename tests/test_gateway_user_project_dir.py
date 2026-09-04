"""``user_project_dir`` is a string check, not a filesystem walk.

It runs on the gateway request loop for every project card and every media
URL; ``Path.resolve()`` there was sampled as the loop's blocking frame under
volume I/O (2026-09-04). The traversal guarantee must hold without touching
the disk.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import HTTPException

import web.gateway_app as gateway_app


@pytest.fixture
def projects_root(monkeypatch, tmp_path: Path) -> Path:
    root = tmp_path / "projects"
    monkeypatch.setattr(gateway_app, "PROJECTS_ROOT", root)
    return root


def test_a_plain_owner_and_project_id_land_under_the_root(projects_root: Path, monkeypatch) -> None:
    def _no_resolve(self, *args, **kwargs):  # noqa: ANN001
        raise AssertionError("user_project_dir must not stat the volume")

    monkeypatch.setattr(Path, "resolve", _no_resolve)
    out = gateway_app.user_project_dir("9835f239-owner", "strangers_in_the_night_178")
    assert out == projects_root / "9835f239-owner" / "strangers_in_the_night_178"
    assert not projects_root.exists(), "nothing was created or touched"


@pytest.mark.parametrize("owner", ["..", "../other", "a/b", "a\\b", ".", "", "x\x00y"])
def test_an_owner_id_that_is_not_one_segment_is_refused(projects_root: Path, owner: str) -> None:
    with pytest.raises(HTTPException) as exc:
        gateway_app.user_project_dir(owner, "proj")
    assert exc.value.status_code in {401, 403}


@pytest.mark.parametrize("project", ["..", "../../etc", "sub/dir", "sub\\dir", ".", ""])
def test_a_project_id_that_is_not_one_segment_is_refused(projects_root: Path, project: str) -> None:
    with pytest.raises(HTTPException) as exc:
        gateway_app.user_project_dir("owner", project)
    assert exc.value.status_code == 403
