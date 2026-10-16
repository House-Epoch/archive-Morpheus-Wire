"""Voiceover through the Higgsfield CLI (ElevenLabs text-to-speech).

The director writes a short script (one or more lines, each with a voice
name); the creator approves it in the chat; this module renders it with the
``voiceover`` route (Eleven v4, falling back to Eleven v4 Turbo), saves the file
under ``media/audio`` and registers it as the VO track so the final cut lays it
over the story.
"""

from __future__ import annotations

import json
import math
import shutil
import time
import hashlib
from pathlib import Path
from typing import Any

from pipeline.media.audio_tracks import compose_timed_voiceover, probe_seconds, register_audio_track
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


def normalize_script(script: Any) -> list[dict[str, Any]]:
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
            line: dict[str, Any] = {"text": text, "voice": str(item.get("voice") or "").strip()}
            if item.get("dialogue_id"):
                line["dialogue_id"] = str(item["dialogue_id"])
            if item.get("moment_id"):
                line["moment_id"] = str(item["moment_id"])
            if item.get("start_sec") is not None:
                try:
                    start = float(item["start_sec"])
                except (TypeError, ValueError) as exc:
                    raise VoiceoverError("Voiceover cue start times must be numbers.") from exc
                if not math.isfinite(start) or start < 0:
                    raise VoiceoverError("Voiceover cue start times must be finite and nonnegative.")
                line["start_sec"] = start
            lines.append(line)
    if not lines:
        raise VoiceoverError("The voiceover script has no lines.")
    if any("start_sec" in line for line in lines) and not all("start_sec" in line for line in lines):
        raise VoiceoverError("Either every voiceover line needs a start time or none may have one.")
    if all("start_sec" in line for line in lines):
        starts = [line["start_sec"] for line in lines]
        if any(right <= left for left, right in zip(starts, starts[1:])):
            raise VoiceoverError("Timed voiceover starts must increase in script order.")
        if not all(line.get("dialogue_id") and line.get("moment_id") for line in lines):
            raise VoiceoverError("Timed voiceover lines need both dialogue IDs and story moment IDs.")
        if not all(line.get("voice") for line in lines):
            raise VoiceoverError("Timed voiceover lines need an explicit reviewed voice.")
    ids = [line["dialogue_id"] for line in lines if line.get("dialogue_id")]
    if len(ids) != len(set(ids)):
        raise VoiceoverError("Voiceover dialogue IDs must be unique.")
    return lines


def resolve_voices(lines: list[dict[str, Any]], voices: list[dict[str, str]]) -> list[dict[str, Any]]:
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
        resolved.append({**line, "voice_id": voice["id"], "voice_type": voice["voice_type"], "voice": voice["name"]})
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


def _account_balance(adapter: Any, binary: str) -> float:
    response = adapter._run(binary, ["account", "status", "--json"], timeout=60)
    if response.returncode:
        raise VoiceoverError("Higgsfield balance could not be read; refusing the next voiceover job.")
    try:
        return float(json.loads(response.stdout)["credits"])
    except (ValueError, KeyError, TypeError) as exc:
        raise VoiceoverError("Higgsfield returned an unreadable balance; refusing the next voiceover job.") from exc


def _quoted_credits(adapter: Any, binary: str, model: str, dialogue: str) -> float:
    response = adapter._run(binary, ["generate", "cost", model, "--dialogue", dialogue, "--json"], timeout=120)
    if response.returncode:
        raise VoiceoverError(f"Could not quote {model}: {response.stderr.strip()[:250]}")
    try:
        quote = float(json.loads(response.stdout)["credits"])
    except (ValueError, KeyError, TypeError) as exc:
        raise VoiceoverError(f"{model} returned an unreadable quote.") from exc
    if quote < 0 or not math.isfinite(quote):
        raise VoiceoverError(f"{model} returned an invalid quote.")
    return quote


def _timed_script_digest(line: dict[str, Any]) -> str:
    stable = {key: line.get(key) for key in ("dialogue_id", "text", "voice_id", "voice_type", "start_sec")}
    return hashlib.sha256(json.dumps(stable, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def _generate_timed_voiceover(root: Path, lines: list[dict[str, Any]], adapter: Any, binary: str,
                              route: dict[str, Any], output_name: str) -> dict[str, Any]:
    from pipeline.local_media_state import LocalMediaLedger, agreed_video_duration_seconds
    from pipeline.media.higgsfield_cli_adapter import HiggsfieldProviderError

    duration = agreed_video_duration_seconds(root)
    if any(float(line["start_sec"]) >= duration for line in lines):
        raise VoiceoverError("A narration cue starts at or beyond the agreed video duration.")
    try:
        story = json.loads((root / "story_context.json").read_text(encoding="utf-8"))
        cut_data = json.loads((root / "story" / "cut.json").read_text(encoding="utf-8"))
        events = {str(event.get("cid")): event for event in story.get("events") or []}
        cut = list(cut_data.get("moments") or [])
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        raise VoiceoverError("The current story context and cut must be readable before timed voiceover.") from exc
    for line in lines:
        moment_id = str(line["moment_id"])
        event = events.get(moment_id)
        if not event or moment_id not in cut:
            raise VoiceoverError(f"Timed voiceover moment {moment_id} is not present in the current cut.")
        event_dialogue = {str(item.get("cid") or item.get("dlg_id") or item.get("id") or "")
                          for item in event.get("dialogue") or [] if isinstance(item, dict)}
        if str(line["dialogue_id"]) not in event_dialogue:
            raise VoiceoverError(f"Timed dialogue {line['dialogue_id']} is not attached to story moment {moment_id}.")
    ledger = LocalMediaLedger(root)
    handoff = ledger.current_handoff()
    if ledger.handoff_kind() != "chr" or not handoff:
        raise VoiceoverError("A current CHR-bound media ledger is required before voiceover generation.")

    prepared = []
    for index, line in enumerate(lines, 1):
        dialogue = json.dumps([{"text": line["text"], "voice_id": line["voice_id"],
                                "voice_type": line["voice_type"]}], ensure_ascii=False)
        item_id = line.get("dialogue_id") or f"voiceover_line_{index:02d}"
        quotes = {model: _quoted_credits(adapter, binary, model, dialogue)
                  for model in (route["model"], route["fallback"])}
        prepared.append((line, dialogue, str(item_id), quotes, _timed_script_digest(line)))

    start_balance = _account_balance(adapter, binary)
    ledger_snapshot = ledger.items_snapshot()
    unresolved = [item_id for item_id, entry in ledger_snapshot.items()
                  if str(item_id).startswith("voiceover:")
                  and entry.get("handoff_sha256") == handoff
                  and (entry.get("status") == "reserved" or (
                      entry.get("status") == "failed"
                      and abs(float((entry.get("metadata") or {}).get("observed_credit_delta") or 0.0)) > 0.05) or (
                      entry.get("status") == "completed"
                      and "observed_credit_delta" in (entry.get("metadata") or {})
                      and abs(float((entry.get("metadata") or {}).get("observed_credit_delta") or 0.0)
                              - float((entry.get("metadata") or {}).get("quoted_credits") or 0.0)) > 0.05))]
    if unresolved:
        raise VoiceoverError("Prior voiceover charges require reconciliation before any line can be submitted: "
                             + ", ".join(unresolved[:6]))
    primary_total = 0.0
    for item in prepared:
        previous = ledger.get(f"voiceover:{item[2]}")
        artifact_path = (root / previous.get("artifact", "")) if previous else None
        if (previous and previous.get("status") == "completed"
                and (previous.get("metadata") or {}).get("script_sha256") == item[4]
                and artifact_path is not None and artifact_path.is_file()):
            continue
        primary_total += item[3][route["model"]]
    if primary_total > start_balance:
        raise VoiceoverError(f"The primary voiceover quote ({primary_total:.2f}) exceeds available credits.")

    audio_dir = root / "media" / "audio"
    rendered: list[dict[str, Any]] = []
    actual_spend = 0.0
    attempt_rows = []
    for index, (line, dialogue, item_id, quotes, line_digest) in enumerate(prepared):
        entry = ledger.get(f"voiceover:{item_id}")
        if entry and entry.get("status") == "reserved":
            raise VoiceoverError(f"Voiceover item {item_id} has an unresolved reservation; reconcile it before retrying.")
        if entry and entry.get("status") == "failed" and (entry.get("metadata") or {}).get("script_sha256") == line_digest:
            raise VoiceoverError(f"Voiceover item {item_id} already failed for this script; automatic repeat is blocked.")
        artifact = root / entry.get("artifact", "") if entry and entry.get("artifact") else None
        if (entry and entry.get("status") == "completed" and (entry.get("metadata") or {}).get("script_sha256") == line_digest
                and artifact is not None and artifact.is_file()):
            audio_path = artifact
            model_used = (entry.get("metadata") or {}).get("model")
            quote_used = float(entry.get("quote") or 0.0)
        else:
            audio_path = None
            model_used = None
            quote_used = 0.0
            for attempt_index, model in enumerate((route["model"], route["fallback"])):
                quote = quotes[model]
                job_key = f"voiceover:{item_id}"
                metadata = {"kind": "voiceover_line", "model": model, "script_sha256": line_digest,
                            "dialogue_id": item_id, "start_sec": float(line["start_sec"]), "voice": line["voice"]}
                try:
                    ledger.reserve(job_key, handoff_sha256=handoff, quote=quote, metadata=metadata)
                except Exception as exc:
                    raise VoiceoverError(f"Could not reserve voiceover line {item_id}; no provider request was sent.") from exc
                try:
                    before = _account_balance(adapter, binary)
                except Exception as exc:
                    raise VoiceoverError(f"Could not read balance for {item_id}; no provider request was sent and its reservation remains unresolved.") from exc
                try:
                    response = adapter._run(binary, ["generate", "create", model, "--dialogue", dialogue,
                                                     "--wait", "--json"], timeout=1200)
                    if response.returncode:
                        raise HiggsfieldProviderError(
                            f"{model} generation failed (exit {response.returncode}): {response.stderr.strip()[:200]}")
                    try:
                        result_url = adapter._result_url(json.loads(response.stdout))
                    except (ValueError, RuntimeError) as exc:
                        raise HiggsfieldProviderError(f"{model} returned no usable voice result.") from exc
                except HiggsfieldProviderError as exc:
                    try:
                        after = _account_balance(adapter, binary)
                    except Exception as balance_exc:
                        raise VoiceoverError(f"Could not reconcile the failed {model} charge for {item_id}; its reservation remains unresolved.") from balance_exc
                    delta = before - after
                    ledger.fail(job_key=job_key, error=str(exc), metadata={**metadata, "observed_credit_delta": delta})
                    if abs(delta) > 0.05:
                        raise VoiceoverError(f"Unexpected {delta:.2f}-credit change after failed {model} line {item_id}; stopped before fallback.") from exc
                    attempt_rows.append({**metadata, "status": "failed", "error": str(exc), "quote": quote})
                    if attempt_index == 1:
                        raise VoiceoverError(f"Voiceover line {item_id} failed on both documented models.") from exc
                    continue
                except Exception as exc:
                    raise VoiceoverError(f"Could not determine whether {model} accepted {item_id}; its reservation remains unresolved for reconciliation.") from exc

                parts_dir = audio_dir / "voiceover_parts"
                try:
                    parts_dir.mkdir(parents=True, exist_ok=True)
                except Exception as exc:
                    raise VoiceoverError(f"{model} returned a result for {item_id}, but project storage is unavailable; its reservation remains unresolved.") from exc
                try:
                    after = _account_balance(adapter, binary)
                except Exception as exc:
                    raise VoiceoverError(f"{model} returned a result for {item_id}, but its charge could not be reconciled; the reservation remains unresolved.") from exc
                delta = before - after
                suffix = Path(result_url.split("?", 1)[0]).suffix or ".mp3"
                audio_path = parts_dir / f"{item_id}{suffix}"
                try:
                    adapter._persist_result(result_url, audio_path)
                    ledger.checkpoint(job_key, artifact=audio_path, metadata={**metadata, "quoted_credits": quote})
                except Exception as exc:
                    raise VoiceoverError(f"{model} returned a result for {item_id}, but local persistence failed; the reservation remains unresolved for recovery.") from exc
                if abs(delta - quote) > 0.05:
                    ledger.checkpoint(job_key, artifact=audio_path,
                                      metadata={**metadata, "quoted_credits": quote, "observed_credit_delta": delta})
                    raise VoiceoverError(f"Unexpected voiceover charge for {item_id}: quote {quote:.2f}, observed {delta:.2f}; stopped.")
                actual_spend += delta
                attempt_rows.append({**metadata, "status": "completed", "quote": quote, "observed_credit_delta": delta,
                                     "path": audio_path.relative_to(root).as_posix()})
                model_used, quote_used = model, quote
                break
            if audio_path is None:
                raise VoiceoverError(f"Voiceover line {item_id} did not produce audio.")

        line_seconds = probe_seconds(audio_path)
        next_start = float(lines[index + 1]["start_sec"]) if index + 1 < len(lines) else duration
        available = next_start - float(line["start_sec"])
        if line_seconds > available + 0.05:
            raise VoiceoverError(f"Voiceover line {item_id} is {line_seconds:.2f}s but its next cue begins in {available:.2f}s. "
                                 "The paid line was preserved; adjust the script or timing before retrying.")
        rendered.append({"dialogue_id": item_id, "start_sec": float(line["start_sec"]), "path": audio_path,
                         "duration_sec": line_seconds, "model": model_used, "quoted_credits": quote_used,
                         "voice": line["voice"], "text": line["text"]})

    pending = root / PENDING_SCRIPT
    if not pending.is_file():
        raise VoiceoverError("The review draft is missing; refusing to synthesize an unreviewed script.")
    approved = json.loads(pending.read_text(encoding="utf-8")).get("lines")
    if normalize_script(approved) != normalize_script([
            {"dialogue_id": line.get("dialogue_id"), "moment_id": line.get("moment_id"),
             "start_sec": line.get("start_sec"), "text": line["text"], "voice": line["voice"]}
            for line in lines]):
        raise VoiceoverError("The approved review draft changed during preparation; no voiceover master was composed.")
    target = audio_dir / output_name
    if target.suffix.lower() != ".mp3":
        target = target.with_suffix(".mp3")
    composed = compose_timed_voiceover(root, rendered, duration_sec=duration, output=target)
    script_copy = audio_dir / "voiceover_script_approved.json"
    shutil.copy2(pending, script_copy)
    line_schedule = [{key: line[key] for key in ("dialogue_id", "start_sec", "duration_sec", "path", "model", "voice")}
                     for line in rendered]
    track = register_audio_track(root, composed, track="VO", name="Voiceover",
                                 extra={"lines": len(rendered), "line_schedule": line_schedule,
                                        "models": sorted({str(line["model"]) for line in rendered}),
                                        "voices": sorted({str(line["voice"]) for line in rendered})})
    receipt = {"at": time.time(), "models": sorted({str(line["model"]) for line in rendered}),
               "quoted_credits": actual_spend, "lines": len(rendered), "line_schedule": line_schedule,
               "path": track["path"], "attempts": attempt_rows}
    with (root / RECEIPTS).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(receipt, ensure_ascii=False) + "\n")
    pending.unlink(missing_ok=True)
    return {"ok": True, "track": track, "models": receipt["models"], "quoted_credits": actual_spend,
            "lines": lines, "line_schedule": line_schedule}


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
    adapter, binary = _adapter()
    route = HIGGSFIELD_MEDIA_ROUTES["voiceover"]
    if lines and "start_sec" in lines[0]:
        return _generate_timed_voiceover(root, lines, adapter, binary, route, output_name)
    dialogue = json.dumps([{k: line[k] for k in ("text", "voice_id", "voice_type")} for line in lines], ensure_ascii=False)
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
