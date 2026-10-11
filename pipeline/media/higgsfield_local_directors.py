"""Local Studio wiring for the real Morpheus directors.

The factory is deliberately opt-in: account connectivity is not spend
authority. Electron/CLI callers must set the explicit local media authorization
flag after their approval/budget gate has passed.
"""
from __future__ import annotations

import os
import json
import hashlib
from pathlib import Path
from typing import Any

from pipeline.directing.native_frame_director import NativeFrameDirector
from pipeline.directing.native_video_director import NativeVideoDirector
from pipeline.media.higgsfield_cli_adapter import HiggsfieldCLIAdapter
from pipeline.directing.story_context import load_story_context, save_story_context
from pipeline.handlers.models import CastImageInput, LocationGridInput
from pipeline.media_style import lead_with_media_style_prefix, resolve_media_style_prefix


_UPLOAD_LOCK = ("Identity lock: the supplied reference image is the only source of truth "
                "for face, build, physiology, species, or object identity. Do not rewrite it from prose.")


def _authored_reference_prompt(role: str, cid: str, value: dict[str, Any], *, uploaded: bool = False,
                               parent: dict[str, Any] | None = None, media_style: str | None = None) -> str:
    """File-first adaptation of the baseline reference prompt contract.

    Only Story Context-authored fields are admitted; world labels and renderer
    invention are deliberately excluded. This keeps the local path honest
    without importing the cloud Story Atom graph.
    """
    name = str(value.get("name") or value.get("label") or cid).strip()
    description = str(value.get("description") or value.get("appearance") or "").strip()
    if role == "cast_age":
        body = f"Age-of-life variant for {name}. Preserve the same identity; change only age of life."
    elif role == "cast_state":
        wardrobe = value.get("wardrobe") or value.get("clothing") or value.get("condition") or ""
        body = f"Wardrobe/state variant for {name}. Same person and age. Wardrobe and surface condition only: {wardrobe}."
    elif role in {"prop", "prop_mode"}:
        function = str(value.get("function") or "").strip()
        body = f"{name}. {description}" + (f" Function/state: {function}." if function else "")
    elif role == "location_tour":
        parent_text = str((parent or {}).get("description") or "").strip()
        body = f"{name}. {description or parent_text} Render a six-view location tour with explicit north/south high, eye, and low camera cells."
    else:
        body = f"{name}. {description}"
    constraint = {
        "cast": "Full-body identity reference, neutral pose, plain white-gray background, no extra people.",
        "cast_age": "Full-body identity reference, plain background, same person.",
        "cast_state": "Full-body wardrobe/state reference, plain background, same person and age.",
        "prop": "One clear object identity reference, square composition, no people, plain background.",
        "prop_mode": "One clear object-state identity reference, square composition, no people, plain background.",
        "location": "One empty wide establishing identity reference, landscape 16:9, no people.",
        "location_tour": "Empty location only; preserve established architecture and lighting across every cell.",
    }.get(role, "Preserve authored identity and continuity.")
    suffix = f" {_UPLOAD_LOCK}" if uploaded else ""
    prompt = f"Morpheus {role} reference. Preserve authored identity and continuity. {body} {constraint} Do not add labels, UI, watermarks, or invented entities.{suffix}".strip()
    # The project's style leads every reference too; live styles open with "live action".
    return lead_with_media_style_prefix(prompt, resolve_media_style_prefix(None, media_style))


def create_higgsfield_directors(project_dir: Path | str) -> dict[str, Any]:
    if os.getenv("MORPHEUSWIRE_LOCAL_MEDIA_AUTHORIZED") != "1":
        raise RuntimeError("Higgsfield media authorization is required before constructing paid directors.")
    adapter = HiggsfieldCLIAdapter()
    return {
        "adapter": adapter,
        "references": HiggsfieldReferenceDirector(project_dir, adapter),
        "frame": NativeFrameDirector(project_dir, handler=adapter),
        "video": NativeVideoDirector(project_dir, handler=adapter),
    }


def _split_location_variants(grid_path: Path, project_dir: Path, location_id: str) -> list[str]:
    """Persist deterministic 2x3 location-tour crops from the accepted grid."""
    try:
        from PIL import Image
        image = Image.open(grid_path)
    except Exception as exc:
        raise RuntimeError(f"location grid cannot be evaluated for variants: {type(exc).__name__}") from exc
    variants_dir = project_dir / "locations" / "variants"
    variants_dir.mkdir(parents=True, exist_ok=True)
    width, height = image.size
    names = ("north_high", "north_eye", "north_low", "south_high", "south_eye", "south_low")
    paths: list[str] = []
    for index, name in enumerate(names):
        row, col = divmod(index, 3)
        crop = image.crop((col * width // 3, row * height // 2, (col + 1) * width // 3, (row + 1) * height // 2))
        path = variants_dir / f"{location_id}_{name}.png"
        crop.save(path)
        paths.append(path.relative_to(project_dir).as_posix())
    return paths


class HiggsfieldReferenceDirector:
    """Generate Story Atom cast, prop, and location references through CLI."""

    def __init__(self, project_dir: Path | str, adapter: HiggsfieldCLIAdapter):
        self.project_dir = Path(project_dir).resolve()
        self.adapter = adapter

    async def run(self, **_: Any) -> dict[str, Any]:
        context = load_story_context(self.project_dir)
        rendered: list[str] = []
        execution: dict[str, Any] = {"format": "morpheus.local_reference_execution/v1", "items": []}

        def record(role: str, cid: str, path: Path, text: str, model: str) -> None:
            execution["items"].append({"role": role, "id": cid, "path": str(path.relative_to(self.project_dir).as_posix()),
                "prompt": text, "prompt_sha256": hashlib.sha256(text.encode()).hexdigest(), "model": model,
                "status": "complete"})
            target = self.project_dir / "morpheus_reference_execution.json"
            target.write_text(json.dumps(execution, indent=2) + "\n", encoding="utf-8")

        async with self.adapter:
            for cid, cast in context.cast.items():
                existing = cast.get("reference_image")
                if existing and (self.project_dir / existing).is_file():
                    rendered.append(str(existing)); continue
                text = _authored_reference_prompt("cast", cid, cast, uploaded=bool(cast.get("uploaded_base_identity")), media_style=context.media_style)
                output = await self.adapter.generate(CastImageInput(
                    cast_id=cid, prompt=text,
                    media_style=context.media_style, output_dir=self.project_dir,
                    aspect_ratio="9:16"))
                if not output.image_path or not Path(output.image_path).is_file(): raise RuntimeError(f"cast reference failed: {cid}")
                cast["reference_image"] = str(Path(output.image_path).relative_to(self.project_dir).as_posix())
                rendered.append(cast["reference_image"])
                record("cast", cid, Path(output.image_path), text, output.model_used)
            for cid, prop in context.props.items():
                existing = prop.get("reference_image")
                if existing and (self.project_dir / existing).is_file():
                    rendered.append(str(existing)); continue
                text = _authored_reference_prompt("prop", cid, prop, uploaded=bool(prop.get("uploaded_base_identity")), media_style=context.media_style)
                output = await self.adapter.generate(CastImageInput(
                    cast_id=cid, prompt=text,
                    media_style=context.media_style, output_dir=self.project_dir,
                    output_path=self.project_dir / "props" / "generated" / f"{cid}.png", aspect_ratio="1:1"))
                if not output.image_path or not Path(output.image_path).is_file(): raise RuntimeError(f"prop reference failed: {cid}")
                prop["reference_image"] = str(Path(output.image_path).relative_to(self.project_dir).as_posix())
                rendered.append(prop["reference_image"])
                record("prop", cid, Path(output.image_path), text, output.model_used)
            for cid, location in context.locations.items():
                existing = location.get("reference_image")
                if existing and (self.project_dir / existing).is_file():
                    rendered.append(str(existing)); continue
                text = _authored_reference_prompt("location_tour", cid, location, uploaded=bool(location.get("uploaded_base_identity")), media_style=context.media_style)
                output = await self.adapter.generate(LocationGridInput(
                    location_id=cid, prompt=text,
                    output_dir=self.project_dir))
                if not output.image_path or not Path(output.image_path).is_file(): raise RuntimeError(f"location reference failed: {cid}")
                location["reference_image"] = str(Path(output.image_path).relative_to(self.project_dir).as_posix())
                rendered.append(location["reference_image"])
                record("location", cid, Path(output.image_path), text, output.model_used)
                variants = _split_location_variants(Path(output.image_path), self.project_dir, cid)
                location["direction_variants"] = variants
                location["tour_family"] = {
                    "format": "morpheus.location_tour/v1",
                    "cells": ["north_high", "north_eye", "north_low", "south_high", "south_eye", "south_low"],
                    "source_grid": location["reference_image"],
                }
                execution["items"][-1]["variants"] = variants
                (self.project_dir / "morpheus_reference_execution.json").write_text(json.dumps(execution, indent=2) + "\n", encoding="utf-8")
        save_story_context(self.project_dir, context)
        return {"rendered": rendered, "count": len(rendered)}
