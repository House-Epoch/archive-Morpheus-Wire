"""An operator clear must survive the payload-preserve pass.

`_preserve_pipeline_payload_metadata` re-fills any preserved key that is merely
ABSENT from the written payload. That silently undid every operator reset:
/clear-failure and /retry both built a payload without `circuit_breaker`, the
preserve pass merged it straight back from the stored row, and the next claim
re-quarantined the job before spawning the subprocess.

Measured live on 2026-07-28: a retry on the deploy carrying BOTH the
clear-failure fix (#251) and the retry fix (#252) still died 0.46s after being
claimed, with `circuit_breaker` intact and no `prior_circuit_breaker` in the
payload -- proving neither clear had ever reached the row.
"""
from __future__ import annotations

import asyncio
from typing import Any

from persistence.pipeline_jobs import PipelineJobs


class _StubJobs(PipelineJobs):
    """Captures the row handed to the writer, with a stored payload to merge."""

    def __init__(self, stored_payload: dict[str, Any]) -> None:  # no client
        self._stored_payload = stored_payload
        self.written_row: dict[str, Any] | None = None

    async def select_rows(self, _table, *, filters=None, columns="*"):
        return [{"payload": dict(self._stored_payload)}]

    async def upsert_rows(self, _table, payload, *, on_conflict, **_kw):
        self.written_row = payload
        return [payload]


_BREAKER = {"signature": "52fee8ce711d1161", "distinct_signatures": 5}
_STORED = {
    "circuit_breaker": _BREAKER,
    "failure_cause": "unknown",
    "dead_lettered": True,
    "economy_hold_id": "hold-1",
    "worker_origin": "railway-prod",
}


def _write(status: str, payload: dict[str, Any], drop: frozenset[str] | None):
    jobs = _StubJobs(_STORED)
    asyncio.run(
        jobs.update_pipeline_job(
            project_id="p",
            job_key="frame_generation",
            status=status,
            progress=0,
            message="",
            payload=payload,
            payload_drop_keys=drop,
        )
    )
    return jobs.written_row["payload"]


def test_preserve_pass_resurrects_a_dropped_key_without_the_declaration():
    """Characterises the bug: absent != removed."""
    out = _write("error", {"worker_origin": "railway-prod"}, None)
    assert out["circuit_breaker"] == _BREAKER
    assert out["failure_cause"] == "unknown"


def test_declared_drops_survive_on_a_terminal_status():
    out = _write(
        "error",
        {"worker_origin": "railway-prod", "prior_circuit_breaker": _BREAKER},
        frozenset({"circuit_breaker", "failure_cause", "dead_lettered"}),
    )
    assert "circuit_breaker" not in out
    assert "failure_cause" not in out
    assert "dead_lettered" not in out
    # Forensics and unrelated preserved metadata are untouched.
    assert out["prior_circuit_breaker"] == _BREAKER
    assert out["economy_hold_id"] == "hold-1"
    assert out["worker_origin"] == "railway-prod"


def test_declared_drops_survive_a_requeue():
    """status='queued' takes the other merge branch -- it must honour drops too.

    This is the branch a retry spawn actually lands on, so a drop that only
    worked on the terminal branch would still let the breaker ride back in.
    """
    out = _write("queued", {"worker_origin": "railway-prod"}, frozenset({"circuit_breaker"}))
    assert "circuit_breaker" not in out
    assert out["economy_hold_id"] == "hold-1"
