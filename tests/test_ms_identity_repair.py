"""Exact historical identity correction through the pinned vendor SDK."""
import asyncio
import json
import subprocess
import sys
from pathlib import Path

import pytest

from core.vendor_pins import vendors_root
from pipeline.storyatom.identity_repair import checkpoint_sdk


@pytest.fixture
def checkpoint(tmp_path):
    path = tmp_path/'store.db'
    script = '''
import sys
from pathlib import Path
from storyatom.store.db import Store
from storyatom.package.speech_tags import assemble_speech_tags
with Store(Path(sys.argv[1]),'story') as s:
 s.write_node(cid='xtr_wan',type='xtr',wave='2.2',authored_by='body_roster_agent',run='paid',fields={'label':'Sister Wan'})
 s.write_node(cid='dlg_0001',type='dlg',wave='2.5',authored_by='dialogue_agent',run='paid',fields={'speaker':'cast_wan','mode':'quoted','line':'Come with me.','addressee':[]})
 s.write_node(cid='fac_house',type='fac',wave='3',authored_by='faction_agent',run='paid',fields={'members':[{'id':'cast_wan','rank':'elder'}]})
 assemble_speech_tags(s)
 c=s.begin_authoring_call(run='paid',agent='beat_agent',wave='5',scope='feature-length',target='scene_0004')
 s.finish_authoring_call(c,parsed=True,has_more=True)
'''
    subprocess.run([sys.executable,'-c',script,str(path)],cwd=vendors_root()/'story_atom',check=True)
    return path


def call(path, **kwargs):
    return asyncio.run(checkpoint_sdk(path,'story',missing='cast_wan',correct='xtr_wan',label='Sister Wan',**kwargs))


def test_corrects_only_exact_reference_slots_and_preserves_paid_history(checkpoint):
    before = call(checkpoint)
    proposal = before['proposal']
    assert len(proposal['changes']) == 3
    assert proposal['unfinished_authoring_calls']
    after = call(checkpoint,apply=True,proposal=proposal,repair_id='test-repair')
    originals = {n['cid']:n for n in before['graph']['nodes']}
    nodes = {n['cid']:n for n in after['graph']['nodes']}
    assert nodes.keys() == originals.keys()
    assert nodes['dlg_0001']['fields']['speaker'] == 'xtr_wan'
    assert nodes['dlg_0001']['fields']['line'] == originals['dlg_0001']['fields']['line']
    assert nodes['spk_dlg_0001_0001']['fields']['speaker'] == 'xtr_wan'
    assert nodes['fac_house']['fields']['members'] == [{'id':'xtr_wan','rank':'elder'}]
    assert nodes['xtr_wan'] == originals['xtr_wan']
    assert after['graph']['unfinished_authoring_calls'] == before['graph']['unfinished_authoring_calls']
    assert all(row['author']=='machine:canonical_body_recovery' for row in after['audit'])


def test_changed_review_is_rejected_without_writing(checkpoint):
    original = call(checkpoint)
    proposal = json.loads(json.dumps(original['proposal']))
    proposal['changes'][0]['after'] = 'cast_other'
    with pytest.raises(ValueError,match='Reviewed checkpoint changed'):
        call(checkpoint,apply=True,proposal=proposal)
    assert call(checkpoint)['graph'] == original['graph']


def test_does_not_guess_a_different_identity_label(checkpoint):
    with pytest.raises(ValueError,match='Exact canonical identity label required'):
        asyncio.run(checkpoint_sdk(checkpoint,'story',missing='cast_wan',correct='xtr_wan',label='Someone Else'))


def test_explicit_prop_declaration_preserves_all_existing_nodes_and_call_history(checkpoint):
    request = dict(missing='prop_fan', correct='prop_fan', label='folded fan',
        declaration={'name':'folded fan','description':'folded fan',
                     'source_quote':'She tapped the folded fan against her wrist.'})
    before = asyncio.run(checkpoint_sdk(checkpoint, 'story', **request))
    after = asyncio.run(checkpoint_sdk(checkpoint, 'story', **request, apply=True,
                                      proposal=before['proposal'], repair_id='source-prop'))
    assert [n for n in after['graph']['nodes'] if n['cid'] != 'prop_fan'] == before['graph']['nodes']
    prop = next(n for n in after['graph']['nodes'] if n['cid'] == 'prop_fan')
    assert prop['authored_by'] == 'machine:source_prop_recovery'
    assert prop['fields']['description'] == 'folded fan'
    assert after['graph']['unfinished_authoring_calls'] == before['graph']['unfinished_authoring_calls']


def test_dependency_review_is_exact_and_preserves_paid_history(checkpoint):
    script = '''
import sys,json,hashlib
from dataclasses import asdict
from pathlib import Path
from storyatom.store.db import Store
with Store(Path(sys.argv[1]),'story') as s:
 s.write_node(cid='chr_0001',type='chr',wave='3',authored_by='chrono_agent',run='paid',fields={'participants':['xtr_wan'],'line':'Sister Wan speaks.'})
 s.flag_stale([('chr_0001','Canonical identity binding corrected; review needed')],author='machine:repair',run='original-repair')
 n=s.node('chr_0001')
 print(hashlib.sha256(json.dumps(asdict(n),sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest())
'''
    hashed = subprocess.check_output([sys.executable,'-c',script,str(checkpoint)],cwd=vendors_root()/'story_atom',text=True).strip()
    reviews = [{'cid':'chr_0001','scope':None,'snapshot_digest':hashed,'repair_id':'original-repair',
                'evidence':'The event already names xtr_wan; correcting the upstream speaker handle does not change the event.'}]
    before = call(checkpoint, stale_reviews=reviews)
    invalid = [dict(reviews[0], repair_id='unrelated')]
    with pytest.raises(ValueError, match='another repair'):
        call(checkpoint, stale_reviews=invalid)
    after = call(checkpoint, stale_reviews=reviews, apply=True, proposal=before['proposal'], repair_id='review')
    assert after['graph']['unfinished_authoring_calls'] == before['graph']['unfinished_authoring_calls']
    assert after['audit'][0]['author'] == 'machine:canonical_dependency_review'
    assert after['audit'][0]['kind'] == 'stale_review'
    with pytest.raises(ValueError, match='snapshot changed'):
        call(checkpoint, stale_reviews=reviews)
