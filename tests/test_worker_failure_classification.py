"""Unit tests for the subprocess failure classifier / pydantic fingerprinter.

Covers Pillar 2.4D of
``docs/operational_symmetry_and_observability_plan.md`` and Section 5 Fix 3
of ``docs/inspections/graph_state_persistence_2026-04-23.md``. These tests
pin the closed failure-bucket vocabulary and the deterministic precedence
order so future edits can't silently re-route a ``pydantic.ValidationError``
into ``unknown`` (which was the original stall).

The classifier is pure — no I/O, no event loop — so no pytest fixtures are
required beyond the standard ``tests/conftest.py`` sys.path shim.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from workers.supabase_pipeline_worker import (
    _classify_failure_cause,
    _extract_pydantic_failure_detail,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _stderr(*lines: str) -> list[str]:
    """Return a stderr tail as the worker would capture it (one line per entry)."""
    return list(lines)


# ---------------------------------------------------------------------------
# Classifier — one test per bucket
# ---------------------------------------------------------------------------


def test_classify_pydantic_validation_v2_header() -> None:
    tail = _stderr(
        "Traceback (most recent call last):",
        '  File "/app/run_pipeline.py", line 3732, in phase_2_morpheus',
        "    store.save(graph)",
        "pydantic_core._pydantic_core.ValidationError: 1 validation error for NarrativeGraph",
        "cast_frame_states.lyron_at_f_002",
        "  Key 'lyron_at_f_002' does not match f'{cast_id}@{frame_id}' contract [type=value_error, input_value='...', input_type=str]",
    )
    assert _classify_failure_cause(tail, return_code=1) == "pydantic_validation"


def test_classify_pydantic_validation_user_facing_marker() -> None:
    tail = _stderr(
        "Graph contract validation failed: provenance.source_prose_chunk required",
    )
    assert _classify_failure_cause(tail, return_code=1) == "pydantic_validation"


def test_classify_replicate_api() -> None:
    tail = _stderr(
        'replicate.exceptions.ReplicateError: The prediction returned an error: CUDA OOM',
    )
    assert _classify_failure_cause(tail, return_code=1) == "replicate_api"


def test_classify_replicate_prediction_text_marker() -> None:
    tail = _stderr("Replicate prediction failed for cast_image lyron")
    assert _classify_failure_cause(tail, return_code=1) == "replicate_api"


def test_classify_xai_api_openai_wrapper() -> None:
    # xai uses the openai SDK shape under the hood, so openai.APIError is the
    # typical stderr marker; the classifier tolerates either.
    tail = _stderr(
        "openai.APIError: upstream xai-grok-4-fast returned 503",
    )
    assert _classify_failure_cause(tail, return_code=1) == "xai_api"


def test_classify_xai_api_bare_xai_marker() -> None:
    tail = _stderr("xai client received 500 from grok-4-fast endpoint")
    assert _classify_failure_cause(tail, return_code=1) == "xai_api"


def test_classify_oom_memoryerror() -> None:
    tail = _stderr(
        "Traceback (most recent call last):",
        "  File ...",
        "MemoryError",
    )
    assert _classify_failure_cause(tail, return_code=1) == "oom"


def test_classify_oom_signal_9_killed_only() -> None:
    # Linux OOM killer: exit -9 and stderr is just "Killed" (or empty).
    assert _classify_failure_cause(["Killed"], return_code=-9) == "oom"
    assert _classify_failure_cause([], return_code=-9) == "oom"


def test_classify_oom_signal_9_with_other_context_is_not_oom() -> None:
    # If the subprocess exited -9 but stderr has real content, we don't
    # assume OOM — the real cause is elsewhere.
    tail = _stderr(
        "pydantic.ValidationError: 1 validation error for FrameNode",
        "frame_id",
        "  field required",
        "Killed",
    )
    # Pydantic wins by precedence; OOM short-circuit requires "Killed"-only stderr.
    assert _classify_failure_cause(tail, return_code=-9) == "pydantic_validation"


def test_classify_disk_full_errno_28() -> None:
    tail = _stderr("OSError: [Errno 28] No space left on device: '/data/tmp/frame.png'")
    assert _classify_failure_cause(tail, return_code=1) == "disk_full"


def test_classify_disk_full_no_space_text() -> None:
    tail = _stderr("ffmpeg: No space left on device while writing out.mp4")
    assert _classify_failure_cause(tail, return_code=1) == "disk_full"


def test_classify_supabase_timeout_requires_both_signals() -> None:
    # Both httpx.ReadTimeout AND supabase.co must be present.
    tail = _stderr(
        "httpx.ReadTimeout: The read operation timed out",
        "  while requesting POST https://abcd1234.supabase.co/rest/v1/screenwire_pipeline_jobs",
    )
    assert _classify_failure_cause(tail, return_code=1) == "supabase_timeout"


def test_classify_supabase_timeout_without_host_is_unknown_or_xai() -> None:
    # httpx.ReadTimeout against a non-supabase host is NOT a supabase timeout;
    # the classifier should fall through (and in this case, "xai" substring in
    # the URL would match xai_api before unknown).
    tail = _stderr(
        "httpx.ReadTimeout while requesting POST https://api.example.com/",
    )
    assert _classify_failure_cause(tail, return_code=1) == "unknown"


def test_classify_unknown_fallthrough() -> None:
    tail = _stderr(
        "Traceback (most recent call last):",
        '  File "/app/handlers/frame.py", line 88',
        "RuntimeError: unexpected state",
    )
    assert _classify_failure_cause(tail, return_code=1) == "unknown"


def test_classify_empty_stderr() -> None:
    assert _classify_failure_cause([], return_code=1) == "unknown"
    # And extract returns None cleanly on empty input.
    assert _extract_pydantic_failure_detail([]) is None


# ---------------------------------------------------------------------------
# Precedence — the load-bearing ordering contract
# ---------------------------------------------------------------------------


def test_classify_precedence_pydantic_over_replicate() -> None:
    # When both markers appear in the same stderr tail (Replicate call that
    # funnelled into a schema validation), pydantic_validation MUST win.
    # This pins Pillar 2.4D's precedence contract — swapping the order
    # would re-bucket Interknotted-2 style failures back into replicate_api.
    tail = _stderr(
        "replicate.exceptions.ReplicateError: prediction timeout",
        "",
        "During handling of the above exception, another exception occurred:",
        "",
        "pydantic.ValidationError: 1 validation error for NarrativeGraph",
        "frames.f_002.provenance.source_prose_chunk",
        "  String should have at least 1 character [type=string_too_short]",
    )
    assert _classify_failure_cause(tail, return_code=1) == "pydantic_validation"


def test_classify_precedence_replicate_over_xai() -> None:
    tail = _stderr(
        "replicate.exceptions.ReplicateError: bytedance/seedream failed",
        "openai.APIError: (chained)",
    )
    assert _classify_failure_cause(tail, return_code=1) == "replicate_api"


def test_classify_case_insensitive() -> None:
    # The matcher lowercases the joined tail; loud stack traces shouldn't
    # bypass the rule.
    tail = _stderr("PYDANTIC.VALIDATIONERROR: 1 validation error for CastNode")
    assert _classify_failure_cause(tail, return_code=1) == "pydantic_validation"


def test_classify_only_last_40_lines_considered() -> None:
    # Legitimate replicate warning from early in the run must not bucket the
    # final pydantic crash as replicate_api. We pack >40 lines of noise before
    # the real cause.
    noise = ["replicate.exceptions.ReplicateError: old warning"] + [
        f"noise line {i}" for i in range(40)
    ]
    tail_last = _stderr(
        "pydantic.ValidationError: 1 validation error for FrameNode",
        "provenance.source_prose_chunk",
        "  field required",
    )
    full = noise + tail_last
    assert _classify_failure_cause(full, return_code=1) == "pydantic_validation"


# ---------------------------------------------------------------------------
# Pydantic fingerprint extraction
# ---------------------------------------------------------------------------


def test_extract_pydantic_detail_v2_shape() -> None:
    tail = _stderr(
        "pydantic_core._pydantic_core.ValidationError: 1 validation error for NarrativeGraph",
        "cast_frame_states.lyron_at_f_002",
        "  Key 'lyron_at_f_002' does not match contract [type=value_error, input_value='lyron_at_f_002', input_type=str]",
    )
    detail = _extract_pydantic_failure_detail(tail)
    assert detail is not None
    assert detail["schema_class"] == "NarrativeGraph"
    assert detail["field_path"] == "cast_frame_states.lyron_at_f_002"
    # The trailing [type=...] marker should be stripped.
    assert detail["error_msg"] is not None
    assert "[type=" not in detail["error_msg"]
    assert "Key 'lyron_at_f_002' does not match contract" in detail["error_msg"]


def test_extract_pydantic_detail_plural_errors_header() -> None:
    tail = _stderr(
        "3 validation errors for FrameNode",
        "frame_id",
        "  field required",
    )
    detail = _extract_pydantic_failure_detail(tail)
    assert detail is not None
    assert detail["schema_class"] == "FrameNode"
    assert detail["field_path"] == "frame_id"
    assert detail["error_msg"] == "field required"


def test_extract_pydantic_detail_handles_missing_error_line() -> None:
    # Truncated stderr: header + field path only.
    tail = _stderr(
        "1 validation error for CastNode",
        "name",
    )
    detail = _extract_pydantic_failure_detail(tail)
    assert detail is not None
    assert detail["schema_class"] == "CastNode"
    assert detail["field_path"] == "name"
    assert detail["error_msg"] is None


def test_extract_pydantic_detail_returns_none_on_no_header() -> None:
    tail = _stderr("RuntimeError: generic failure", "some other line")
    assert _extract_pydantic_failure_detail(tail) is None


def test_extract_pydantic_detail_returns_none_on_corrupt_output() -> None:
    # Pydantic v1 style "validation error" message without the "for <Class>"
    # suffix should NOT match — extractor returns None instead of raising.
    tail = _stderr("ValidationError: something broke but no class name")
    assert _extract_pydantic_failure_detail(tail) is None


# ---------------------------------------------------------------------------
# Graph schema drift — GraphStore.load raises structured exception
# ---------------------------------------------------------------------------


def test_graph_store_load_raises_drift_error_on_schema_mismatch() -> None:
    """A corrupt on-disk graph must surface as GraphSchemaDriftError, not a
    bare pydantic.ValidationError. The downstream worker classifier relies on
    this — Fix 3C in Section 5 of the inspection report.
    """
    from graph.store import GraphStore
    from graph.errors import GraphSchemaDriftError

    with tempfile.TemporaryDirectory() as tmp:
        project_dir = Path(tmp)
        graph_dir = project_dir / "graph"
        graph_dir.mkdir(parents=True)
        # Deliberately corrupt: a NarrativeGraph requires a project field;
        # an empty object fails validation with a structured error.
        (graph_dir / "narrative_graph.json").write_text(json.dumps({}))

        store = GraphStore(project_dir)
        with pytest.raises(GraphSchemaDriftError) as exc_info:
            store.load()

        err = exc_info.value
        assert err.schema_class == "NarrativeGraph"
        # Missing-required-field violation lives somewhere under the root;
        # the path should be a non-empty string so operators can jump to it.
        assert err.field_path is not None and err.field_path != ""
        # Chained from the original ValidationError so operators can still
        # introspect the full pydantic error tree if they need to.
        assert err.__cause__ is not None
