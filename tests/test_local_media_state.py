import json
import pytest

from pipeline.local_media_state import LocalMediaLedger, LocalMediaStateError


def test_local_ledger_binds_revision_reserves_and_checkpoints(tmp_path):
    ledger = LocalMediaLedger(tmp_path)
    ledger.bind_handoff("h1")
    ledger.reserve("frame:1", handoff_sha256="h1", quote=1, cap=2)
    artifact = tmp_path / "frame.png"
    artifact.write_bytes(b"frame")
    row = ledger.checkpoint("frame:1", artifact=artifact, metadata={"stage": "frames"})
    assert row["status"] == "completed"
    assert row["artifact_sha256"]
    # A new story revision rebinds; finished media stays on record.
    state = ledger.bind_handoff("h2")
    assert state["previous_handoffs"] == ["h1"]
    assert state["items"]["frame:1"]["status"] == "completed"


def test_local_ledger_will_not_move_on_while_a_render_is_in_flight(tmp_path):
    ledger = LocalMediaLedger(tmp_path)
    ledger.bind_handoff("h1")
    ledger.reserve("video:1", handoff_sha256="h1", quote=10)
    with pytest.raises(LocalMediaStateError, match="still in progress"):
        ledger.bind_handoff("h2")


def test_local_ledger_records_quotes_and_refuses_missing_checkpoint(tmp_path):
    ledger = LocalMediaLedger(tmp_path)
    ledger.bind_handoff("h1")
    ledger.reserve("video:1", handoff_sha256="h1", quote=2000.0, cap=2)
    with pytest.raises(LocalMediaStateError, match="missing or empty artifact"):
        ledger.checkpoint("video:1", artifact=tmp_path / "missing.mp4")


def test_rendering_again_is_a_new_spend_with_history(tmp_path):
    ledger = LocalMediaLedger(tmp_path)
    ledger.bind_handoff("h1")
    artifact = tmp_path / "frame.png"
    artifact.write_bytes(b"first")
    ledger.reserve("frame:1", handoff_sha256="h1", quote=0.25)
    ledger.checkpoint("frame:1", artifact=artifact)
    again = ledger.reserve("frame:1", handoff_sha256="h1", quote=0.25)
    assert again["status"] == "reserved"
    assert again["history"][0]["status"] == "completed"


def test_a_reservation_from_a_process_that_died_does_not_block(tmp_path):
    ledger = LocalMediaLedger(tmp_path)
    ledger.bind_handoff("h1")
    ledger.reserve("video:1", handoff_sha256="h1", quote=15)
    state = json.loads(ledger.path.read_text(encoding="utf-8"))
    state["items"]["video:1"]["pid"] = 999999  # the render process is gone
    ledger.path.write_text(json.dumps(state), encoding="utf-8")
    assert ledger.bind_handoff("h2")["handoff_sha256"] == "h2"
    again = ledger.reserve("video:1", handoff_sha256="h2", quote=15)
    assert again["status"] == "reserved" and again["history"][0]["status"] == "reserved"


def test_a_failed_render_is_recorded(tmp_path):
    ledger = LocalMediaLedger(tmp_path)
    ledger.bind_handoff("h1")
    ledger.reserve("frame:1", handoff_sha256="h1", quote=1)
    assert ledger.fail(job_key="frame:1", error="provider said no")["status"] == "failed"
    assert ledger.reserve("frame:1", handoff_sha256="h1", quote=1)["status"] == "reserved"
