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
    ensure_calls = []

    async def fake_select(table, *, filters, columns="*"):
        return []  # no stored row yet -> must write

    async def fake_upsert(table, payload, *, on_conflict, return_representation=True):
        captured.append((table, payload, on_conflict, return_representation))
        return [] if not return_representation else [payload]

    async def fake_ensure_project(path, *, include_graph_snapshot=False):
        ensure_calls.append((path, include_graph_snapshot))
        return {"id": path.name}

    client.select_rows = fake_select
    client.upsert_rows = fake_upsert
    client.ensure_project = fake_ensure_project

    result = asyncio.run(client.upsert_graph_snapshot(project_dir, reason="test"))

    assert isinstance(client, GraphSnapshots)
    # Parent admin-mirror row must exist before the FK write.
    assert ensure_calls == [(project_dir, False)]
    table, payload, on_conflict, return_representation = captured[0]
    assert table == MORPHEUSWIRE_GRAPH_SNAPSHOTS_TABLE
    assert on_conflict == "project_id,snapshot_kind"
    # The heavy snapshot row skips the read-back so PostgREST doesn't
    # serialize the multi-MB graph blob back into the response.
    assert return_representation is False
    assert payload["project_id"] == "project_123"
    assert payload["graph"] == {"title": "AB", "items": ["CD"]}
    assert result["metadata"]["reason"] == "test"


def test_story_atom_project_never_upserts_residual_narrative_snapshot(tmp_path):
    project_dir = tmp_path / "project_story_atom"
    story_graph = project_dir / "story_atom" / "sa" / "graph" / "project_graph.json"
    story_graph.parent.mkdir(parents=True)
    story_graph.write_text(
        json.dumps({"nodes": [{"cid": "cast_ada", "fields": {"name": "Ada"}}]}),
        encoding="utf-8",
    )
    v5 = project_dir / "graph" / "narrative_graph.v5.json"
    v5.parent.mkdir(parents=True)
    v5.write_text(json.dumps({"schema_version": 5, "cast": []}), encoding="utf-8")
    client = _client()

    async def forbidden(*_args, **_kwargs):
        raise AssertionError("active Story Atom projects must not touch graph snapshots")

    client.select_rows = forbidden
    client.upsert_rows = forbidden
    client.ensure_project = forbidden

    result = asyncio.run(client.upsert_graph_snapshot(project_dir, reason="tree_sync"))

    assert result is None
    assert v5.is_file(), "retirement skips residue; it does not destructively delete it"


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


def test_upsert_graph_snapshot_skips_empty_clobber_of_richer_remote(tmp_path):
    """project_ensure must not overwrite a full snapshot with a scaffold shell."""
    project_dir = tmp_path / "project_clobber"
    graph_dir = project_dir / "graph"
    graph_dir.mkdir(parents=True)
    (graph_dir / "narrative_graph.v5.json").write_text(
        json.dumps({"schema_version": 5, "scenes": [], "cast": [], "locations": []}),
        encoding="utf-8",
    )

    client = _client()
    writes: list[str] = []
    remote_graph = {
        "schema_version": 5,
        "scenes": [{"scene_id": "scene_1"}],
        "cast": [{"cast_id": "cast_1"}],
        "locations": [{"location_id": "loc_1"}],
    }

    async def fake_select(table, *, filters, columns="*"):
        if columns == "graph_checksum":
            return [{"graph_checksum": "remote-rich-digest"}]
        if "graph" in str(columns):
            return [
                {
                    "graph": remote_graph,
                    "graph_checksum": "remote-rich-digest",
                    "metadata": {"reason": "worker_complete", "contentScore": 3},
                }
            ]
        return []

    async def fake_upsert(table, payload, *, on_conflict, return_representation=True):
        writes.append(payload["graph_checksum"])
        return []

    async def fake_ensure_project(path, *, include_graph_snapshot=False):
        return {"id": path.name}

    client.select_rows = fake_select
    client.upsert_rows = fake_upsert
    client.ensure_project = fake_ensure_project

    result = asyncio.run(client.upsert_graph_snapshot(project_dir, reason="project_ensure"))
    assert result is None
    assert writes == [], "empty local must not overwrite richer remote"


def test_upsert_graph_snapshot_skips_only_when_db_already_has_checksum(tmp_path):
    project_dir = tmp_path / "project_dedup"
    graph_dir = project_dir / "graph"
    graph_dir.mkdir(parents=True)
    graph_file = graph_dir / "narrative_graph.json"
    graph_file.write_text(json.dumps({"title": "stable"}), encoding="utf-8")

    client = _client()
    db_checksum: dict[str, str] = {}  # simulates the stored `current` row
    writes: list[str] = []
    reads = 0
    ensure_count = 0

    async def fake_select(table, *, filters, columns="*"):
        nonlocal reads
        reads += 1
        assert columns == "graph_checksum"  # must not pull the heavy blob
        stored = db_checksum.get("graph_checksum")
        return [{"graph_checksum": stored}] if stored is not None else []

    async def fake_upsert(table, payload, *, on_conflict, return_representation=True):
        writes.append(payload["graph_checksum"])
        db_checksum["graph_checksum"] = payload["graph_checksum"]  # DB now holds it
        return []

    async def fake_ensure_project(path, *, include_graph_snapshot=False):
        nonlocal ensure_count
        ensure_count += 1
        assert include_graph_snapshot is False
        return {"id": path.name}

    client.select_rows = fake_select
    client.upsert_rows = fake_upsert
    client.ensure_project = fake_ensure_project

    # Back-to-back syncs of the same graph (mirrors the duplicate
    # project_ensure -> tree_sync upserts in one sync_project_tree pass):
    # the second sees its own checksum already stored and skips the write.
    asyncio.run(client.upsert_graph_snapshot(project_dir, reason="first"))
    asyncio.run(client.upsert_graph_snapshot(project_dir, reason="second"))
    assert writes == [db_checksum["graph_checksum"]], "identical graph must write once"
    # ensure_project only runs on the write path (not on checksum short-circuit).
    assert ensure_count == 1

    # A real content change must still write.
    graph_file.write_text(json.dumps({"title": "changed"}), encoding="utf-8")
    asyncio.run(client.upsert_graph_snapshot(project_dir, reason="third"))
    assert len(writes) == 2
    assert writes[0] != writes[1]
    assert ensure_count == 2

    # Cross-process safety (the Codex/Augment finding): if another writer
    # replaced the shared row with a different graph, this process must NOT
    # skip — it re-publishes its own graph, preserving last-writer-wins.
    db_checksum["graph_checksum"] = "another-writer-digest"
    asyncio.run(client.upsert_graph_snapshot(project_dir, reason="resync"))
    assert len(writes) == 3, "must re-write when the DB holds a different checksum"
    assert ensure_count == 3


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
