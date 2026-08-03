"""Tranche 3 — reference image lane (northstar Stage 2).

Covers the img2img conditioning path for cast/prop state variants, the
location-grid model swap onto the nano-banana chain, and pricing-row
completeness for every model reachable through MODEL_ROUTES (the drift
class where a route swap lands without its rate-card row).
"""

from __future__ import annotations

import asyncio
import io
from pathlib import Path

from PIL import Image

from pipeline.handlers.base import adapt_input_for_model
from pipeline.handlers.cast_image import CastImageHandler
from pipeline.handlers.location_grid import LocationGridHandler
from pipeline.handlers.models import (
    MODEL_ROUTES,
    RESOLUTION_SPECS,
    CastImageInput,
    LocationGridInput,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _png_bytes(size: tuple[int, int] = (4, 8)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color=(10, 20, 30)).save(buf, format="PNG")
    return buf.getvalue()


# ── img2img input adaptation per exact model string ─────────────────────────


def _img2img_input() -> dict:
    return {
        "prompt": "wardrobe state over approved base",
        "image_input": ["data:image/png;base64,AAA"],
        "aspect_ratio": "9:16",
        "resolution": "1K",
        "output_format": "png",
        "seed": 7,
    }


def test_adapt_keeps_image_input_for_nano_banana_2_lite() -> None:
    adapted = adapt_input_for_model("google/nano-banana-2-lite", _img2img_input())
    assert adapted["image_input"] == ["data:image/png;base64,AAA"]
    assert adapted["resolution"] == "1K"
    assert adapted["aspect_ratio"] == "9:16"
    assert "safety_filter_level" not in adapted
    assert "allow_fallback_model" not in adapted


def test_adapt_keeps_image_input_for_nano_banana_pro() -> None:
    adapted = adapt_input_for_model("google/nano-banana-pro", _img2img_input())
    assert adapted["image_input"] == ["data:image/png;base64,AAA"]
    # pro injects its permissive safety default
    assert adapted["safety_filter_level"] == "block_only_high"


def test_adapt_drops_image_input_for_p_image() -> None:
    """p-image's schema is text-only: conditioning silently vanishes.

    This is exactly why the ``cast_state_img2img`` route must never include
    prunaai/p-image — the state would regress to an unconditioned re-prompt
    without any error.
    """
    adapted = adapt_input_for_model("prunaai/p-image", _img2img_input())
    assert "image_input" not in adapted
    assert adapted["prompt"]


# ── model routing table ─────────────────────────────────────────────────────


def test_cast_state_img2img_route_is_nano_banana_only() -> None:
    route = MODEL_ROUTES["cast_state_img2img"]
    assert [route.primary, *route.fallback] == [
        "google/nano-banana-2-lite",
        "google/nano-banana-pro",
    ]
    # The p-image-upscale post-process is switched off for now. The handler
    # gates it on `route.upscale`, so a null route is what disables the second
    # billed Replicate call on every live-action cast render.
    assert route.upscale is None
    spec = RESOLUTION_SPECS["cast_state_img2img"]
    assert spec.aspect_ratio == "9:16"
    assert spec.resolution == "1K"


def test_location_grid_routes_to_nano_banana_chain() -> None:
    route = MODEL_ROUTES["location_grid"]
    assert route.primary == "google/nano-banana-2-lite"
    assert route.fallback == ["google/nano-banana-pro"]
    spec = RESOLUTION_SPECS["location_grid"]
    assert spec.aspect_ratio == "16:9"
    assert spec.resolution == "1K"
    assert spec.quality is None  # gpt-image-2 tier knob no longer applies


# ── cast handler: base-image routing ────────────────────────────────────────


def _capture_cast_handler(record: dict) -> CastImageHandler:
    handler = CastImageHandler(replicate_token="rep-token")

    async def fake_chain(route_key, pred_input, *, extra_headers=None, generation_metadata=None):
        record["route_key"] = route_key
        record["pred_input"] = dict(pred_input)
        record["metadata"] = dict(generation_metadata or {})
        return {"id": "pred_1", "status": "succeeded", "output": "https://x/y.png"}, (
            "google/nano-banana-2-lite" if route_key == "cast_state_img2img" else "google/nano-banana-2-lite"
        )

    async def fake_download(url: str, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(_png_bytes())
        return output_path

    async def fake_upload(path: Path) -> str:
        return f"data:image/png;base64,{path.stem}"

    handler._run_model_chain = fake_chain  # type: ignore[method-assign]
    handler.download_output = fake_download  # type: ignore[method-assign]
    handler.upload_to_replicate = fake_upload  # type: ignore[method-assign]
    return handler


def test_cast_state_render_routes_img2img_with_base_and_explicit_output(tmp_path: Path) -> None:
    base = tmp_path / "cast" / "composites" / "cast_a_ref.png"
    base.parent.mkdir(parents=True, exist_ok=True)
    base.write_bytes(_png_bytes())
    variant = tmp_path / "cast" / "variants" / "cast_a_storm.png"
    record: dict = {}
    handler = _capture_cast_handler(record)

    result = asyncio.run(
        handler.generate(
            CastImageInput(
                cast_id="cast_a",
                prompt="storm coat state",
                media_style="anime_flat",
                output_dir=tmp_path,
                base_image=base,
                output_path=variant,
            )
        )
    )

    assert result.success is True
    assert result.image_path == variant and variant.exists()
    assert result.model_used == "google/nano-banana-2-lite"
    # The base composite the state was conditioned on is untouched.
    assert base.read_bytes() == _png_bytes()
    assert record["route_key"] == "cast_state_img2img"
    assert record["pred_input"]["image_input"] == ["data:image/png;base64,cast_a_ref"]
    assert record["pred_input"]["resolution"] == "1K"
    assert record["metadata"]["generation_stage"] == "state_img2img"
    assert record["metadata"]["output_asset_path"] == str(
        Path("cast") / "variants" / "cast_a_storm.png"
    )


def test_cast_render_without_base_keeps_text_to_image(tmp_path: Path) -> None:
    record: dict = {}
    handler = _capture_cast_handler(record)

    result = asyncio.run(
        handler.generate(
            CastImageInput(
                cast_id="cast_a",
                prompt="full body reference",
                media_style="anime_flat",
                output_dir=tmp_path,
            )
        )
    )

    assert result.success is True
    assert result.image_path == tmp_path / "cast" / "composites" / "cast_a_ref.png"
    assert record["route_key"] == "cast_image"
    assert "image_input" not in record["pred_input"]
    assert record["metadata"]["generation_stage"] == "base"


def test_cast_render_with_missing_base_degrades_to_text_to_image(tmp_path: Path) -> None:
    record: dict = {}
    handler = _capture_cast_handler(record)

    result = asyncio.run(
        handler.generate(
            CastImageInput(
                cast_id="cast_a",
                prompt="state without a local base (published + unlinked)",
                media_style="anime_flat",
                output_dir=tmp_path,
                base_image=tmp_path / "cast" / "composites" / "gone_ref.png",
                output_path=tmp_path / "cast" / "variants" / "cast_a_storm.png",
            )
        )
    )

    assert result.success is True
    assert record["route_key"] == "cast_image"
    assert "image_input" not in record["pred_input"]
    # The explicit output target still holds so the base slot is never clobbered.
    assert result.image_path == tmp_path / "cast" / "variants" / "cast_a_storm.png"


# ── media runtime: states after the base carry the base composite ───────────


def test_media_runtime_state_render_conditions_on_base_composite(tmp_path: Path) -> None:
    from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
    from pipeline.ensemble.runner import EnsemblePipeline
    from pipeline.graph.v5.models import EntityState

    from tests.test_ensemble_media_runtime import _FakeHandler
    from tests.test_ensemble_pipeline_v31 import FakeClient, _project

    project, document_id = _project(tmp_path)
    pipeline = EnsemblePipeline(project, client=FakeClient(document_id), model="grok-4.3")
    pipeline.run(through_phase=4, auto_approve=True, approval_actor="test")

    graph = pipeline._graph()
    cast = graph.cast[0]
    pipeline.graph = graph.model_copy(
        update={
            "cast": [
                cast.model_copy(
                    update={
                        "states": [
                            *cast.states,
                            EntityState(state_id="storm", wardrobe={"top": "storm coat"}),
                        ]
                    }
                ),
                *graph.cast[1:],
            ],
        }
    )
    pipeline._save_graph()

    records: list[CastImageInput] = []

    class _Recorder(_FakeHandler):
        async def generate(self, inp):  # noqa: ANN001 - mirrors handler duck-type
            if self.name == "cast_image":
                records.append(inp)
            return await super().generate(inp)

    runtime = EnsembleMediaRuntime(
        pipeline,
        replicate_token="test-token",
        xai_key="test-key",
        handler_factory=lambda name, **_kwargs: _Recorder(name),
    )
    report = asyncio.run(runtime.render_references())
    assert not report.failures

    base_composite = pipeline.project_dir / "cast" / "composites" / f"{cast.cast_id}_ref.png"
    variant_target = pipeline.project_dir / "cast" / "variants" / f"{cast.cast_id}_storm.png"

    base_call = records[0]
    assert base_call.base_image is None
    assert base_call.output_path is None

    state_call = next(r for r in records if r.output_path == variant_target)
    assert state_call.base_image == base_composite

    # A prop is one render — the all-states grid, staged then moved into
    # place. With no operator upload there is no base_image and no separate
    # hero under props/generated/.
    prop_calls = [
        r for r in records if str(r.output_path or "").startswith(
            str(pipeline.project_dir / "props")
        )
    ]
    assert len(prop_calls) == 1
    assert prop_calls[0].base_image is None
    assert "props/variants/prop_lantern_state_grid" in prop_calls[0].output_path.as_posix()


# ── location handler: nano-banana chain call shape ──────────────────────────


def test_location_grid_handler_runs_nano_banana_chain(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_LOCATION_PREVIS", "off")  # text-only, no skeleton
    handler = LocationGridHandler(replicate_token="rep-token")
    record: dict = {}

    async def fake_chain(route_key, pred_input, *, extra_headers=None, generation_metadata=None):
        record["route_key"] = route_key
        record["pred_input"] = dict(pred_input)
        record["metadata"] = dict(generation_metadata or {})
        return {
            "id": "pred_grid",
            "status": "succeeded",
            "output": ["https://x/grid.png"],
        }, "google/nano-banana-2-lite"

    async def fake_download(url: str, output_path: Path) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (390, 222), color=(5, 5, 5)).save(output_path, format="PNG")
        return output_path

    handler._run_model_chain = fake_chain  # type: ignore[method-assign]
    handler.download_output = fake_download  # type: ignore[method-assign]

    output = asyncio.run(
        handler.generate(
            LocationGridInput(
                location_id="loc_hall",
                prompt="the great hall",
                template_type="interior",
                output_dir=tmp_path,
            )
        )
    )

    assert output.success is True
    assert output.model_used == "google/nano-banana-2-lite"
    assert output.resolution == "1K"
    assert record["route_key"] == "location_grid"
    pred = record["pred_input"]
    assert pred["aspect_ratio"] == "16:9"
    assert pred["resolution"] == "1K"
    assert "quality" not in pred
    assert "moderation" not in pred
    # The split+TAGGER machinery is model-agnostic: the returned grid is still
    # cut into per-cell variants regardless of which model produced it.
    assert output.variant_paths
    for cell_path in output.variant_paths.values():
        assert Path(cell_path).exists()


# ── pricing lockstep: every routed model has a rate-card row ────────────────


def _routed_models() -> list[tuple[str, str]]:
    """(route_name, model) for every model reachable through MODEL_ROUTES."""
    pairs: list[tuple[str, str]] = []
    for route_name, route in MODEL_ROUTES.items():
        models = [route.primary, *route.fallback]
        if route.upscale:
            models.append(route.upscale)
        pairs.extend((route_name, model) for model in models)
    return pairs


def _provider_for(model: str) -> str:
    # Replicate slugs are owner/name; bare model ids are direct xAI SKUs.
    return "replicate" if "/" in model else "xai"


def test_every_routed_model_has_a_client_pricing_row() -> None:
    from core.usage_tracking import lookup_pricing_row

    for route_name, model in _routed_models():
        provider = _provider_for(model)
        row = lookup_pricing_row(provider, model)
        assert row is not None, (
            f"MODEL_ROUTES[{route_name!r}] uses ({provider}, {model}) with no "
            "FALLBACK_PRICING row — route swaps must move pricing in lockstep"
        )
        assert row.per_call_usd > 0, (
            f"({provider}, {model}) resolves to a zero per-call rate; media "
            "models bill per call"
        )


def test_every_routed_replicate_model_is_in_a_pricing_migration() -> None:
    migrations = sorted((REPO_ROOT / "supabase" / "migrations").glob("*model_pricing*.sql"))
    assert migrations, "expected at least one supabase model-pricing migration"
    migration_text = "\n".join(path.read_text(encoding="utf-8") for path in migrations)
    for route_name, model in _routed_models():
        assert model in migration_text, (
            f"MODEL_ROUTES[{route_name!r}] model {model} is missing from the "
            "supabase model-pricing migrations"
        )
