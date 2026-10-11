"""Voiceover through the Higgsfield CLI (ElevenLabs text-to-speech).

The director writes a short script (one or more lines, each with a voice
name); the creator approves it in the chat; this module renders it with the
``voiceover`` route (Eleven v4, falling back to Eleven v4 Turbo), saves the file
under ``media/audio`` and registers it as the VO track so the final cut lays it
over the story.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from pipeline.media.audio_tracks import register_audio_track
from pipeline.media.higgsfield_routes import HIGGSFIELD_MEDIA_ROUTES

PENDING_SCRIPT = Path("media") / "audio" / "voiceover_script.json"
RECEIPTS = Path("media") / "audio" / "voiceover_receipts.jsonl"
VOICE_CACHE = Path.home() / ".morpheuswire" / "higgsfield_voices.json"
VOICE_CACHE_SECONDS = 24 * 3600
MAX_LINES = 40
MAX_LINE_CHARS = 600


class VoiceoverError(RuntimeError):
    pass


def _adapter():
    from pipeline.media.higgsfield_cli_adapter import HiggsfieldCLIAdapter

    adapter = HiggsfieldCLIAdapter()
    binary = adapter.locate_binary()
    if not binary:
        raise VoiceoverError("The Higgsfield CLI is not installed. Connect it in Settings › Higgsfield.")
    return adapter, binary


def list_voices(*, refresh: bool = False) -> list[dict[str, str]]:
    """Preset and cloned voices on the Higgsfield account, cached for a day."""
    if not refresh and VOICE_CACHE.is_file() and time.time() - VOICE_CACHE.stat().st_mtime < VOICE_CACHE_SECONDS:
        try:
            cached = json.loads(VOICE_CACHE.read_text(encoding="utf-8"))
            if isinstance(cached, list) and cached:
                return cached
        except ValueError:
            pass
    adapter, binary = _adapter()
    response = adapter._run(binary, ["voices", "list", "--json"], timeout=60)
    if response.returncode:
        raise VoiceoverError(f"Higgsfield voices could not be listed (CLI exit {response.returncode}).")
    payload = json.loads(response.stdout)
    items = payload if isinstance(payload, list) else payload.get("items") or payload.get("voices") or []
    voices = [{"id": v["id"], "name": v.get("name") or v["id"], "voice_type": v.get("voice_type") or "preset"}
              for v in items if isinstance(v, dict) and v.get("id") and v.get("status", "completed") == "completed"]
    if not voices:
        raise VoiceoverError("The Higgsfield account returned no voices.")
    VOICE_CACHE.parent.mkdir(parents=True, exist_ok=True)
    VOICE_CACHE.write_text(json.dumps(voices), encoding="utf-8")
    return voices


def normalize_script(script: Any) -> list[dict[str, str]]:
    """Accept a string or a list of {text, voice}; return clean lines."""
    if isinstance(script, str):
        script = [{"text": line} for line in script.splitlines()]
    if not isinstance(script, list):
        raise VoiceoverError("A voiceover script is a list of lines.")
    lines = []
    for item in script[:MAX_LINES]:
        if isinstance(item, str):
            item = {"text": item}
        if not isinstance(item, dict):
            continue
        text = " ".join(str(item.get("text") or "").split())[:MAX_LINE_CHARS]
        if text:
            lines.append({"text": text, "voice": str(item.get("voice") or "").strip()})
    if not lines:
        raise VoiceoverError("The voiceover script has no lines.")
    return lines


def resolve_voices(lines: list[dict[str, str]], voices: list[dict[str, str]]) -> list[dict[str, str]]:
    """Map each line's voice name (or id) to a Higgsfield voice; default to the first voice used."""
    by_name = {v["name"].lower(): v for v in voices}
    by_id = {v["id"]: v for v in voices}
    default = None
    resolved = []
    for line in lines:
        wanted = line.get("voice", "")
        voice = by_id.get(wanted) or by_name.get(wanted.lower()) if wanted else None
        if wanted and voice is None:
            raise VoiceoverError(f"Unknown voice '{wanted}'. Pick one from the voice list.")
        voice = voice or default or voices[0]
        default = default or voice
        resolved.append({"text": line["text"], "voice_id": voice["id"], "voice_type": voice["voice_type"], "voice": voice["name"]})
    return resolved


def save_pending_script(project_root: Path, script: Any, *, title: str = "Voiceover") -> dict[str, Any]:
    """Record the script the creator is being asked to approve."""
    root = Path(project_root)
    lines = normalize_script(script)
    path = root / PENDING_SCRIPT
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"title": title, "lines": lines}
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload


def generate_voiceover(project_root: Path, *, script: Any = None, authorized: bool = False,
                       output_name: str = "voiceover.mp3") -> dict[str, Any]:
    """Render the (pending or given) script and register it as the VO track. Spends credits."""
    root = Path(project_root).resolve()
    if not authorized:
        raise VoiceoverError("Voiceover spends Higgsfield credits; it needs the creator's approval.")
    if script is None:
        pending = root / PENDING_SCRIPT
        if not pending.is_file():
            raise VoiceoverError("There is no voiceover script waiting for approval.")
        script = json.loads(pending.read_text(encoding="utf-8")).get("lines")
    lines = resolve_voices(normalize_script(script), list_voices())
    dialogue = json.dumps([{k: line[k] for k in ("text", "voice_id", "voice_type")} for line in lines], ensure_ascii=False)
    adapter, binary = _adapter()
    route = HIGGSFIELD_MEDIA_ROUTES["voiceover"]
    errors = []
    for model in (route["model"], route["fallback"]):
        quote = None
        cost = adapter._run(binary, ["generate", "cost", model, "--dialogue", dialogue, "--json"], timeout=120)
        if cost.returncode == 0:
            try:
                quote = float(json.loads(cost.stdout)["credits"])
            except (ValueError, KeyError, TypeError):
                quote = None
        response = adapter._run(binary, ["generate", "create", model, "--dialogue", dialogue, "--wait", "--json"], timeout=900)
        if response.returncode:
            errors.append(f"{model}: CLI exit {response.returncode} {response.stderr.strip()[:200]}")
            continue
        try:
            result_url = adapter._result_url(json.loads(response.stdout))
        except (ValueError, RuntimeError) as exc:
            errors.append(f"{model}: {exc}")
            continue
        suffix = Path(result_url.split("?", 1)[0]).suffix or ".mp3"
        target = root / "media" / "audio" / (Path(output_name).stem + suffix)
        adapter._persist_result(result_url, target)
        track = register_audio_track(root, target, track="VO", name="Voiceover",
                                     extra={"model": model, "voices": sorted({l["voice"] for l in lines}), "lines": len(lines)})
        receipt = {"at": time.time(), "model": model, "quoted_credits": quote, "lines": len(lines), "path": track["path"]}
        with (root / RECEIPTS).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(receipt) + "\n")
        (root / PENDING_SCRIPT).unlink(missing_ok=True)
        return {"ok": True, "track": track, "model": model, "quoted_credits": quote, "lines": lines}
    raise VoiceoverError("Voiceover failed: " + "; ".join(errors))
