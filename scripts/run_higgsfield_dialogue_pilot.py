"""Run exactly one authorized four-output Higgsfield dialogue pilot."""
from __future__ import annotations

import asyncio
import json
import sys
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline.directing.story_context import load_story_context
from pipeline.handlers.models import CastImageInput, LocationGridInput, VideoClipInput
from pipeline.media.higgsfield_budget import HiggsfieldBudgetGuard
from pipeline.media.higgsfield_cli_adapter import HiggsfieldCLIAdapter


PROJECT = ROOT / "projects" / "local_higgsfield_dialogue_pilot_20261010"
CAP = 28.31


async def main() -> None:
    context = load_story_context(PROJECT)
    assert len(context.events) == 1 and context.events[0].get("dialogue"), "Pilot requires one non-empty dialogue event"
    event = context.events[0]
    dialogue = event["dialogue"][0]
    dialogue_text = f'{dialogue.get("speaker_name")}: {dialogue.get("text")}'
    context_bytes = json.dumps(context.to_dict(), sort_keys=True, separators=(",", ":")).encode()
    handoff = {"format": "morpheus.local_director_handoff/v1", "project_id": context.project_id,
        "source": "story_atom.wave_3_5_chr", "authority": "morpheus.directors_only",
        "context_sha256": hashlib.sha256(context_bytes).hexdigest(), "chronology_ids": ["chr_0001"],
        "chronology_sequences": [1], "dialogue": [dialogue]}
    (PROJECT / "morpheus_director_handoff.json").write_text(json.dumps(handoff, indent=2) + "\n", encoding="utf-8")

    adapter = HiggsfieldCLIAdapter()
    budget = HiggsfieldBudgetGuard(PROJECT / "higgsfield_budget.json", CAP)
    outputs = []

    async def submit(key: str, quote: float, input_value):
        budget.pre_submit(job_key=key, quote=quote)
        result = await adapter.generate(input_value)
        path = getattr(result, "image_path", None) or getattr(result, "video_path", None)
        budget.record(job_key=key, model=getattr(result, "model_used", ""), quote=quote,
                      result={"success": result.success, "path": str(path) if path else None})
        outputs.append({"key": key, "path": str(path), "model": result.model_used, "quote": quote})
        return Path(path)

    cast = await submit("cast_mara", 0.12, CastImageInput(
        cast_id="mara", prompt="One adult woman, Mara, natural live-action portrait reference.",
        media_style="live_clear", output_dir=PROJECT,
    ))
    location = await submit("location_kitchen", 0.12, LocationGridInput(
        location_id="kitchen", prompt="Quiet dawn kitchen before sunrise, live-action location reference.",
        output_dir=PROJECT,
    ))
    frame = await submit("frame_0001", 0.12, CastImageInput(
        cast_id="frame_0001", prompt=f"Mara in the dawn kitchen. {event.get('line')}",
        media_style="live_clear", base_image=cast, output_dir=PROJECT,
        output_path=PROJECT / "frames" / "frame_0001.png",
    ))
    await submit("video_0001", 15.0, VideoClipInput(
        frame_id="frame_0001", dialogue_text=dialogue_text,
        motion_prompt="A slow push-in as Mara keeps the envelope beside the lamp.",
        frame_image_path=frame, reference_images=[cast, location], output_dir=PROJECT,
        suggested_duration=5,
    ))
    (PROJECT / "pilot_result.json").write_text(json.dumps({
        "format": "morpheus.higgsfield_dialogue_pilot/v1", "cap": CAP,
        "charged": budget.charged, "dialogue": dialogue_text, "outputs": outputs,
        "handoff": handoff,
    }, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"charged": budget.charged, "outputs": outputs, "dialogue": dialogue_text}, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
