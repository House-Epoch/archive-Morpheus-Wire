"""Actual FFmpeg assembly with cloud adapters and discarded scratch, not live footage."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.production import autonomous_output
from tests.test_ms_av_observation import clip
from tests.test_ms_production_output import setup


@pytest.mark.asyncio
async def test_video_worker_persists_and_rehydrates_final_assembly_without_browser(monkeypatch, clip):
    db, service, identity, put = await setup()
    for slot in db.snapshot['clips']:
        record = slot['acceptance']['record']
        record['artifact'] = await put(clip, 'clip', 'video/mp4')
        from pipeline.directing.video_samples import _decode
        from tests.test_ms_video_media import LIMITS
        record['measured_media'], _ = _decode(clip, (), LIMITS)
        record['delivery'] = {'start_ms': 0, 'end_ms': record['measured_media']['duration_ms']}
    original_rpc = db.rpc
    claims = []
    async def rpc(name, args):
        if name == 'morpheuswire_validate_paid_recovery_claim':
            claims.append(args)
            return {}
        return await original_rpc(name, args)
    db.rpc = rpc
    monkeypatch.setattr(autonomous_output, 'ProductionOutput', lambda _: service)
    run = db.snapshot['run']
    runtime = SimpleNamespace(client=db, identity={**identity, 'run_id': run['run_id']},
        context=run['context'], fence={'job_id': 'claim', 'fence_token': 'lease', 'fence_version': 1}, put=put)
    reference = await autonomous_output.assemble(runtime)
    async def read(project, user, ref, role):
        return await service._json(identity, ref, role)
    runs = SimpleNamespace(cloud=service.cloud, _json=read)
    # Re-read only cloud records after every temporary export directory is gone.
    result = await autonomous_output.verify(db, runs, **identity, run_id=run['run_id'], reference=reference)
    assert len(claims) == 4 and [item['kind'] for item in result['exports']] == ['images','storyboard','clips','film']
