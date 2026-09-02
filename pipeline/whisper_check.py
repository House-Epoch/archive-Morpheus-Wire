"""Whisper transcript checks for dialogue video-extension loops."""

from __future__ import annotations

import math
import os
import re
from typing import Any


VIDEO_EXTENSION_TAIL_SECONDS = 3.0
VIDEO_EXTENSION_SEGMENT_SECONDS = 7.0
VIDEO_EXTENSION_LEAD_IN_WORDS = 5
VIDEO_EXTENSION_DIALOGUE_CHUNK_WORDS = max(
    1,
    int(os.getenv("MORPHEUSWIRE_VIDEO_DIALOGUE_EXTENSION_CHUNK_WORDS") or "15"),
)
try:
    VIDEO_DIALOGUE_SINGLE_TURN_MAX_SECONDS = max(
        1.0,
        float(os.getenv("MORPHEUSWIRE_VIDEO_DIALOGUE_SINGLE_TURN_MAX_SECONDS") or "31"),
    )
except (TypeError, ValueError):
    VIDEO_DIALOGUE_SINGLE_TURN_MAX_SECONDS = 31.0
VIDEO_DIALOGUE_TRANSCRIPTION_ENABLED = str(
    os.getenv("MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_ENABLED") or "1"
).strip().lower() not in {"0", "false", "no", "off"}
VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER = (
    os.getenv("MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER") or "replicate"
).strip().lower()
VIDEO_DIALOGUE_TRANSCRIPTION_MODEL = (
    os.getenv("MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_MODEL")
    or (
        "vaibhavs10/incredibly-fast-whisper"
        if VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER == "replicate"
        else "whisper-1"
    )
).strip()
VIDEO_DIALOGUE_EXTENSION_MAX_ITERATIONS = max(
    1,
    int(os.getenv("MORPHEUSWIRE_VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS") or "6"),
)
try:
    VIDEO_DIALOGUE_COMPLETION_GREEN_THRESHOLD = max(
        0.5,
        min(1.0, float(os.getenv("MORPHEUSWIRE_VIDEO_DIALOGUE_COMPLETION_GREEN_THRESHOLD") or "0.96")),
    )
except (TypeError, ValueError):
    VIDEO_DIALOGUE_COMPLETION_GREEN_THRESHOLD = 0.96
try:
    VIDEO_DIALOGUE_CHUNK_COMPLETION_GREEN_THRESHOLD = max(
        0.5,
        min(1.0, float(os.getenv("MORPHEUSWIRE_VIDEO_DIALOGUE_CHUNK_COMPLETION_GREEN_THRESHOLD") or "0.75")),
    )
except (TypeError, ValueError):
    VIDEO_DIALOGUE_CHUNK_COMPLETION_GREEN_THRESHOLD = 0.75

WORD_TOKEN_RE = re.compile(r"[A-Za-z0-9']+")
SPEAKER_LABEL_RE = re.compile(r"^\s*([A-Za-z][A-Za-z0-9 _.'-]{0,48})\s*:\s*(.+)$")
# Story Atom v2 acting rows are printed as
#   Riko (cast_riko; pitch=medium-high; tone=playful; performance=teasing): "line" [pause 0.4s before]
# The parenthesised voice card and the bracketed performance notes are
# direction for the provider, never words to be spoken. Live 2026-09-02 the
# tracker took the whole label as authored speech: a clip that said the line
# perfectly scored zero prefix progress, every extension re-prompted the voice
# card as the "remaining dialogue", and the verdict was dialogue_incomplete.
V2_SPEAKER_LABEL_RE = re.compile(
    r"^\s*(?P<speaker>[^\"\u201c\u201d():\[\]]{0,60}?)\s*\((?P<meta>[^()]*(?:\([^()]*\)[^()]*)*)\)\s*:\s*(?P<spoken>.+)$"
)
PERFORMANCE_NOTE_SUFFIX_RE = re.compile(r"\s*\[[^\]]*\]\s*$")


def split_speaker_label(line: str) -> tuple[str, str] | None:
    """Return ``(speaker, spoken)`` for an attributed line, else ``None``.

    Handles the plain ``Name: words`` form and the v2 ``Name (voice card):
    "words" [performance note]`` form. The spoken part keeps its quotes; the
    performance note is dropped because it is never spoken.
    """
    text = str(line or "").strip()
    if not text:
        return None
    v2 = V2_SPEAKER_LABEL_RE.match(text)
    if v2:
        speaker = v2.group("speaker").strip()
        spoken = PERFORMANCE_NOTE_SUFFIX_RE.sub("", v2.group("spoken")).strip()
        if not speaker:
            cast = re.match(r"\s*(cast_[A-Za-z0-9_]+)", v2.group("meta"))
            speaker = cast.group(1) if cast else ""
        return speaker, spoken
    plain = SPEAKER_LABEL_RE.match(text)
    if plain and _looks_like_speaker_label(plain.group(1)):
        return plain.group(1).strip(), PERFORMANCE_NOTE_SUFFIX_RE.sub("", plain.group(2)).strip()
    return None
PROMPT_SECTION_RE = re.compile(r"(?m)^([A-Z][A-Z /_-]+):\n")
PROMPT_SHEET_VIDEO_SECTIONS: set[str] = {
    "POSITION BLOCKS",
    "ACTING",
    "CAMERA",
    "NEGATIVE CONSTRAINTS",
    "CAST",
    "PROPS",
    "LOCATION_BACKGROUND",
    "LOCATION BACKGROUND",
}

_DIALOGUE_TIMING_UNITS_PER_SECOND = 2.15
_DIALOGUE_TIMING_SENTENCE_PAUSE_SECONDS = 0.55
_DIALOGUE_TIMING_CLAUSE_PAUSE_SECONDS = 0.20
_DIALOGUE_TIMING_TURN_PAUSE_SECONDS = 0.75
_DIALOGUE_TIMING_LEAD_IN_SECONDS = 0.90
_DIALOGUE_TIMING_MULTI_TURN_LEAD_IN_SECONDS = 1.35


def _looks_like_speaker_label(label: str) -> bool:
    normalized = str(label or "").strip()
    if not normalized:
        return False
    if re.fullmatch(r"(?:cast|speaker|narrator|voiceover|vo)(?:[ _-]?[A-Za-z0-9]+)*", normalized, re.I):
        return True
    words = [word for word in re.split(r"\s+", normalized) if word]
    if not words or len(words) > 4:
        return False
    # Story Atom intentionally preserves source-role names such as
    # "the survivor" and "the lighthouse keeper" in lowercase. Treat those
    # article-led noun phrases as speaker attribution. Without this, Whisper
    # compares its transcript against the words "the survivor" first, records
    # zero prefix progress, and aborts an otherwise recoverable extension.
    if (
        words[0].lower() in {"the", "a", "an"}
        and normalized == normalized.lower()
        and all(re.fullmatch(r"[a-z0-9.'-]+", word) for word in words)
    ):
        return True
    for word in words:
        if re.fullmatch(r"\d+", word):
            continue
        if word.isupper():
            continue
        if re.fullmatch(r"[A-Z][A-Za-z0-9.'-]*", word):
            continue
        return False
    return True


def _straight_quote_wrapped_text(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if (
        len(text) >= 2
        and text[0] in {'"', "“"}
        and text[-1] in {'"', "”"}
    ):
        return f'"{text[1:-1].strip()}"'
    return f'"{text}"'


def quote_dialogue_for_video_request(dialogue_text: str) -> str:
    """Wrap spoken dialogue in straight quotes for video model prompts."""
    formatted_lines: list[str] = []
    for raw_line in str(dialogue_text or "").splitlines():
        line = raw_line.strip()
        if not line:
            if formatted_lines and formatted_lines[-1] != "":
                formatted_lines.append("")
            continue
        split = split_speaker_label(line)
        if split is not None:
            speaker, spoken_raw = split
            v2 = V2_SPEAKER_LABEL_RE.match(line)
            # Keep the v2 voice card on the label: it is direction the
            # provider reads, and the tracker now knows to ignore it.
            meta = v2.group("meta").strip() if v2 else ""
            label = f"{speaker} ({meta})" if meta else speaker
            spoken = _straight_quote_wrapped_text(spoken_raw)
            formatted_lines.append(f"{label}: {spoken}" if label else spoken)
        else:
            formatted_lines.append(_straight_quote_wrapped_text(line))
    return "\n".join(formatted_lines).strip()


def dialogue_speaker_from_text(dialogue_text: str) -> str:
    """Return speaker labels embedded in authored dialogue text."""
    speakers: list[str] = []
    for raw_line in str(dialogue_text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        split = split_speaker_label(line)
        if split is not None:
            speaker = re.sub(r"\s+", " ", split[0]).strip().strip(":")
            if speaker and speaker not in speakers:
                speakers.append(speaker)
    return ", ".join(speakers)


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
        split = split_speaker_label(line)
        if split is not None:
            line = split[1].strip()
        else:
            line = PERFORMANCE_NOTE_SUFFIX_RE.sub("", line).strip()
        if line:
            cleaned_lines.append(line)
    cleaned = " ".join(cleaned_lines)
    cleaned = cleaned.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    return re.sub(r"\s+", " ", cleaned).strip().strip('"')


def dialogue_safe_primary_clip_seconds(
    dialogue_text: str,
    *,
    minimum_seconds: float = 2.0,
    maximum_seconds: float = 10.0,
) -> float:
    """Minimum primary-clip time that can carry the authored spoken turns.

    This is a planning floor, not evidence that the provider actually spoke
    the line; Whisper still verifies the rendered audio. It protects active
    projects whose older Story Atom video prompts carry the former flat 2s
    duration, and keeps pricing equal to the request made by the renderer.
    """
    raw_lines = [line.strip() for line in str(dialogue_text or "").splitlines() if line.strip()]
    cleaned_lines = [clean_dialogue_for_tracking(line) for line in raw_lines]
    cleaned_lines = [line for line in cleaned_lines if line]
    minimum = max(1.0, float(minimum_seconds or 0.0))
    maximum = max(minimum, float(maximum_seconds or minimum))
    if not cleaned_lines:
        return min(maximum, minimum)

    combined = " ".join(cleaned_lines)
    units = max(len(dialogue_word_keys(combined)), 1)
    sentence_breaks = len(re.findall(r"[.!?]+", combined))
    clause_breaks = len(re.findall(r"[,;:—-]", combined))
    speaker_turns = max(len(cleaned_lines) - 1, 0)
    lead_in = (
        _DIALOGUE_TIMING_MULTI_TURN_LEAD_IN_SECONDS
        if speaker_turns
        else _DIALOGUE_TIMING_LEAD_IN_SECONDS
    )
    seconds = (
        units / _DIALOGUE_TIMING_UNITS_PER_SECOND
        + sentence_breaks * _DIALOGUE_TIMING_SENTENCE_PAUSE_SECONDS
        + clause_breaks * _DIALOGUE_TIMING_CLAUSE_PAUSE_SECONDS
        + speaker_turns * _DIALOGUE_TIMING_TURN_PAUSE_SECONDS
        + lead_in
    )
    return min(maximum, max(minimum, float(math.ceil(seconds))))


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


def dialogue_tail_lead_in(dialogue_text: str, *, word_count: int = VIDEO_EXTENSION_LEAD_IN_WORDS) -> str:
    """Return the last few spoken words used to anchor a video-extension tail."""
    clean_text = clean_dialogue_for_tracking(dialogue_text)
    if not clean_text:
        return ""
    matches = dialogue_word_matches(clean_text)
    if not matches:
        return ""
    start_index = max(0, len(matches) - max(1, int(word_count)))
    return clean_text[matches[start_index].start() : matches[-1].end()].strip(" \t\n\r,.;:!?-")


def dialogue_word_span(dialogue_text: str, *, start_word: int = 0, word_count: int | None = None) -> str:
    """Return an authored dialogue word span while preserving interior punctuation."""
    clean_text = clean_dialogue_for_tracking(dialogue_text)
    if not clean_text:
        return ""
    matches = dialogue_word_matches(clean_text)
    if not matches:
        return ""
    start_index = max(0, int(start_word or 0))
    if start_index >= len(matches):
        return ""
    if word_count is None:
        end_index = len(matches) - 1
    else:
        end_index = min(len(matches), start_index + max(1, int(word_count))) - 1
    end_pos = matches[end_index].end()
    while end_pos < len(clean_text) and clean_text[end_pos] in ".,!?;:":
        end_pos += 1
    return clean_text[matches[start_index].start() : end_pos].strip(" \t\n\r,;:-")


def dialogue_chunk_count(dialogue_text: str, *, chunk_word_count: int = VIDEO_EXTENSION_DIALOGUE_CHUNK_WORDS) -> int:
    words = dialogue_word_keys(clean_dialogue_for_tracking(dialogue_text))
    if not words:
        return 0
    chunk_size = max(1, int(chunk_word_count or VIDEO_EXTENSION_DIALOGUE_CHUNK_WORDS))
    return (len(words) + chunk_size - 1) // chunk_size


def dialogue_single_turn_extension_segment_cap(
    *,
    primary_clip_seconds: float | None = None,
    segment_seconds: float | None = None,
    max_total_seconds: float | None = None,
) -> int:
    """Return extension segments allowed without exceeding one dialogue-turn duration."""
    try:
        primary = float(primary_clip_seconds) if primary_clip_seconds is not None else 10.0
    except (TypeError, ValueError):
        primary = 10.0
    try:
        segment = float(segment_seconds) if segment_seconds is not None else VIDEO_EXTENSION_SEGMENT_SECONDS
    except (TypeError, ValueError):
        segment = VIDEO_EXTENSION_SEGMENT_SECONDS
    try:
        max_total = (
            float(max_total_seconds)
            if max_total_seconds is not None
            else VIDEO_DIALOGUE_SINGLE_TURN_MAX_SECONDS
        )
    except (TypeError, ValueError):
        max_total = VIDEO_DIALOGUE_SINGLE_TURN_MAX_SECONDS
    segment = max(segment, 0.001)
    remaining = max(max_total - max(primary, 0.0), 0.0)
    return max(0, int(remaining // segment))


def _join_dialogue_lead_in(lead_in: str, remaining_dialogue: str) -> str:
    lead = clean_dialogue_for_tracking(lead_in).strip(" \t\n\r,.;:!?-")
    remaining = clean_dialogue_for_tracking(remaining_dialogue)
    if not lead:
        return remaining
    if not remaining:
        return lead
    if lead[-1] in ".!?;:," or remaining[0].islower() or remaining[0].isdigit():
        separator = " "
    else:
        separator = ". "
    return f"{lead}{separator}{remaining}".strip()


def _extension_speaker_label(extension_plan: dict[str, Any]) -> str:
    for key in ("speaker", "speaker_tag", "speaker_id"):
        speaker = str(extension_plan.get(key) or "").strip()
        if speaker:
            return re.sub(r"\s+", " ", speaker).strip().strip(":")
    return dialogue_speaker_from_text(str(extension_plan.get("dialogue_text") or ""))


def strip_dialogue_section_from_prompt(prompt: str) -> str:
    """Keep the motion text sent to video APIs when dialogue is prefixed."""
    text = str(prompt or "").strip()
    if not text:
        return ""
    matches = list(PROMPT_SECTION_RE.finditer(text))
    if not matches:
        return text
    rebuilt: list[str] = []
    lead = text[:matches[0].start()].strip()
    if lead:
        rebuilt.append(lead)
    for index, match in enumerate(matches):
        title = match.group(1).strip().upper()
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        if not body or title == "DIALOGUE" or title in PROMPT_SHEET_VIDEO_SECTIONS:
            continue
        rebuilt.append(f"{title}:\n{body}")
    return "\n\n".join(part for part in rebuilt if part.strip())


def _format_dialogue_request_line(dialogue_text: str, *, speaker: str = "") -> str:
    spoken = clean_dialogue_for_tracking(dialogue_text)
    if not spoken:
        return ""
    quoted_spoken = _straight_quote_wrapped_text(spoken)
    speaker = re.sub(r"\s+", " ", str(speaker or "")).strip().strip(":")
    return f"{speaker}: {quoted_spoken}" if speaker else quoted_spoken


def _extension_chunk_word_count(extension_plan: dict[str, Any]) -> int:
    try:
        return max(
            1,
            int(
                extension_plan.get("extension_dialogue_chunk_word_count")
                or extension_plan.get("dialogue_chunk_word_count")
                or VIDEO_EXTENSION_DIALOGUE_CHUNK_WORDS
            ),
        )
    except (TypeError, ValueError):
        return VIDEO_EXTENSION_DIALOGUE_CHUNK_WORDS


def dialogue_initial_generation_text(
    extension_plan: dict[str, Any] | None,
    dialogue_text: str,
    *,
    chunk_word_count: int | None = None,
) -> str:
    """Return the first short dialogue chunk for the original R2V request."""
    if not extension_plan:
        return str(dialogue_text or "").strip()
    chunk_size = chunk_word_count or _extension_chunk_word_count(extension_plan)
    source_dialogue = str(dialogue_text or extension_plan.get("dialogue_text") or "").strip()
    initial_chunk = dialogue_word_span(source_dialogue, start_word=0, word_count=chunk_size)
    if not initial_chunk:
        return source_dialogue
    speaker = _extension_speaker_label(extension_plan) or dialogue_speaker_from_text(source_dialogue)
    return _format_dialogue_request_line(initial_chunk, speaker=speaker)


def scheduled_dialogue_extension_text(
    extension_plan: dict[str, Any],
    authored_dialogue: str,
    *,
    matched_word_count: int = 0,
    extension_index: int = 0,
) -> str:
    """Return the next authored dialogue chunk plus the prior tail lead-in."""
    source_dialogue = clean_dialogue_for_tracking(
        authored_dialogue or str(extension_plan.get("dialogue_text") or "")
    )
    if not source_dialogue:
        return ""
    total_words = len(dialogue_word_keys(source_dialogue))
    if total_words <= 0:
        return ""
    chunk_size = _extension_chunk_word_count(extension_plan)
    try:
        matched = max(0, int(matched_word_count or 0))
    except (TypeError, ValueError):
        matched = 0
    try:
        index = max(0, int(extension_index or 0))
    except (TypeError, ValueError):
        index = 0
    scheduled_start = chunk_size * (index + 1)
    start_word = max(matched, scheduled_start)
    if start_word >= total_words:
        return ""
    lead_start = max(0, start_word - VIDEO_EXTENSION_LEAD_IN_WORDS)
    word_count = (start_word - lead_start) + chunk_size
    return dialogue_word_span(source_dialogue, start_word=lead_start, word_count=word_count)


def dialogue_phrase_in_transcript(phrase: str, transcript: str) -> bool:
    phrase_words = dialogue_word_keys(phrase)
    transcript_words = dialogue_word_keys(transcript)
    if not phrase_words or not transcript_words or len(phrase_words) > len(transcript_words):
        return False
    for index in range(0, len(transcript_words) - len(phrase_words) + 1):
        if transcript_words[index:index + len(phrase_words)] == phrase_words:
            return True
    return False


def _lcs_word_count(target_words: list[str], transcript_words: list[str]) -> int:
    previous = [0] * (len(transcript_words) + 1)
    for target in target_words:
        current = [0]
        for index, spoken in enumerate(transcript_words, start=1):
            if target == spoken:
                current.append(previous[index - 1] + 1)
            else:
                current.append(max(previous[index], current[-1]))
        previous = current
    return previous[-1]


def best_dialogue_window_match_word_count(
    phrase: str,
    transcript: str,
    *,
    window_extra_words: int | None = None,
) -> int:
    phrase_words = dialogue_word_keys(phrase)
    transcript_words = dialogue_word_keys(transcript)
    if not phrase_words or not transcript_words:
        return 0
    if dialogue_phrase_in_transcript(phrase, transcript):
        return len(phrase_words)
    if window_extra_words is None:
        window_extra_words = max(5, (len(phrase_words) + 1) // 2)
    window_size = min(len(transcript_words), len(phrase_words) + max(0, int(window_extra_words)))
    best = 0
    for start in range(0, len(transcript_words)):
        window = transcript_words[start:start + window_size]
        if not window:
            break
        matched = _lcs_word_count(phrase_words, window)
        best = max(best, matched)
        if best >= len(phrase_words):
            break
    return best


def dialogue_scheduled_chunk_coverage(
    original_dialogue: str,
    transcript: str,
    *,
    chunk_word_count: int = VIDEO_EXTENSION_DIALOGUE_CHUNK_WORDS,
    threshold: float | None = None,
) -> dict[str, Any]:
    """Measure planned dialogue chunks independently of strict prefix alignment."""
    original = clean_dialogue_for_tracking(original_dialogue)
    original_words = dialogue_word_keys(original)
    if not original_words:
        return {
            "chunk_word_count": max(1, int(chunk_word_count or VIDEO_EXTENSION_DIALOGUE_CHUNK_WORDS)),
            "chunk_count": 0,
            "covered_chunk_count": 0,
            "coverage_ratio": 1.0,
            "threshold": VIDEO_DIALOGUE_CHUNK_COMPLETION_GREEN_THRESHOLD,
            "is_complete": True,
            "chunks": [],
        }
    chunk_size = max(1, int(chunk_word_count or VIDEO_EXTENSION_DIALOGUE_CHUNK_WORDS))
    try:
        resolved_threshold = (
            VIDEO_DIALOGUE_CHUNK_COMPLETION_GREEN_THRESHOLD
            if threshold is None
            else max(0.5, min(1.0, float(threshold)))
        )
    except (TypeError, ValueError):
        resolved_threshold = VIDEO_DIALOGUE_CHUNK_COMPLETION_GREEN_THRESHOLD
    chunks: list[dict[str, Any]] = []
    for chunk_index, start_word in enumerate(range(0, len(original_words), chunk_size)):
        chunk_text = dialogue_word_span(
            original,
            start_word=start_word,
            word_count=chunk_size,
        )
        chunk_total_words = len(dialogue_word_keys(chunk_text))
        matched_words = best_dialogue_window_match_word_count(chunk_text, transcript)
        match_ratio = (matched_words / chunk_total_words) if chunk_total_words else 1.0
        chunks.append(
            {
                "chunk_index": chunk_index,
                "start_word": start_word,
                "word_count": chunk_total_words,
                "text": chunk_text,
                "matched_word_count": matched_words,
                "match_ratio": round(match_ratio, 4),
                "is_covered": bool(chunk_total_words and match_ratio >= resolved_threshold),
            }
        )
    covered_chunk_count = sum(1 for chunk in chunks if chunk["is_covered"])
    chunk_count = len(chunks)
    return {
        "chunk_word_count": chunk_size,
        "chunk_count": chunk_count,
        "covered_chunk_count": covered_chunk_count,
        "coverage_ratio": round((covered_chunk_count / chunk_count) if chunk_count else 1.0, 4),
        "threshold": resolved_threshold,
        "is_complete": bool(chunk_count and covered_chunk_count >= chunk_count),
        "chunks": chunks,
    }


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
    duration: float | None = None,
    primary_clip_seconds: float | None = None,
    max_total_seconds: float | None = None,
) -> dict[str, Any] | None:
    clean_dialogue = clean_dialogue_for_tracking(dialogue_text)
    if not clean_dialogue:
        return None
    speaker = dialogue_speaker_from_text(dialogue_text)
    if segment_seconds is None and duration is not None:
        segment_seconds = duration
    segment_seconds = VIDEO_EXTENSION_SEGMENT_SECONDS if segment_seconds is None else segment_seconds
    chunk_count = dialogue_chunk_count(clean_dialogue)
    segment_cap = dialogue_single_turn_extension_segment_cap(
        primary_clip_seconds=primary_clip_seconds,
        segment_seconds=segment_seconds,
        max_total_seconds=max_total_seconds,
    )
    if max_iterations is None:
        desired_extension_count = max(1, chunk_count - 1)
    else:
        try:
            desired_extension_count = max(1, int(max_iterations))
        except (TypeError, ValueError):
            desired_extension_count = max(1, chunk_count - 1)
    extension_count = min(desired_extension_count, segment_cap)
    planned_chunk_count = min(chunk_count, extension_count + 1) if chunk_count else 0
    return {
        "dialogue_id": "",
        "dialogue_text": clean_dialogue,
        "speaker": speaker,
        "extension_count": extension_count,
        "extension_total_duration_sec": float(extension_count * segment_seconds),
        "extension_segment_duration_sec": int(segment_seconds),
        "extension_dialogue_chunk_word_count": VIDEO_EXTENSION_DIALOGUE_CHUNK_WORDS,
        "extension_dialogue_chunk_count": planned_chunk_count,
        "extension_dialogue_total_chunk_count": chunk_count,
        "extension_prompt": fallback_prompt,
        "ending_phrase": default_dialogue_ending_phrase(clean_dialogue),
        "extension_reason": "whisper_dialogue_completion_check",
        "single_turn_max_duration_sec": float(max_total_seconds or VIDEO_DIALOGUE_SINGLE_TURN_MAX_SECONDS),
        "single_turn_duration_cap_applied": desired_extension_count > extension_count,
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
    authored_dialogue: str = "",
    matched_word_count: int | None = None,
    extension_index: int | None = None,
) -> str:
    remaining = clean_dialogue_for_tracking(remaining_dialogue)
    authored_prompts = extension_plan.get("extension_prompts") or []
    authored_prompt = ""
    if isinstance(authored_prompts, (list, tuple)) and extension_index is not None:
        try:
            authored_prompt = str(authored_prompts[max(0, int(extension_index))] or "").strip()
        except (IndexError, TypeError, ValueError):
            authored_prompt = ""
    motion_prompt = strip_dialogue_section_from_prompt(
        str(
            authored_prompt
            or extension_plan.get("extension_prompt")
            or fallback_prompt
            or ""
        ).strip()
    )
    # Story Atom v2 carries a clip-local dialogue_timeline beside the motion
    # grounding. Whisper owns the actual continuation words at runtime, based
    # on what the canonical clip really spoke, so remove those authored lines
    # before appending the transcript-derived request below. This retains the
    # extension's camera/action/tail preprompt without duplicating dialogue.
    motion_prompt = "\n".join(
        line
        for line in motion_prompt.splitlines()
        if line.strip() != "dialogue_timeline"
        and not line.strip().startswith("dialogue_t=")
        and line.strip() != "dialogue=(none)"
    ).strip()
    scheduled_dialogue = ""
    if authored_dialogue or matched_word_count is not None or extension_index is not None:
        scheduled_dialogue = scheduled_dialogue_extension_text(
            extension_plan,
            authored_dialogue or str(extension_plan.get("dialogue_text") or ""),
            matched_word_count=matched_word_count or 0,
            extension_index=extension_index or 0,
        )
    if not remaining and not scheduled_dialogue:
        return motion_prompt
    if scheduled_dialogue:
        target_dialogue = scheduled_dialogue
    else:
        lead_in = dialogue_tail_lead_in(transcript)
        chunk = dialogue_word_span(
            remaining,
            start_word=0,
            word_count=_extension_chunk_word_count(extension_plan),
        )
        target_dialogue = _join_dialogue_lead_in(lead_in, chunk or remaining)
    dialogue_line = _format_dialogue_request_line(
        target_dialogue,
        speaker=_extension_speaker_label(extension_plan),
    )
    return "\n\n".join(part for part in (dialogue_line, motion_prompt) if part).strip()
