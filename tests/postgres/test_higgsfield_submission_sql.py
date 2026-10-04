"""65000 RPC qualification cases for the root-allocated PG17 joined foundation.

Synthetic Storage SDK URLs are declared test writer evidence, not signatures
or paid-provider proof. Functional qualification is deferred until an authentic
publication fixture replaces the legacy foundation's policy-mutating seed.
"""
import base64
import hashlib
import importlib.util
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pg8000.dbapi
import pytest

from pipeline.directing.higgsfield_video_transport import HiggsfieldVideoTransport
from pipeline.directing.video_routes import compile_video_request, HIGGSFIELD_SEEDANCE_IMAGE_PROFILE, HIGGSFIELD_SEEDANCE_REFERENCE_PROFILE
from pipeline.production.tariffs import Meter, TariffSnapshot

pytestmark = pytest.mark.skipif(os.getenv('MW_HIGGS_ISOLATED') != '1',
    reason='root-allocated localhost:65432 full predecessor + 61434 + 65000 required')


def connect(*, service=False):
    db = pg8000.dbapi.connect(host='127.0.0.1', port=65432, user='supabase_admin',
        password=os.environ['MW_HIGGS_DB_PASSWORD'], database=os.environ.get('MW_HIGGS_DB_NAME', 'mw_higgs_full'))
    db.autocommit = True
    if service:
        one(db, 'set role service_role')
    return db


def one(db, sql, *params):
    cursor = db.cursor()
    cursor.execute(sql, params)
    return cursor.fetchone() if cursor.description else None


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def foundation():
    # The joined checkout has this frozen fixture. During source-only work an
    # explicit read-only fixture path may be supplied by the sole integrator.
    path = Path(os.getenv('MW_HIGGS_FOUNDATION_FIXTURE', str(
        Path(__file__).with_name('test_modern_generated_av_sql.py'))))
    spec = importlib.util.spec_from_file_location('higgsfield_foundation_fixture', path)
    import sys
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.connect = connect
    return module


@pytest.fixture(params=[HIGGSFIELD_SEEDANCE_IMAGE_PROFILE, HIGGSFIELD_SEEDANCE_REFERENCE_PROFILE])
def purchase(request):
    support = foundation()
    now = datetime.now(timezone.utc)
    profile = request.param
    is_image = profile == HIGGSFIELD_SEEDANCE_IMAGE_PROFILE
    api_operation = 'image-to-video' if is_image else 'reference-to-video'
    model = 'bytedance/seedance-2.5/' + api_operation
    price = TariffSnapshot('tariff-v1', 'higgsfield', model, api_operation.replace('-', '_'),
        (now-timedelta(minutes=5)).isoformat(), (Meter('generated_ms', 250),),
        fees_and_taxes_included=True)
    snapshot = price.reservation_snapshot({'generated_ms': 4000})
    base = {key: value for key, value in snapshot.items() if key != 'maximum_micro_usd'}
    base['meters'] = [{key: value for key, value in meter.items() if key != 'maximum_quantity'}
        for meter in snapshot['meters']]
    config = {'format': 'ms.executor_config/v1', 'revision': 'higgs-sql-' + uuid4().hex,
        'capability_revision': 'cap-v1', 'tariff_revision': 'tariff-v1',
        'recorded_at': price.recorded_at, 'expires_at': (now+timedelta(hours=1)).isoformat(),
        'videos': [{'request_profile_id': profile,
            'account_access': True, 'capability_verified': True, 'transport_canary_passed': True,
            'tariff': base}]}
    run = support.seed_run(executor_config=config)
    support.create_run(run)
    admin = connect()
    one(admin, 'insert into public.morpheuswire_director_executor_configs(revision,config,sha256,active) values(%s,%s::jsonb,%s,true)',
        config['revision'], canonical(config), support.digest(config))
    fixture = support.seed_clip_authority(run, request_profile_id=profile)
    ref = fixture.frame_reference
    bucket_path = ref['durable_uri'].removeprefix('supabase://')
    issued = int(now.timestamp())
    claims = {'url': bucket_path, 'iat': issued, 'exp': issued+86400}
    encoded = base64.urlsafe_b64encode(canonical(claims).encode()).decode().rstrip('=')
    uri = 'https://fixture.supabase.co/storage/v1/object/sign/'+bucket_path+'?token=header.'+encoded+'.signature'
    fixture.request = compile_video_request(request_profile_id=profile,
        prompt='A faithful four second action.', references=[{**ref, 'uri': uri,
            'role': 'opening_anchor' if is_image else 'action_beat',
            'entity_id': fixture.request['selected_frame_ids'][0]}],
        selected_frame_ids=fixture.request['selected_frame_ids'], target_duration_ms=4000,
        expected_artifact_ids=[ref['artifact_id']], branch_revision=run.revision,
        visual_input_mode='single_frame' if is_image else 'reference_set')
    fixture.request_reference = support.saved_manifest(admin, run.project, fixture.request)
    usage = support.seed_video_usage_job(fixture)
    db = connect(service=True)
    support.ensure_clip(db, fixture)
    one(db, '''select public.morpheuswire_reserve_media_request(
        %s,%s,%s,%s,'video',false,%s,%s::jsonb,%s::jsonb,1000000,4000,'normal',
        %s::jsonb,%s,%s,%s,2)''', run.run_id, run.owner, fixture.media_id, fixture.target_id,
        fixture.request['request_digest'], canonical(snapshot), canonical(run.revision),
        canonical(fixture.request_reference), usage, fixture.job_id, fixture.fence_token)
    charge_id, lease = support.seed_clip_wallet(fixture, usage, provider='higgsfield', model=model)
    one(db, 'select public.morpheuswire_bind_production_media_wallet(%s,%s,%s,%s,%s)',
        run.run_id, run.owner, fixture.media_id, charge_id, lease)
    one(db, 'select public.morpheuswire_begin_media_request(%s,%s,%s,%s,%s,2,%s)',
        run.run_id, run.owner, fixture.media_id, fixture.job_id, fixture.fence_token,
        fixture.request['request_digest'])
    source = canonical(fixture.request)
    intent, body = HiggsfieldVideoTransport._intent(fixture.request, compiled_request_text=source)
    yield fixture, intent, source, body, db, admin
    db.close()
    admin.close()


def register(purchase, *, intent=None, source=None, body=None, fence=None):
    f, original, source_text, body_text, db, _ = purchase
    return one(db, 'select public.morpheuswire_register_higgsfield_submission_intent(%s,%s,%s,2,%s::jsonb,%s,%s)',
        f.media_id, f.job_id, fence or f.fence_token, canonical(intent or original),
        source if source is not None else source_text, body if body is not None else body_text)[0]


def replay(purchase, *, intent=None):
    f, original, _, _, db, _ = purchase
    return one(db, 'select public.morpheuswire_authorize_higgsfield_submission_replay(%s,%s,%s,2,%s::jsonb)',
        f.media_id, f.job_id, f.fence_token, canonical(intent or original))[0]


def receipt(purchase, *, request_id=None, status=True, url=None, fence=None):
    f, intent, _, _, db, _ = purchase
    identity = request_id or str(uuid4())
    fact = {key: intent[key] for key in ['provider', 'model', 'operation', 'idempotency_key', 'endpoint', 'body_sha256']}
    fact['request_id'] = identity
    if status:
        fact['status_url'] = url or f'https://api.higgsfield.ai/requests/{identity}/status'
    return one(db, 'select public.morpheuswire_record_higgsfield_submission_receipt(%s,%s,%s,2,%s::jsonb)',
        f.media_id, f.job_id, fence or f.fence_token, canonical(fact))[0]


def test_actual_profile_register_then_at_most_one_exact_replay(purchase):
    _, intent, _, body, _, _ = purchase
    assert register(purchase) == {'intent': intent, 'request_body_text': body, 'may_submit': True, 'replayed': False}
    assert register(purchase)['may_submit'] is False
    assert replay(purchase)['may_submit'] is True
    assert replay(purchase)['may_submit'] is False


@pytest.mark.parametrize('change', ['source_bytes', 'body_bytes', 'intent_body', 'fence'])
def test_registration_failures_leave_no_permission_or_intent(purchase, change):
    f, intent, source, body, db, _ = purchase
    kwargs = {}
    if change == 'source_bytes': kwargs['source'] = source+' '
    elif change == 'body_bytes': kwargs['body'] = body+' '
    elif change == 'intent_body': kwargs['intent'] = {**intent, 'endpoint': 'https://evil.example'}
    else: kwargs['fence'] = str(uuid4())
    with pytest.raises(Exception): register(purchase, **kwargs)
    assert one(db, "select receipt from public.morpheuswire_production_attempts where id=%s", f.media_id)[0] is None


def test_replay_rejects_changed_intent_and_current_fence_loss(purchase):
    f, intent, _, _, _, admin = purchase
    register(purchase)
    with pytest.raises(Exception): replay(purchase, intent={**intent, 'body_sha256': '0'*64})
    one(admin, "update public.morpheuswire_project_execution_fences set expires_at=now()-interval '1 second' where project_id=%s", f.run.project)
    with pytest.raises(Exception): replay(purchase)


def test_valid_id_without_status_url_is_durable_reconciliation(purchase):
    f, _, _, _, db, _ = purchase
    register(purchase)
    result = receipt(purchase, status=False)
    assert result['recorded'] and result['recovery_ready'] is False
    row = one(db, "select status,provider_request_id,receipt,maximum_micro_usd from public.morpheuswire_production_attempts where id=%s", f.media_id)
    assert row[0] == 'reconcile_required' and row[1] == result['provider_request_id']
    assert row[2]['submission_intent'] == purchase[1] and row[2]['submission_body_text'] == purchase[3]
    assert row[3] == 1000000


def test_purchase_fact_can_arrive_after_fence_loss_but_not_under_new_claim(purchase):
    f, _, _, _, _, admin = purchase
    register(purchase)
    one(admin, "update public.morpheuswire_project_execution_fences set expires_at=now()-interval '1 second' where project_id=%s", f.run.project)
    with pytest.raises(Exception): receipt(purchase, fence=str(uuid4()))
    assert receipt(purchase)['recorded'] is True


def test_receipt_conflicts_and_direct_generic_immutability(purchase):
    f, intent, _, _, db, _ = purchase
    register(purchase)
    identity = str(uuid4())
    receipt(purchase, request_id=identity)
    with pytest.raises(Exception): receipt(purchase, request_id=str(uuid4()))
    with pytest.raises(Exception): receipt(purchase, request_id=identity, url='https://evil.example/status')
    with pytest.raises(Exception, match='higgsfield_submission_intent_immutable'):
        one(db, "update public.morpheuswire_production_attempts set receipt=receipt-'submission_intent' where id=%s", f.media_id)
    with pytest.raises(Exception, match='higgsfield_provider_rpc_required'):
        one(db, "update public.morpheuswire_production_attempts set receipt=receipt||'{\"higgsfield_replay_used\":false}'::jsonb where id=%s", f.media_id)
    assert one(db, "select receipt->'submission_intent' from public.morpheuswire_production_attempts where id=%s", f.media_id)[0] == intent


def test_direct_provider_flip_and_preseeded_purchase_insert_are_denied(purchase):
    f, _, _, _, db, _ = purchase
    with pytest.raises(Exception, match='immutable'):
        one(db, "update public.morpheuswire_production_attempts set tariff_snapshot=jsonb_set(tariff_snapshot,'{provider}','\"xai\"'::jsonb) where id=%s", f.media_id)
    with pytest.raises(Exception, match='higgsfield_provider_rpc_required'):
        one(db, '''insert into public.morpheuswire_production_attempts(
          id,run_id,target_id,category,repair,request_digest,tariff_snapshot,revision_stamp,
          maximum_micro_usd,generated_ms,status,provider_request_id,receipt)
          select %s,run_id,'direct-purchase','video',false,request_digest,tariff_snapshot,
          revision_stamp,0,4000,'reserved',%s,'{}'::jsonb
          from public.morpheuswire_production_attempts where id=%s''', str(uuid4()), str(uuid4()), f.media_id)
