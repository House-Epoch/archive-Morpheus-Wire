from __future__ import annotations

from pathlib import Path

import web.workspace_api as workspace_api
import web.workspace_schema as workspace_schema


def test_schema_compatibility_helpers_are_noops(tmp_path: Path) -> None:
    assert workspace_schema.detect_schema_staleness(tmp_path) == {"stale": False}
    assert workspace_schema.refresh_schema(tmp_path) == {
        "applied": False,
        "reason": "simplified_manifest_schema",
    }


def test_workspace_api_reexports_schema_helpers() -> None:
    assert workspace_api.detect_schema_staleness is workspace_schema.detect_schema_staleness
    assert workspace_api.refresh_schema is workspace_schema.refresh_schema
