from __future__ import annotations

import subprocess

from pipeline import whisper_check
from pipeline.phase6_dialogue_extension import (
    DialogueExtensionContext,
    extend_dialogue_clip_from_remaining_text,
)
from pipeline.whisper_check import (
    build_transcript_dialogue_extension_plan,
    clean_dialogue_for_tracking,
    covered_dialogue_prefix,
    dialogue_completion_after_transcript,
    dialogue_scheduled_chunk_coverage,
    dialogue_single_turn_extension_segment_cap,
    dialogue_tail_lead_in,
    matched_dialogue_prefix_word_count,
    quote_dialogue_for_video_request,
    dialogue_transcription_can_track,
    remaining_dialogue_after_transcript,
    replicate_model_reference_parts,
    transcript_text_from_model_output,
)


def test_clean_dialogue_for_tracking_removes_speaker_label() -> None:
    assert (
        clean_dialogue_for_tracking('Danny: "Yeah ma, I just got off work."')
        == 'Yeah ma, I just got off work.'
    )


def test_story_atom_lowercase_role_is_a_speaker_not_dialogue() -> None:
    authored = "the survivor: You have a radio."

    assert clean_dialogue_for_tracking(authored) == "You have a radio."
    assert quote_dialogue_for_video_request(authored) == 'the survivor: "You have a radio."'
    completion = dialogue_completion_after_transcript(authored, "You have a record.")
    assert completion["matched_word_count"] == 3
    assert completion["remaining_dialogue"] == "radio."


def test_dialogue_primary_duration_floor_covers_speech_and_clamps_overflow() -> None:
    assert whisper_check.dialogue_safe_primary_clip_seconds(
        "the survivor: You have a radio."
    ) == 4.0
    assert whisper_check.dialogue_safe_primary_clip_seconds(
        "the keeper: Lamp needs winding every four hours. Supply boat is not coming."
    ) == 8.0
    assert whisper_check.dialogue_safe_primary_clip_seconds(
        "the survivor: " + " ".join(f"word{i}" for i in range(60))
    ) == 10.0


def test_clean_dialogue_for_tracking_removes_delivery_metadata() -> None:
    assert (
        clean_dialogue_for_tracking(
            "Madame Chou: \"A woman's words must be chosen, not many.\" | delivery: low and exact"
        )
        == "A woman's words must be chosen, not many."
    )


def test_clean_dialogue_for_tracking_preserves_prose_colon() -> None:
    line = (
        "So I am going to say it plainly now: I found the letter, "
        "I know who sent it, and I know why everyone has been pretending."
    )

    assert clean_dialogue_for_tracking(line) == line


def test_quote_dialogue_for_video_request_wraps_spoken_text() -> None:
    assert quote_dialogue_for_video_request("spoken line") == '"spoken line"'
    assert quote_dialogue_for_video_request('"spoken line"') == '"spoken line"'
    assert quote_dialogue_for_video_request("Danny: spoken line") == 'Danny: "spoken line"'
    assert quote_dialogue_for_video_request('Danny: "spoken line"') == 'Danny: "spoken line"'


def test_dialogue_tail_lead_in_returns_last_five_words() -> None:
    assert (
        dialogue_tail_lead_in("They know I almost left home before sunrise.")
        == "almost left home before sunrise"
    )


def test_dialogue_initial_generation_text_uses_first_short_chunk() -> None:
    dialogue = (
        "Carmen: They're early. I steady my hands, lift the red balloon higher, "
        "and keep smiling because everyone is watching, but I need one quiet breath."
    )

    assert whisper_check.dialogue_initial_generation_text(
        {"speaker": "Carmen", "extension_dialogue_chunk_word_count": 15},
        dialogue,
    ) == (
        'Carmen: "They\'re early. I steady my hands, lift the red balloon higher, '
        'and keep smiling because"'
    )


def test_scheduled_dialogue_extension_prompt_advances_past_initial_chunk() -> None:
    dialogue = (
        "Carmen: They're early. I steady my hands, lift the red balloon higher, "
        "and keep smiling because the room is watching for fear before it watches "
        "for fire."
    )
    plan = {
        "speaker": "Carmen",
        "dialogue_text": dialogue,
        "extension_dialogue_chunk_word_count": 15,
        "extension_prompt": (
            "Generate a cinematic motion clip with native audio.\n\n"
            "ACTING:\n- Static detail already lives on prompt sheet.\n\n"
            "MOTION:\n- Keep the shot continuous.\n\n"
            "NEGATIVE CONSTRAINTS:\n- No captions."
        ),
    }

    prompt = whisper_check.dialogue_extension_prompt(
        plan,
        dialogue,
        fallback_prompt="fallback",
        authored_dialogue=dialogue,
        matched_word_count=0,
        extension_index=0,
    )

    assert prompt.startswith(
        'Carmen: "higher, and keep smiling because the room is watching '
        'for fear before it watches for fire."'
    )
    assert 'Carmen: "They\'re early' not in prompt
    assert "ACTING:" not in prompt
    assert "NEGATIVE CONSTRAINTS:" not in prompt
    assert "MOTION:\n- Keep the shot continuous." in prompt


def test_transcript_dialogue_extension_plan_accepts_worker_duration_alias() -> None:
    plan = build_transcript_dialogue_extension_plan(
        dialogue_text="Nova: one two three four five six",
        fallback_prompt="motion",
        max_iterations=2,
        duration=9,
    )

    assert plan is not None
    assert plan["extension_segment_duration_sec"] == 9
    assert plan["extension_total_duration_sec"] == 18.0


def test_dialogue_extension_prompt_uses_next_short_chunk_after_lead_in() -> None:
    plan = {
        "speaker": "Carmen",
        "extension_dialogue_chunk_word_count": 15,
        "extension_prompt": "MOTION:\nHold the shot.",
    }
    remaining = (
        "I almost left home before sunrise, carrying only the note in my pocket "
        "and the photograph I promised I would never show anyone."
    )

    prompt = whisper_check.dialogue_extension_prompt(
        plan,
        remaining,
        fallback_prompt="fallback",
        transcript="I tell them the truth",
    )

    assert prompt.startswith(
        'Carmen: "I tell them the truth. I almost left home before sunrise, '
        'carrying only the note in my pocket and the"'
    )
    assert "photograph" not in prompt.split("\n\n", 1)[0]
    assert prompt.endswith("MOTION:\nHold the shot.")


def test_dialogue_extension_prompt_strips_full_dialogue_section_from_fallback() -> None:
    plan = {
        "speaker": "Carmen",
        "extension_dialogue_chunk_word_count": 6,
        "extension_prompt": (
            "Generate a cinematic motion clip with native audio.\n\n"
            "DIALOGUE:\n"
            "- Native spoken dialogue is required.\n"
            "- Carmen: \"the full old line should not remain\"\n\n"
            "MOTION:\n"
            "- Keep moving."
        ),
    }

    prompt = whisper_check.dialogue_extension_prompt(
        plan,
        "the next words should be spoken now",
        fallback_prompt="fallback",
        transcript="",
    )

    assert 'Carmen: "the next words should be spoken"' in prompt
    assert "DIALOGUE:" not in prompt
    assert "the full old line should not remain" not in prompt
    assert "MOTION:\n- Keep moving." in prompt


def test_remaining_dialogue_after_transcript_preserves_unsaid_suffix() -> None:
    original = 'Sarah: "Yeah ma, I just got off work, I will pick up the dry cleaning."'
    transcript = "Yeah ma I just got off work"

    assert (
        remaining_dialogue_after_transcript(original, transcript)
        == "I will pick up the dry cleaning."
    )


def test_remaining_dialogue_after_empty_transcript_keeps_original_line() -> None:
    original = "Marshall: We still have time before the train."

    assert (
        remaining_dialogue_after_transcript(original, "")
        == "We still have time before the train."
    )


def test_dialogue_progress_does_not_skip_unsaid_words_on_repeated_transcript() -> None:
    original = "I do hold the balloon in the air"
    transcript = "I do hold the balloon hold the balloon done"

    matched = matched_dialogue_prefix_word_count(original, transcript)
    result = dialogue_completion_after_transcript(
        original,
        transcript,
        ending_phrase="in the air",
    )

    assert matched == 5
    assert covered_dialogue_prefix(original, matched) == "I do hold the balloon"
    assert result["covered_dialogue"] == "I do hold the balloon"
    assert result["remaining_dialogue"] == "in the air"
    assert result["is_green"] is False


def test_dialogue_completion_accepts_ending_phrase_after_prefix_covered() -> None:
    result = dialogue_completion_after_transcript(
        "Sarah: Yeah ma, I just got off work, I will pick up the dry cleaning.",
        "Yeah ma I just got off work I will pick up the dry cleaning",
        ending_phrase="pick up the dry cleaning",
    )

    assert result["is_green"] is True
    assert result["status"] == "green:full_dialogue"
    assert result["remaining_dialogue"] == ""


def test_dialogue_completion_ignores_delivery_metadata_in_authored_line() -> None:
    result = dialogue_completion_after_transcript(
        "Madame Chou: \"A woman's words must be chosen, not many.\" | delivery: low and exact",
        "A woman's words must be chosen, not many.",
        ending_phrase="not many",
    )

    assert result["is_green"] is True
    assert result["status"] == "green:full_dialogue"
    assert result["total_word_count"] == 8
    assert result["remaining_dialogue"] == ""


def test_dialogue_completion_rejects_ending_phrase_without_prefix_coverage() -> None:
    original = (
        "They're early. I steady my hands, lift the red balloon higher, and keep "
        "smiling because everyone is watching, but I need one quiet breath before "
        "I tell them the truth about tonight and why I almost left home today alone."
    )
    transcript = (
        "They're early. I say my heneth bask is my nink before I tell them the "
        "truth about tonight and why I almost left home today alone."
    )

    result = dialogue_completion_after_transcript(
        original,
        transcript,
        ending_phrase="left home today alone",
    )

    assert result["ending_phrase_completed"] is True
    assert result["is_green"] is False
    assert result["status"] == "needs_extension:ending_phrase_without_prefix"
    assert result["matched_word_count"] == 3
    assert result["remaining_dialogue"].startswith("steady my hands")


def test_dialogue_scheduled_chunk_coverage_tracks_after_prefix_gap() -> None:
    original = (
        "one two three four five six seven eight nine ten eleven twelve "
        "thirteen fourteen fifteen sixteen seventeen eighteen"
    )
    transcript = (
        "one two three four five six "
        "seven eight nine ten eleven "
        "thirteen fourteen fifteen sixteen seventeen eighteen"
    )

    coverage = dialogue_scheduled_chunk_coverage(
        original,
        transcript,
        chunk_word_count=6,
    )

    assert coverage["is_complete"] is True
    assert coverage["covered_chunk_count"] == 3
    assert coverage["chunks"][1]["matched_word_count"] == 5
    assert coverage["chunks"][1]["is_covered"] is True


def test_transcript_extension_plan_derives_ending_phrase() -> None:
    plan = build_transcript_dialogue_extension_plan(
        dialogue_text="Sarah: Yeah ma, I just got off work, I will pick up the dry cleaning.",
        fallback_prompt="Continue the shot.",
    )

    assert plan is not None
    assert plan["ending_phrase"] == "will pick up the dry cleaning"
    assert plan["speaker"] == "Sarah"
    assert plan["extension_count"] == 1
    assert plan["extension_segment_duration_sec"] == 7
    assert plan["extension_total_duration_sec"] == 7.0


def test_transcript_extension_plan_allows_thirty_one_second_turn() -> None:
    dialogue = " ".join(f"word{i}" for i in range(1, 47))

    plan = build_transcript_dialogue_extension_plan(
        dialogue_text=f"Carmen: {dialogue}",
        fallback_prompt="Continue the shot.",
    )

    assert plan is not None
    assert plan["extension_dialogue_total_chunk_count"] == 4
    assert plan["extension_dialogue_chunk_count"] == 4
    assert plan["extension_count"] == 3
    assert plan["extension_total_duration_sec"] == 21.0
    assert plan["single_turn_duration_cap_applied"] is False


def test_transcript_extension_plan_caps_chunks_after_thirty_one_seconds() -> None:
    dialogue = " ".join(f"word{i}" for i in range(1, 62))

    plan = build_transcript_dialogue_extension_plan(
        dialogue_text=f"Carmen: {dialogue}",
        fallback_prompt="Continue the shot.",
    )

    assert plan is not None
    assert plan["extension_dialogue_total_chunk_count"] == 5
    assert plan["extension_dialogue_chunk_count"] == 4
    assert plan["extension_count"] == 3
    assert plan["extension_total_duration_sec"] == 21.0
    assert plan["single_turn_duration_cap_applied"] is True


def test_single_turn_extension_segment_cap_allows_thirty_one_seconds() -> None:
    assert dialogue_single_turn_extension_segment_cap(
        primary_clip_seconds=10,
        segment_seconds=7,
    ) == 3
    assert dialogue_single_turn_extension_segment_cap(
        primary_clip_seconds=9,
        segment_seconds=7,
    ) == 3


def test_replicate_transcript_output_parser_handles_chunk_dict() -> None:
    output = {
        "text": "",
        "chunks": [
            {"timestamp": [0, 1.5], "text": "Yeah ma,"},
            {"timestamp": [1.5, 3.0], "text": "I just got off work."},
        ],
    }

    assert transcript_text_from_model_output(output) == "Yeah ma, I just got off work."


def test_replicate_provider_can_track_with_replicate_token(monkeypatch) -> None:
    monkeypatch.setattr(whisper_check, "VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER", "replicate")
    monkeypatch.setenv("REPLICATE_API_TOKEN", "r8_test")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("WHISPER_API_KEY", raising=False)

    assert dialogue_transcription_can_track(dry_run=False) is True


def test_replicate_model_reference_parts_supports_community_version_url() -> None:
    owner_name, version = replicate_model_reference_parts(
        "https://replicate.com/vaibhavs10/incredibly-fast-whisper/versions/3ab86df6c8f54c11309d4d1f930ac292bad43ace52d10c80d87eb258b3c9f79c/api"
    )

    assert owner_name == "vaibhavs10/incredibly-fast-whisper"
    assert version == "3ab86df6c8f54c11309d4d1f930ac292bad43ace52d10c80d87eb258b3c9f79c"


def test_replicate_model_reference_parts_supports_owner_name_version() -> None:
    owner_name, version = replicate_model_reference_parts(
        "vaibhavs10/incredibly-fast-whisper:3ab86df6c8f54c11309d4d1f930ac292bad43ace52d10c80d87eb258b3c9f79c"
    )

    assert owner_name == "vaibhavs10/incredibly-fast-whisper"
    assert version == "3ab86df6c8f54c11309d4d1f930ac292bad43ace52d10c80d87eb258b3c9f79c"


def test_dialogue_extension_continues_past_planned_count_until_green(tmp_path) -> None:
    source = tmp_path / "f_001.mp4"
    source.write_bytes(b"primary video")
    out_path = tmp_path / "f_001_extended.mp4"
    prompts: list[str] = []
    transcripts = {
        "f_001.mp4": "Yeah ma I just got off work",
        "f_001_extended_seg01_continuation_only.mp4": "I will pick up",
        "f_001_extended_continuation_only.mp4": "the dry cleaning",
    }

    def fake_transcribe(_frame_id, source_video_path, *, dry_run=False):
        return transcripts.get(source_video_path.name, "")

    def fake_extend(_frame_id, _source_video_path, prompt, _duration, segment_out, _dry_run):
        prompts.append(prompt)
        segment_out.write_bytes(b"extended video")
        continuation = segment_out.with_name(f"{segment_out.stem}_continuation_only{segment_out.suffix}")
        continuation.write_bytes(b"continuation video")
        return subprocess.CompletedProcess([], 0, stdout="", stderr="")

    context = DialogueExtensionContext(
        project_dir=tmp_path,
        log_ok=lambda _message: None,
        log_warn=lambda _message: None,
        transcribe_video_audio=fake_transcribe,
        dialogue_transcription_can_track=lambda *, dry_run: True,
        dialogue_completion_after_transcript=dialogue_completion_after_transcript,
        extend_video_clip_from_tail=fake_extend,
        project_relative_path=lambda project_dir, path: str(path.relative_to(project_dir)),
    )

    result = extend_dialogue_clip_from_remaining_text(
        "f_001",
        source,
        {
            "dialogue_text": "Sarah: Yeah ma, I just got off work, I will pick up the dry cleaning.",
            "extension_count": 1,
            "extension_segment_duration_sec": 4,
            "ending_phrase": "the dry cleaning",
        },
        context=context,
        fallback_prompt="Continue the shot.",
        original_dialogue_text="Sarah: Yeah ma, I just got off work, I will pick up the dry cleaning.",
        duration=4,
        out_path=out_path,
        max_segments_cap=2,
        dry_run=False,
    )

    assert result is not None
    assert result.returncode == 0
    assert len(prompts) == 2
    assert prompts[0].startswith(
        'Sarah: "I just got off work. I will pick up the dry cleaning."\n\nContinue the shot.'
    )
    assert prompts[1].startswith(
        'Sarah: "work, I will pick up the dry cleaning."\n\nContinue the shot.'
    )
    assert out_path.exists()


V2_LINE = (
    "Riko (cast_riko; pitch=medium-high, lively; timbre=bright, carries easily; "
    "tone=playful and teasing; delivery=interrupts herself with laughter or questions; "
    "line_tone=teasing, playful; performance=casual and playful): "
    "\"Are we taking the scenic route again, or are you avoiding your homework?\" [pause 0.4s before]"
)


def test_a_v2_voice_card_label_is_direction_not_speech() -> None:
    """Live 2026-09-02: the transcript matched the line word for word and the verdict was incomplete."""
    spoken = "Are we taking the scenic route again, or are you avoiding your homework?"
    assert clean_dialogue_for_tracking(V2_LINE) == spoken
    assert whisper_check.dialogue_speaker_from_text(V2_LINE) == "Riko"
    assert whisper_check.default_dialogue_ending_phrase(V2_LINE) == "or are you avoiding your homework"
    completion = dialogue_completion_after_transcript(
        V2_LINE, "Are we taking the scenic route again or are you avoiding your homework?"
    )
    assert completion["is_green"] is True
    assert completion["remaining_dialogue"] == ""
    # the provider still receives the voice card, with the words quoted
    quoted = quote_dialogue_for_video_request(V2_LINE)
    assert quoted.startswith("Riko (cast_riko; pitch=medium-high")
    assert quoted.endswith(": \"" + spoken + "\"")
    assert "[pause" not in quoted


def test_a_label_without_a_name_falls_back_to_the_cast_id() -> None:
    line = "(cast_mina; pitch=medium, even): \"The river is quieter than my apartment.\""
    assert clean_dialogue_for_tracking(line) == "The river is quieter than my apartment."
    assert whisper_check.dialogue_speaker_from_text(line) == "cast_mina"
