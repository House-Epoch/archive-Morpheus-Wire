from __future__ import annotations

from pathlib import Path

from workspace.projection import resolve_workspace_snapshot


def test_workspace_snapshot_cache_returns_hot_entry() -> None:
    cache = {"project": (10.0, "sig", {"cached": True})}
    builds: list[str] = []

    snapshot = resolve_workspace_snapshot(
        project_id="project",
        project_dir=Path("/projects/project"),
        cache=cache,
        max_size=10,
        ttl_seconds=5.0,
        cache_key_fn=lambda _: "project",
        signature_fn=lambda _: "sig",
        build_fn=lambda project_id, _: builds.append(project_id) or {"cached": False},
        log_warning=lambda *_: None,
        now_fn=lambda: 12.0,
    )

    assert snapshot == {"cached": True}
    assert builds == []


def test_workspace_snapshot_cache_refreshes_ttl_without_rebuild() -> None:
    cache = {"project": (1.0, "sig", {"cached": True})}

    snapshot = resolve_workspace_snapshot(
        project_id="project",
        project_dir=Path("/projects/project"),
        cache=cache,
        max_size=10,
        ttl_seconds=5.0,
        cache_key_fn=lambda _: "project",
        signature_fn=lambda _: "sig",
        build_fn=lambda *_: {"cached": False},
        log_warning=lambda *_: None,
        now_fn=lambda: 20.0,
    )

    assert snapshot == {"cached": True}
    assert cache["project"][0] == 20.0


def test_workspace_snapshot_cache_rebuilds_on_signature_change_and_prunes() -> None:
    cache = {
        "old": (1.0, "sig-old", {"old": True}),
        "older": (0.0, "sig-older", {"older": True}),
    }

    snapshot = resolve_workspace_snapshot(
        project_id="project",
        project_dir=Path("/projects/project"),
        cache=cache,
        max_size=2,
        ttl_seconds=5.0,
        cache_key_fn=lambda _: "project",
        signature_fn=lambda _: "sig-new",
        build_fn=lambda project_id, _: {"projectId": project_id},
        log_warning=lambda *_: None,
        now_fn=lambda: 30.0,
    )

    assert snapshot == {"projectId": "project"}
    assert "project" in cache
    assert "older" not in cache


def test_workspace_snapshot_cache_fails_open_on_lookup_error() -> None:
    warnings: list[tuple[str, str, str]] = []

    snapshot = resolve_workspace_snapshot(
        project_id="project",
        project_dir=Path("/projects/project"),
        cache={},
        max_size=10,
        ttl_seconds=5.0,
        cache_key_fn=lambda _: (_ for _ in ()).throw(RuntimeError("boom")),
        signature_fn=lambda _: "sig",
        build_fn=lambda project_id, _: {"projectId": project_id},
        log_warning=lambda operation, project_id, exc: warnings.append((operation, project_id, type(exc).__name__)),
        now_fn=lambda: 1.0,
    )

    assert snapshot == {"projectId": "project"}
    assert warnings == [("lookup", "project", "RuntimeError")]
