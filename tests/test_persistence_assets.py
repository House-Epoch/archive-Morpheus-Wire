import asyncio

from persistence.assets import (
    ASSET_SCAFFOLD_KINDS,
    MORPHEUSWIRE_PROJECT_ASSETS_TABLE,
    Assets,
    guess_asset_kind,
    should_persist_rel_path,
)
from persistence.assets.core import _positive_int_env
from persistence import SupabasePersistence, SupabaseSettings


def _client() -> SupabasePersistence:
    return SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="assets",
            export_bucket="exports",
            signed_url_ttl_seconds=3600,
        )
    )


def test_asset_helpers_classify_and_filter_paths():
    assert guess_asset_kind("source_files/script.txt") == "source_file"
    assert guess_asset_kind("frames/composed/frame_001.png") == "frame_image"
    assert guess_asset_kind("video/export/final.mp4") == "video_export"
    assert should_persist_rel_path("graph/narrative_graph.json")
    assert not should_persist_rel_path("dispatch/manifest_queue/job.json")
    assert not should_persist_rel_path("creative_output/.gitkeep")
    assert not should_persist_rel_path("observability/workflow_ledger.sqlite3")
    assert not should_persist_rel_path("observability/workflow_ledger.sqlite3-wal")
    assert should_persist_rel_path("observability/workflow_report.json")
    assert not should_persist_rel_path("creative_output/p2cp/.cp.abc123.tmp")
    assert not should_persist_rel_path("graph/narrative_graph.json.partial")
    assert not should_persist_rel_path("frames/composed/frame_001.png.lock")
    assert "graph_artifact" in ASSET_SCAFFOLD_KINDS


def test_runtime_persistence_inherits_assets_domain():
    client = _client()
    captured = []

    async def fake_select(table, *, filters, columns="*"):
        captured.append((table, filters, columns))
        return [{"logical_path": "graph/narrative_graph.json"}]

    client.select_rows = fake_select

    rows = asyncio.run(client.list_project_assets("project_1", asset_kinds=["graph_artifact"]))

    table, filters, columns = captured[0]
    assert isinstance(client, Assets)
    assert rows == [{"logical_path": "graph/narrative_graph.json"}]
    assert table == MORPHEUSWIRE_PROJECT_ASSETS_TABLE
    assert columns == "*"
    assert filters["project_id"] == "eq.project_1"
    assert filters["asset_kind"] == "in.(graph_artifact)"


def test_positive_int_env_uses_first_valid_positive_value(monkeypatch):
    monkeypatch.setenv("PRIMARY_LIMIT", "0")
    monkeypatch.setenv("SECONDARY_LIMIT", "6")

    assert _positive_int_env("PRIMARY_LIMIT", "SECONDARY_LIMIT", default=4) == 6

    monkeypatch.setenv("SECONDARY_LIMIT", "invalid")

    assert _positive_int_env("PRIMARY_LIMIT", "SECONDARY_LIMIT", default=4) == 4
