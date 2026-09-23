"""Gateway projection parity; native UI and real DB evidence are separate."""
import asyncio
import threading
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace

import pytest
from fastapi import HTTPException

from tests.test_gateway_bridge_project_routes import _deps
from web.routes import gateway_bridge_projects


@pytest.fixture
def workspace(monkeypatch, tmp_path):
    import pipeline.storyatom.v15_graph as graph
    import web.production_output as output
    import web.workspace_snapshot as snapshots
    from pipeline.storyatom import consumption

    monkeypatch.setenv('MORPHEUSWIRE_MS_DIRECTOR_ENABLED', 'true')
    monkeypatch.setattr(gateway_bridge_projects, '_workspace_refreshed_at', {})
    monkeypatch.setattr(gateway_bridge_projects, '_workspace_refresh_locks', {})
    project_dir = tmp_path / 'owner_1' / 'project_1'
    project_dir.mkdir(parents=True)
    (project_dir / 'project_manifest.json').write_text('{}', encoding='utf-8')
    cached = {'project': {'id': 'project_1'}, 'storyboardFrames': [{'id': 'legacy_frame'}],
        'timelineFrames': [{'id': 'legacy_clip'}], 'beatFrameSets': [{'ready': True}],
        'timelineBeatSlots': [{'id': 'legacy_beat'}], 'dialogueBlocks': [{'id': 'legacy_dialogue'}],
        'reports': {'finalExport': 'legacy.mp4'}}
    calls = {}
    main_thread = threading.get_ident()
    state = threading.local()
    original_scope = graph.story_atom_graph_read_scope

    @contextmanager
    def scoped():
        assert threading.get_ident() != main_thread
        state.depth = getattr(state, 'depth', 0) + 1
        try:
            with original_scope():
                yield
        finally:
            state.depth -= 1

    def read_snapshot(project_id, directory):
        assert project_id == 'project_1' and directory == project_dir
        assert threading.get_ident() != main_thread and state.depth > 0
        calls['snapshots'] = calls.get('snapshots', 0) + 1
        return cached

    def revision(directory):
        assert directory == project_dir
        assert threading.get_ident() != main_thread and state.depth > 0
        calls['revisions'] = calls.get('revisions', 0) + 1
        return 'current-source', 'package', True

    persistence = object()
    deps = _deps(tmp_path, calls, get_projects_persistence=lambda _client: persistence,
        schedule_background=asyncio.create_task)
    control = {'projection': None}

    async def project_output(client, *, project_id, user_id, authoring_revision):
        assert client is persistence
        assert (project_id, user_id, authoring_revision) == ('project_1', 'owner_1', 'current-source')
        calls['projections'] = calls.get('projections', 0) + 1
        assert calls['projections'] == calls['snapshots'] == calls['revisions']
        if isinstance(control['projection'], Exception):
            raise control['projection']
        return deepcopy(control['projection'])

    monkeypatch.setattr(graph, 'story_atom_graph_read_scope', scoped)
    monkeypatch.setattr(snapshots, 'build_workspace_snapshot', read_snapshot)
    monkeypatch.setattr(consumption, 'resolve_presentation_revision', revision)
    monkeypatch.setattr(output, 'project_production_output', project_output)
    return deps, control, cached, calls


def projection(generated=False):
    return {'project_id': 'project_1', 'run_id': 'active-run', 'frames': [{
        'id': 'frame_1', 'generated_media_id': 'media_1', 'scene_id': 'scene_1', 'sequence': 1,
        'chronology_context': {'chr_id': 'chr_1', 'summary': 'Current generated moment.'},
        'prompt': 'Exact current prompt', 'preview_url': 'https://storage.example/current.png',
        'generated': True, 'media_status': 'generated'}] if generated else [], 'clips': [], 'clips_complete': False}


@pytest.mark.parametrize('stage', ['pending_preparation', 'generated', 'no_active_run'])
def test_gateway_replaces_legacy_media_for_every_active_run(workspace, stage):
    deps, control, cached, calls = workspace
    control['projection'] = None if stage == 'no_active_run' else projection(stage == 'generated')
    result = asyncio.run(gateway_bridge_projects.bridge_project_workspace('project_1', object(), deps=deps))
    assert calls['projections'] == 1
    if stage == 'no_active_run':
        assert result['storyboardFrames'] == [{'id': 'legacy_frame'}]
        assert result['beatFrameSets'] == [{'ready': True}]
    else:
        assert [row['id'] for row in result['storyboardFrames']] == (['frame_1'] if stage == 'generated' else [])
        if stage == 'generated':
            assert result['productionOutput']['frames'][0]['generated_media_id'] == 'media_1'
            assert result['storyboardFrames'][0]['imageUrl'] == 'https://storage.example/current.png'
            assert not ({'accepted', 'acceptance', 'reviews'}
                & set(result['productionOutput']['frames'][0]))
        assert result['productionOutput']['run_id'] == 'active-run'
        assert result['timelineFrames'] == result['beatFrameSets'] == result['timelineBeatSlots'] == result['dialogueBlocks'] == []
        assert result['reports']['finalExport'] is None
    assert cached['storyboardFrames'] == [{'id': 'legacy_frame'}]


def test_gateway_refresh_reads_current_generated_media_after_reusing_cached_story(workspace):
    deps, control, cached, calls = workspace
    control['projection'] = projection()
    pending = asyncio.run(gateway_bridge_projects.bridge_project_workspace('project_1', object(), deps=deps))
    control['projection'] = projection(generated=True)
    generated = asyncio.run(gateway_bridge_projects.bridge_project_workspace('project_1', object(), deps=deps))
    assert pending['storyboardFrames'] == []
    assert generated['storyboardFrames'][0]['id'] == 'frame_1'
    assert generated['productionOutput']['frames'][0]['generated_media_id'] == 'media_1'
    assert calls['projections'] == 2
    assert cached['storyboardFrames'] == [{'id': 'legacy_frame'}]


@pytest.mark.parametrize('failure', [ValueError('Conflicting cloud take'), RuntimeError('Persistence unavailable')])
def test_gateway_projection_error_never_falls_back_to_legacy_media(workspace, failure):
    deps, control, cached, _calls = workspace
    control['projection'] = failure
    result = asyncio.run(gateway_bridge_projects.bridge_project_workspace('project_1', object(), deps=deps))
    assert result['storyboardFrames'] == []
    assert result['timelineFrames'] == result['beatFrameSets'] == result['timelineBeatSlots'] == result['dialogueBlocks'] == []
    assert result['productionOutput']['run_id'] is None
    assert cached['storyboardFrames'] == [{'id': 'legacy_frame'}]


def test_gateway_missing_persistence_never_presents_legacy_media(workspace):
    deps, _control, cached, calls = workspace
    deps = replace(deps, get_projects_persistence=lambda _client: None)
    result = asyncio.run(gateway_bridge_projects.bridge_project_workspace('project_1', object(), deps=deps))
    assert result['storyboardFrames'] == []
    assert result['timelineFrames'] == []
    assert result['productionOutput']['run_id'] is None
    assert 'projections' not in calls
    assert cached['storyboardFrames'] == [{'id': 'legacy_frame'}]


def test_gateway_disabled_director_preserves_legacy_workspace(workspace, monkeypatch):
    deps, control, _cached, calls = workspace
    monkeypatch.setenv('MORPHEUSWIRE_MS_DIRECTOR_ENABLED', 'false')
    control['projection'] = RuntimeError('Disabled feature must not query production output')
    result = asyncio.run(gateway_bridge_projects.bridge_project_workspace('project_1', object(), deps=deps))
    assert result['storyboardFrames'] == [{'id': 'legacy_frame'}]
    assert 'projections' not in calls and 'revisions' not in calls
