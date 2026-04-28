from __future__ import annotations

import asyncio
import importlib.machinery
import importlib.util
from pathlib import Path

from PIL import Image

from graph.reference_collector import ReferenceImageCollector
from graph.runtime_state import mark_cast_variant_asset
from graph.schema import CastStateVariant
from tests.live_smoke_graph import build_live_smoke_graph


def _load_graph_generate_assets():
    path = Path(__file__).resolve().parents[1] / "skills" / "graph_generate_assets"
    loader = importlib.machinery.SourceFileLoader("graph_generate_assets_skill", str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class _FakeResponse:
    status_code = 200
    content = b"{}"
    text = ""

    def json(self) -> dict[str, str]:
        return {"model": "google/nano-banana-2"}

    def raise_for_status(self) -> None:
        return None


class _FakeAsyncClient:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def post(self, url: str, *, json: dict, timeout: int):
        self.calls.append({"url": url, "json": json, "timeout": timeout})
        return _FakeResponse()


def test_graph_generate_assets_creates_cast_variant_work_from_active_state_tag(tmp_path: Path) -> None:
    module = _load_graph_generate_assets()
    graph = build_live_smoke_graph(tmp_path)
    graph.cast_frame_states["cast_nova@f_002"].active_state_tag = "wet"
    base_path = tmp_path / "cast" / "composites" / "cast_nova_ref.png"
    base_path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64), color="blue").save(base_path)

    created = module._ensure_cast_state_variants_from_frames(graph)
    work_items, projected = module._build_cast_variant_work_items(graph, tmp_path, skip_existing=False)

    assert created == 1
    assert projected == []
    assert len(work_items) == 1
    item = work_items[0]
    assert item["category"] == "cast_variant"
    assert item["entity_id"] == "cast_nova"
    assert item["variant_tag"] == "wet"
    assert item["out_rel"] == "cast/variants/cast_nova_wet.png"
    assert "soaking wet" in item["prompt"]

    client = _FakeAsyncClient()
    result = asyncio.run(module.generate_cast_variant_one(client, item, run_id="run-1", phase="phase_3"))

    assert result["success"] is True
    assert client.calls[0]["url"].endswith("/internal/edit-image")
    assert client.calls[0]["json"]["input_path"] == str(base_path)
    assert client.calls[0]["json"]["output_path"] == str(tmp_path / "cast" / "variants" / "cast_nova_wet.png")
    assert client.calls[0]["json"]["size"] == "square"

    assert mark_cast_variant_asset(graph, "cast_nova", "wet", "cast/variants/cast_nova_wet.png")
    assert graph.cast["cast_nova"].state_variants["wet"].image_path == "cast/variants/cast_nova_wet.png"


def test_build_cast_variant_work_items_emits_skip_telemetry_when_base_missing(
    tmp_path: Path, capsys
) -> None:
    """When the cast base composite hasn't landed (Replicate 502, model
    rejection, prompt error), every variant gets silently dropped because
    the variant generator uses image-edit with the base as input. The
    legacy `print(SKIP: ...)` was the only signal — invisible to UI and
    SQL — so users saw "no variants exist" with no telemetry to explain
    why. This test locks in the new CHECKPOINT marker emit so the skip
    surfaces in `screenwire_pipeline_events` (via the worker's marker
    scraper) and the UI's Recent Failures strip.
    """
    module = _load_graph_generate_assets()
    graph = build_live_smoke_graph(tmp_path)
    graph.cast_frame_states["cast_nova@f_002"].active_state_tag = "wet"
    # Deliberately do NOT create the base composite file — simulate
    # the live failure mode where Phase 3's cast generation failed
    # before reaching the variants step.

    module._ensure_cast_state_variants_from_frames(graph)
    work_items, projected = module._build_cast_variant_work_items(
        graph, tmp_path, skip_existing=False
    )

    assert work_items == [], "Variants must not be queued when base is missing"
    assert projected == [], "Nothing to project when base is missing"

    captured = capsys.readouterr()
    assert "SKIP: 1 cast variant(s) for cast_nova" in captured.out
    assert "missing base composite" in captured.out
    # The CHECKPOINT marker must land in stdout where the worker's
    # marker scraper picks it up. Format mirrors the existing per-asset
    # checkpoints emitted by `_emit_marker`.
    assert "[CHECKPOINT]" in captured.out
    assert "kind=cast_variant" in captured.out
    assert "id=cast_nova:wet" in captured.out
    assert "status=skipped" in captured.out
    assert "reason=base_composite_missing" in captured.out


def test_reference_collector_uses_cast_state_variant_image_for_active_tag(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    graph.cast["cast_nova"].state_variants["wet"] = CastStateVariant(
        state_tag="wet",
        derived_from="base",
        image_path="cast/variants/cast_nova_wet.png",
    )
    graph.cast_frame_states["cast_nova@f_002"].active_state_tag = "wet"

    for rel, color in (
        ("cast/composites/cast_nova_ref.png", "blue"),
        ("cast/variants/cast_nova_wet.png", "cyan"),
    ):
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (64, 64), color=color).save(path)

    refs = ReferenceImageCollector(graph, tmp_path).get_frame_references("f_002")
    rels = [path.relative_to(tmp_path).as_posix() for path in refs.cast_composites]

    assert rels == ["cast/variants/cast_nova_wet.png"]
