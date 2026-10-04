"""Direct-write guard checks against the installed isolated PostgreSQL schema.

These tests share only fixture builders with test_modern_generated_av_sql. They
never install replacement DDL or bypass a production trigger.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from test_modern_generated_av_sql import (
    connect, create_run, ensure_clip, ensure_frame, one, reserve_clip_av,
    reserve_clip_media, saved_manifest, seed_clip_authority, seed_clip_wallet,
    seed_frame_authority, seed_run, seed_synthetic_higgs_replay,
    seed_video_usage_job, settle_clip_media,
)


pytestmark = pytest.mark.skipif(
    os.getenv("MW_AV_ISOLATED") != "1",
    reason="dedicated localhost:64432 full-schema PostgreSQL required",
)


@pytest.mark.parametrize("patch", [
    {"review_policy": "automatic_clear"},
    {"format": "ms.other_runtime/v1"},
    {"mode": "other"},
    {"refs": {"executor_config": {"artifact_id": "injected_config", "sha256": "0" * 64}}},
])
def test_modern_context_cannot_be_reclassified_by_service_role(patch):
    run = seed_run()
    create_run(run)
    db = connect(service=True)
    try:
        changed = {**run.context, **patch}
        with pytest.raises(Exception, match="generated_av_modern_context_immutable"):
            one(db, """update public.morpheuswire_production_runs
              set context=%s::jsonb where run_id=%s""", json.dumps(changed), run.run_id)
        assert one(db, "select context from public.morpheuswire_production_runs where run_id=%s",
                   run.run_id)[0] == run.context
    finally:
        db.close()


def test_modern_plan_and_budget_identity_cannot_be_rewritten():
    run = seed_run()
    create_run(run)
    db = connect(service=True)
    try:
        altered_plan = {**run.plan, "authorized_micro_usd": run.plan["authorized_micro_usd"] + 1}
        with pytest.raises(Exception, match="generated_av_budget_identity_immutable"):
            one(db, """update public.morpheuswire_production_budgets
              set plan=%s::jsonb where id=%s""", json.dumps(altered_plan), run.run_id)
        with pytest.raises(Exception, match="generated_av_budget_identity_immutable"):
            one(db, """update public.morpheuswire_production_budgets
              set owner_user_id=%s where id=%s""", str(uuid4()), run.run_id)
        saved = one(db, """select plan,owner_user_id from public.morpheuswire_production_budgets
          where id=%s""", run.run_id)
        assert saved[0] == run.plan and str(saved[1]) == run.owner
    finally:
        db.close()


def test_held_and_call_counter_direct_debits_fail_at_commit():
    run = seed_run()
    create_run(run)
    fixture = seed_frame_authority(run)
    db = connect(service=True)
    try:
        ensure_frame(db, fixture)
        original = one(db, """select held_micro_usd,normal_held_micro_usd,counters
          from public.morpheuswire_production_budgets where id=%s""", run.run_id)
        assert original[0] > 0 and original[1] > 0
        assert int(original[2]["agent_call_cap"]) > 0
        for sql in (
            "update public.morpheuswire_production_budgets set held_micro_usd=0 where id=%s",
            "update public.morpheuswire_production_budgets set normal_held_micro_usd=0 where id=%s",
            """update public.morpheuswire_production_budgets
              set counters=jsonb_set(counters,'{agent_call_cap}','0'::jsonb) where id=%s""",
        ):
            with pytest.raises(Exception, match="generated_av_budget_conservation_failed"):
                one(db, sql, run.run_id)
        assert one(db, """select held_micro_usd,normal_held_micro_usd,counters
          from public.morpheuswire_production_budgets where id=%s""", run.run_id) == original
    finally:
        db.close()


def test_direct_media_insert_without_canonical_creation_usage_is_blocked():
    run = seed_run()
    create_run(run)
    fixture = seed_frame_authority(run)
    db = connect(service=True)
    try:
        ensure_frame(db, fixture)
        # Matching the observer hold does not mint the separate usage binding
        # and budget debit owned by the canonical media reservation RPC.
        with pytest.raises(Exception, match="production_media_creation_usage_required"):
            one(db, """insert into public.morpheuswire_production_attempts
              (id,run_id,target_id,category,repair,request_digest,tariff_snapshot,
               revision_stamp,maximum_micro_usd,generated_ms,input_manifest)
              values(%s,%s,%s,'image',false,%s,'{}'::jsonb,%s::jsonb,1000000,0,%s::jsonb)""",
                fixture.media_id, run.run_id, fixture.target_id,
                fixture.request["request_digest"], json.dumps(run.revision),
                json.dumps(fixture.request_reference))
        assert one(db, "select count(*) from public.morpheuswire_production_attempts where id=%s",
                   fixture.media_id)[0] == 0
    finally:
        db.close()


def test_direct_attempt_insert_without_budget_liability_fails_at_commit():
    run = seed_run()
    create_run(run)
    fixture = seed_frame_authority(run)
    db = connect(service=True)
    try:
        ensure_frame(db, fixture)
        attempt_id = str(uuid4())
        with pytest.raises(Exception, match="generated_av_budget_conservation_failed"):
            one(db, """insert into public.morpheuswire_production_attempts
              (id,run_id,target_id,category,repair,request_digest,tariff_snapshot,
               revision_stamp,maximum_micro_usd,generated_ms)
              values(%s,%s,'unfunded-agent','agent',false,%s,'{}'::jsonb,%s::jsonb,1000000,0)""",
                attempt_id, run.run_id, "d" * 64, json.dumps(run.revision))
        assert one(db, "select count(*) from public.morpheuswire_production_attempts where id=%s",
                   attempt_id)[0] == 0
    finally:
        db.close()


def test_direct_terminal_media_write_requires_canonical_settlement():
    run = seed_run()
    create_run(run)
    fixture = seed_clip_authority(run)
    usage_id = seed_video_usage_job(fixture)
    db = connect(service=True)
    try:
        ensure_clip(db, fixture)
        attempt = reserve_clip_media(db, fixture, usage_id)
        charge_id, lease = seed_clip_wallet(fixture, usage_id)
        one(db, """select public.morpheuswire_bind_production_media_wallet(
          %s,%s,%s,%s,%s)""", run.run_id, run.owner, fixture.media_id, charge_id, lease)
        begun = one(db, """select public.morpheuswire_begin_media_request(
          %s,%s,%s,%s,%s,2,%s)""", run.run_id, run.owner, fixture.media_id,
            fixture.job_id, fixture.fence_token, fixture.request["request_digest"])[0]
        assert begun["may_submit"] is True
        provider_id = "guard-" + uuid4().hex
        receipt = {"provider": attempt["tariff_snapshot"]["provider"],
                   "model": attempt["tariff_snapshot"]["model"],
                   "operation": attempt["tariff_snapshot"]["operation"],
                   "request_id": provider_id, "response_digest": "e" * 64}
        submitted = one(db, """select public.morpheuswire_record_production_receipt(
          %s,%s,%s,%s,%s,%s::jsonb)""", run.run_id, run.owner, fixture.media_id,
            fixture.request["request_digest"], provider_id, json.dumps(receipt))[0]
        assert submitted["status"] == "submitted"
        admin = connect()
        try:
            response_reference = saved_manifest(admin, run.project,
                {"id": provider_id, "status": "failed"}, role="observation")
        finally:
            admin.close()
        one(db, """select public.morpheuswire_record_production_response(
          %s,%s,%s,%s,%s,%s::jsonb)""", run.run_id, run.owner, fixture.media_id,
            fixture.request["request_digest"], provider_id,
            json.dumps(response_reference))
        terminal = {"request_id": provider_id, "status": "failed",
                    "response_digest": response_reference["sha256"], "actual_micro_usd": 0,
                    "actual_generated_ms": 0}
        with pytest.raises(Exception, match="generated_av_canonical_settlement_required"):
            one(db, """update public.morpheuswire_production_attempts
              set status='complete',outcome='provider_failed',actual_micro_usd=0,
                  actual_generated_ms=0,terminal_receipt=%s::jsonb where id=%s""",
                json.dumps(terminal), fixture.media_id)
        with pytest.raises(Exception, match="generated_av_canonical_settlement_required"):
            one(db, """select public.morpheuswire_settle_production_attempt(
              %s,%s,%s,0,0,'provider_failed',null,%s::jsonb)""",
                run.run_id, run.owner, fixture.media_id, json.dumps(terminal))
        assert one(db, "select status from public.morpheuswire_production_attempts where id=%s",
                   fixture.media_id)[0] == "submitted"
    finally:
        db.close()


def test_direct_terminal_av_write_requires_canonical_settlement():
    run = seed_run()
    create_run(run)
    fixture = seed_clip_authority(run)
    usage_id = seed_video_usage_job(fixture)
    db = connect(service=True)
    try:
        ensure_clip(db, fixture)
        reserve_clip_media(db, fixture, usage_id)
        charge_id, lease = seed_clip_wallet(fixture, usage_id)
        one(db, """select public.morpheuswire_bind_production_media_wallet(
          %s,%s,%s,%s,%s)""", run.run_id, run.owner, fixture.media_id, charge_id, lease)
        begun = one(db, """select public.morpheuswire_begin_media_request(
          %s,%s,%s,%s,%s,2,%s)""", run.run_id, run.owner, fixture.media_id,
            fixture.job_id, fixture.fence_token, fixture.request["request_digest"])[0]
        assert begun["may_submit"] is True
        clip_reference = settle_clip_media(db, fixture, charge_id)
        av = reserve_clip_av(db, fixture, clip_reference, usage_id)
        begun = one(db, """select public.morpheuswire_begin_av_observation(
          %s,%s,%s,%s,%s,2,%s)""", run.run_id, run.owner, av["attempt_id"],
            fixture.job_id, fixture.fence_token, av["request"]["request_digest"])[0]
        assert begun["may_submit"] is True
        provider_id = "avguard-" + uuid4().hex
        tariff = av["attempt"]["tariff_snapshot"]
        receipt = {"provider": tariff["provider"], "model": tariff["model"],
                   "operation": tariff["operation"], "request_id": provider_id,
                   "response_digest": "f" * 64}
        submitted = one(db, """select public.morpheuswire_record_production_receipt(
          %s,%s,%s,%s,%s,%s::jsonb)""", run.run_id, run.owner, av["attempt_id"],
            av["request"]["request_digest"], provider_id, json.dumps(receipt))[0]
        assert submitted["status"] == "submitted"
        admin = connect()
        try:
            response_reference = saved_manifest(admin, run.project,
                {"id": provider_id, "status": "failed"}, role="observation")
        finally:
            admin.close()
        one(db, """select public.morpheuswire_record_production_response(
          %s,%s,%s,%s,%s,%s::jsonb)""", run.run_id, run.owner, av["attempt_id"],
            av["request"]["request_digest"], provider_id,
            json.dumps(response_reference))
        terminal = {"request_id": provider_id, "status": "failed",
                    "response_digest": response_reference["sha256"],
                    "actual_micro_usd": 0, "actual_generated_ms": 0}
        with pytest.raises(Exception, match="generated_av_canonical_settlement_required"):
            one(db, """update public.morpheuswire_production_attempts
              set status='complete',outcome='provider_failed',actual_micro_usd=0,
                  actual_generated_ms=0,terminal_receipt=%s::jsonb where id=%s""",
                json.dumps(terminal), av["attempt_id"])
        assert one(db, "select status from public.morpheuswire_production_attempts where id=%s",
                   av["attempt_id"])[0] == "submitted"
    finally:
        db.close()


def _seed_legacy_run(*, prepared_frame_fixture=None):
    """Directly seed a retained automatic_clear row; current create RPC forbids it."""
    run = prepared_frame_fixture.run if prepared_frame_fixture else seed_run()
    if prepared_frame_fixture is None:
        legacy_id = run.run_id
    else:
        legacy_id = str(uuid4())
        admin = connect()
        try:
            one(admin, """update public.morpheuswire_production_runs
              set status='closed' where run_id=%s""", run.run_id)
        finally:
            admin.close()
    context = {**run.context, "run_id": legacy_id, "review_policy": "automatic_clear",
               "prerequisites": ["historical preparation"]}
    admin = connect()
    try:
        reference = saved_manifest(admin, run.project, context)
    finally:
        admin.close()
    service = connect(service=True)
    try:
        one(service, """select public.morpheuswire_create_production_budget(
          %s,%s,%s,%s::jsonb,%s::jsonb)""", legacy_id, run.project, run.owner,
            json.dumps(run.plan), json.dumps(run.revision))
    finally:
        service.close()
    admin = connect()
    try:
        one(admin, """insert into public.morpheuswire_production_runs
          (run_id,project_id,owner_user_id,context,context_reference,status)
          values(%s,%s,%s,%s::jsonb,%s::jsonb,'pending_preparation')""",
            legacy_id, run.project, run.owner, json.dumps(context), json.dumps(reference))
    finally:
        admin.close()
    return run, legacy_id, context


def test_legacy_context_update_stays_available():
    run, legacy_id, context = _seed_legacy_run()
    db = connect(service=True)
    try:
        updated = {**context, "historical_note": "retained run"}
        one(db, """update public.morpheuswire_production_runs
          set context=%s::jsonb where run_id=%s""", json.dumps(updated), legacy_id)
        assert one(db, "select context from public.morpheuswire_production_runs where run_id=%s",
                   legacy_id)[0] == updated
    finally:
        db.close()


def test_legacy_automatic_av_cannot_first_submit_while_preparing():
    modern = seed_run()
    create_run(modern)
    fixture = seed_frame_authority(modern)
    run, legacy_id, _ = _seed_legacy_run(prepared_frame_fixture=fixture)
    attempt_id = str(uuid4())
    db = connect(service=True)
    try:
        one(db, """insert into public.morpheuswire_production_attempts
          (id,run_id,target_id,category,repair,request_digest,tariff_snapshot,
           revision_stamp,maximum_micro_usd,generated_ms,job_id)
          values(%s,%s,%s,'agent',false,%s,'{}'::jsonb,%s::jsonb,100,0,%s)""",
            attempt_id, legacy_id, str(uuid4()) + ":av_audit", "a" * 64,
            json.dumps(run.revision), fixture.job_id)
        with pytest.raises(Exception, match="legacy_automatic_av_run_not_ready"):
            one(db, """update public.morpheuswire_production_attempts
              set status='submitting' where id=%s""", attempt_id)
        assert one(db, "select status from public.morpheuswire_production_attempts where id=%s",
                   attempt_id)[0] == "reserved"
    finally:
        db.close()


def test_exact_execution_document_has_scoped_32mb_bound_and_byte_identity():
    run = seed_run()
    db = connect()
    try:
        large = {"format": "ms.compiled-video/4.0.0", "pad": "x" * 16_000_000}
        raw = json.dumps(large, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        assert 16_000_000 < len(raw.encode()) < 32_000_000
        reference = saved_manifest(db, run.project, large)
        assert one(db, """select public.morpheuswire_exact_execution_document(
          %s,%s::jsonb,%s)->>'format'""", run.project, json.dumps(reference), raw)[0] == large["format"]
        with pytest.raises(Exception, match="automatic_document_hash_mismatch"):
            one(db, """select public.morpheuswire_automatic_document(
              %s,%s::jsonb,%s,'manifest')""", run.project, json.dumps(reference), raw)
        with pytest.raises(Exception, match="generated_execution_document_hash_mismatch"):
            one(db, """select public.morpheuswire_exact_execution_document(
              %s,%s::jsonb,%s)""", run.project, json.dumps(reference), raw + " ")
        with pytest.raises(Exception, match="generated_execution_document_hash_mismatch"):
            one(db, """select public.morpheuswire_exact_execution_document(
              %s,%s::jsonb,%s)""", run.project, json.dumps(reference), "x" * 32_000_001)
        one(db, """update public.morpheuswire_project_assets set byte_size=byte_size+1
          where id=%s""", reference["artifact_id"])
        with pytest.raises(Exception, match="generated_execution_document_unavailable"):
            one(db, """select public.morpheuswire_exact_execution_document(
              %s,%s::jsonb,%s)""", run.project, json.dumps(reference), raw)
    finally:
        db.close()


@pytest.mark.skip(reason="private replay helper requires the later authorized 65000 register/replay caller")
@pytest.mark.parametrize("change, expected", [
    ("withdraw_route", "renderer_replay_executor_stale"),
    ("change_config_binding", "renderer_replay_executor_stale"),
    ("expire_route", "renderer_replay_executor_expired"),
    ("disable_transport", "renderer_replay_tariff_stale"),
    ("change_original_binding", "renderer_replay_ordered_input_stale"),
])
def test_higgsfield_replay_rechecks_current_route_and_original_input(change, expected):
    run, clip, intent, config, service, admin = seed_synthetic_higgs_replay()
    try:
        if change == "withdraw_route":
            one(admin, """update public.morpheuswire_director_executor_configs
              set active=false where revision=%s""", config["revision"])
        elif change == "change_config_binding":
            one(admin, """update public.morpheuswire_director_executor_configs
              set sha256=%s where revision=%s""", "0" * 64, config["revision"])
        elif change == "expire_route":
            expired = (datetime.now(timezone.utc) - timedelta(minutes=1)).strftime(
                "%Y-%m-%dT%H:%M:%SZ")
            one(admin, """update public.morpheuswire_director_executor_configs
              set config=jsonb_set(config,'{expires_at}',%s::jsonb) where revision=%s""",
                json.dumps(expired), config["revision"])
        elif change == "disable_transport":
            one(admin, """update public.morpheuswire_director_executor_configs
              set config=jsonb_set(config,'{videos,0,transport_canary_passed}','false'::jsonb)
              where revision=%s""", config["revision"])
        else:
            one(admin, """update public.morpheuswire_observer_commitments
              set source_authority=jsonb_set(source_authority,
                '{renderer_input_bindings,0,role}','\"closing_anchor\"'::jsonb)
              where media_attempt_id=%s""", clip.media_id)
        with pytest.raises(Exception, match=expected):
            one(admin, """select public.morpheuswire_assert_renderer_replay_authority(
              %s,%s,%s,%s,%s,2,%s::jsonb)""", clip.media_id, run.owner,
                run.project, clip.job_id, clip.fence_token, json.dumps(intent))
    finally:
        service.close()
        admin.close()
