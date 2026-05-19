from __future__ import annotations

import json
from pathlib import Path

import web.workspace_api as workspace_api
import web.workspace_cover as workspace_cover


def test_project_cover_helpers_read_meta_manifest_and_phase_completion(tmp_path: Path) -> None:
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "project_cover_meta.json").write_text(
        json.dumps({"imagePath": "./reports/uploaded.png"}),
        encoding="utf-8",
    )
    manifest = {
        "phases": {"phase_4": {"status": "running"}},
        "project": {
            "cover": {
                "summaryPath": "reports/summary.md",
                "summary": "A generated cover.",
            }
        },
    }

    assert workspace_cover._load_project_cover_meta(tmp_path)["imagePath"] == "./reports/uploaded.png"
    assert workspace_cover._manifest_phase_complete({"phases": {"phase_3": {"status": "complete"}}}, 3)
    assert workspace_cover._manifest_project_cover(manifest)["summary"] == "A generated cover."
    assert workspace_cover._project_cover_known(tmp_path, manifest=manifest) is True
    assert workspace_cover._project_cover_rel(tmp_path, manifest=manifest) == "reports/uploaded.png"


def test_project_cover_helpers_fallback_to_completed_phase(tmp_path: Path) -> None:
    manifest = {"phases": {"phase_4": {"status": "complete"}}}

    assert workspace_cover._project_cover_known(tmp_path, manifest=manifest) is True
    assert workspace_cover._project_cover_rel(tmp_path, manifest=manifest) == "reports/project_cover.png"
    assert workspace_cover._project_cover_known(tmp_path, manifest={}, completion_state={4: True}) is True


def test_workspace_api_reexports_workspace_cover_helpers() -> None:
    assert workspace_api._PROJECT_COVER_IMAGE_REL == workspace_cover._PROJECT_COVER_IMAGE_REL
    assert workspace_api._PROJECT_COVER_SUMMARY_REL == workspace_cover._PROJECT_COVER_SUMMARY_REL
    assert workspace_api._PROJECT_COVER_META_REL == workspace_cover._PROJECT_COVER_META_REL
    assert workspace_api._load_project_cover_meta is workspace_cover._load_project_cover_meta
    assert workspace_api._manifest_phase_complete is workspace_cover._manifest_phase_complete
    assert workspace_api._manifest_project_cover is workspace_cover._manifest_project_cover
    assert workspace_api._project_cover_known is workspace_cover._project_cover_known
    assert workspace_api._project_cover_rel is workspace_cover._project_cover_rel
