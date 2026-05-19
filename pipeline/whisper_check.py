"""Whisper transcript checks for dialogue video-extension loops."""

from __future__ import annotations

import os
import re
from typing import Any


VIDEO_EXTENSION_TAIL_SECONDS = 3.0
VIDEO_EXTENSION_SEGMENT_SECONDS = 7.0
VIDEO_DIALOGUE_TRANSCRIPTION_ENABLED = str(
    os.getenv("SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_ENABLED") or "1"
).strip().lower() not in {"0", "false", "no", "off"}
VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER = (
    os.getenv("SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER") or "replicate"
).strip().lower()
VIDEO_DIALOGUE_TRANSCRIPTION_MODEL = (
    os.getenv("SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_MODEL")
    or (
        "vaibhavs10/incredibly-fast-whisper"
        if VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER == "replicate"
        else "whisper-1"
    )
).strip()
VIDEO_DIALOGUE_EXTENSION_MAX_ITERATIONS = max(
    1,
    int(os.getenv("SCREENWIRE_VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS") or "4"),
)
try:
    VIDEO_DIALOGUE_COMPLETION_GREEN_THRESHOLD = max(
        0.5,
        min(1.0, float(os.getenv("SCREENWIRE_VIDEO_DIALOGUE_COMPLETION_GREEN_THRESHOLD") or "0.96")),
    )
except (TypeError, ValueError):
    VIDEO_DIALOGUE_COMPLETION_GREEN_THRESHOLD = 0.96

WORD_TOKEN_RE = re.compile(r"[A-Za-z0-9']+")


def clean_dialogue_for_tracking(text: str) -> str:
    """Return dialogue text without speaker labels for transcript matching."""
    cleaned_lines: list[str] = []
    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        line = re.sub(
            r"\s*\|\s*(?:delivery|tone_delivery)\s*:?.*$",
            "",
            line,
            flags=re.IGNORECASE,
        ).strip()
        line = re.sub(r"^\s*[A-Za-z][A-Za-z0-9 _.'-]{0,48}\s*:\s*", "", line).strip()
        if line:
            cleaned_lines.append(line)
    cleaned = " ".join(cleaned_lines)
    cleaned = cleaned.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    return re.sub(r"\s+", " ", cleaned).strip().strip('"')


def word_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def dialogue_word_matches(text: str) -> list[re.Match[str]]:
    return list(WORD_TOKEN_RE.finditer(text or ""))


def dialogue_word_keys(text: str) -> list[str]:
    return [word_key(match.group(0)) for match in dialogue_word_matches(text) if word_key(match.group(0))]


def matched_dialogue_prefix_word_count(original: str, transcript: str) -> int:
    transcript_words = [word_key(match.group(0)) for match in WORD_TOKEN_RE.finditer(transcript or "")]
    transcript_words = [word for word in transcript_words if word]
    if not transcript_words:
        return 0

    original_matches = dialogue_word_matches(original)
    original_words = [word_key(match.group(0)) for match in original_matches]
    consumed = 0
    for spoken in transcript_words:
        if consumed >= len(original_words):
            break
        if spoken == original_words[consumed]:
            consumed += 1

    return consumed


def covered_dialogue_prefix(original_dialogue: str, matched_word_count: int) -> str:
    """Return the authored dialogue prefix covered by the matched word count."""
    original = clean_dialogue_for_tracking(original_dialogue)
    if matched_word_count <= 0 or not original:
        return ""
    original_matches = dialogue_word_matches(original)
    if not original_matches:
        return ""
    end_index = min(matched_word_count, len(original_matches)) - 1
    return original[: original_matches[end_index].end()].strip(" \t\n\r,.;:!?-")


def default_dialogue_ending_phrase(original_dialogue: str) -> str:
    """Return a compact final phrase that can stand in for full-line completion."""
    original = clean_dialogue_for_tracking(original_dialogue)
    if not original:
        return ""
    segments = [segment.strip() for segment in re.split(r"[.!?;:]+", original) if segment.strip()]
    candidate = segments[-1] if segments else original
    words = [match.group(0) for match in dialogue_word_matches(candidate)]
    if len(words) < 3:
        words = [match.group(0) for match in dialogue_word_matches(original)]
    return " ".join(words[-6:]).strip()


def dialogue_phrase_in_transcript(phrase: str, transcript: str) -> bool:
    phrase_words = dialogue_word_keys(phrase)
    transcript_words = dialogue_word_keys(transcript)
    if not phrase_words or not transcript_words or len(phrase_words) > len(transcript_words):
        return False
    for index in range(0, len(transcript_words) - len(phrase_words) + 1):
        if transcript_words[index:index + len(phrase_words)] == phrase_words:
            return True
    return False


def dialogue_completion_after_transcript(
    original_dialogue: str,
    transcript: str,
    *,
    ending_phrase: str = "",
    threshold: float | None = None,
) -> dict[str, Any]:
    """Measure whether Whisper indicates the authored dialogue is complete."""
    threshold = VIDEO_DIALOGUE_COMPLETION_GREEN_THRESHOLD if threshold is None else threshold
    original = clean_dialogue_for_tracking(original_dialogue)
    if not original:
        return {
            "status": "green:no_dialogue",
            "is_green": True,
            "remaining_dialogue": "",
            "match_ratio": 1.0,
            "matched_word_count": 0,
            "total_word_count": 0,
            "ending_phrase": "",
            "ending_phrase_completed": True,
        }

    original_matches = dialogue_word_matches(original)
    total_words = len(original_matches)
    consumed = matched_dialogue_prefix_word_count(original, transcript)
    match_ratio = (consumed / total_words) if total_words else 1.0
    resolved_ending_phrase = (ending_phrase or default_dialogue_ending_phrase(original)).strip()
    ending_phrase_completed = dialogue_phrase_in_transcript(resolved_ending_phrase, transcript)
    ending_phrase_word_count = len(dialogue_word_keys(resolved_ending_phrase))
    full_line_green = bool(total_words and consumed >= total_words)
    threshold_green = bool(total_words and match_ratio >= threshold and ending_phrase_completed)
    ending_phrase_green = bool(
        ending_phrase_completed
        and total_words
        and consumed >= max(total_words - ending_phrase_word_count, 0)
    )
    is_green = full_line_green or threshold_green or ending_phrase_green

    if is_green:
        remaining = ""
    elif consumed <= 0:
        remaining = original
    else:
        remaining = original[original_matches[min(consumed, total_words - 1)].start() :].lstrip(" \t\n\r,.;:!?-")
    covered_dialogue = covered_dialogue_prefix(original, consumed)

    if full_line_green:
        status = "green:full_dialogue"
    elif ending_phrase_green:
        status = "green:ending_phrase"
    elif ending_phrase_completed:
        status = "needs_extension:ending_phrase_without_prefix"
    elif transcript and transcript.strip():
        status = "needs_extension"
    else:
        status = "needs_extension:no_transcript"

    return {
        "status": status,
        "is_green": is_green,
        "remaining_dialogue": remaining,
        "match_ratio": round(match_ratio, 4),
        "matched_word_count": consumed,
        "total_word_count": total_words,
        "covered_dialogue": covered_dialogue,
        "ending_phrase": resolved_ending_phrase,
        "ending_phrase_completed": ending_phrase_completed,
    }


def remaining_dialogue_after_transcript(
    original_dialogue: str,
    transcript: str,
    *,
    threshold: float | None = None,
) -> str:
    """Subtract the spoken transcript from the front of the authored line."""
    return str(
        dialogue_completion_after_transcript(
            original_dialogue,
            transcript,
            threshold=threshold,
        ).get("remaining_dialogue") or ""
    )


def dialogue_transcription_can_track(
    *,
    dry_run: bool = False,
    enabled: bool | None = None,
    provider: str | None = None,
) -> bool:
    enabled = VIDEO_DIALOGUE_TRANSCRIPTION_ENABLED if enabled is None else enabled
    provider = VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER if provider is None else provider
    if dry_run or not enabled:
        return False
    provider = (provider or "").strip().lower()
    if provider == "replicate":
        return bool(os.getenv("REPLICATE_API_TOKEN"))
    if provider == "openai":
        return bool(os.getenv("OPENAI_API_KEY") or os.getenv("WHISPER_API_KEY"))
    return (
        bool(os.getenv("REPLICATE_API_TOKEN"))
        or bool(os.getenv("OPENAI_API_KEY") or os.getenv("WHISPER_API_KEY"))
    )


def build_transcript_dialogue_extension_plan(
    *,
    dialogue_text: str,
    fallback_prompt: str,
    max_iterations: int | None = None,
    segment_seconds: float | None = None,
) -> dict[str, Any] | None:
    clean_dialogue = clean_dialogue_for_tracking(dialogue_text)
    if not clean_dialogue:
        return None
    max_iterations = VIDEO_DIALOGUE_EXTENSION_MAX_ITERATIONS if max_iterations is None else max_iterations
    segment_seconds = VIDEO_EXTENSION_SEGMENT_SECONDS if segment_seconds is None else segment_seconds
    return {
        "dialogue_id": "",
        "dialogue_text": clean_dialogue,
        "speaker": "",
        "extension_count": max_iterations,
        "extension_total_duration_sec": float(max_iterations * segment_seconds),
        "extension_segment_duration_sec": int(segment_seconds),
        "extension_prompt": fallback_prompt,
        "ending_phrase": default_dialogue_ending_phrase(clean_dialogue),
        "extension_reason": "whisper_dialogue_completion_check",
    }


def transcript_text_from_model_output(output: Any) -> str:
    if output is None:
        return ""
    if isinstance(output, str):
        return output.strip()
    if isinstance(output, dict):
        for key in ("text", "transcription", "transcript", "output"):
            value = output.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
            if isinstance(value, (dict, list)):
                nested = transcript_text_from_model_output(value)
                if nested:
                    return nested
        for key in ("chunks", "segments", "words"):
            value = output.get(key)
            if isinstance(value, list):
                text = " ".join(
                    transcript_text_from_model_output(item)
                    for item in value
                ).strip()
                if text:
                    return re.sub(r"\s+", " ", text)
    if isinstance(output, list):
        text = " ".join(transcript_text_from_model_output(item) for item in output).strip()
        return re.sub(r"\s+", " ", text)
    return str(output).strip()


def replicate_model_reference_parts(model: str) -> tuple[str, str]:
    normalized = str(model or "").strip()
    if not normalized:
        return "", ""
    if "/versions/" in normalized:
        before, version_tail = normalized.rsplit("/versions/", 1)
        version = version_tail.split("/", 1)[0].strip()
        owner_name = before.split("replicate.com/", 1)[-1].strip("/")
        return owner_name, version
    if ":" in normalized and not normalized.startswith(("http://", "https://")):
        owner_name, version = normalized.rsplit(":", 1)
        return owner_name.strip("/"), version.strip()
    if re.fullmatch(r"[0-9a-fA-F]{32,}", normalized):
        return "", normalized
    return normalized.strip("/"), ""


def dialogue_extension_prompt(
    extension_plan: dict[str, Any],
    remaining_dialogue: str,
    *,
    fallback_prompt: str,
    transcript: str = "",
) -> str:
    speaker = str(extension_plan.get("speaker") or "").strip()
    speaker_prefix = f" for {speaker}" if speaker else ""
    remaining = clean_dialogue_for_tracking(remaining_dialogue)
    ending_phrase = str(
        extension_plan.get("ending_phrase")
        or extension_plan.get("completion_ending_phrase")
        or default_dialogue_ending_phrase(extension_plan.get("dialogue_text") or remaining)
        or ""
    ).strip()
    if not remaining:
        return str(extension_plan.get("extension_prompt") or fallback_prompt or "").strip()
    prompt = (
        f"Continue the exact same shot and performance{speaker_prefix}. "
        "Use the provided clip tail as the visual and audio continuity anchor. "
        "Keep the same camera angle, blocking, lighting, cast identity, wardrobe, and room tone. "
        f"Continue only the remaining unsaid dialogue, without repeating earlier words: {remaining}"
    )
    if ending_phrase:
        prompt += f" End cleanly once this final phrase is spoken: {ending_phrase}"
    if transcript:
        prompt += f" Already spoken/transcribed so far: {transcript.strip()}"
    return prompt.strip()
