"""Operator drops survive generate even when skip/cancel miss the race."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from media.paths import entity_upload_media_path
from pipeline.handlers.cast_image import CastImageHandler
from pipeline.handlers.models import CastImageInput
from pipeline.media.operator_lock import (
    lock_path_for,
    refuse_overwrite,
    write_operator_lock,
)
from web.sidecar_upload_helpers import save_entity_upload_as_png


def _png_bytes() -> bytes:
    from PIL import Image
    from io import BytesIO

    buffer = BytesIO()
    Image.new("RGB", (8, 8), (12, 34, 56)).save(buffer, format="PNG")
    return buffer.getvalue()


def test_age_upload_path_never_lands_in_props() -> None:
    path = entity_upload_media_path("cast_age", "age_lyron_adult")
    assert path.startswith("cast/")
    assert "props/" not in path


def test_multi_age_upload_uses_parent_and_age_in_the_path() -> None:
    path = entity_upload_media_path(
        "cast_age", "age_lyron_adult", cast_id="cast_lyron"
    )
    assert path == "cast/composites/cast_lyron_age_lyron_adult_ref.png"


def test_failed_decode_does_not_leave_a_lock(tmp_path: Path) -> None:
    from fastapi import HTTPException

    try:
        save_entity_upload_as_png(
            tmp_path,
            "cast_lyron",
            "cast",
            b"not-an-image",
            log_exception=lambda *a, **k: None,
        )
    except HTTPException as exc:
        assert exc.status_code == 415
    else:
        raise AssertionError("expected 415 on undecodable bytes")
    still = tmp_path / "cast" / "composites" / "cast_lyron_ref.png"
    assert not lock_path_for(still).is_file()
    assert refuse_overwrite(tmp_path, still) == ""


def test_lock_file_blocks_generate(tmp_path: Path) -> None:
    still = tmp_path / "cast" / "composites" / "cast_lyron_ref.png"
    still.parent.mkdir(parents=True)
    still.write_bytes(b"operator-bytes")
    write_operator_lock(still)
    assert refuse_overwrite(tmp_path, still) == "operator-upload lock"


def test_production_stamp_blocks_generate_without_lock_file(tmp_path: Path) -> None:
    still = tmp_path / "cast" / "composites" / "cast_mother_ref.png"
    still.parent.mkdir(parents=True)
    still.write_bytes(b"operator-bytes")
    prod = tmp_path / "graph" / "production_state.json"
    prod.parent.mkdir(parents=True)
    prod.write_text(
        json.dumps(
            {
                "artifacts": {
                    "cast_mother": {
                        "image_artifact_id": "cast/composites/cast_mother_ref.png",
                        "modified_by": "ui_upload",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    assert refuse_overwrite(tmp_path, still) == "production upload stamp"


def test_upload_helper_writes_the_lock_before_the_png(tmp_path: Path) -> None:
    target, _stale = save_entity_upload_as_png(
        tmp_path, "cast_lyron", "cast", _png_bytes(), log_exception=lambda *a, **k: None
    )
    assert target.is_file()
    assert lock_path_for(target).is_file()
    assert refuse_overwrite(tmp_path, target)


def test_cast_handler_keeps_the_drop_when_locked(tmp_path: Path) -> None:
    still = tmp_path / "cast" / "composites" / "cast_lyron_ref.png"
    still.parent.mkdir(parents=True)
    original = _png_bytes()
    still.write_bytes(original)
    write_operator_lock(still)

    called = {"chain": 0}

    handler = CastImageHandler(replicate_token="rep-token")

    async def fake_chain(*_args, **_kwargs):
        called["chain"] += 1
        return {"id": "pred", "status": "succeeded", "output": "https://x/y.png"}, "model"

    handler._run_model_chain = fake_chain  # type: ignore[method-assign]

    result = asyncio.run(
        handler.generate(
            CastImageInput(
                cast_id="cast_lyron",
                prompt="invent a new person",
                media_style="new_digital_anime",
                output_dir=tmp_path,
                output_path=still,
            )
        )
    )

    assert result.success is True
    assert called["chain"] == 0
    assert still.read_bytes() == original


def test_cast_handler_keeps_the_drop_if_lock_lands_during_download(tmp_path: Path) -> None:
    still = tmp_path / "cast" / "composites" / "cast_mother_ref.png"
    still.parent.mkdir(parents=True)
    original = _png_bytes()
    still.write_bytes(original)

    handler = CastImageHandler(replicate_token="rep-token")

    async def fake_chain(*_args, **_kwargs):
        return {"id": "pred", "status": "succeeded", "output": "https://x/y.png"}, "model"

    async def fake_download(_url: str, output_path: Path) -> Path:
        write_operator_lock(still)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"generated-overwrite")
        return output_path

    handler._run_model_chain = fake_chain  # type: ignore[method-assign]
    handler.download_output = fake_download  # type: ignore[method-assign]

    result = asyncio.run(
        handler.generate(
            CastImageInput(
                cast_id="cast_mother",
                prompt="invent a new person",
                media_style="new_digital_anime",
                output_dir=tmp_path,
                output_path=still,
            )
        )
    )

    assert result.success is True
    assert still.read_bytes() == original
    assert not still.with_name(f"{still.stem}.gen-staging{still.suffix}").exists()
    assert not list(still.parent.glob(f".{still.stem}.gen-staging.*{still.suffix}"))


def test_cast_handler_does_not_double_stage_revision_output(tmp_path: Path) -> None:
    staged = tmp_path / "cast" / ".mwrs.unique.png"
    handler = CastImageHandler(replicate_token="rep-token")
    downloaded_to: list[Path] = []

    async def fake_chain(*_args, **_kwargs):
        return {"id": "pred", "status": "succeeded", "output": "https://x/y.png"}, "model"

    async def fake_download(_url: str, output_path: Path) -> Path:
        downloaded_to.append(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(_png_bytes())
        return output_path

    handler._run_model_chain = fake_chain  # type: ignore[method-assign]
    handler.download_output = fake_download  # type: ignore[method-assign]

    result = asyncio.run(
        handler.generate(
            CastImageInput(
                cast_id="cast_revision",
                prompt="authorized revision render",
                media_style="new_digital_anime",
                output_dir=tmp_path,
                output_path=staged,
            )
        )
    )

    assert result.success is True
    assert downloaded_to == [staged]
    assert staged.is_file()
    assert not list(staged.parent.glob("*.gen-staging.*"))
