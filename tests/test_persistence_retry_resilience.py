"""Write-reliability regression tests for findings G4 + D4 (2026-07-01).

Two production failures drove these:

* (A) The graph-snapshot upsert died on attempt 1 with HTTP 500 +
  Postgres 57014 ("canceling statement due to statement timeout") —
  the retry wrapper only covered 502/503/504 and the 400/429 body
  markers, so a 500 (or a 57014 signature) got zero retries.
* (B) One flaky Storage PUT 400 on a ref-pack sidecar image
  (frames/ref_packs/f_028/previous_1.jpg) aborted the whole mid-phase
  sync and helped strand a 36-frame project.

Covered here, all against a fake httpx transport:

* 5xx then success -> succeeds with 2 attempts (retry warning logged).
* 57014-in-body (500 and 400-wrapped) -> retried.
* Plain 400 / 404 -> never retried; 429 without body marker -> retried.
* Storage upload 400 -> exactly one re-read-from-disk + retry, then
  persistent failure.
* Non-essential artifact upload failure in sync_project_tree -> one
  warning, sync completes; essential artifact failure still raises.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path

import httpx
import pytest

from persistence import SupabasePersistence, SupabaseSettings
from persistence.client import SupabaseClient, SupabaseRequestError
from persistence.assets.core import is_nonessential_sync_rel


def _settings() -> SupabaseSettings:
    return SupabaseSettings(
        url="https://example.supabase.co",
        service_role_key="service-role",
        asset_bucket="assets",
        export_bucket="exports",
        signed_url_ttl_seconds=3600,
    )


def _no_sleep_client(monkeypatch, handler, *, cls=SupabaseClient):
    client = cls(
        _settings(),
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )

    async def no_sleep(_attempt: int) -> None:
        return None

    monkeypatch.setattr(client, "_sleep_with_backoff", no_sleep)
    return client


def _capture_log_events(monkeypatch, module_path: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []

    def fake_log_event(_logger, _level, event, **fields):
        events.append((event, fields))

    monkeypatch.setattr(f"{module_path}.log_event", fake_log_event)
    return events


STATEMENT_TIMEOUT_BODY = (
    '{"code":"57014","details":null,"hint":null,'
    '"message":"canceling statement due to statement timeout"}'
)


# ---------------------------------------------------------------------------
# Client-level retry envelope
# ---------------------------------------------------------------------------


def test_http_500_statement_timeout_retries_then_succeeds(monkeypatch) -> None:
    """Failure (A): 500 + 57014 body must retry, not die on attempt 1."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(500, text=STATEMENT_TIMEOUT_BODY, request=request)
        return httpx.Response(201, text="", request=request)

    client = _no_sleep_client(monkeypatch, handler)
    events = _capture_log_events(monkeypatch, "persistence.client")

    rows = asyncio.run(
        client.upsert_rows(
            "morpheuswire_project_graph_snapshots",
            {"project_id": "p1", "snapshot_kind": "current", "graph": {}},
            on_conflict="project_id,snapshot_kind",
            return_representation=False,
        )
    )
    asyncio.run(client.aclose())

    assert rows == []
    assert len(requests) == 2
    retry_events = [(name, f) for name, f in events if name == "supabase_request_retry"]
    assert len(retry_events) == 1
    name, fields = retry_events[0]
    assert fields["attempt"] == 1
    assert fields["status_code"] == 500
    assert "/rest/v1/morpheuswire_project_graph_snapshots" in fields["path"]


def test_persistent_500_statement_timeout_exhausts_bounded_attempts(monkeypatch) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(500, text=STATEMENT_TIMEOUT_BODY, request=request)

    client = _no_sleep_client(monkeypatch, handler)

    with pytest.raises(SupabaseRequestError) as excinfo:
        asyncio.run(client._request("POST", "/rest/v1/morpheuswire_project_graph_snapshots"))
    asyncio.run(client.aclose())

    assert len(requests) == SupabaseClient._RETRY_MAX_ATTEMPTS
    assert excinfo.value.status_code == 500
    assert "57014" in str(excinfo.value)


def test_wrapped_400_statement_timeout_body_marker_is_retried(monkeypatch) -> None:
    """57014 wrapped in an outer 400 rides the body-marker retry path."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(400, text=STATEMENT_TIMEOUT_BODY, request=request)
        return httpx.Response(200, json=[{"ok": True}], request=request)

    client = _no_sleep_client(monkeypatch, handler)
    events = _capture_log_events(monkeypatch, "persistence.client")

    response = asyncio.run(client._request("POST", "/rest/v1/some_table"))
    asyncio.run(client.aclose())

    assert response.status_code == 200
    assert len(requests) == 2
    wrapped = [f for name, f in events if name == "supabase_request_retry_wrapped"]
    assert len(wrapped) == 1
    assert wrapped[0]["attempt"] == 1


def test_plain_400_and_404_are_not_retried(monkeypatch) -> None:
    for status in (400, 404):
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(status, text="Bad Request", request=request)

        client = _no_sleep_client(monkeypatch, handler)
        with pytest.raises(SupabaseRequestError) as excinfo:
            asyncio.run(
                client._request("POST", "/rest/v1/some_table", suppress_error_log=True)
            )
        asyncio.run(client.aclose())
        assert len(requests) == 1, f"status {status} must not be retried"
        assert excinfo.value.status_code == status


def test_429_without_body_marker_is_retried(monkeypatch) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(429, text="rate limited", request=request)
        return httpx.Response(200, json={"ok": True}, request=request)

    client = _no_sleep_client(monkeypatch, handler)
    response = asyncio.run(client._request("GET", "/rest/v1/some_table"))
    asyncio.run(client.aclose())

    assert response.status_code == 200
    assert len(requests) == 2


def test_connection_error_is_retried(monkeypatch) -> None:
    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise httpx.ConnectError("connection reset", request=request)
        return httpx.Response(200, json={"ok": True}, request=request)

    client = _no_sleep_client(monkeypatch, handler)
    response = asyncio.run(client._request("GET", "/rest/v1/some_table"))
    asyncio.run(client.aclose())

    assert response.status_code == 200
    assert attempts["count"] == 2


# ---------------------------------------------------------------------------
# Storage upload: 400 -> one re-read from disk + retry, then persistent
# ---------------------------------------------------------------------------


def _asset_upsert_response(request: httpx.Request) -> httpx.Response:
    payload = json.loads(request.content.decode("utf-8"))
    row = dict(payload if isinstance(payload, dict) else payload[0])
    row["id"] = "asset-row-1"
    return httpx.Response(201, json=[row], request=request)


def test_storage_400_triggers_exactly_one_reread_retry_then_succeeds(
    monkeypatch, tmp_path: Path
) -> None:
    project_dir = tmp_path / "proj_a"
    rel = "frames/ref_packs/f_028/previous_1.jpg"
    local = project_dir / rel
    local.parent.mkdir(parents=True)
    local.write_bytes(b"half-written")

    put_bodies: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path.startswith("/rest/v1/morpheuswire_project_assets"):
            return httpx.Response(200, json=[], request=request)
        if request.method == "PUT" and path.startswith("/storage/v1/object/assets/"):
            put_bodies.append(request.content)
            if len(put_bodies) == 1:
                # Simulate the half-written-file race: the pipeline finishes
                # the file between the failed PUT and the re-read.
                local.write_bytes(b"complete-jpeg-bytes")
                return httpx.Response(400, text="Bad Request", request=request)
            return httpx.Response(200, json={"Key": "ok"}, request=request)
        if request.method == "GET" and path.startswith("/storage/v1/object/info/"):
            return httpx.Response(200, json={"metadata": {}}, request=request)
        if request.method == "POST" and path.startswith("/rest/v1/morpheuswire_project_assets"):
            return _asset_upsert_response(request)
        raise AssertionError(f"unexpected request {request.method} {path}")

    client = _no_sleep_client(monkeypatch, handler, cls=SupabasePersistence)
    events = _capture_log_events(monkeypatch, "persistence.assets.core")

    row = asyncio.run(
        client.ensure_asset_synced(project_dir, rel, _skip_ensure_project=True)
    )
    asyncio.run(client.aclose())

    assert len(put_bodies) == 2
    assert put_bodies[0] == b"half-written"
    assert put_bodies[1] == b"complete-jpeg-bytes"
    # The indexed row must describe the bytes that actually landed.
    assert row["checksum_sha256"] == hashlib.sha256(b"complete-jpeg-bytes").hexdigest()
    assert row["byte_size"] == len(b"complete-jpeg-bytes")
    retry_logs = [f for name, f in events if name == "storage_upload_400_reread_retry"]
    assert len(retry_logs) == 1
    assert retry_logs[0]["attempt"] == 2
    assert retry_logs[0]["rel"] == rel


def test_storage_400_persistent_after_single_reread_retry(
    monkeypatch, tmp_path: Path
) -> None:
    project_dir = tmp_path / "proj_b"
    rel = "frames/ref_packs/f_028/previous_1.jpg"
    local = project_dir / rel
    local.parent.mkdir(parents=True)
    local.write_bytes(b"jpeg-bytes")

    put_count = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path.startswith("/rest/v1/morpheuswire_project_assets"):
            return httpx.Response(200, json=[], request=request)
        if request.method == "PUT" and path.startswith("/storage/v1/object/assets/"):
            put_count["count"] += 1
            return httpx.Response(400, text="Bad Request", request=request)
        raise AssertionError(f"unexpected request {request.method} {path}")

    client = _no_sleep_client(monkeypatch, handler, cls=SupabasePersistence)

    with pytest.raises(SupabaseRequestError) as excinfo:
        asyncio.run(
            client.ensure_asset_synced(project_dir, rel, _skip_ensure_project=True)
        )
    asyncio.run(client.aclose())

    assert put_count["count"] == 2, "exactly one re-read retry, then persistent"
    assert excinfo.value.status_code == 400


def test_storage_5xx_is_not_double_wrapped_by_the_reread_path(
    monkeypatch, tmp_path: Path
) -> None:
    """5xx retries live in _request; the re-read seam must not add more."""
    project_dir = tmp_path / "proj_c"
    rel = "frames/ref_packs/f_001/location.jpg"
    local = project_dir / rel
    local.parent.mkdir(parents=True)
    local.write_bytes(b"jpeg-bytes")

    put_count = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path.startswith("/rest/v1/morpheuswire_project_assets"):
            return httpx.Response(200, json=[], request=request)
        if request.method == "PUT" and path.startswith("/storage/v1/object/assets/"):
            put_count["count"] += 1
            return httpx.Response(503, text="upstream unavailable", request=request)
        raise AssertionError(f"unexpected request {request.method} {path}")

    client = _no_sleep_client(monkeypatch, handler, cls=SupabasePersistence)

    with pytest.raises(SupabaseRequestError) as excinfo:
        asyncio.run(
            client.ensure_asset_synced(project_dir, rel, _skip_ensure_project=True)
        )
    asyncio.run(client.aclose())

    assert put_count["count"] == SupabaseClient._RETRY_MAX_ATTEMPTS
    assert excinfo.value.status_code == 503


# ---------------------------------------------------------------------------
# sync_project_tree: non-essential artifact classes degrade to a warning
# ---------------------------------------------------------------------------


def test_nonessential_sync_rel_classification() -> None:
    assert is_nonessential_sync_rel("frames/ref_packs/f_028/previous_1.jpg")
    assert is_nonessential_sync_rel("video/ref_packs/f_004/prompt_sheet_video.png")
    assert is_nonessential_sync_rel("reports/phase_5_report.json")
    assert is_nonessential_sync_rel("logs/pipeline_events.jsonl")
    # Everything load-bearing stays fatal.
    assert not is_nonessential_sync_rel("graph/narrative_graph.json")
    assert not is_nonessential_sync_rel("project_manifest.json")
    assert not is_nonessential_sync_rel("frames/composed/f_028_gen.png")
    assert not is_nonessential_sync_rel("frames/prompts/f_028_image.json")
    assert not is_nonessential_sync_rel("cast/composites/cast_mei.png")
    assert not is_nonessential_sync_rel("video/clips/f_028.mp4")
    assert not is_nonessential_sync_rel("creative_output/manifest.md")
    assert not is_nonessential_sync_rel("source_files/onboarding_config.json")


def _sync_tree_client(monkeypatch, handler) -> SupabasePersistence:
    client = _no_sleep_client(monkeypatch, handler, cls=SupabasePersistence)

    async def fake_ensure_project(*_args, **_kwargs):
        return {}

    monkeypatch.setattr(client, "ensure_project", fake_ensure_project)
    return client


def test_sync_tree_nonessential_upload_failure_warns_and_completes(
    monkeypatch, tmp_path: Path
) -> None:
    """Failure (B): a ref-pack sidecar PUT failure must not abort the sync."""
    project_dir = tmp_path / "proj_d"
    ref_pack = project_dir / "frames" / "ref_packs" / "f_028" / "previous_1.jpg"
    ref_pack.parent.mkdir(parents=True)
    ref_pack.write_bytes(b"sidecar-jpeg")
    essential = project_dir / "creative_output" / "notes.json"
    essential.parent.mkdir(parents=True)
    essential.write_bytes(b'{"a": 1}')

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path.startswith("/rest/v1/morpheuswire_project_assets"):
            return httpx.Response(200, json=[], request=request)
        if request.method == "PUT" and path.startswith("/storage/v1/object/assets/"):
            if "ref_packs" in path:
                return httpx.Response(400, text="Bad Request", request=request)
            return httpx.Response(200, json={"Key": "ok"}, request=request)
        if request.method == "GET" and path.startswith("/storage/v1/object/info/"):
            return httpx.Response(200, json={"metadata": {}}, request=request)
        if request.method == "POST" and path.startswith("/rest/v1/morpheuswire_project_assets"):
            return _asset_upsert_response(request)
        raise AssertionError(f"unexpected request {request.method} {path}")

    client = _sync_tree_client(monkeypatch, handler)
    events = _capture_log_events(monkeypatch, "persistence.assets.core")

    stats = asyncio.run(client.sync_project_tree(project_dir))
    asyncio.run(client.aclose())

    assert stats["failed_nonessential"] == 1
    assert stats["synced"] == 1  # the essential file still landed
    warnings = [
        fields
        for name, fields in events
        if name == "sync_project_tree_nonessential_upload_failed"
    ]
    assert len(warnings) == 1
    assert warnings[0]["rel"] == "frames/ref_packs/f_028/previous_1.jpg"
    assert warnings[0]["asset_kind"] == "frame_prompt"


def test_sync_tree_empty_file_skipped_not_fatal(monkeypatch, tmp_path: Path) -> None:
    """A 0-byte file (the normalized artifact for a binary source) is skipped.

    _upload_storage_object refuses empty content, and before this skip the
    ValueError aborted the whole tree sync — live 2026-07-28, an intake image
    reference produced an empty source_files/.normalized/lyra_*.txt and
    atom_outline died at 99%.
    """
    project_dir = tmp_path / "proj_f"
    empty_norm = project_dir / "source_files" / ".normalized" / "lyra_8ac3371c.txt"
    empty_norm.parent.mkdir(parents=True)
    empty_norm.write_bytes(b"")
    essential = project_dir / "creative_output" / "notes.json"
    essential.parent.mkdir(parents=True)
    essential.write_bytes(b'{"a": 1}')

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path.startswith("/rest/v1/morpheuswire_project_assets"):
            return httpx.Response(200, json=[], request=request)
        if request.method == "PUT" and path.startswith("/storage/v1/object/assets/"):
            assert "normalized" not in path, "empty file must never reach storage"
            return httpx.Response(200, json={"Key": "ok"}, request=request)
        if request.method == "GET" and path.startswith("/storage/v1/object/info/"):
            return httpx.Response(200, json={"metadata": {}}, request=request)
        if request.method == "POST" and path.startswith("/rest/v1/morpheuswire_project_assets"):
            return _asset_upsert_response(request)
        raise AssertionError(f"unexpected request {request.method} {path}")

    client = _sync_tree_client(monkeypatch, handler)
    events = _capture_log_events(monkeypatch, "persistence.assets.core")

    stats = asyncio.run(client.sync_project_tree(project_dir))
    asyncio.run(client.aclose())

    assert stats["synced"] == 1  # the essential file still landed
    skips = [
        fields
        for name, fields in events
        if name == "sync_project_tree_empty_file_skipped"
    ]
    assert len(skips) == 1
    assert skips[0]["rel"] == "source_files/.normalized/lyra_8ac3371c.txt"


def test_sync_tree_essential_upload_failure_still_raises(
    monkeypatch, tmp_path: Path
) -> None:
    project_dir = tmp_path / "proj_e"
    essential = project_dir / "creative_output" / "manifest.md"
    essential.parent.mkdir(parents=True)
    essential.write_bytes(b"# manifest")

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path.startswith("/rest/v1/morpheuswire_project_assets"):
            return httpx.Response(200, json=[], request=request)
        if request.method == "PUT" and path.startswith("/storage/v1/object/assets/"):
            return httpx.Response(400, text="Bad Request", request=request)
        raise AssertionError(f"unexpected request {request.method} {path}")

    client = _sync_tree_client(monkeypatch, handler)

    with pytest.raises(SupabaseRequestError):
        asyncio.run(client.sync_project_tree(project_dir))
    asyncio.run(client.aclose())
