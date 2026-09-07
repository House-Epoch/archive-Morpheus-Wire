import sqlite3
from types import SimpleNamespace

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
        ''')
    return root


def test_complete_fanout_is_recovered_from_fresh_copied_checkpoint(checkpoint,tmp_path):
    import shutil
    hydrated = tmp_path/'new-worker'/'story'
    hydrated.mkdir(parents=True)
    shutil.copy2(checkpoint/'store.db',hydrated/'store.db')
    assert stage3_authorship_complete(hydrated,'comic')
    assert not stage3_authorship_complete(hydrated,'feature-length')


@pytest.mark.parametrize('mutation', [
    "delete from authoring_calls where target='page_0002'",
    "update authoring_calls set status='started' where target='page_0002'",
    "update nodes set stale=1 where cid='page_0001'",
    "insert into authoring_calls values(4,'story','panel_agent','comic','page_0002','incomplete')",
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
        return SimpleNamespace(ok=True)
    engine = SimpleNamespace(run_waves=lambda **kwargs: paid.append(kwargs),package=package)
    for _ in range(2):
        result = adapter.run_stage3(checkpoint.parent,engine)
        assert result.ok and result.phases == ()
    assert not paid
    assert len(packages)==2
