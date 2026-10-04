"""Opt-in probes on the genuine fixture owner's existing transaction cursor.

The owner produces/publishes/approves the native checkpoint and buys the
synthetic References item through the real joined path before invoking these
helpers. No connections, fixture rows, approvals, publications, checker flags,
policy changes, or replacement authority functions are created here.

Call probe_generic_claim_revision while its canonical usage is running. Call
probe_settled_reference_revision after the original usage closes, while the
same origin job still owns its current fence. Each stale-job counterexample
uses a savepoint and restores the row before returning. The optional pytest
entry points require a native_checkpoint_transaction fixture supplied by that
sole owner; rolled-back IDs must never be passed to a separate connection.
"""
from __future__ import annotations

import hashlib
import json
import os
from typing import Any

import pytest


def _one(cursor: Any, sql: str, *parameters: Any):
    cursor.execute(sql, parameters)
    return cursor.fetchone()


def _json(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


def _predecessor_schema(cursor: Any) -> None:
    cursor.execute("""select column_name,data_type from information_schema.columns
      where table_schema='public' and table_name='morpheuswire_checkpoint_bindings'""")
    bindings = dict(cursor.fetchall())
    assert "output_revision" not in bindings, "regression must use canonical 40209 bindings"
    assert bindings["approval_revision"] == "bigint"
    assert _one(cursor, """select data_type from information_schema.columns
      where table_schema='public' and table_name='morpheuswire_checkpoint_publications'
        and column_name='output_revision'""")[0] == "text"


def _generic(cursor: Any, claim: dict[str, Any], usage_job_id: str) -> bool:
    return _one(cursor, """select public.morpheuswire_validate_registered_internal_claim(
      %s,%s,%s,%s,%s,%s,%s,null)""", claim["job_id"], claim["project_id"],
      claim["owner_id"], claim["fence_token"], int(claim["fence_version"]),
      claim["input_revision"], usage_job_id)[0]


def _recovery(cursor: Any, claim: dict[str, Any], usage_job_id: str,
              billing_item_ids: list[str]) -> dict[str, Any]:
    return _json(_one(cursor, """select public.morpheuswire_validate_reference_recovery_claim(
      %s::jsonb,%s,%s::uuid[])""", json.dumps(claim), usage_job_id,
      billing_item_ids)[0])


def _assert_usage(cursor: Any, claim: dict[str, Any], usage_job_id: str, *, running: bool) -> None:
    row = _one(cursor, """select project_id,user_id::text,pipeline_job_id::text,status
      from public.morpheuswire_usage_jobs where id=%s""", usage_job_id)
    assert row is not None and tuple(row[:3]) == (
        claim["project_id"], claim["owner_id"], claim["job_id"])
    assert (row[3] == "running") is running


def _stale_job(cursor: Any, claim: dict[str, Any]) -> dict[str, Any]:
    stale = dict(claim, input_revision="sha256:" + hashlib.sha256(
        (claim["input_revision"] + ":unapproved-regression").encode()).hexdigest())
    assert stale["input_revision"] != claim["input_revision"]
    cursor.execute("""update public.morpheuswire_pipeline_jobs
      set expected_authoring_revision=%s where id=%s""",
      (stale["input_revision"], claim["job_id"]))
    assert cursor.rowcount == 1
    return stale


def probe_generic_claim_revision(cursor: Any, *, claim: dict[str, Any],
                                 usage_job_id: str) -> dict[str, Any]:
    """Assert a real current generic claim, then deny matching job/header drift."""
    _predecessor_schema(cursor)
    _assert_usage(cursor, claim, usage_job_id, running=True)
    assert _generic(cursor, claim, usage_job_id) is True
    cursor.execute("savepoint approved_revision_generic_probe")
    try:
        stale = _stale_job(cursor, claim)
        # Header and job now agree. Only the approved publication stays old.
        assert _generic(cursor, stale, usage_job_id) is False
    finally:
        cursor.execute("rollback to savepoint approved_revision_generic_probe")
        cursor.execute("release savepoint approved_revision_generic_probe")
    assert _generic(cursor, claim, usage_job_id) is True
    return {"generic_current": True, "unapproved_revision_denied": True}


def probe_settled_reference_revision(cursor: Any, *, claim: dict[str, Any],
                                     original_usage_job_id: str,
                                     billing_item_ids: list[str]) -> dict[str, Any]:
    """Assert exact settled recovery after usage closure, then deny source drift."""
    _predecessor_schema(cursor)
    _assert_usage(cursor, claim, original_usage_job_id, running=False)
    assert billing_item_ids and len(billing_item_ids) == len(set(billing_item_ids))
    accepted = _recovery(cursor, claim, original_usage_job_id, billing_item_ids)
    assert accepted == {"mode": "settled_recovery", "may_submit": False,
                        "usage_job_id": original_usage_job_id,
                        "billing_item_ids": billing_item_ids}
    cursor.execute("savepoint approved_revision_reference_probe")
    try:
        stale = _stale_job(cursor, claim)
        with pytest.raises(Exception, match="reference_recovery_current_source_required"):
            _recovery(cursor, stale, original_usage_job_id, billing_item_ids)
    finally:
        cursor.execute("rollback to savepoint approved_revision_reference_probe")
        cursor.execute("release savepoint approved_revision_reference_probe")
    assert _recovery(cursor, claim, original_usage_job_id, billing_item_ids) == accepted
    return {"same_settled_purchase": True, "closed_original_usage": True,
            "may_submit": False, "unapproved_revision_denied": True}


_OWNER_PROBE = pytest.mark.skipif(
    os.getenv("MW_NATIVE_APPROVED_REVISION_TRANSACTION") != "1",
    reason="requires sole fixture owner's genuine in-transaction native checkpoint",
)


@_OWNER_PROBE
def test_current_generic_claim_uses_approved_publication(native_checkpoint_transaction):
    fixture = native_checkpoint_transaction
    probe_generic_claim_revision(fixture["cursor"], claim=fixture["claim"],
                                 usage_job_id=fixture["running_usage_job_id"])


@_OWNER_PROBE
def test_closed_usage_same_purchase_recovery_uses_approved_publication(native_checkpoint_transaction):
    fixture = native_checkpoint_transaction
    probe_settled_reference_revision(fixture["cursor"], claim=fixture["claim"],
                                     original_usage_job_id=fixture["closed_original_usage_job_id"],
                                     billing_item_ids=fixture["settled_billing_item_ids"])
