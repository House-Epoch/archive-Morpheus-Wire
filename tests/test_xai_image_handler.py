from __future__ import annotations

import asyncio
import base64
import os
from pathlib import Path

from PIL import Image

import web.sidecar_app as server
from core.windows_path import path_for_io
from pipeline.handlers import XAIImageHandler, XAIImageInput


def test_path_for_io_can_force_a_safe_root_for_deep_generated_children(
    tmp_path: Path,
) -> None:
    root = path_for_io(tmp_path / "generated-root", force=True)
    descendant = root / "locations" / "variants" / "cell.png"
    descendant.parent.mkdir(parents=True, exist_ok=True)
    descendant.write_bytes(b"cell")

    assert descendant.read_bytes() == b"cell"
    if os.name == "nt":
        assert str(root).startswith("\\\\?\\")


def test_xai_image_handler_writes_generation_b64(tmp_path: Path) -> None:
    output = tmp_path / "out.png"
    captured: dict[str, object] = {}
    handler = XAIImageHandler(replicate_token="", xai_key="xai-test")

    async def fake_request(endpoint: str, payload: dict, extra_headers: dict) -> dict:
        captured["endpoint"] = endpoint
        captured["payload"] = payload
        captured["headers"] = extra_headers
        return {
            "id": "img_1",
            "data": [{"b64_json": base64.b64encode(b"fake-image").decode("ascii")}],
        }

    handler._xai_image_request = fake_request  # type: ignore[method-assign]

    result = asyncio.run(
        handler.generate(
            XAIImageInput(
                prompt="Generate a vertical cast reference.",
                output_path=output,
                aspect_ratio="portrait_9_16",
                frame_id="f_001",
                run_id="run_1",
                phase="phase_4",
            )
        )
    )

    assert result.success is True
    assert result.image_path == output
    assert output.read_bytes() == b"fake-image"
    assert captured["endpoint"] == "/images/generations"
    assert captured["payload"]["aspect_ratio"] == "9:16"  # type: ignore[index]
    assert captured["payload"]["model"] == "grok-imagine-image-pro"  # type: ignore[index]
    assert captured["headers"]["X-MorpheusWire-Frame-Id"] == "f_001"  # type: ignore[index]


def test_xai_image_handler_uses_compact_atomic_name_for_long_output(
    tmp_path: Path, monkeypatch
) -> None:
    output = tmp_path / ("descriptive_location_" * 8 + ".png")
    observed: dict[str, str] = {}
    real_replace = __import__("os").replace

    def capture_replace(source: str, destination: str) -> None:
        observed["source"] = str(source)
        observed["destination"] = str(destination)
        real_replace(source, destination)

    monkeypatch.setattr("core.windows_path.os.replace", capture_replace)
    handler = XAIImageHandler(replicate_token="", xai_key="xai-test")

    wrote = asyncio.run(
        handler._write_response_image(
            {"data": [{"b64_json": base64.b64encode(b"image").decode("ascii")}]},
            output,
        )
    )

    assert wrote is True
    assert path_for_io(output).read_bytes() == b"image"
    assert Path(observed["source"]).name.startswith(".mwa.")
    assert output.name not in Path(observed["source"]).name


def test_xai_image_handler_uses_edits_with_reference_sheet(tmp_path: Path) -> None:
    ref = tmp_path / "cast_ref.png"
    Image.new("RGB", (64, 96), (20, 80, 160)).save(ref)
    output = tmp_path / "rescue.png"
    captured: dict[str, object] = {}
    handler = XAIImageHandler(replicate_token="", xai_key="xai-test")

    async def fake_request(endpoint: str, payload: dict, extra_headers: dict) -> dict:
        captured["endpoint"] = endpoint
        captured["payload"] = payload
        return {
            "id": "img_2",
            "data": [{"b64_json": base64.b64encode(b"edited-image").decode("ascii")}],
        }

    handler._xai_image_request = fake_request  # type: ignore[method-assign]

    result = asyncio.run(
        handler.generate(
            XAIImageInput(
                prompt="Rescue the failed cast image.",
                output_path=output,
                reference_images=[ref],
                aspect_ratio="9:16",
                asset_id="cast_mara",
                rescue_reason="MODEL_ERROR",
            )
        )
    )

    assert result.success is True
    assert result.endpoint == "edits"
    assert result.reference_count == 1
    assert output.read_bytes() == b"edited-image"
    assert captured["endpoint"] == "/images/edits"
    payload = captured["payload"]
    assert payload["model"] == "grok-imagine-image-pro"  # type: ignore[index]
    assert payload["image"]["type"] == "image_url"  # type: ignore[index]
    assert payload["image"]["url"].startswith("data:image/jpeg;base64,")  # type: ignore[index]


def test_xai_standalone_aspect_matches_rescued_asset_kind(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(server, "PROJECT_DIR", tmp_path)
    (tmp_path / "onboarding_config.json").write_text('{"aspectRatio": "9:16"}', encoding="utf-8")

    assert server._infer_xai_image_aspect_ratio(
        tmp_path / "cast" / "composites" / "cast_mara_ref.png",
        size="auto",
    ) == "9:16"
    assert server._infer_xai_image_aspect_ratio(
        tmp_path / "frames" / "composed" / "f_001_gen.png",
        size="auto",
    ) == "16:9"
    assert server._infer_xai_image_aspect_ratio(
        tmp_path / "locations" / "primary" / "loc_lab.png",
        size="auto",
    ) == "9:16"
    assert server._infer_xai_image_aspect_ratio(
        tmp_path / "props" / "generated" / "prop_orb.png",
        size="auto",
    ) == "9:16"
    assert server._infer_xai_image_aspect_ratio(
        tmp_path / "frames" / "composed" / "f_001_gen.png",
        size="square_hd",
    ) == "1:1"
