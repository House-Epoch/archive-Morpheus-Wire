"""STRICT's empty DLGX wave must not restart paid upstream authoring."""
from pathlib import Path

import pytest

from pipeline.storyatom.authoring_checkpoint import OUTLINE_WAVES, incomplete_authoring_frontier


@pytest.mark.asyncio
@pytest.mark.parametrize('freedom,absent,failed,expected', [
    ('strict', '3.2', {'3.5'}, ('3.5',)), ('balanced', '3.2', {'3.5'}, None),
    (None, '3.2', {'3.5'}, None), ('strict', '2.5', {'3.5'}, None),
    ('strict', None, {'3.2', '3.5'}, ('3.2', '3.4', '3.5')),
])
async def test_cold_viewer_recovery_accounts_for_disabled_dlgx(monkeypatch, tmp_path, freedom, absent, failed, expected):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'vendors/story_atom'))
    from storyatom.store.db import Store
    from pipeline.production.artifacts import CloudArtifacts
    from tests.test_ms_cloud_artifacts import StorageDouble

    db = StorageDouble()
    scratch = tmp_path / 'original' / 'test-project'
    scratch.mkdir(parents=True)
    with Store(scratch / 'store.db', 'test-project') as store:
        for wave in OUTLINE_WAVES:
            if wave == absent:
                continue
            sequence = store.begin_authoring_call(run='original', agent='agent_' + wave,
                wave=wave, scope='feature-length', target=None)
            store.finish_authoring_call(sequence, parsed=True, has_more=wave in failed)
    cloud = CloudArtifacts(db, namespace='strict-recovery-test')
    artifact = await cloud.put(project_id='test-project', user_id=db.user,
        content=(scratch / 'store.db').read_bytes(), media_type='application/vnd.sqlite3', role='checkpoint')
    (scratch / 'store.db').unlink()
    scratch.rmdir()
    _, restored_bytes = await cloud.read(project_id='test-project', user_id=db.user, artifact_id=artifact.artifact_id)
    restored = tmp_path / 'replacement' / 'test-project'
    restored.mkdir(parents=True)
    (restored / 'store.db').write_bytes(restored_bytes)
    assert incomplete_authoring_frontier(restored, OUTLINE_WAVES, 'feature-length', freedom=freedom) == expected
    assert (restored / 'store.db').read_bytes() == restored_bytes


def test_strict_disabled_wave_matches_published_sdk(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'vendors/story_atom'))
    from storyatom.policy import resolve_policy
    from storyatom.waves.spec import agents_for

    assert agents_for('3.2', resolve_policy('strict', 'feature-length', project='fixture', run='test')) == []
    assert agents_for('3.2', resolve_policy('balanced', 'feature-length', project='fixture', run='test'))
