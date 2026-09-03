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


def test_graph_content_score_counts_entities():
    from persistence.graph_snapshots import graph_content_score

    assert graph_content_score({}) == 0
    assert graph_content_score({"scenes": [], "cast": []}) == 0
    assert (
        graph_content_score(
            {
                "scenes": [{"scene_id": "s1"}],
                "cast": [{"cast_id": "c1"}, {"cast_id": "c2"}],
                "story": {"synopsis": "A short pitch."},
            }
        )
        == 4
    )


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
