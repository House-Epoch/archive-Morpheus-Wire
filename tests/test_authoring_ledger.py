from pathlib import Path

from pipeline.storyatom.authoring_ledger import (
    latest_calls,
    recovery_summary,
    resume_plan,
    safe_wave_suffix,
    record_completed,
    record_failed,
    record_started,
)


def test_authoring_ledger_marks_completion_only_after_durable_artifacts(tmp_path: Path):
    key = record_started(
        sandbox=tmp_path, run="run-1", wave="2", agent="location_agent",
        target=None, selected_provider="agy", selected_model="flash",
        transport_provider="xai", transport_model="grok-4.3",
    )
    assert recovery_summary(tmp_path)["in_progress"] == 1

    record_completed(
        sandbox=tmp_path, key=key, response='{"nodes":[]}',
        artifacts=["main.output.json", "main.usage.json"],
        usage={"input_tokens": 12, "output_tokens": 4, "secret": "omit"},
    )
    event = latest_calls(tmp_path)[key]
    assert event["status"] == "completed"
    assert event["response_sha256"]
    assert len(event["artifact_sha256"]) == 2
    assert "secret" not in event["usage"]


def test_authoring_ledger_failed_call_is_not_safe_to_resume(tmp_path: Path):
    key = record_started(
        sandbox=tmp_path, run="run-2", wave="2", agent="location_agent",
        target="loc_a", selected_provider="agy", selected_model="flash",
        transport_provider="xai", transport_model="grok-4.3",
    )
    record_failed(sandbox=tmp_path, key=key, error="provider validation failed")
    summary = recovery_summary(tmp_path)
    assert summary["failed"] == 1
    assert key in summary["unsafe_keys"]
    assert key not in summary["safe_completed_keys"]


def test_resume_plan_reuses_only_matching_completed_artifacts(tmp_path: Path):
    key = record_started(
        sandbox=tmp_path, run="run-3", wave="1", agent="synopsis_agent",
        target=None, selected_provider="agy", selected_model="flash",
        transport_provider="xai", transport_model="grok-4.3",
    )
    record_completed(sandbox=tmp_path, key=key, response="answer", artifacts=["a", "b"])
    from pipeline.storyatom.authoring_ledger import digest_text
    hashes = [digest_text("a"), digest_text("b")]
    assert resume_plan(tmp_path, artifact_hashes_by_key={key: hashes}) == {
        "reuse": [key], "retry": [], "indeterminate": [], "safe": True
    }
    unsafe = resume_plan(tmp_path, artifact_hashes_by_key={key: ["a", "changed"]})
    assert unsafe["safe"] is False
    assert unsafe["indeterminate"] == [key]


def test_safe_wave_suffix_stops_at_explicit_failed_wave(tmp_path: Path):
    for wave in ("1", "2"):
        key = record_started(
            sandbox=tmp_path, run="run-4", wave=wave, agent="agent",
            target=None, selected_provider="agy", selected_model="flash",
            transport_provider="xai", transport_model="grok-4.3",
        )
        record_completed(sandbox=tmp_path, key=key, response=wave, artifacts=[wave])
    key = record_started(
        sandbox=tmp_path, run="run-4", wave="2.5", agent="dialogue_agent",
        target="rows", selected_provider="agy", selected_model="flash",
        transport_provider="xai", transport_model="grok-4.3",
    )
    record_failed(sandbox=tmp_path, key=key, error="no accepted result")
    assert safe_wave_suffix(tmp_path, ("1", "2", "2.5", "2.7")) == ("2.5", "2.7")


def test_safe_wave_suffix_fails_closed_on_in_progress_call(tmp_path: Path):
    key = record_started(
        sandbox=tmp_path, run="run-5", wave="1", agent="agent",
        target=None, selected_provider="agy", selected_model="flash",
        transport_provider="xai", transport_model="grok-4.3",
    )
    assert key
    assert safe_wave_suffix(tmp_path, ("1", "2")) is None


def test_scope_and_run_are_part_of_resume_identity(tmp_path: Path):
    old_key = record_started(
        sandbox=tmp_path, run="run-old", wave="3", agent="chrono_agent",
        target=None, selected_provider="agy", selected_model="flash",
        transport_provider="xai", transport_model="grok-4.3", scope="full-feature",
    )
    record_completed(sandbox=tmp_path, key=old_key, response="old", artifacts=["old"])
    current_key = record_started(
        sandbox=tmp_path, run="run-current", wave="3", agent="chrono_agent",
        target=None, selected_provider="agy", selected_model="flash",
        transport_provider="xai", transport_model="grok-4.3", scope="trailer",
    )
    record_completed(sandbox=tmp_path, key=current_key, response="new", artifacts=["new"])

    # A different scope or invocation cannot satisfy the current run's wave.
    assert safe_wave_suffix(tmp_path, ("3", "3.5"), scope="trailer", run="run-current") == ("3.5",)
    assert safe_wave_suffix(tmp_path, ("3", "3.5"), scope="trailer", run="run-old") is None
    assert old_key != current_key


def test_unscoped_historical_events_are_not_scope_resume_evidence(tmp_path: Path):
    key = record_started(
        sandbox=tmp_path, run="legacy-run", wave="1", agent="synopsis_agent",
        target=None, selected_provider="agy", selected_model="flash",
        transport_provider="xai", transport_model="grok-4.3",
    )
    record_completed(sandbox=tmp_path, key=key, response="old", artifacts=["old"])
    assert safe_wave_suffix(tmp_path, ("1", "2"), scope="trailer") is None
