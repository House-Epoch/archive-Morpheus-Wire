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
    with pytest.raises(LocalMediaStateError, match="different CHR"):
        ledger.bind_handoff("h2")


def test_local_ledger_records_quotes_and_refuses_missing_checkpoint(tmp_path):
    ledger = LocalMediaLedger(tmp_path)
    ledger.bind_handoff("h1")
    ledger.reserve("video:1", handoff_sha256="h1", quote=2000.0, cap=2)
    with pytest.raises(LocalMediaStateError, match="missing or empty artifact"):
        ledger.checkpoint("video:1", artifact=tmp_path / "missing.mp4")
