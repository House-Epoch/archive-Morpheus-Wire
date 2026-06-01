import asyncio
import json

from persistence.graph_snapshots import (
    GraphSnapshots,
    MORPHEUSWIRE_GRAPH_OPS_TABLE,
    MORPHEUSWIRE_GRAPH_SNAPSHOTS_TABLE,
)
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


def test_upsert_graph_snapshot_uses_graph_snapshots_domain(tmp_path):
    project_dir = tmp_path / "project_123"
    graph_dir = project_dir / "graph"
    graph_dir.mkdir(parents=True)
    (graph_dir / "narrative_graph.json").write_text(
        json.dumps({"title": "A\x00B", "items": ["C\x00D"]}),
        encoding="utf-8",
    )
    client = _client()
    captured = []

    async def fake_upsert(table, payload, *, on_conflict, return_representation=True):
        captured.append((table, payload, on_conflict, return_representation))
        return [] if not return_representation else [payload]

    client.upsert_rows = fake_upsert

    result = asyncio.run(client.upsert_graph_snapshot(project_dir, reason="test"))

    assert isinstance(client, GraphSnapshots)
    table, payload, on_conflict, return_representation = captured[0]
    assert table == MORPHEUSWIRE_GRAPH_SNAPSHOTS_TABLE
    assert on_conflict == "project_id,snapshot_kind"
    # The heavy snapshot row skips the read-back so PostgREST doesn't
    # serialize the multi-MB graph blob back into the response.
    assert return_representation is False
    assert payload["project_id"] == "project_123"
    assert payload["graph"] == {"title": "AB", "items": ["CD"]}
    assert result["metadata"]["reason"] == "test"


def test_upsert_graph_snapshot_skips_byte_identical_rewrite(tmp_path):
    project_dir = tmp_path / "project_dedup"
    graph_dir = project_dir / "graph"
    graph_dir.mkdir(parents=True)
    graph_file = graph_dir / "narrative_graph.json"
    graph_file.write_text(json.dumps({"title": "stable"}), encoding="utf-8")

    client = _client()
    checksums = []

    async def fake_upsert(table, payload, *, on_conflict, return_representation=True):
        checksums.append(payload["graph_checksum"])
        return []

    client.upsert_rows = fake_upsert

    # Two back-to-back syncs of the same graph (mirrors the duplicate
    # project_ensure -> tree_sync upserts in one sync_project_tree pass).
    asyncio.run(client.upsert_graph_snapshot(project_dir, reason="first"))
    asyncio.run(client.upsert_graph_snapshot(project_dir, reason="second"))
    assert len(checksums) == 1, "identical graph must not be rewritten"

    # A real content change must still write.
    graph_file.write_text(json.dumps({"title": "changed"}), encoding="utf-8")
    asyncio.run(client.upsert_graph_snapshot(project_dir, reason="third"))
    assert len(checksums) == 2
    assert checksums[0] != checksums[1]


def test_record_graph_op_posts_graph_op_row():
    client = _client()
    calls = []

    class FakeResponse:
        def json(self):
            return [{"id": "op_1"}]

    async def fake_request(method, path, **kwargs):
        calls.append((method, path, kwargs))
        return FakeResponse()

    client._request = fake_request

    result = asyncio.run(
        client.record_graph_op(
            project_id="project_123",
            operation="patch",
            node_type="Frame",
            node_id="f_001",
            actor="test",
            payload={"field": "value"},
        )
    )

    method, path, kwargs = calls[0]
    assert result == {"id": "op_1"}
    assert method == "POST"
    assert path == f"/rest/v1/{MORPHEUSWIRE_GRAPH_OPS_TABLE}"
    assert kwargs["json"]["payload"] == {"field": "value"}
