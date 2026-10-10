import asyncio
import json
from pathlib import Path

from pipeline.media.higgsfield_local_directors import HiggsfieldReferenceDirector, _authored_reference_prompt
from pipeline.handlers.models import CastImageOutput, LocationGridOutput


class FakeAdapter:
    async def __aenter__(self): return self
    async def __aexit__(self, *args): return None

    async def generate(self, inp):
        if hasattr(inp, "cast_id"):
            path = inp.output_path or (inp.output_dir / "cast" / "composites" / f"{inp.cast_id}_ref.png")
            path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(b"image")
            return CastImageOutput(success=True, model_used="text2image_soul_v2", cast_id=inp.cast_id, image_path=path)
        path = inp.output_dir / "locations" / f"{inp.location_id}_grid.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        from PIL import Image
        Image.new("RGB", (60, 40), "white").save(path)
        return LocationGridOutput(success=True, model_used="text2image_soul_v2", location_id=inp.location_id, image_path=path)


def test_reference_director_assembles_identity_prompts_and_persists_receipt(tmp_path):
    (tmp_path / "story_context.json").write_text(json.dumps({
        "project_id": "p", "name": "P", "scope": "film", "media_style": "live_clear", "aspect_ratio": "16:9",
        "cast": {"cast_1": {"name": "Mara", "description": "adult woman"}},
        "props": {"prop_1": {"name": "Envelope", "description": "paper envelope"}},
        "locations": {"loc_1": {"name": "Kitchen", "description": "quiet dawn kitchen"}},
        "events": [],
    }), encoding="utf-8")
    result = asyncio.run(HiggsfieldReferenceDirector(tmp_path, FakeAdapter()).run())
    assert result["count"] == 3
    receipt = json.loads((tmp_path / "morpheus_reference_execution.json").read_text(encoding="utf-8"))
    assert [row["role"] for row in receipt["items"]] == ["cast", "prop", "location"]
    assert all("Preserve authored identity" in row["prompt"] for row in receipt["items"])


def test_reference_prompt_preserves_baseline_identity_and_variant_rules():
    cast = _authored_reference_prompt("cast", "cast_1", {"name": "Mara", "description": "adult woman"}, uploaded=True)
    state = _authored_reference_prompt("cast_state", "cast_1_state", {"name": "Mara", "wardrobe": "wet coat"})
    prop = _authored_reference_prompt("prop_mode", "prop_1_mode", {"name": "Envelope", "appearance": "sealed", "function": "letter"})
    tour = _authored_reference_prompt("location_tour", "loc_1", {"name": "Kitchen", "description": "dawn kitchen"})
    assert "Identity lock" in cast
    assert "same person and age" in state
    assert "sealed" in prop and "letter" in prop
    assert "north/south high, eye, and low" in tour


def test_location_tour_metadata_is_durable(tmp_path):
    (tmp_path / "story_context.json").write_text(json.dumps({
        "project_id": "p", "name": "P", "scope": "film", "media_style": "live_clear", "aspect_ratio": "16:9",
        "cast": {}, "props": {}, "locations": {"loc_1": {"name": "Kitchen", "description": "dawn kitchen"}}, "events": [],
    }), encoding="utf-8")
    asyncio.run(HiggsfieldReferenceDirector(tmp_path, FakeAdapter()).run())
    context = json.loads((tmp_path / "story_context.json").read_text(encoding="utf-8"))
    tour = context["locations"]["loc_1"]["tour_family"]
    assert tour["format"] == "morpheus.location_tour/v1"
    assert tour["cells"] == ["north_high", "north_eye", "north_low", "south_high", "south_eye", "south_low"]
