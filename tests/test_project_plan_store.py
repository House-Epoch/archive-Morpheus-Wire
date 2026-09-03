from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from pipeline.llm.project_plan_store import ProjectPlanStore


class SharedPlanPersistence:
    def __init__(self) -> None:
        self.rows: dict[str, dict[str, Any]] = {}

    async def upsert_rows(self, _table, payload, *, on_conflict):
        assert on_conflict == "preview_id"
        self.rows[payload["preview_id"]] = dict(payload)
        return [dict(payload)]

    async def ensure_asset_synced(self, _project, rel_path, *, local_path):
        assert local_path.is_file()
        return {"storage_object_path": str(rel_path)}

    async def select_rows(self, _table, *, filters, columns="*"):
        row = self.rows.get(filters["preview_id"].removeprefix("eq."))
        if row is None or row["project_id"] != filters["project_id"].removeprefix("eq."):
            return []
        return [dict(row)]

    async def rpc(self, _name, payload):
        row = self.rows.get(payload["p_preview_id"])
        if row is None:
            return {"status": "missing"}
        if (row.get("owner_user_id") or "") != (payload.get("p_owner_user_id") or ""):
            return {"status": "forbidden"}
        key = payload["p_idempotency_key"]
        if row["status"] == "complete" and row.get("idempotency_key") == key:
            return {"status": "replay", "result": row["result"]}
        if row["status"] == "committing" and row.get("idempotency_key") == key:
            return {"status": "in_progress"}
        if row["status"] != "pending":
            return {"status": "conflict"}
        row["status"] = "committing"
        row["idempotency_key"] = key
        return {"status": "claimed"}

    async def update_rows(self, _table, *, payload, filters):
        row = self.rows.get(filters["preview_id"].removeprefix("eq."))
        if row is None or row["status"] != "committing":
            return []
        if row.get("idempotency_key") != filters["idempotency_key"].removeprefix("eq."):
            return []
        row.update(payload)
        return [dict(row)]


@pytest.mark.asyncio
async def test_plan_and_idempotent_result_survive_a_fresh_pod(tmp_path: Path) -> None:
    persistence = SharedPlanPersistence()
    pod_a = tmp_path / "pod_a" / "project_1"
    pod_b = tmp_path / "pod_b" / "project_1"
    pod_a.mkdir(parents=True)
    pod_b.mkdir(parents=True)
    first = ProjectPlanStore(pod_a, persistence)
    second = ProjectPlanStore(pod_b, persistence)
    preview = {
        "preview_id": "preview_crosspod01",
        "owner_user_id": "owner-1",
        "request": "rename Ada",
        "operations": [{"kind": "update_graph_node", "node_id": "cast_ada"}],
        "impact": {"references": ["cast_ada"]},
        "cost": {"credits": 0},
        "created_at": "2026-09-03T00:00:00+00:00",
    }

    await first.save_preview(preview)
    assert not (pod_b / "reports/morpheus_plans/preview_crosspod01.json").exists()
    assert await second.claim_commit(
        "preview_crosspod01",
        owner_user_id="owner-1",
        idempotency_key="commit-1",
    ) == {"status": "claimed"}
    loaded = await second.load_preview("preview_crosspod01", owner_user_id="owner-1")
    assert loaded is not None
    assert loaded["operations"] == preview["operations"]

    result = {"ok": True, "commit_id": "commit-one"}
    await second.complete_commit(
        "preview_crosspod01",
        idempotency_key="commit-1",
        result=result,
    )
    assert await first.claim_commit(
        "preview_crosspod01",
        owner_user_id="owner-1",
        idempotency_key="commit-1",
    ) == {"status": "replay", "result": result}


@pytest.mark.asyncio
async def test_plan_claim_rejects_another_owner(tmp_path: Path) -> None:
    persistence = SharedPlanPersistence()
    project = tmp_path / "project_1"
    project.mkdir()
    store = ProjectPlanStore(project, persistence)
    await store.save_preview(
        {
            "preview_id": "preview_owner01",
            "owner_user_id": "owner-1",
            "operations": [{"kind": "render"}],
        }
    )

    assert await store.claim_commit(
        "preview_owner01",
        owner_user_id="owner-2",
        idempotency_key="commit-2",
    ) == {"status": "forbidden"}
