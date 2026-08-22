"""An unclassified failure must leave something a human can read.

Subprocess output is reduced to a sha256 on purpose: it can carry authored
story text or raw provider bodies. That is correct right up until
`_classify_failure_cause` returns ``unknown``, which means no known marker
matched and a person now has to read it. At that moment the fingerprint is the
wrong artifact -- it proves two failures are identical without saying what
either was.

Live `Brandon`, 2026-08-17: `video_generation` failed all 30 clips in 150s with
`exit 2, unknown`, a generic "render failed" per item, and a stderr_signature.
The provider's real message existed only inside a process that had exited. The
same job had already been quarantined on five distinct signatures, every one
`cause=unknown`.
"""

from __future__ import annotations

import importlib

worker = importlib.import_module("workers.supabase_pipeline_worker")


# ── the excerpt ────────────────────────────────────────────────────────────


def test_an_unknown_failure_keeps_a_readable_tail() -> None:
    stderr = [
        "  File \"/app/pipeline/handlers/video_clip.py\", line 88, in generate",
        "xai.APIError: 422 model grok-imagine-video-1.5 rejected reference_image_2",
    ]
    excerpt = worker._failure_excerpt(stderr, [])
    assert "422" in excerpt
    assert "reject" in excerpt


def test_the_excerpt_is_bounded() -> None:
    """Bounded on both axes: a runaway tail cannot become a database blob."""
    excerpt = worker._failure_excerpt([f"line {i} " + "x" * 400 for i in range(200)], [])
    assert len(excerpt.splitlines()) <= worker.FAILURE_EXCERPT_MAX_LINES
    assert len(excerpt) <= worker.FAILURE_EXCERPT_MAX_CHARS


def test_blank_streams_produce_nothing_rather_than_whitespace() -> None:
    assert worker._failure_excerpt([], []) == ""
    assert worker._failure_excerpt(["", "   ", "\n"], []) == ""


def test_stdout_is_used_when_stderr_is_silent() -> None:
    """pipeline.runtime.log.fail() prints to stdout before exiting."""
    excerpt = worker._failure_excerpt([], ["FAIL: clip package has no motion direction"])
    assert "no motion direction" in excerpt


# ── redaction ──────────────────────────────────────────────────────────────


def test_provider_keys_never_reach_the_database() -> None:
    """The tail was hashed for a reason; persisting it must not undo that."""
    secrets = [
        "authorization: Bearer sk-abcdefghijklmnopqrstuvwxyz123456",
        "xai-AAAAAAAAAAAAAAAAAAAAAAAAAAAA called with api_key=r8_BBBBBBBBBBBBBBBBBBBB",
        "token: eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijklmnop",
    ]
    excerpt = worker._failure_excerpt(secrets, [])
    for leak in ("sk-abcdefghijklmnopqrstuvwxyz123456", "r8_BBBBBBBBBBBBBBBBBBBB"):
        assert leak not in excerpt, f"leaked {leak}"
    assert "xai-AAAAAAAAAAAAAAAAAAAAAAAAAAAA" not in excerpt
    assert "REDACTED" in excerpt


def test_redaction_keeps_the_surrounding_diagnosis() -> None:
    """Scrubbing must not destroy the sentence the operator needs."""
    excerpt = worker._failure_excerpt(
        ["xai.APIError: 401 unauthorized for api_key=xai-ZZZZZZZZZZZZZZZZZZZZ"], []
    )
    assert "401 unauthorized" in excerpt
    assert "xai-ZZZZZZZZZZZZZZZZZZZZ" not in excerpt


def test_ordinary_text_is_left_alone() -> None:
    line = "RuntimeError: clip_scene_0001_0001 consumed 3 frames but 2 were durable"
    assert worker._redact_secrets(line) == line


def test_windows_max_path_failure_is_classified_actionably() -> None:
    path = "C:\\mw\\" + "p" * 250
    stderr = [
        "FileNotFoundError: [Errno 2] No such file or directory: " + repr(path)
    ]

    assert worker._classify_failure_cause(stderr, 1, []) == "project_path_too_long"


def test_short_missing_path_remains_a_missing_project_file() -> None:
    stderr = [
        "FileNotFoundError: [Errno 2] No such file or directory: "
        "'C:\\mw\\project\\graph.json'"
    ]

    assert worker._classify_failure_cause(stderr, 1, []) == "project_files_missing"


def test_storyatom_structurally_unreadable_output_is_retryable_provider_failure() -> None:
    stderr = [
        "storyatom.waves.runner.AuthoringWaveFailed: wave 11 has 1 structurally "
        "unreadable authoring call(s); exact outputs are preserved under agents/wave_11, "
        "and downstream waves were not started"
    ]

    assert worker._classify_failure_cause(stderr, 1, []) == "provider_output_invalid"


def test_item_credit_shortfall_is_classified_as_resumable_pause() -> None:
    stderr = [
        "core.media_item_billing.InsufficientMediaCredits: "
        "insufficient_credits: item=clip_scene_0001_0002 "
        "balance=3 required=8 shortfall=5"
    ]

    assert worker._classify_failure_cause(stderr, 1, []) == "insufficient_credits"


def test_live_age_plate_instruction_gap_is_not_unknown() -> None:
    """Probe D049 2026-08-21 died in 8s with this exact stdout line."""
    stdout = [
        "Pipeline job failed (exit 1, unknown): "
        "pkg_cast_violinist_age_violinist_adult (reference): "
        "pkg_cast_violinist_age_violinist_adult: waiting_for_story_atom "
        "(cast_variant_authored_renderer_instruction_missing)"
    ]
    assert (
        worker._classify_failure_cause([], 1, stdout)
        == "authored_package_contract_invalid"
    )
