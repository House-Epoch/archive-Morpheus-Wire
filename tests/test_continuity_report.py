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
