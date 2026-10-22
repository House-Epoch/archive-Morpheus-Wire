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
