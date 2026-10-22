"""Native-file host contract tests; story and image inputs are test fixtures."""
import json
from pathlib import Path
import pytest
from contracts.local_story_atom import LocalStoryAtom
from contracts.local_mcp_runtime import ContractError


def test_native_navigator_and_verification_follow_real_store(tmp_path):
    service = LocalStoryAtom(tmp_path)
    assert not service.call('verify_workspace', {})['verified']
    started = service.call('story_atom_start', {'name': 'UI fixture', 'text': 'Mara lights a lantern.', 'expectedRevision': 0})
    view = service.call('open_workspace', {})
    assert view['projectId'] == started['project_id']
    assert view['timePoints'][0]['text'] == 'Mara lights a lantern.'
    assert view['stream']['revision'] == service.store.read()['revision']
    assert service.call('verify_workspace', {})['verified']
    assert service.call('service_status', {})['build']
    with pytest.raises(ContractError):
        service.call('open_workspace', {'project_id': 'wrong'})
    for invalid in [None, [], 0]:
        with pytest.raises(ContractError):
            service.call('open_workspace', invalid)
    assert LocalStoryAtom(tmp_path).call('open_workspace', {})['timePoints'] == view['timePoints']


def test_missing_media_is_not_verified(tmp_path):
    service = LocalStoryAtom(tmp_path)
    service.call('story_atom_start', {'name': 'fixture', 'text': 'Mara waits.', 'expectedRevision': 0})
    doc = service.store.read()
    doc['nodes'].append({'id': '__morpheus_media__', 'type': 'morpheus_media_state', 'fields': {'format':1,'media': {'fixture': {'media_id':'fixture','clean_path':'missing.png'}},'links':{}}})
    # Corrupt-media fixture, deliberately written only in this disposable test.
    service.store._write(doc)
    check = service.call('verify_workspace', {})
    assert check['verified'] is False
    assert check['missingMedia'] == ['fixture']


def test_agent_timeline_tools_use_real_shared_host(tmp_path):
    service = LocalStoryAtom(tmp_path)
    timeline = service.call('timeline_read', {})
    assert len(timeline['tracks']) == 4
    timeline['tracks'][0]['name'] = 'Agent edit'
    saved = service.call('timeline_save', {'timeline': timeline, 'expectedRevision': 0})
    assert saved['revision'] == 1
    assert service.call('timeline_read', {})['tracks'][0]['name'] == 'Agent edit'
    with pytest.raises(ContractError, match='changed on disk'):
        service.call('timeline_save', {'timeline': timeline, 'expectedRevision': 0})
    with pytest.raises(ContractError, match='changed before rendering'):
        service.call('timeline_render', {'expectedRevision': 0})


def test_timeline_schema_names_missing_metadata_and_clip_identity(tmp_path):
    service=LocalStoryAtom(tmp_path)
    timeline=service.call('timeline_read', {})
    del timeline['revision']
    with pytest.raises(ContractError,match="'revision' is a required property"):
        service.call('timeline_save',{'timeline':timeline,'expectedRevision':0})
    timeline['revision']=0
    timeline['clips']=[{'trackId':'v1','kind':'video','path':'test-only-missing.mp4','start':0,'trim':0,'duration':90,'volume':1}]
    with pytest.raises(ContractError,match="'id' is a required property"):
        service.call('timeline_save',{'timeline':timeline,'expectedRevision':0})
    assert service.call('timeline_read',{})['revision']==0


def test_skill_discovery_preserves_story_entry_and_exposes_media_catalog(tmp_path):
    service=LocalStoryAtom(tmp_path)
    discovery=service.call('get_skill',{})
    assert discovery['skill']=='story-atom' and discovery['text']
    names={s['name'] for s in discovery['skills']}
    assert {'morpheus_provider_execution','morpheus_generate_references'}<=names
    page=service.call('get_skill',{'skill':'morpheus_provider_execution','offset':0,'limit':500})
    assert len(page['content'])==500 and page['next_offset']==500
    assert service.store.read()['revision']==0


def test_python_video_host_forwards_custom_browser_path_to_real_child(tmp_path,monkeypatch):
    from contracts import local_video
    custom=str(tmp_path/'installed-browsers')
    monkeypatch.setenv('PLAYWRIGHT_BROWSERS_PATH',custom)
    run=local_video.subprocess.run
    observed=[]
    def inspect_child(*args,**kwargs):
        observed.append(kwargs['env'].get('PLAYWRIGHT_BROWSERS_PATH'))
        return run(*args,**kwargs)
    monkeypatch.setattr(local_video.subprocess,'run',inspect_child)
    assert local_video.call(tmp_path,'timeline_read',{})['revision']==0
    assert observed==[custom]
