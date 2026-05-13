import asyncio
from pathlib import Path

from pipeline.phase2_rep_layer import run_phase2_rep_layer


class FakeXAIClient:
    def __init__(self, *, api_key: str) -> None:
        self.api_key = api_key

    async def generate_json(self, **_kwargs):
        return {}


class FakeGraphStore:
    def __init__(self, project_dir: Path) -> None:
        self.graph_path = project_dir / "graph" / "narrative_graph.json"


def test_phase2_rep_layer_skips_graph_layers_when_graph_missing(tmp_path):
    calls: list[str] = []
    logs: list[str] = []
    warnings: list[str] = []

    async def run_entity_rep(_project_dir: Path, *, llm, world_lock: dict):
        calls.append("entity")
        assert world_lock == {"era": "night"}
        assert await llm.generate_json() == {}
        return {
            "applied": 1,
            "by_kind": {"cast": 1, "location": 0, "prop": 0},
            "coverage_after": {"cast": {"entities_complete": 1, "total_entities": 1}},
            "graph_writes": [],
        }

    async def run_frame_position_rep(*_args, **_kwargs):
        calls.append("frame")
        return {}

    async def run_state_variant_rep(*_args, **_kwargs):
        calls.append("state")
        return {}

    asyncio.run(
        run_phase2_rep_layer(
            tmp_path,
            api_key="test-key",
            world_lock={"era": "night"},
            log=logs.append,
            log_ok=logs.append,
            log_warn=warnings.append,
            xai_client_cls=FakeXAIClient,
            graph_store_cls=FakeGraphStore,
            run_entity_rep_fn=run_entity_rep,
            apply_entity_graph_writes_fn=lambda *_args, **_kwargs: 0,
            referential_integrity_sweep_fn=lambda _project_dir: {"applied": False},
            run_frame_position_rep_fn=run_frame_position_rep,
            run_state_variant_rep_fn=run_state_variant_rep,
        )
    )

    assert calls == ["entity"]
    assert any("Entity-REP applied 1 field-writes" in line for line in logs)
    assert any("Frame-Position-REP skipped" in line for line in warnings)
    assert any("State-Variant-REP skipped" in line for line in warnings)
