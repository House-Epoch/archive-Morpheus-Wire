"""Mechanical contact-point reporter — capture + summarize, and (via conftest)
feeds the session's observability debrief PDF written to Downloads on finish."""
from observability.continuity_report import (
    CP_BLOCKING,
    CP_CAMERA_FACING,
    CP_CARDINAL_LOCATION,
    SRC_ENGINE,
    SRC_FALLBACK,
    SRC_LLM,
    read_records,
    record_contact,
    set_default_report_dir,
    summarize,
)


def test_contact_records_capture_and_summarize(tmp_path, monkeypatch):
    # Self-contained: set our own report dir so the test passes regardless of
    # whether the harness (conftest) enabled observability for the session.
    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(tmp_path))
    report_dir = str(tmp_path)

    record_contact(CP_CAMERA_FACING, frame_id="f_001", source=SRC_ENGINE, camera_facing="north")
    record_contact(CP_CAMERA_FACING, frame_id="f_002", source=SRC_ENGINE, camera_facing="west")
    record_contact(CP_CARDINAL_LOCATION, frame_id="f_001", source=SRC_ENGINE,
                   location_id="loc_tailor", facing="north", variant="loc_tailor_north.png", selected=True)
    record_contact(CP_CARDINAL_LOCATION, frame_id="f_003", source=SRC_FALLBACK,
                   location_id="loc_tailor", facing="", selected=False, note="fell back to 2x2 grid")
    record_contact(CP_BLOCKING, frame_id="f_001", source=SRC_LLM,
                   cast_id="cast_ana", position="frame_left_third", depth="midground")

    recs = read_records(report_dir)
    assert len(recs) >= 5

    summ = summarize(report_dir)
    assert summ["by_contact_point"][CP_CAMERA_FACING]["engine"] >= 2
    # the fallback at a contact point is the debug signal we want surfaced
    assert summ["by_contact_point"][CP_CARDINAL_LOCATION]["fallback"] >= 1


def test_per_call_report_dir_used_when_env_unset(tmp_path, monkeypatch):
    """Default-on logging: with no env override, the per-call report_dir wins."""
    monkeypatch.delenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", raising=False)
    set_default_report_dir(None)
    per_call = tmp_path / "proj" / "logs"

    record_contact(CP_CAMERA_FACING, frame_id="f_001", source=SRC_ENGINE,
                   report_dir=per_call, camera_facing="north")

    assert (per_call / "continuity_contacts.jsonl").exists()
    recs = read_records(per_call)
    assert recs and recs[0]["frame_id"] == "f_001"


def test_process_default_dir_used_when_env_and_per_call_unset(tmp_path, monkeypatch):
    """GraphStore-style process default catches contacts with no project context."""
    monkeypatch.delenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", raising=False)
    default_dir = tmp_path / "proj_default" / "logs"
    set_default_report_dir(default_dir)
    try:
        record_contact(CP_CAMERA_FACING, frame_id="f_002", source=SRC_ENGINE,
                       camera_facing="west")
        assert (default_dir / "continuity_contacts.jsonl").exists()
        recs = read_records(default_dir)
        assert recs and recs[0]["frame_id"] == "f_002"
    finally:
        set_default_report_dir(None)


def test_env_override_beats_per_call_and_default(tmp_path, monkeypatch):
    """Tests/harness env var keeps absolute precedence (existing contract)."""
    env_dir = tmp_path / "env"
    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(env_dir))
    default_dir = tmp_path / "default"
    per_call = tmp_path / "per_call"
    set_default_report_dir(default_dir)
    try:
        record_contact(CP_CAMERA_FACING, frame_id="f_003", source=SRC_ENGINE,
                       report_dir=per_call, camera_facing="east")
        assert (env_dir / "continuity_contacts.jsonl").exists()
        assert not (per_call / "continuity_contacts.jsonl").exists()
        assert not (default_dir / "continuity_contacts.jsonl").exists()
    finally:
        set_default_report_dir(None)


def test_graph_store_sets_process_default(tmp_path, monkeypatch):
    """GraphStore.__init__ is the choke point that turns logging on per project."""
    monkeypatch.delenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", raising=False)
    set_default_report_dir(None)
    try:
        from pipeline.graph.store import GraphStore

        GraphStore(tmp_path / "proj_x")
        record_contact(CP_CAMERA_FACING, frame_id="f_004", source=SRC_ENGINE,
                       camera_facing="south")
        assert (tmp_path / "proj_x" / "logs" / "continuity_contacts.jsonl").exists()
    finally:
        set_default_report_dir(None)
