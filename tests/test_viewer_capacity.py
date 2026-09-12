import json

from storyatom.waves.viewer_capacity import estimate_viewer_output


def test_observed_rates_include_only_complete_valid_disclosure_outputs(tmp_path):
    for name,tokens in [('first',9159),('second',21618),('broken',12743)]:
        usage=dict(agent='viewer_agent',parsed=name!='broken',has_more=False,finish_reason='stop',output_tokens=tokens)
        (tmp_path/f'{name}.usage.json').write_text(json.dumps(usage))
        (tmp_path/f'{name}.output.json').write_text(json.dumps({'nodes':[{'cid':f'vw_{i}'} for i in range(24)]}))
    evidence=estimate_viewer_output(tmp_path,484,131072)
    assert len(evidence['samples'])==2
    assert evidence['observed_rate_low_estimate']==184707
    assert evidence['observed_rate_high_estimate']==435963
    assert evidence['fits_observed_rates'] is False
    assert evidence['safety_threshold']==104857


def test_missing_or_malformed_evidence_does_not_become_capacity_permission(tmp_path):
    for i,value in enumerate([None,[],{}, {'nodes':None},{'nodes':['bad']}]):
        (tmp_path/f'{i}.usage.json').write_text(json.dumps(value))
        (tmp_path/f'{i}.output.json').write_text(json.dumps(value))
    assert estimate_viewer_output(tmp_path,484,131072)['fits_observed_rates'] is None
