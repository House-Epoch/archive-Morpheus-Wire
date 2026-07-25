"""The snapshot sync must never rewrite the graph file it just read.

upsert_graph_snapshot reads narrative_graph.v5.json and then dual-wrote via
write_local_graph_files, which rewrites BOTH the legacy mirror and the v5
canonical from the payload captured by that earlier read. When a render-side
_save_graph() os.replace lands between the read and the write, the rewrite
silently rolls the canonical file back and discards the stamps that save had
just persisted.

That is the same class of failure as the _save_graph rebind fixed earlier --
artifact stamps vanishing after a successful render -- reached by a different
route, and the callers make it likely rather than theoretical:
schedule_graph_snapshot_sync fires once per rendered item on a daemon thread's
event loop, and the worker parent's sync_project_tree calls upsert_graph_snapshot
from a different PROCESS against the same file.
"""

from __future__ import annotations

import json
from pathlib import Path

from persistence.graph_snapshots import (
    write_legacy_graph_mirror,
    write_local_graph_files,
)


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_legacy_mirror_leaves_the_v5_canonical_untouched(tmp_path: Path) -> None:
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir()
    v5 = graph_dir / "narrative_graph.v5.json"

    # A render has just stamped an artifact onto the canonical file.
    v5.write_text(
        json.dumps({"schema_version": 5, "props": [{"prop_id": "p1", "stamped": True}]}),
        encoding="utf-8",
    )

    # A snapshot sync that captured the graph BEFORE that stamp mirrors it.
    stale_payload = {"schema_version": 5, "props": [{"prop_id": "p1", "stamped": False}]}
    write_legacy_graph_mirror(tmp_path, stale_payload)

    # The stamp survives: the canonical file was not rewritten.
    assert _read(v5)["props"][0]["stamped"] is True
    # The legacy mirror still gets written.
    assert _read(graph_dir / "narrative_graph.json")["props"][0]["stamped"] is False


def test_write_local_graph_files_still_dual_writes(tmp_path: Path) -> None:
    """The original helper keeps its contract for callers that own the payload."""
    payload = {"schema_version": 5, "props": []}
    write_local_graph_files(tmp_path, payload)
    graph_dir = tmp_path / "graph"
    assert _read(graph_dir / "narrative_graph.v5.json") == payload
    assert _read(graph_dir / "narrative_graph.json") == payload


def test_mirror_creates_the_graph_dir_when_absent(tmp_path: Path) -> None:
    write_legacy_graph_mirror(tmp_path, {"schema_version": 5})
    assert (tmp_path / "graph" / "narrative_graph.json").is_file()
    # It must NOT conjure a v5 file it was never given authority over.
    assert not (tmp_path / "graph" / "narrative_graph.v5.json").exists()
