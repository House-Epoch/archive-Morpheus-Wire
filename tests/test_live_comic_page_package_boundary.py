import json

import pytest

from pipeline.storyatom.adapter import StoryAtomStageError, _require_stage3_comic_package
from web.sidecar_pipeline_jobs import pipeline_execution_state_from_row


def test_comic_script_refuses_live_page_tiling_gap_before_review(tmp_path):
    graph = tmp_path / 'graph'
    graph.mkdir()
    handoff = graph / 'generation_packages.comic.json'
    handoff.write_text(json.dumps({
        'format': 'storyatom.generation_packages.v1',
        'scope': 'comic',
        'authoring_revision': 'sha256:sample',
        'packages': [],
        'gaps': [{'kind': 'page_tiling_unknown', 'where': 'page_0002',
                  'detail': "'six_panel' is not canonical"}],
    }), encoding='utf-8')
    with pytest.raises(StoryAtomStageError, match='page_tiling_unknown@page_0002'):
        _require_stage3_comic_package(tmp_path)
    handoff.write_text(json.dumps({
        'format': 'storyatom.generation_packages.v1',
        'scope': 'comic',
        'authoring_revision': 'sha256:sample',
        'packages': [],
        'gaps': [],
    }), encoding='utf-8')
    _require_stage3_comic_package(tmp_path)


def test_package_contract_failure_requires_system_repair():
    state = pipeline_execution_state_from_row({
        'job_key': 'script_generation', 'status': 'error',
        'payload': {'failure_cause': 'storyatom_package_incomplete'},
    })
    assert state['action'] == 'none'
    assert state['retryable'] is False
    assert state['recoveryMode'] == 'system'
    assert 'production package' in state['displayMessage']
