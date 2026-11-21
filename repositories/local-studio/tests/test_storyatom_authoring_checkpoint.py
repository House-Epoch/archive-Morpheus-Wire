import json
import os
import sqlite3
import sys
from types import SimpleNamespace
from pathlib import Path

import pytest

from pipeline.storyatom.authoring_checkpoint import stage3_authorship_complete
from pipeline.storyatom import adapter


@pytest.fixture
def checkpoint(tmp_path):
    root = tmp_path/'story'
    root.mkdir()
    with sqlite3.connect(root/'store.db') as c:
        c.executescript('''
        create table authoring_calls(sequence integer primary key, project text, agent text, scope text, target text, status text);
        create table nodes(cid text, project text, scope text, is_current integer, authored_by text, stale integer);
        insert into nodes values('page_0001','story','comic',1,'page_agent',0),('page_0002','story','comic',1,'page_agent',0);
        insert into authoring_calls values(1,'story','page_agent','comic','','complete'),
          (2,'story','panel_agent','comic','page_0001','complete'),(3,'story','panel_agent','comic','page_0002','complete');
        alter table authoring_calls add column wave text default '5';
        ''')
    return root


def test_complete_fanout_is_recovered_from_fresh_copied_checkpoint(checkpoint,tmp_path):
    import shutil
    hydrated = tmp_path/'new-worker'/'story'
    hydrated.mkdir(parents=True)
    shutil.copy2(checkpoint/'store.db',hydrated/'store.db')
    assert stage3_authorship_complete(hydrated,'comic')
    assert not stage3_authorship_complete(hydrated,'feature-length')


@pytest.mark.skipif(os.name != "nt" or sys.version_info[:2] != (3, 12),
                    reason="exercises SQLite access on a real Windows Python 3.12 long path")
def test_readonly_checkpoint_opens_extended_path_without_uri_corruption(tmp_path: Path):
    from core.windows_path import path_for_io
    from pipeline.storyatom.authoring_checkpoint import _readonly_checkpoint

    sandbox = tmp_path.joinpath(*(["checkpoint-segment-" + "x" * 32] * 5))
    database = sandbox / "store.db"
    assert len(str(database)) > 260
    path_for_io(database.parent).mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(path_for_io(database))) as connection:
        connection.execute("CREATE TABLE probe (value TEXT)")
        connection.execute("INSERT INTO probe VALUES ('long-path-ok')")

    connection = _readonly_checkpoint(database)
    try:
        assert connection.execute("SELECT value FROM probe").fetchone()[0] == "long-path-ok"
        assert connection.execute("PRAGMA query_only").fetchone()[0] == 1
    finally:
        connection.close()


@pytest.mark.parametrize('mutation', [
    "delete from authoring_calls where target='page_0002'",
    "update authoring_calls set status='started' where target='page_0002'",
    "update nodes set stale=1 where cid='page_0001'",
    "insert into authoring_calls values(4,'story','panel_agent','comic','page_0002','incomplete','5')",
    "insert into nodes values('page_0003','story','comic',1,'page_agent',0)",
])
def test_partial_or_changed_authorship_cannot_skip_work(checkpoint,mutation):
    with sqlite3.connect(checkpoint/'store.db') as c:
        c.execute(mutation)
    assert not stage3_authorship_complete(checkpoint,'comic')


def test_package_retry_never_rebuys_completed_authorship(checkpoint,monkeypatch):
    (checkpoint/'source').mkdir()
    (checkpoint/'source'/'grid.json').write_text('{}')
    monkeypatch.setattr(adapter,'read_onboarding_config',lambda _: {})
    monkeypatch.setattr(adapter,'storyatom_project_id',lambda *_: 'story')
    monkeypatch.setattr(adapter,'sandbox_root',lambda _: checkpoint.parent)
    monkeypatch.setattr(adapter,'project_scope',lambda *_: 'comic')
    monkeypatch.setattr(adapter,'_stage3_package_complete',lambda *_: True)
    paid = []
    packages = []
    def package(**kwargs):
        packages.append(kwargs)
        graph = checkpoint/'graph'
        graph.mkdir(exist_ok=True)
        (graph/'generation_packages.comic.json').write_text(json.dumps({
            'format': 'storyatom.generation_packages.v1',
            'scope': 'comic', 'authoring_revision': 'sha256:complete',
            'packages': [], 'gaps': [],
        }), encoding='utf-8')
        return SimpleNamespace(ok=True)
    engine = SimpleNamespace(run_waves=lambda **kwargs: paid.append(kwargs),package=package)
    for _ in range(2):
        result = adapter.run_stage3(checkpoint.parent,engine)
        assert result.ok and result.phases == ()
    assert not paid
    assert len(packages)==2


def test_later_wave_failure_does_not_rebuy_stage_three(checkpoint, monkeypatch):
    with sqlite3.connect(checkpoint/'store.db') as c:
        c.execute("insert into authoring_calls values(4,'story','blocking_agent','comic','page_0001','incomplete','7')")
    assert stage3_authorship_complete(checkpoint,'comic')
    (checkpoint/'source').mkdir()
    (checkpoint/'source'/'grid.json').write_text('{}')
    monkeypatch.setattr(adapter,'read_onboarding_config',lambda _: {})
    monkeypatch.setattr(adapter,'storyatom_project_id',lambda *_: 'story')
    monkeypatch.setattr(adapter,'sandbox_root',lambda _: checkpoint.parent)
    monkeypatch.setattr(adapter,'project_scope',lambda *_: 'comic')
    monkeypatch.setattr(adapter,'_stage3_package_complete',lambda *_: True)
    def prohibited(**kwargs):
        pytest.fail('Completed stage three must not author or package over an unfinished later wave')
    assert adapter.run_stage3(checkpoint.parent,SimpleNamespace(run_waves=prohibited,package=prohibited)).ok


def test_completed_frame_wave_recovery_requires_every_current_scene(checkpoint):
    from pipeline.storyatom.authoring_checkpoint import frame_authorship_complete
    with sqlite3.connect(checkpoint/'store.db') as c:
        c.execute("update nodes set scope='feature-length',cid=replace(cid,'page_','scene_'),authored_by='scene_agent'")
        c.execute("update authoring_calls set scope='feature-length',target=replace(target,'page_','scene_'),agent=case when agent='page_agent' then 'scene_agent' else 'beat_agent' end")
        c.execute("alter table authoring_calls add column run text default 'paid'")
        c.execute("alter table nodes add column run text default 'paid'")
        for i in (1,2):
            c.execute("insert into authoring_calls values(?, 'story','frame_agent','feature-length',?,'complete','6','paid')",(i+3,f'scene_000{i}'))
            c.execute("insert into nodes values(?,'story','feature-length',1,'frame_agent',0,'paid')",(f'frame_scene_000{i}_0001',))
        c.execute("insert into authoring_calls values(6,'story','blocking_agent','feature-length','scene_0001','incomplete','7','later')")
    assert frame_authorship_complete(checkpoint,'feature-length')
    with sqlite3.connect(checkpoint/'store.db') as c:
        c.execute("delete from nodes where cid='frame_scene_0002_0001'")
    assert not frame_authorship_complete(checkpoint,'feature-length')


@pytest.mark.parametrize('finishes', [True, False])
def test_picture_leaf_presence_cannot_hide_unfinished_paid_calls(checkpoint, monkeypatch, finishes):
    from pipeline.storyatom import authoring_checkpoint
    with sqlite3.connect(checkpoint/'store.db') as c:
        c.execute("insert into authoring_calls values(4,'story','blocking_agent','comic','page_0001','incomplete','7')")
    monkeypatch.setattr(adapter,'read_onboarding_config',lambda _: {})
    monkeypatch.setattr(adapter,'storyatom_project_id',lambda *_: 'story')
    monkeypatch.setattr(adapter,'sandbox_root',lambda _: checkpoint.parent)
    monkeypatch.setattr(adapter,'project_scope',lambda *_: 'comic')
    monkeypatch.setattr(adapter,'stage_phases',lambda _: ((),(),('6','7','8')))
    for name in ('intake_complete','store_checkpoint_complete','stage3_complete','stage4_complete','_stage4_handoff_complete'):
        monkeypatch.setattr(adapter,name,lambda *_: True)
    monkeypatch.setattr(authoring_checkpoint,'frame_authorship_complete',lambda *_: True)
    calls=[]
    def resume(**kwargs):
        calls.append(kwargs['waves'])
        if finishes:
            with sqlite3.connect(checkpoint/'store.db') as c:
                c.execute("insert into authoring_calls values(5,'story','blocking_agent','comic','page_0001','complete','7')")
        return SimpleNamespace(ok=True)
    engine=SimpleNamespace(run_waves=resume,package=lambda **_: SimpleNamespace(ok=True))
    if finishes:
        assert adapter.run_stage4(checkpoint.parent,engine).ok
        assert not authoring_checkpoint.has_unfinished_authorship(checkpoint,'comic')
    else:
        with pytest.raises(adapter.StoryAtomStageError,match='unfinished authoring calls'):
            adapter.run_stage4(checkpoint.parent,engine)
    assert calls==[('7','8')]

@pytest.mark.parametrize('stale,package_ready,later,expected', [
    (False, True, True, True),
    (True, True, True, False),
    (False, False, True, False),
    (False, True, False, False),
])
def test_tail_resume_requires_current_complete_authorship(checkpoint, monkeypatch, stale, package_ready, later, expected):
    with sqlite3.connect(checkpoint/'store.db') as c:
        if later:
            c.execute("insert into authoring_calls values(4,'story','blocking_agent','comic','page_0001','incomplete','7')")
        if stale:
            c.execute("update nodes set stale=1 where cid='page_0001'")
    monkeypatch.setattr(adapter,'read_onboarding_config',lambda _: {})
    monkeypatch.setattr(adapter,'storyatom_project_id',lambda *_: 'story')
    monkeypatch.setattr(adapter,'sandbox_root',lambda _: checkpoint.parent)
    monkeypatch.setattr(adapter,'project_scope',lambda *_: 'comic')
    monkeypatch.setattr(adapter,'_stage3_package_complete',lambda *_: package_ready)
    assert adapter.script_tail_resume_ready(checkpoint.parent) is expected


def test_accepted_global_artifact_retires_legacy_packet_obligation(checkpoint):
    from pipeline.storyatom.authoring_checkpoint import unfinished_authorship
    with sqlite3.connect(checkpoint/'store.db') as c:
        c.execute("alter table authoring_calls add column superseded_by text default ''")
        c.execute("insert into authoring_calls values(4,'story','viewer_agent','comic','chr_0001__chr_0024','incomplete','3.5','')")
    assert unfinished_authorship(checkpoint, 'comic') == ('viewer_agent:chr_0001__chr_0024',)
    # Morpheus ignores Viewer for stage-three recovery; unfinished Viewer alone
    # must not keep stage3_authorship_complete false.
    assert stage3_authorship_complete(checkpoint, 'comic')
    with sqlite3.connect(checkpoint/'store.db') as c:
        c.execute("insert into authoring_calls values(5,'story','viewer_agent','comic','','complete','3.5','')")
        c.execute("update authoring_calls set superseded_by='global:5' where sequence=4")
    assert unfinished_authorship(checkpoint, 'comic') == ()
    assert stage3_authorship_complete(checkpoint, 'comic')


def test_incomplete_viewer_does_not_block_script_tail_resume(checkpoint, monkeypatch):
    """Legacy incomplete Viewer must not deny stage-three tail recovery."""
    with sqlite3.connect(checkpoint/'store.db') as c:
        c.execute("alter table authoring_calls add column superseded_by text default ''")
        c.execute("insert into authoring_calls values(4,'story','viewer_agent','comic','chr_0001__chr_0024','incomplete','3.5','')")
        c.execute("insert into authoring_calls values(5,'story','blocking_agent','comic','page_0001','incomplete','7','')")
    monkeypatch.setattr(adapter,'read_onboarding_config',lambda _: {})
    monkeypatch.setattr(adapter,'storyatom_project_id',lambda *_: 'story')
    monkeypatch.setattr(adapter,'sandbox_root',lambda _: checkpoint.parent)
    monkeypatch.setattr(adapter,'project_scope',lambda *_: 'comic')
    monkeypatch.setattr(adapter,'_stage3_package_complete',lambda *_: True)
    assert stage3_authorship_complete(checkpoint, 'comic')
    assert adapter.script_tail_resume_ready(checkpoint.parent) is True

