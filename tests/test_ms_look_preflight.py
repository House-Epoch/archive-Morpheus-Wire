"""Sanitized structure of the captured paid draft; no real approval or media."""
import json
import subprocess
import sys
from copy import deepcopy

from storyatom.contracts import digest
from storyatom.contracts.look import preflight_look
from storyatom.contracts.visual_authoring import accept_visual_development
from tests import test_ms_visual_authoring as visual_fixture


def captured_structure():
    owner = visual_fixture.VisualAuthoringTests()
    owner.setUp()
    value = owner.response()
    bible = value['result']
    # Preserve the observed operation/type/lock relationships; source prose and
    # cloud identifiers are intentionally replaced with the canonical fixture.
    fields = ('animation_grammar', 'camera_grammar', 'forbidden_treatments', 'lighting_grammar')
    bible['locks'] = [{'pointer': '/values/'+field, 'source_id': 'cast_mara',
        'reason': 'Preserve the canonical source constraint.'} for field in fields]
    bible['overrides'] = [{'scope_id': 'scene_01', 'pointer': '/values/'+field,
        'operation': 'append', 'value': 'Retain this scene-specific source detail.',
        'reason': 'Complete source coverage.'} for field in fields]
    bible['unresolved_decisions'] = ['Six creative choices remain for the owner.']
    return owner, value


def test_captured_locked_scalar_appends_report_every_issue_without_approving_or_mutating():
    _, value = captured_structure()
    original = deepcopy(value['result'])
    result = preflight_look(value['result'])
    assert result['valid'] is False and result['automatic_acceptance'] is False
    assert result['bible_sha256'] == digest(original)
    assert len(result['issues']) == 8
    assert {issue['code'] for issue in result['issues']} == {'LOOK_LOCKED', 'LOOK_APPEND'}
    assert {issue['override_index'] for issue in result['issues']} == {0, 1, 2, 3}
    assert all(issue['owner'] == 'visual_development' and issue['message'] for issue in result['issues'])
    assert value['result'] == original and value['result']['approval'] == 'draft'


def test_paid_invalid_draft_retains_exact_text_and_has_only_a_repair_candidate():
    owner, value = captured_structure()
    raw = json.dumps(value, indent=3)
    receipt = accept_visual_development(prepared=owner.prepared(), raw_response=raw)
    assert receipt['status'] == 'rejected' and receipt['result'] is None
    assert receipt['raw_response'] == raw and receipt['response'] == value
    assert receipt['draft_result'] == value['result']
    assert receipt['diagnostic']['code'] == 'INVALID_LOOK_SEMANTICS'
    assert receipt['diagnostic']['preflight']['bible_sha256'] == digest(value['result'])


def test_valid_array_append_on_an_unlocked_field_remains_a_draft():
    owner, value = captured_structure()
    bible = value['result']
    bible['locks'] = []
    for override in bible['overrides']:
        override['value'] = [override['value']]
    assert preflight_look(bible)['valid'] is True
    assert owner.accept(value)['status'] == 'accepted'
    assert bible['approval'] == 'draft' and bible['unresolved_decisions']


def test_invalid_lock_and_required_field_clear_are_actionable():
    _, value = captured_structure()
    bible = value['result']
    bible['locks'] = [{'pointer': '/values/missing', 'source_id': 'cast_mara', 'reason': 'Fixture'}]
    bible['overrides'] = [{**bible['overrides'][0], 'operation': 'clear', 'value': None}]
    result = preflight_look(bible)
    assert result['valid'] is False
    assert any('lock_index' in issue for issue in result['issues'])
    assert any(issue['code'] == 'LOOK_REQUIRED' for issue in result['issues'])


def test_resulting_override_value_is_checked_against_visual_values():
    _, value = captured_structure()
    bible = value['result']
    bible['locks'] = []
    bible['overrides'] = [{**bible['overrides'][0], 'operation': 'replace', 'value': 7}]
    result = preflight_look(bible)
    assert result['valid'] is False and result['issues'][0]['override_index'] == 0


def test_pure_subprocess_preflight_never_needs_or_emits_approved_bible():
    _, value = captured_structure()
    response = subprocess.run([sys.executable, '-m', 'storyatom.contracts'], input=json.dumps({
        'operation': 'preflight_look', 'context': {'bible': value['result']}}),
        text=True, capture_output=True, check=False)
    assert response.returncode == 0, response.stdout
    result = json.loads(response.stdout)['result']
    assert result['valid'] is False and len(result['issues']) == 8
    assert 'approval' not in result and 'values' not in result
